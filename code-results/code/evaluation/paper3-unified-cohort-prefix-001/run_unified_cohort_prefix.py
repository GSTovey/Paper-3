#!/usr/bin/env python3
"""Build one fixed flow cohort and evaluate all prefix budgets on that cohort."""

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
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupShuffleSplit


BUDGETS = (16, 32, 64, 128, 256)
ALL_BUDGETS = (*BUDGETS, "full")
DIRECTIONS = ("up", "down")
FEATURE_NAMES = (
    "event_count", "payload_event_count", "frame_bytes", "payload_bytes",
    "payload_mean", "payload_std", "iat_mean_ms", "iat_std_ms",
    "first_to_last_ms", "burst_count", "direction_switch_rate",
    "budget_reached",
)
STEPS = 2000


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
    return {"all": new_stat(), "up": new_stat(), "down": new_stat(), "last_direction": None, "switches": 0.0, "snapshots": {}}


def freeze_state(state: dict[str, object]) -> dict[str, object]:
    return {
        "all": dict(state["all"]), "up": dict(state["up"]), "down": dict(state["down"]),
        "switches": float(state["switches"]),
    }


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


def feature_vector(state: dict[str, object], direction: str, budget_reached: bool) -> np.ndarray:
    stat = state[direction]
    if direction == "bidirectional":
        stat = state["all"]
    payload_count = float(stat["payload_events"])
    payload_mean = float(stat["payload_sum"]) / max(payload_count, 1.0)
    payload_variance = float(stat["payload_sum_sq"]) / max(payload_count, 1.0) - payload_mean * payload_mean
    payload_std = math.sqrt(max(payload_variance, 0.0))
    iat_count = float(stat["iat_count"])
    iat_mean = float(stat["iat_sum"]) / max(iat_count, 1.0)
    iat_variance = float(stat["iat_sum_sq"]) / max(iat_count, 1.0) - iat_mean * iat_mean
    iat_std = math.sqrt(max(iat_variance, 0.0))
    first = float(stat["first_timestamp"] or 0.0)
    last = float(stat["last_timestamp"] or first)
    events = float(stat["events"])
    switches = float(state["switches"]) if direction == "bidirectional" else 0.0
    return np.asarray([
        events, payload_count, float(stat["frame_bytes"]), float(stat["payload_bytes"]),
        payload_mean, payload_std, iat_mean, iat_std,
        max(last - first, 0.0) * 1000.0, switches + 1.0,
        switches / max(events - 1.0, 1.0), float(budget_reached),
    ], dtype=float)


def read_manifest(path: Path) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    all_rows = 0
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            condition = row.get("condition", "").lower()
            if condition not in {"top", "pure"}:
                continue
            grouped[(row.get("pair_key", ""), condition)].append(row)
            all_rows += 1
    selected = []
    for _, rows in grouped.items():
        rows.sort(key=lambda row: stable_hash(row["candidate_id"]))
        selected.append(rows[0])
    metadata = {
        row["candidate_id"]: {
            "label": int(row.get("condition", "") == "top"),
            "wrapper": row.get("wrapper", ""), "site": row.get("site", ""),
            "pair_key": row.get("pair_key", ""), "condition": row.get("condition", ""),
        }
        for row in selected
    }
    return metadata, {
        "all_candidate_rows": all_rows, "selected_rows": len(selected),
        "selected_top": sum(int(row.get("condition", "") == "top") for row in selected),
        "selected_pure": sum(int(row.get("condition", "") == "pure") for row in selected),
        "selection_rule": "stable_candidate_hash_first_within_pair_condition",
    }


