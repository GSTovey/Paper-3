#!/usr/bin/env python3
"""Separate oracle-vs-transfer thresholds and inspect single-flow score paths."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupShuffleSplit

sys.path.insert(0, "/tmp")
from analyze_rq1_mechanisms import BUDGETS, DIRECTIONS, consume_events, read_manifest, rows_for_budget  # type: ignore
from run_rq1_minimal_comparison import fit_linear, predict, threshold_for_fpr  # type: ignore


def split_indices(X: np.ndarray, y: np.ndarray, wrappers: list[str], sites: list[str], test_wrapper: str):
    test_mask = np.asarray([value == test_wrapper for value in wrappers], dtype=bool)
    dev_mask = ~test_mask
    if test_mask.sum() < 10 or dev_mask.sum() < 10 or len(np.unique(y[test_mask])) < 2 or len(np.unique(y[dev_mask])) < 2:
        return None
    dev_indices = np.where(dev_mask)[0]
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    train_local, calibration_local = next(splitter.split(X[dev_mask], y[dev_mask], groups=np.asarray(sites)[dev_mask]))
    train_indices = dev_indices[train_local]
    calibration_indices = dev_indices[calibration_local]
    if len(np.unique(y[train_indices])) < 2 or len(np.unique(y[calibration_indices])) < 2:
        return None
    return train_indices, calibration_indices, np.where(test_mask)[0]


def threshold_from_test_negatives(y: np.ndarray, scores: np.ndarray, target: float) -> float:
    return threshold_for_fpr(y, scores, target)


def metric_at_threshold(y: np.ndarray, scores: np.ndarray, threshold: float) -> tuple[float, float]:
    positive = y == 1
    negative = ~positive
    return (
        float(np.mean(scores[positive] >= threshold)) if np.any(positive) else float("nan"),
        float(np.mean(scores[negative] >= threshold)) if np.any(negative) else float("nan"),
    )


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
    metadata, selection, _ = read_manifest(args.manifest)
    states = consume_events(args.events_dir, metadata)
    wrappers = sorted({str(info["wrapper"]) for info in metadata.values()})

    metric_rows: list[dict[str, object]] = []
    # Prefix-specific source models separate ranking, transferred threshold,
    # and target-wrapper oracle threshold.
    for budget in [str(value) for value in BUDGETS] + ["full"]:
        for direction in ("up", "down"):
            X, y, wrapper_values, sites, pairs, ids = rows_for_budget(states, metadata, budget, direction)
            if len(X) == 0:
                continue
            for test_wrapper in wrappers:
                split = split_indices(X, y, wrapper_values, sites, test_wrapper)
                if split is None:
                    metric_rows.append({"budget": budget, "direction": direction, "test_wrapper": test_wrapper, "status": "insufficient_split"})
                    continue
                train_indices, calibration_indices, test_indices = split
                model = fit_linear(X, y, pairs, train_indices, pairwise=False)
                calibration_scores = predict(model, X[calibration_indices])
                test_scores = predict(model, X[test_indices])
                row: dict[str, object] = {
                    "budget": budget, "direction": direction, "test_wrapper": test_wrapper,
                    "status": "ok", "train_rows": int(len(train_indices)),
                    "calibration_rows": int(len(calibration_indices)), "test_rows": int(len(test_indices)),
                    "test_top": int(y[test_indices].sum()), "test_pure": int((y[test_indices] == 0).sum()),
                    "auroc": float(roc_auc_score(y[test_indices], test_scores)),
                    "oracle_is_diagnostic_only": True, "event_order": "capture_time_order",
                }
                for target in (0.01, 0.001):
                    transfer_threshold = threshold_for_fpr(y[calibration_indices], calibration_scores, target)
                    oracle_threshold = threshold_from_test_negatives(y[test_indices], test_scores, target)
                    transfer_recall, transfer_fpr = metric_at_threshold(y[test_indices], test_scores, transfer_threshold)
                    oracle_recall, oracle_fpr = metric_at_threshold(y[test_indices], test_scores, oracle_threshold)
                    row.update({
                        f"transfer_threshold_{target}": transfer_threshold,
                        f"transfer_recall_{target}": transfer_recall,
                        f"transfer_fpr_{target}": transfer_fpr,
                        f"oracle_threshold_{target}": oracle_threshold,
                        f"oracle_recall_{target}": oracle_recall,
                        f"oracle_fpr_{target}": oracle_fpr,
                        f"oracle_gain_{target}": oracle_recall - transfer_recall,
                    })
                metric_rows.append(row)

    # Fit source-wrapper full-prefix models once and use them to produce
    # per-flow trajectories for the selected difficult wrapper.
    trajectory_rows: list[dict[str, object]] = []
    trajectory_summary: list[dict[str, object]] = []
    trajectory_budgets = [str(value) for value in BUDGETS] + ["full"]
    for direction in ("up", "down"):
        full_X, full_y, full_wrappers, full_sites, full_pairs, full_ids = rows_for_budget(states, metadata, "full", direction)
        split = split_indices(full_X, full_y, full_wrappers, full_sites, args.trajectory_wrapper)
        if split is None:
            continue
        train_indices, calibration_indices, full_test_indices = split
        model = fit_linear(full_X, full_y, full_pairs, train_indices, pairwise=False)
        prefix_maps: dict[str, dict[str, object]] = {}
        transfer_thresholds: dict[str, float] = {}
        for budget in trajectory_budgets:
            X, y, wrapper_values, sites, pairs, ids = rows_for_budget(states, metadata, budget, direction)
            id_to_row = {candidate_id: (row, label, wrapper) for candidate_id, row, label, wrapper in zip(ids, X, y, wrapper_values)}
            prefix_maps[budget] = id_to_row
            # Use source-wrapper calibration rows from the current prefix.
            source_indices = [index for index, wrapper in enumerate(wrapper_values) if wrapper != args.trajectory_wrapper]
            source_X = X[source_indices]; source_y = y[source_indices]; source_sites = [sites[index] for index in source_indices]; source_pairs = [pairs[index] for index in source_indices]
            if len(source_X) and len(np.unique(source_y)) == 2:
                source_splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
                train_local, cal_local = next(source_splitter.split(source_X, source_y, groups=np.asarray(source_sites)))
                cal_scores = predict(model, source_X[cal_local])
                transfer_thresholds[budget] = threshold_for_fpr(source_y[cal_local], cal_scores, 0.01)
            else:
                transfer_thresholds[budget] = float("nan")

        common_ids = sorted(set(prefix_maps["full"]).intersection(*(set(prefix_maps[budget]) for budget in trajectory_budgets)) if trajectory_budgets else set())
        for candidate_id in common_ids:
            info = metadata[candidate_id]
            scores = []
            statuses = []
            for budget in trajectory_budgets:
                row, label, wrapper = prefix_maps[budget][candidate_id]
                score = float(predict(model, np.asarray([row]))[0])
                scores.append(score)
                statuses.append(score >= transfer_thresholds[budget] if np.isfinite(transfer_thresholds[budget]) else False)
            changes = sum(int(statuses[index] != statuses[index - 1]) for index in range(1, len(statuses)))
            first_cross = next((budget for budget, status in zip(trajectory_budgets, statuses) if status), "never")
            trajectory_rows.append({
                "candidate_id": candidate_id, "wrapper": args.trajectory_wrapper,
                "direction": direction, "label": int(info["label"]), "pair_key": info["pair_key"],
                "score_16": scores[0], "score_32": scores[1], "score_64": scores[2],
                "score_128": scores[3], "score_256": scores[4], "score_full": scores[5],
                "threshold_status_changes": changes, "first_transfer_crossing": first_cross,
                "final_status": int(statuses[-1]), "score_range": max(scores) - min(scores),
                "score_delta_full_minus_16": scores[-1] - scores[0],
            })
        if trajectory_rows:
            current = [row for row in trajectory_rows if row["direction"] == direction]
            for label in (0, 1):
                subset = [row for row in current if int(row["label"]) == label]
                trajectory_summary.append({
                    "wrapper": args.trajectory_wrapper, "direction": direction, "label": label,
                    "rows": len(subset), "mean_status_changes": float(np.mean([r["threshold_status_changes"] for r in subset])) if subset else float("nan"),
                    "reversal_rate": float(np.mean([int(r["threshold_status_changes"] > 0) for r in subset])) if subset else float("nan"),
                    "full_crossing_rate": float(np.mean([int(r["final_status"]) for r in subset])) if subset else float("nan"),
                    "mean_score_delta": float(np.mean([r["score_delta_full_minus_16"] for r in subset])) if subset else float("nan"),
                })

    write_csv(args.output / "oracle_transfer_metrics.csv", metric_rows)
    write_csv(args.output / "trojan_score_trajectories.csv", trajectory_rows)
    write_csv(args.output / "trajectory_summary.csv", trajectory_summary)
    summary = {
        "manifest": str(args.manifest), "events_dir": str(args.events_dir),
        "selection": selection, "oracle_is_diagnostic_only": True,
        "trajectory_wrapper": args.trajectory_wrapper,
        "metric_rows": len(metric_rows), "trajectory_rows": len(trajectory_rows),
        "trajectory_summary_rows": len(trajectory_summary),
        "event_order": "capture_time_order", "arrival_order_available": False,
        "outputs": ["oracle_transfer_metrics.csv", "trojan_score_trajectories.csv", "trajectory_summary.csv"],
    }
    (args.output / "oracle_trajectory_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
