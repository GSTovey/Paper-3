#!/usr/bin/env python3
"""Mechanism analysis for the first single-direction ToP feasibility gate.

The analysis uses the user-confirmed operational-scope Vast candidate manifest
and capture-order event sidecar.  It is diagnostic evidence, not an online
detector: all labels remain conditional and no arrival-order claim is made.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


BUDGETS = (16, 32, 64, 128, 256)
DIRECTIONS = ("up", "down", "bidirectional")
FEATURE_NAMES = (
    "event_count", "payload_event_count", "frame_bytes", "payload_bytes",
    "payload_mean", "payload_std", "iat_mean_ms", "iat_std_ms",
    "first_to_last_ms", "burst_count", "direction_switch_rate",
)


def stable_hash(value: str) -> int:
    return int(hashlib.sha256(value.encode("utf-8")).hexdigest()[:16], 16)


def new_stat() -> dict[str, float | None]:
    return {
        "events": 0.0, "payload_events": 0.0, "frame_bytes": 0.0,
        "payload_bytes": 0.0, "payload_sum": 0.0, "payload_sum_sq": 0.0,
        "first_timestamp": None, "last_timestamp": None,
        "previous_timestamp": None, "iat_count": 0.0,
        "iat_sum": 0.0, "iat_sum_sq": 0.0,
    }


def new_state() -> dict[str, object]:
    return {"all": new_stat(), "up": new_stat(), "down": new_stat(), "last_direction": None, "snapshots": {}}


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


def vector(stat: dict[str, float | None], direction: str, switches: float) -> np.ndarray | None:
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
    first = float(stat["first_timestamp"])
    last = float(stat["last_timestamp"])
    all_events = float(stat["events"])
    switch_value = switches if direction == "bidirectional" else 0.0
    return np.asarray([
        all_events, payload_count, float(stat["frame_bytes"]), float(stat["payload_bytes"]),
        payload_mean, payload_std, iat_mean, iat_std,
        max(last - first, 0.0) * 1000.0,
        switch_value + 1.0,
        switch_value / max(all_events - 1.0, 1.0),
    ], dtype=float)


def snapshot(state: dict[str, object]) -> dict[str, list[float] | None]:
    switches = float(state.get("switches", 0.0))
    return {
        direction: (vector(state["all" if direction == "bidirectional" else direction], direction, switches).tolist()
                   if vector(state["all" if direction == "bidirectional" else direction], direction, switches) is not None else None)
        for direction in DIRECTIONS
    }


def read_manifest(path: Path) -> tuple[dict[str, dict[str, object]], dict[str, object], dict[str, dict[str, int]]]:
    rows: list[dict[str, str]] = []
    pair_counts: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            condition = row.get("condition", "").lower()
            if condition not in {"top", "pure"}:
                continue
            pair_key = row.get("pair_key", "")
            candidate_id = row.get("candidate_id", "")
            if not pair_key or not candidate_id:
                continue
            row["label"] = "1" if condition == "top" else "0"
            rows.append(row)
            pair_counts[(pair_key, condition)].append(row)

    selected_rows = []
    for key, candidates in pair_counts.items():
        candidates.sort(key=lambda row: stable_hash(row["candidate_id"]))
        selected_rows.append(candidates[0])
    metadata = {
        row["candidate_id"]: {
            "label": int(row["label"]), "wrapper": row.get("wrapper", ""),
            "site": row.get("site", ""), "pair_key": row["pair_key"],
            "condition": row["condition"],
        }
        for row in selected_rows
    }
    multiplicity: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in rows:
        key = (row.get("wrapper", ""), row.get("condition", ""))
        multiplicity[key][row["pair_key"]] += 1
    multiplicity_rows: dict[str, dict[str, int]] = {}
    for (wrapper, condition), values in multiplicity.items():
        counts = np.asarray(list(values.values()), dtype=float)
        multiplicity_rows[f"{wrapper}:{condition}"] = {
            "candidate_rows": int(sum(values.values())),
            "unique_pairs": int(len(values)),
            "min_per_pair": int(np.min(counts)) if len(counts) else 0,
            "median_per_pair": int(np.median(counts)) if len(counts) else 0,
            "p95_per_pair": int(np.quantile(counts, 0.95)) if len(counts) else 0,
            "max_per_pair": int(np.max(counts)) if len(counts) else 0,
        }
    return metadata, {
        "all_candidate_rows": len(rows),
        "selected_rows": len(selected_rows),
        "selected_top": sum(int(row["label"]) for row in selected_rows),
        "selected_pure": sum(int(not int(row["label"])) for row in selected_rows),
        "selection_rule": "stable_candidate_hash_first_within_pair_condition",
    }, multiplicity_rows


def consume_events(events_dir: Path, metadata: dict[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    states = {candidate_id: new_state() for candidate_id in metadata}
    for part_path in sorted(events_dir.glob("events_*.jsonl.gz")):
        with gzip.open(part_path, "rt", encoding="utf-8") as handle:
            for line in handle:
                event = json.loads(line)
                candidate_id = str(event.get("candidate_id", ""))
                state = states.get(candidate_id)
                if state is None:
                    continue
                timestamp = float(event.get("timestamp", 0.0))
                frame_length = int(event.get("frame_length", 0) or 0)
                payload_length = int(event.get("tcp_payload_length", event.get("payload_length", 0)) or 0)
                raw_direction = str(event.get("direction", "unknown"))
                direction = {"client_to_proxy": "up", "proxy_to_client": "down"}.get(raw_direction)
                update_stat(state["all"], timestamp, frame_length, payload_length)
                if direction is not None:
                    update_stat(state[direction], timestamp, frame_length, payload_length)
                if "switches" not in state:
                    state["switches"] = 0.0
                if state["last_direction"] is not None and state["last_direction"] != raw_direction:
                    state["switches"] = float(state["switches"]) + 1.0
                state["last_direction"] = raw_direction
                event_count = int(state["all"]["events"])
                if event_count in BUDGETS:
                    state["snapshots"][str(event_count)] = snapshot(state)
    for state in states.values():
        state["snapshots"]["full"] = snapshot(state)
    return states


def rows_for_budget(states: dict[str, dict[str, object]], metadata: dict[str, dict[str, object]], budget: str, direction: str) -> tuple[np.ndarray, np.ndarray, list[str], list[str], list[str], list[str]]:
    X, y, wrappers, sites, pairs, ids = [], [], [], [], [], []
    for candidate_id, state in states.items():
        snap = state["snapshots"].get(str(budget))
        if not snap or snap.get(direction) is None:
            continue
        info = metadata[candidate_id]
        X.append(snap[direction]); y.append(int(info["label"])); wrappers.append(str(info["wrapper"]))
        sites.append(str(info["site"])); pairs.append(str(info["pair_key"])); ids.append(candidate_id)
    if not X:
        return np.empty((0, len(FEATURE_NAMES))), np.empty(0, dtype=int), wrappers, sites, pairs, ids
    return np.asarray(X, dtype=float), np.asarray(y, dtype=int), wrappers, sites, pairs, ids


def threshold_for_fpr(y_cal: np.ndarray, scores: np.ndarray, target: float) -> float:
    negatives = scores[y_cal == 0]
    if len(negatives) == 0:
        return float("nan")
    index = min(max(int(math.ceil((1.0 - target) * len(negatives))) - 1, 0), len(negatives) - 1)
    return float(np.sort(negatives)[index])


def eval_rows(X: np.ndarray, y: np.ndarray, wrappers: list[str], sites: list[str], pairs: list[str], test_wrapper: str, transform: str = "absolute") -> dict[str, object]:
    test_mask = np.asarray([wrapper == test_wrapper for wrapper in wrappers], dtype=bool)
    dev_mask = ~test_mask
    if test_mask.sum() < 10 or dev_mask.sum() < 10 or len(np.unique(y[test_mask])) < 2 or len(np.unique(y[dev_mask])) < 2:
        return {"status": "insufficient_split", "test_wrapper": test_wrapper, "transform": transform, "rows": int(len(y))}
    if transform == "pair_centered":
        sums: dict[str, np.ndarray] = defaultdict(lambda: np.zeros(X.shape[1], dtype=float))
        counts: Counter[str] = Counter()
        for row, pair in zip(X, pairs):
            sums[pair] += row; counts[pair] += 1
        X = np.asarray([row - sums[pair] / counts[pair] for row, pair in zip(X, pairs)])
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    dev_indices = np.where(dev_mask)[0]
    train_local, cal_local = next(splitter.split(X[dev_mask], y[dev_mask], groups=np.asarray(sites)[dev_mask]))
    train_indices, cal_indices = dev_indices[train_local], dev_indices[cal_local]
    if len(np.unique(y[train_indices])) < 2 or len(np.unique(y[cal_indices])) < 2:
        return {"status": "insufficient_calibration_classes", "test_wrapper": test_wrapper, "transform": transform, "rows": int(len(y))}
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, class_weight="balanced", random_state=42))
    model.fit(X[train_indices], y[train_indices])
    cal_scores = model.predict_proba(X[cal_indices])[:, 1]
    test_indices = np.where(test_mask)[0]
    test_scores = model.predict_proba(X[test_indices])[:, 1]
    result = {
        "status": "ok", "test_wrapper": test_wrapper, "transform": transform,
        "train_rows": int(len(train_indices)), "calibration_rows": int(len(cal_indices)),
        "test_rows": int(len(test_indices)), "test_top": int(y[test_indices].sum()),
        "test_pure": int((y[test_indices] == 0).sum()),
        "auroc": float(roc_auc_score(y[test_indices], test_scores)),
        "conditional_label_scope": True, "event_order": "capture_time_order",
    }
    for target in (0.01, 0.001):
        threshold = threshold_for_fpr(y[cal_indices], cal_scores, target)
        positive = y[test_indices] == 1; negative = ~positive
        result[f"recall_at_fpr_{target}"] = float(np.mean(test_scores[positive] >= threshold)) if np.any(positive) else float("nan")
        result[f"empirical_fpr_at_target_{target}"] = float(np.mean(test_scores[negative] >= threshold)) if np.any(negative) else float("nan")
    return result


def feature_stability(states: dict[str, dict[str, object]], metadata: dict[str, dict[str, object]]) -> list[dict[str, object]]:
    rows = []
    for direction in DIRECTIONS:
        X, y, wrappers, sites, pairs, ids = rows_for_budget(states, metadata, "full", direction)
        if len(X) == 0:
            continue
        for feature_index, feature_name in enumerate(FEATURE_NAMES):
            wrapper_smd = {}
            for wrapper in sorted(set(wrappers)):
                mask = np.asarray([value == wrapper for value in wrappers])
                top = X[mask & (y == 1), feature_index]
                pure = X[mask & (y == 0), feature_index]
                # The Shadowsocks subset has too few selected pairs for a
                # distributional stability claim; omit sparse groups rather
                # than letting a near-zero variance create an infinite SMD.
                if len(top) < 50 or len(pure) < 50:
                    continue
                pooled = math.sqrt(max((float(np.var(top)) + float(np.var(pure))) / 2.0, 1e-12))
                if pooled <= 1e-6:
                    continue
                wrapper_smd[wrapper] = float((np.mean(top) - np.mean(pure)) / pooled)
            values = list(wrapper_smd.values())
            rows.append({
                "direction": direction, "feature": feature_name,
                "stable_sign_count": int(sum(value > 0 for value in values)),
                "wrapper_count": len(values), "mean_smd": float(np.mean(values)) if values else float("nan"),
                "std_smd": float(np.std(values)) if values else float("nan"),
                "trojan_smd": wrapper_smd.get("trojan", float("nan")),
                "wrapper_smd_json": json.dumps(wrapper_smd, sort_keys=True),
            })
    return rows


def wrapper_probe(states: dict[str, dict[str, object]], metadata: dict[str, dict[str, object]]) -> list[dict[str, object]]:
    rows = []
    for direction in ("up", "down", "bidirectional"):
        X, _, wrappers, sites, _, _ = rows_for_budget(states, metadata, "full", direction)
        labels = np.asarray(wrappers)
        if len(X) < 20 or len(set(labels)) < 2:
            continue
        splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
        train, test = next(splitter.split(X, labels, groups=np.asarray(sites)))
        model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, class_weight="balanced", multi_class="multinomial", random_state=42))
        model.fit(X[train], labels[train])
        predicted = model.predict(X[test])
        rows.append({"direction": direction, "train_rows": int(len(train)), "test_rows": int(len(test)),
                     "wrapper_accuracy": float(accuracy_score(labels[test], predicted)),
                     "wrapper_macro_f1": float(f1_score(labels[test], predicted, average="macro", zero_division=0)),
                     "classes": sorted(set(labels.tolist())), "group": "site"})
    return rows


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        path.write_text("\n", encoding="utf-8")
        return
    fields = []
    for row in rows:
        for field in row:
            if field not in fields:
                fields.append(field)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--events-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    metadata, selection, multiplicity = read_manifest(args.manifest)
    states = consume_events(args.events_dir, metadata)

    metric_rows = []
    wrappers = sorted({str(info["wrapper"]) for info in metadata.values()})
    for budget in [str(value) for value in BUDGETS] + ["full"]:
        for direction in DIRECTIONS:
            X, y, wrapper_values, sites, pairs, ids = rows_for_budget(states, metadata, budget, direction)
            for wrapper in wrappers:
                result = eval_rows(X, y, wrapper_values, sites, pairs, wrapper, "absolute")
                result.update({"budget": budget, "direction": direction})
                metric_rows.append(result)
            if budget == "full":
                for wrapper in wrappers:
                    result = eval_rows(X, y, wrapper_values, sites, pairs, wrapper, "pair_centered")
                    result.update({"budget": budget, "direction": direction})
                    metric_rows.append(result)

    stability_rows = feature_stability(states, metadata)
    probe_rows = wrapper_probe(states, metadata)
    write_csv(args.output / "wrapper_leaveout_prefix_metrics.csv", metric_rows)
    write_csv(args.output / "feature_stability.csv", stability_rows)
    write_csv(args.output / "wrapper_probe_metrics.csv", probe_rows)
    write_csv(args.output / "candidate_multiplicity.csv", [{"group": key, **value} for key, value in sorted(multiplicity.items())])

    summary = {
        "manifest": str(args.manifest), "events_dir": str(args.events_dir),
        "selection": selection, "prefix_budgets": list(BUDGETS),
        "directions": list(DIRECTIONS), "feature_names": list(FEATURE_NAMES),
        "wrapper_count": len(wrappers), "wrapper_values": wrappers,
        "metric_rows": len(metric_rows), "feature_stability_rows": len(stability_rows),
        "wrapper_probe_rows": len(probe_rows), "candidate_multiplicity_rows": len(multiplicity),
        "conditional_label_scope": True, "event_order": "capture_time_order",
        "arrival_order_available": False, "online_validity": False,
        "outputs": ["wrapper_leaveout_prefix_metrics.csv", "feature_stability.csv", "wrapper_probe_metrics.csv", "candidate_multiplicity.csv"],
    }
    (args.output / "rq1_mechanism_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