def consume_events(events_dir: Path, metadata: dict[str, dict[str, object]]) -> tuple[dict[str, dict[str, object]], dict[str, dict[str, object]]]:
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
                if state["last_direction"] is not None and state["last_direction"] != raw_direction:
                    state["switches"] = float(state["switches"]) + 1.0
                state["last_direction"] = raw_direction
                event_count = int(float(state["all"]["events"]))
                if event_count in BUDGETS:
                    state["snapshots"][str(event_count)] = freeze_state(state)
    for state in states.values():
        state["snapshots"]["full"] = freeze_state(state)
        for budget in BUDGETS:
            key = str(budget)
            if key not in state["snapshots"]:
                state["snapshots"][key] = freeze_state(state)
    return states, {candidate_id: state for candidate_id, state in states.items() if float(state["all"]["events"]) > 0}


def build_rows(states: dict[str, dict[str, object]], metadata: dict[str, dict[str, object]], direction: str) -> list[dict[str, object]]:
    rows = []
    for candidate_id, info in metadata.items():
        state = states[candidate_id]
        total_events = int(float(state["all"]["events"]))
        total_payload = int(float(state["all"]["payload_events"]))
        first = float(state["all"]["first_timestamp"] or 0.0)
        last = float(state["all"]["last_timestamp"] or first)
        for budget in ALL_BUDGETS:
            reached = True if budget == "full" else total_events >= int(budget)
            # The same flow remains in the cohort.  For a short flow, the
            # feature vector is its final observed prefix and reached=False.
            prefix_state = state["snapshots"][str(budget)]
            vector = feature_vector(prefix_state, direction, reached)
            rows.append({
                "candidate_id": candidate_id, "pair_key": info["pair_key"],
                "wrapper": info["wrapper"], "site": info["site"],
                "label": int(info["label"]), "direction": direction,
                "budget": str(budget), "budget_reached": int(reached),
                "ended_before_budget": int(not reached),
                "total_event_count": total_events, "total_payload_event_count": total_payload,
                "capture_start": first, "capture_end": last,
                **{name: float(value) for name, value in zip(FEATURE_NAMES, vector)},
                "event_order": "capture_time_order", "label_scope": "user_confirmed_operational_scope_conditional",
            })
    return rows


def sigmoid(value: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(value, -50.0, 50.0)))


def standardize(X: np.ndarray):
    mean = np.mean(X, axis=0); std = np.std(X, axis=0); std = np.where(std < 1e-8, 1.0, std)
    return (X - mean) / std, mean, std


def fit_linear(X: np.ndarray, y: np.ndarray, sample_weight: np.ndarray):
    Xn, mean, std = standardize(X)
    w = np.zeros(Xn.shape[1], dtype=float); b = 0.0
    weight = sample_weight / max(float(np.sum(sample_weight)), 1.0)
    for step in range(STEPS):
        scores = Xn @ w + b; probabilities = sigmoid(scores)
        grad_score = (probabilities - y) * weight
        grad_w = Xn.T @ grad_score + 2e-4 * w
        grad_b = float(np.sum(grad_score))
        lr = 0.05 / (1.0 + 0.0005 * step)
        w -= lr * grad_w; b -= lr * grad_b
    return {"mean": mean, "std": std, "w": w, "b": b}


def score(model: dict[str, object], X: np.ndarray) -> np.ndarray:
    return sigmoid(((X - model["mean"]) / model["std"]) @ model["w"] + model["b"])


def threshold_for_fpr(y: np.ndarray, scores: np.ndarray, target: float) -> float:
    negatives = scores[y == 0]
    if len(negatives) == 0:
        return float("nan")
    index = min(max(int(np.ceil((1.0 - target) * len(negatives))) - 1, 0), len(negatives) - 1)
    return float(np.sort(negatives)[index])


def split_source(rows: list[dict[str, object]], test_wrapper: str):
    wrappers = np.asarray([str(row["wrapper"]) for row in rows])
    y = np.asarray([int(row["label"]) for row in rows])
    sites = np.asarray([str(row["site"]) for row in rows])
    test = wrappers == test_wrapper; dev = ~test
    if test.sum() < 10 or dev.sum() < 10 or len(np.unique(y[test])) < 2 or len(np.unique(y[dev])) < 2:
        return None
    dev_indices = np.where(dev)[0]
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    train_local, cal_local = next(splitter.split(dev_indices, y[dev], groups=sites[dev]))
    return dev_indices[train_local], dev_indices[cal_local], np.where(test)[0]


