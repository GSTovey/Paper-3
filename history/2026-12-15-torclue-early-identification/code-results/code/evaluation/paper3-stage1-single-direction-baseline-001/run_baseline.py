#!/usr/bin/env python3
"""Run the first single-direction ToP/Pure feasibility baseline.

The runner consumes the user-confirmed operational-scope Vast flow manifest and
its capture-order event sidecar.  It is deliberately limited to full observed
candidate-flow summaries: it does not claim online validity, real arrival
order, or independent flow-label provenance.  Use the explicit opt-in flag
before running it so conditional labels cannot be mistaken for final evidence.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


FEATURE_NAMES = (
    "event_count", "payload_event_count", "frame_bytes", "payload_bytes",
    "payload_mean", "payload_std", "iat_mean_ms", "iat_std_ms",
    "first_to_last_ms", "burst_count", "direction_switch_rate",
)


def stable_int(value: str) -> int:
    return int(hashlib.sha256(value.encode("utf-8")).hexdigest()[:16], 16)


def read_manifest(path: Path, max_per_pair_condition: int) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
    rows: list[dict[str, str]] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            condition = row.get("condition", "").lower()
            if condition not in {"top", "pure"}:
                continue
            candidate_id = row.get("candidate_id", "")
            pair_key = row.get("pair_key", "")
            if not candidate_id or not pair_key:
                continue
            row["label"] = "1" if condition == "top" else "0"
            rows.append(row)

    # Candidate streams are numerous and uneven across PCAPs.  If a cap is
    # requested, choose by a stable hash rather than packet volume or score.
    if max_per_pair_condition > 0:
        grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
        for row in rows:
            grouped[(row["pair_key"], row["condition"])].append(row)
        selected = []
        for key, values in grouped.items():
            values.sort(key=lambda row: stable_int(row["candidate_id"]))
            selected.extend(values[:max_per_pair_condition])
        rows = selected

    selected_ids = {row["candidate_id"] for row in rows}
    metadata = {
        row["candidate_id"]: {
            "label": int(row["label"]),
            "wrapper": row.get("wrapper", ""),
            "site": row.get("site", ""),
            "pair_key": row["pair_key"],
            "condition": row["condition"],
        }
        for row in rows
    }
    return metadata, {
        "manifest": str(path),
        "selected_rows": len(rows),
        "selected_ids": selected_ids,
        "labels": {"top": sum(int(row["label"]) for row in rows), "pure": sum(int(not int(row["label"])) for row in rows)},
        "selection_rule": "stable_candidate_hash_within_pair_condition" if max_per_pair_condition > 0 else "all_manifest_rows",
    }


def new_stat() -> dict[str, float | None]:
    return {
        "events": 0.0, "payload_events": 0.0, "frame_bytes": 0.0,
        "payload_bytes": 0.0, "payload_sum_sq": 0.0, "payload_sum": 0.0,
        "first_timestamp": None, "last_timestamp": None,
        "previous_timestamp": None, "iat_count": 0.0,
        "iat_sum": 0.0, "iat_sum_sq": 0.0, "switches": 0.0,
    }


def new_accumulator() -> dict[str, object]:
    return {"all": new_stat(), "up": new_stat(), "down": new_stat(), "last_direction": None}


def update_stat(stat: dict[str, float | None], timestamp: float, frame_length: int, payload_length: int) -> None:
    previous = stat["previous_timestamp"]
    if previous is not None:
        iat = max(timestamp - float(previous), 0.0) * 1000.0
        stat["iat_count"] = float(stat["iat_count"]) + 1.0
        stat["iat_sum"] = float(stat["iat_sum"]) + iat
        stat["iat_sum_sq"] = float(stat["iat_sum_sq"]) + iat * iat
    if stat["first_timestamp"] is None:
        stat["first_timestamp"] = timestamp
    stat["previous_timestamp"] = timestamp
    stat["last_timestamp"] = timestamp
    stat["events"] = float(stat["events"]) + 1.0
    stat["frame_bytes"] = float(stat["frame_bytes"]) + float(frame_length)
    if payload_length > 0:
        stat["payload_events"] = float(stat["payload_events"]) + 1.0
        stat["payload_bytes"] = float(stat["payload_bytes"]) + float(payload_length)
        stat["payload_sum"] = float(stat["payload_sum"]) + float(payload_length)
        stat["payload_sum_sq"] = float(stat["payload_sum_sq"]) + float(payload_length) ** 2


def consume_events(events_dir: Path, metadata: dict[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    accumulators = {candidate_id: new_accumulator() for candidate_id in metadata}
    paths = sorted(events_dir.glob("events_*.jsonl.gz"))
    if not paths:
        raise FileNotFoundError(f"No events_*.jsonl.gz files in {events_dir}")
    for part_path in paths:
        with gzip.open(part_path, "rt", encoding="utf-8") as handle:
            for line in handle:
                event = json.loads(line)
                candidate_id = str(event.get("candidate_id", ""))
                accumulator = accumulators.get(candidate_id)
                if accumulator is None:
                    continue
                timestamp = float(event.get("timestamp", 0.0))
                frame_length = int(event.get("frame_length", 0) or 0)
                payload_length = int(event.get("tcp_payload_length", event.get("payload_length", 0)) or 0)
                raw_direction = str(event.get("direction", "unknown"))
                direction = {"client_to_proxy": "up", "proxy_to_client": "down"}.get(raw_direction)
                update_stat(accumulator["all"], timestamp, frame_length, payload_length)
                if direction is not None:
                    update_stat(accumulator[direction], timestamp, frame_length, payload_length)
                previous_direction = accumulator["last_direction"]
                if previous_direction is not None and previous_direction != raw_direction:
                    accumulator["all"]["switches"] = float(accumulator["all"]["switches"]) + 1.0
                accumulator["last_direction"] = raw_direction
    return accumulators


def feature_vector(accumulator: dict[str, object], direction: str) -> np.ndarray | None:
    stat_key = {"up": "up", "down": "down", "bidirectional": "all"}.get(direction)
    if stat_key is None:
        raise ValueError(direction)
    stat = accumulator[stat_key]
    if float(stat["events"]) == 0.0:
        return None
    payload_count = float(stat["payload_events"])
    payload_mean = float(stat["payload_sum"]) / max(payload_count, 1.0)
    payload_variance = float(stat["payload_sum_sq"]) / max(payload_count, 1.0) - payload_mean * payload_mean
    payload_std = math.sqrt(max(payload_variance, 0.0))
    iat_count = float(stat["iat_count"])
    iat_mean = float(stat["iat_sum"]) / max(iat_count, 1.0)
    iat_variance = float(stat["iat_sum_sq"]) / max(iat_count, 1.0) - iat_mean * iat_mean
    iat_std = math.sqrt(max(iat_variance, 0.0))
    first_timestamp = float(stat["first_timestamp"])
    last_timestamp = float(stat["last_timestamp"])
    event_count = float(stat["events"])
    switches = float(accumulator["all"]["switches"]) if direction == "bidirectional" else 0.0
    return np.asarray([
        event_count, payload_count, float(stat["frame_bytes"]), float(stat["payload_bytes"]),
        payload_mean, payload_std, iat_mean, iat_std,
        max(last_timestamp - first_timestamp, 0.0) * 1000.0,
        float(switches + 1.0), float(switches / max(float(accumulator["all"]["events"]) - 1.0, 1.0)),
    ], dtype=float)


def threshold_for_fpr(calibration_y: np.ndarray, calibration_scores: np.ndarray, target_fpr: float) -> float:
    negatives = calibration_scores[calibration_y == 0]
    if not len(negatives):
        return float("nan")
    threshold_index = min(max(int(math.ceil((1.0 - target_fpr) * len(negatives))) - 1, 0), len(negatives) - 1)
    return float(np.sort(negatives)[threshold_index])


def metrics_at_threshold(y_true: np.ndarray, scores: np.ndarray, threshold: float) -> tuple[float, float]:
    if not np.isfinite(threshold):
        return float("nan"), float("nan")
    positives = y_true == 1
    negatives = y_true == 0
    return float(np.mean(scores[positives] >= threshold)) if np.any(positives) else float("nan"), float(np.mean(scores[negatives] >= threshold)) if np.any(negatives) else float("nan")


def evaluate_direction(metadata: dict[str, dict[str, object]], accumulators: dict[str, dict[str, object]], test_wrapper: str, direction: str, seed: int) -> dict[str, object]:
    rows = []
    for candidate_id, info in metadata.items():
        if info["wrapper"] == test_wrapper:
            split = "test"
        else:
            split = "development"
        vector = feature_vector(accumulators[candidate_id], direction)
        if vector is not None:
            rows.append((candidate_id, info, vector, split))
    if not rows:
        return {"direction": direction, "test_wrapper": test_wrapper, "status": "no_features"}
    X = np.stack([row[2] for row in rows])
    y = np.asarray([int(row[1]["label"]) for row in rows], dtype=int)
    # Website groups keep training and calibration from sharing the same site.
    # The held-out wrapper remains the test boundary; cross-wrapper site
    # overlap is reported as a separate protocol limitation until the full
    # website/capture matrix is assembled.
    groups = np.asarray([str(row[1]["site"]) for row in rows])
    dev = np.asarray([row[3] == "development" for row in rows])
    if dev.sum() < 10 or (~dev).sum() < 10 or len(np.unique(y[dev])) < 2 or len(np.unique(y[~dev])) < 2:
        return {"direction": direction, "test_wrapper": test_wrapper, "status": "insufficient_split", "rows": int(len(rows))}
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=seed)
    dev_indices = np.where(dev)[0]
    train_local, calibration_local = next(splitter.split(X[dev], y[dev], groups[dev]))
    train_indices, calibration_indices = dev_indices[train_local], dev_indices[calibration_local]
    if len(np.unique(y[train_indices])) < 2 or len(np.unique(y[calibration_indices])) < 2:
        return {"direction": direction, "test_wrapper": test_wrapper, "status": "insufficient_calibration_classes", "rows": int(len(rows))}
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, class_weight="balanced", random_state=seed))
    model.fit(X[train_indices], y[train_indices])
    calibration_y = y[calibration_indices]
    calibration_scores = model.predict_proba(X[calibration_indices])[:, 1]
    test_indices = np.where(~dev)[0]
    test_scores = model.predict_proba(X[test_indices])[:, 1]
    result: dict[str, object] = {
        "direction": direction, "test_wrapper": test_wrapper, "status": "ok",
        "train_rows": int(len(train_indices)), "calibration_rows": int(len(calibration_indices)),
        "test_rows": int(len(test_indices)), "test_top": int(y[test_indices].sum()),
        "test_pure": int((y[test_indices] == 0).sum()),
        "test_auroc": float(roc_auc_score(y[test_indices], test_scores)),
        "test_auprc": float(average_precision_score(y[test_indices], test_scores)),
        "conditional_label_scope": True, "event_order": "capture_time_order",
        "online_validity": False,
    }
    for target in (0.01, 0.001):
        threshold = threshold_for_fpr(calibration_y, calibration_scores, target)
        recall, fpr = metrics_at_threshold(y[test_indices], test_scores, threshold)
        result[f"threshold_at_fpr_{target}"] = threshold
        result[f"recall_at_fpr_{target}"] = recall
        result[f"empirical_fpr_at_target_{target}"] = fpr
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--events-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--test-wrapper", required=True)
    parser.add_argument("--max-per-pair-condition", type=int, default=0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--allow-conditional-operational-labels", action="store_true")
    args = parser.parse_args()
    if not args.allow_conditional_operational_labels:
        raise SystemExit("Refusing to run: pass --allow-conditional-operational-labels for the user-confirmed conditional flow scope")
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {args.output}")
    args.output.mkdir(parents=True)
    metadata, selection = read_manifest(args.manifest, args.max_per_pair_condition)
    accumulators = consume_events(args.events_dir, metadata)
    if args.test_wrapper == "all":
        test_wrappers = sorted({str(info["wrapper"]) for info in metadata.values()})
    else:
        test_wrappers = [value.strip() for value in args.test_wrapper.split(",") if value.strip()]
    results = [
        evaluate_direction(metadata, accumulators, test_wrapper, direction, args.seed)
        for test_wrapper in test_wrappers
        for direction in ("up", "down", "bidirectional")
    ]
    payload = {
        "manifest": str(args.manifest), "events_dir": str(args.events_dir),
        "test_wrapper": args.test_wrapper, "selection": {k: v for k, v in selection.items() if k != "selected_ids"},
        "directions": results, "feature_names": FEATURE_NAMES,
        "conditional_label_scope": True, "event_order": "capture_time_order",
        "arrival_order_available": False, "online_validity": False,
    }
    (args.output / "baseline_results.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