def evaluate(rows: list[dict[str, object]], test_wrapper: str, direction: str) -> list[dict[str, object]]:
    subset = [row for row in rows if row["direction"] == direction]
    result_rows = []
    split = split_source(subset, test_wrapper)
    if split is None:
        return [{"direction": direction, "test_wrapper": test_wrapper, "status": "insufficient_split"}]
    train_indices, cal_indices, test_indices = split
    feature_columns = list(FEATURE_NAMES)
    X = np.asarray([[float(row[name]) for name in feature_columns] for row in subset], dtype=float)
    y = np.asarray([int(row["label"]) for row in subset], dtype=int)
    # Equal per-flow weight across six budget rows prevents long-lived flows
    # from being counted six times more than short flows in training.
    weights = np.full(len(train_indices), 1.0 / len(ALL_BUDGETS), dtype=float)
    model = fit_linear(X[train_indices], y[train_indices], weights)
    cal_scores = score(model, X[cal_indices]); test_scores = score(model, X[test_indices])
    for budget in [str(value) for value in ALL_BUDGETS]:
        budget_mask_test = np.asarray([subset[index]["budget"] == budget for index in test_indices])
        budget_mask_cal = np.asarray([subset[index]["budget"] == budget for index in cal_indices])
        if not np.any(budget_mask_test):
            continue
        cal_budget_scores = cal_scores[budget_mask_cal]
        cal_budget_y = y[cal_indices][budget_mask_cal]
        test_budget_scores = test_scores[budget_mask_test]
        test_budget_y = y[test_indices][budget_mask_test]
        test_rows = [subset[index] for index in test_indices if subset[index]["budget"] == budget]
        reached = np.asarray([int(row["budget_reached"]) == 1 for row in test_rows], dtype=bool)
        row_base = {"direction": direction, "test_wrapper": test_wrapper, "budget": budget, "status": "ok",
                    "test_rows": len(test_rows), "test_top": int(test_budget_y.sum()), "test_pure": int((test_budget_y == 0).sum()),
                    "reached_rows": int(reached.sum()), "unreached_rows": int((~reached).sum()),
                    "coverage": float(np.mean(reached)), "event_order": "capture_time_order",
                    "label_scope": "user_confirmed_operational_scope_conditional"}
        for target in (0.01, 0.001):
            transfer_threshold = threshold_for_fpr(cal_budget_y, cal_budget_scores, target)
            oracle_threshold = threshold_for_fpr(test_budget_y, test_budget_scores, target)
            for name, threshold, diagnostic in (("transfer", transfer_threshold, False), ("oracle", oracle_threshold, True)):
                decisions = test_budget_scores >= threshold
                decided = reached
                positive_decisions = decisions & decided
                all_positive = test_budget_y == 1
                all_negative = test_budget_y == 0
                recall_all = float(np.sum(positive_decisions & all_positive) / max(np.sum(all_positive), 1))
                fpr_all = float(np.sum(positive_decisions & all_negative) / max(np.sum(all_negative), 1))
                decided_top = all_positive & decided; decided_pure = all_negative & decided
                row_base.update({f"{name}_threshold_{target}": threshold,
                                 f"{name}_all_recall_{target}": recall_all,
                                 f"{name}_all_fpr_{target}": fpr_all,
                                 f"{name}_undecided_rate_{target}": float(np.mean(~decided)),
                                 f"{name}_diagnostic_only_{target}": diagnostic,
                                 f"{name}_reachable_recall_{target}": float(np.sum(positive_decisions & all_positive) / max(np.sum(decided_top), 1)),
                                 f"{name}_reachable_fpr_{target}": float(np.sum(positive_decisions & all_negative) / max(np.sum(decided_pure), 1)),})
        result_rows.append(row_base)
    return result_rows


def trajectory(rows: list[dict[str, object]], test_wrapper: str, direction: str, model: dict[str, object], thresholds: dict[str, float]) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    subset = [row for row in rows if row["direction"] == direction and row["wrapper"] == test_wrapper]
    by_id: dict[str, dict[str, dict[str, object]]] = defaultdict(dict)
    for row in subset:
        by_id[str(row["candidate_id"])][str(row["budget"])] = row
    trajectory_rows = []; summary_rows = []
    for candidate_id, budget_rows in by_id.items():
        if len(budget_rows) != len(ALL_BUDGETS):
            continue
        scores = []
        statuses = []
        info = budget_rows[str(ALL_BUDGETS[0])]
        for budget in ALL_BUDGETS:
            row = budget_rows[str(budget)]
            x = np.asarray([[float(row[name]) for name in FEATURE_NAMES]], dtype=float)
            value = float(score(model, x)[0]); scores.append(value)
            statuses.append(bool(row["budget_reached"] and value >= thresholds[str(budget)]))
        changes = sum(int(statuses[index] != statuses[index - 1]) for index in range(1, len(statuses)))
        trajectory_rows.append({"candidate_id": candidate_id, "direction": direction, "wrapper": test_wrapper,
                                "label": info["label"], "score_16": scores[0], "score_32": scores[1], "score_64": scores[2],
                                "score_128": scores[3], "score_256": scores[4], "status_changes": changes,
                                "first_crossing": next((str(b) for b, s in zip(ALL_BUDGETS, statuses) if s), "never"),
                                "final_status": int(statuses[-1]), "all_budgets_reached": int(all(int(budget_rows[str(b)]["budget_reached"]) for b in ALL_BUDGETS))})
    for label in (0, 1):
        group = [row for row in trajectory_rows if int(row["label"]) == label]
        summary_rows.append({"direction": direction, "wrapper": test_wrapper, "label": label, "rows": len(group),
                             "reversal_rate": float(np.mean([int(row["status_changes"]) > 0 for row in group])) if group else float("nan"),
                             "mean_status_changes": float(np.mean([int(row["status_changes"]) for row in group])) if group else float("nan"),
                             "all_budgets_reached_rate": float(np.mean([int(row["all_budgets_reached"]) for row in group])) if group else float("nan"),
                             "final_positive_rate": float(np.mean([int(row["final_status"]) for row in group])) if group else float("nan")})
    return trajectory_rows, summary_rows


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    fields: list[str] = []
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
    parser.add_argument("--trajectory-wrapper", default="trojan")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    metadata, selection = read_manifest(args.manifest)
    states, states_with_events = consume_events(args.events_dir, metadata)
    all_rows: dict[str, list[dict[str, object]]] = {}
    cohort_rows: list[dict[str, object]] = []
    for direction in DIRECTIONS:
        rows = build_rows(states, metadata, direction)
        all_rows[direction] = rows; cohort_rows.extend(rows)
    # Save the fixed cohort once, with event totals independent of budget.
    cohort_manifest = []
    for candidate_id, info in metadata.items():
        state = states[candidate_id]; total_events = int(float(state["all"]["events"]))
        total_payload = int(float(state["all"]["payload_events"]))
        cohort_manifest.append({"candidate_id": candidate_id, "pair_key": info["pair_key"], "wrapper": info["wrapper"],
                               "site": info["site"], "label": info["label"], "total_event_count": total_events,
                               "total_payload_event_count": total_payload, "available_16": int(total_events >= 16),
                               "available_32": int(total_events >= 32), "available_64": int(total_events >= 64),
                               "available_128": int(total_events >= 128), "available_256": int(total_events >= 256), "available_full": 1,
                               "ended_before_16": int(total_events < 16), "ended_before_32": int(total_events < 32),
                               "ended_before_64": int(total_events < 64), "ended_before_128": int(total_events < 128),
                               "ended_before_256": int(total_events < 256), "ended_before_full": 0, "capture_start": float(state["all"]["first_timestamp"] or 0.0),
                               "capture_end": float(state["all"]["last_timestamp"] or 0.0),
                               "event_order": "capture_time_order", "label_scope": "user_confirmed_operational_scope_conditional"})
    metric_rows = []
    wrappers = sorted({str(info["wrapper"]) for info in metadata.values()})
    for direction in DIRECTIONS:
        for wrapper in wrappers:
            metric_rows.extend(evaluate(all_rows[direction], wrapper, direction))
    trajectory_rows = []; trajectory_summary = []
    for direction in DIRECTIONS:
        source_rows = [row for row in all_rows[direction] if row["budget"] == "16" and row["wrapper"] != args.trajectory_wrapper]
        if len(source_rows) < 20 or len({row["label"] for row in source_rows}) < 2:
            continue
        source_sites = np.asarray([str(row["site"]) for row in source_rows])
        source_y = np.asarray([int(row["label"]) for row in source_rows], dtype=int)
        train, cal = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42).split(source_rows, source_y, groups=source_sites))
        X_train = np.asarray([[float(row[name]) for name in FEATURE_NAMES] for row in source_rows], dtype=float)
        model = fit_linear(X_train[train], source_y[train], np.full(len(train), 1.0, dtype=float))
        thresholds = {}
        for budget in ALL_BUDGETS:
            cal_rows = [row for row in all_rows[direction] if row["budget"] == str(budget) and row["wrapper"] != args.trajectory_wrapper]
            X_cal = np.asarray([[float(row[name]) for name in FEATURE_NAMES] for row in cal_rows], dtype=float)
            y_cal = np.asarray([int(row["label"]) for row in cal_rows], dtype=int)
            thresholds[str(budget)] = threshold_for_fpr(y_cal, score(model, X_cal), 0.01)
        tr, su = trajectory(all_rows[direction], args.trajectory_wrapper, direction, model, thresholds)
        trajectory_rows.extend(tr); trajectory_summary.extend(su)
    write_csv(args.output / "unified_flow_cohort.csv", cohort_manifest)
    with gzip.open(args.output / "unified_prefix_features.csv.gz", "wt", encoding="utf-8", newline="") as handle:
        fields = ["candidate_id", "pair_key", "wrapper", "site", "label", "direction", "budget", "budget_reached", "ended_before_budget", "total_event_count", "total_payload_event_count", "capture_start", "capture_end", *FEATURE_NAMES, "event_order", "label_scope"]
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(cohort_rows)
    write_csv(args.output / "unified_cohort_metrics.csv", metric_rows)
    write_csv(args.output / "unified_score_trajectories.csv", trajectory_rows)
    write_csv(args.output / "unified_trajectory_summary.csv", trajectory_summary)
    summary = {"manifest": str(args.manifest), "events_dir": str(args.events_dir), "selection": selection,
               "cohort_rows": len(cohort_manifest), "prefix_rows": len(cohort_rows), "metric_rows": len(metric_rows),
               "trajectory_rows": len(trajectory_rows), "budgets": list(ALL_BUDGETS), "directions": list(DIRECTIONS),
               "estimands": ["all_cohort", "reachable_cohort"], "event_order": "capture_time_order",
               "arrival_order_available": False, "label_scope": "user_confirmed_operational_scope_conditional",
               "short_flow_policy": "retain_final_observed_prefix_and_mark_budget_unreached",
               "outputs": ["unified_flow_cohort.csv", "unified_prefix_features.csv.gz", "unified_cohort_metrics.csv", "unified_score_trajectories.csv", "unified_trajectory_summary.csv"]}
    (args.output / "unified_cohort_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
