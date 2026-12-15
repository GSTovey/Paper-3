#!/usr/bin/env python3
"""Compare the three minimum RQ1 evidence-learning methods.

Methods share the same linear score capacity and optimization budget:
absolute evidence, train-only pairwise ranking, and evidence plus observation
quality state.  The pairwise counterpart is never used at inference.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, "/tmp")
from analyze_rq1_mechanisms import (  # type: ignore
    BUDGETS,
    DIRECTIONS,
    FEATURE_NAMES,
    consume_events,
    read_manifest,
    rows_for_budget,
)


STEPS = 2000
LEARNING_RATE = 0.05
L2 = 1e-4
PAIR_LAMBDA = 1.0


def sigmoid(value: np.ndarray) -> np.ndarray:
    value = np.clip(value, -50.0, 50.0)
    return 1.0 / (1.0 + np.exp(-value))


def quality_features(X: np.ndarray) -> np.ndarray:
    if len(X) == 0:
        return np.empty((0, 4), dtype=float)
    event_count = np.maximum(X[:, 0], 1.0)
    frame_bytes = np.maximum(X[:, 2], 1.0)
    span_ms = np.maximum(X[:, 8], 1.0)
    return np.column_stack((
        X[:, 1] / event_count,
        X[:, 3] / frame_bytes,
        X[:, 3] / span_ms,
        event_count / span_ms,
    )).astype(float)


def standardize(X: np.ndarray, mean: np.ndarray | None = None, std: np.ndarray | None = None):
    if mean is None:
        mean = np.mean(X, axis=0)
    if std is None:
        std = np.std(X, axis=0)
    std = np.where(std < 1e-8, 1.0, std)
    return (X - mean) / std, mean, std


def pair_indices(pairs: list[str], y: np.ndarray, train_indices: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    lookup: dict[str, dict[int, int]] = {}
    for index in train_indices:
        lookup.setdefault(pairs[index], {})[int(y[index])] = int(index)
    top, pure = [], []
    for values in lookup.values():
        if 1 in values and 0 in values:
            top.append(values[1]); pure.append(values[0])
    return np.asarray(top, dtype=int), np.asarray(pure, dtype=int)


def fit_linear(X: np.ndarray, y: np.ndarray, pairs: list[str], train_indices: np.ndarray, pairwise: bool) -> dict[str, object]:
    X_train, mean, std = standardize(X[train_indices])
    y_train = y[train_indices].astype(float)
    w = np.zeros(X_train.shape[1], dtype=float)
    b = 0.0
    top_global, pure_global = pair_indices(pairs, y, train_indices)
    position = {int(global_index): local for local, global_index in enumerate(train_indices.tolist())}
    top = np.asarray([position[index] for index in top_global if index in position], dtype=int)
    pure = np.asarray([position[index] for index in pure_global if index in position], dtype=int)
    n = max(len(X_train), 1)
    pair_count = max(len(top), 1)
    for step in range(STEPS):
        scores = X_train @ w + b
        probabilities = sigmoid(scores)
        grad_scores = (probabilities - y_train) / n
        pair_loss = 0.0
        if pairwise and len(top):
            differences = scores[top] - scores[pure]
            pair_prob = sigmoid(-differences)
            grad_scores[top] -= PAIR_LAMBDA * pair_prob / pair_count
            grad_scores[pure] += PAIR_LAMBDA * pair_prob / pair_count
            pair_loss = float(np.mean(np.logaddexp(0.0, -differences)))
        grad_w = X_train.T @ grad_scores + 2.0 * L2 * w
        grad_b = float(np.sum(grad_scores))
        decay = LEARNING_RATE / (1.0 + 0.0005 * step)
        w -= decay * grad_w
        b -= decay * grad_b
    return {"mean": mean, "std": std, "w": w, "b": b, "pair_count": int(len(top)), "pair_loss": pair_loss}


def predict(model: dict[str, object], X: np.ndarray) -> np.ndarray:
    X_norm = (X - model["mean"]) / model["std"]
    return sigmoid(X_norm @ model["w"] + model["b"])


def threshold_for_fpr(y_cal: np.ndarray, scores: np.ndarray, target: float) -> float:
    negatives = scores[y_cal == 0]
    if len(negatives) == 0:
        return float("nan")
    index = min(max(int(np.ceil((1.0 - target) * len(negatives))) - 1, 0), len(negatives) - 1)
    return float(np.sort(negatives)[index])


def evaluate_method(X: np.ndarray, y: np.ndarray, wrappers: list[str], sites: list[str], pairs: list[str], test_wrapper: str, method: str) -> dict[str, object]:
    test_mask = np.asarray([value == test_wrapper for value in wrappers], dtype=bool)
    dev_mask = ~test_mask
    result: dict[str, object] = {"method": method, "test_wrapper": test_wrapper, "status": "insufficient_split"}
    if test_mask.sum() < 10 or dev_mask.sum() < 10 or len(np.unique(y[test_mask])) < 2 or len(np.unique(y[dev_mask])) < 2:
        return result
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    dev_indices = np.where(dev_mask)[0]
    train_local, calibration_local = next(splitter.split(X[dev_mask], y[dev_mask], groups=np.asarray(sites)[dev_mask]))
    train_indices, calibration_indices = dev_indices[train_local], dev_indices[calibration_local]
    if len(np.unique(y[train_indices])) < 2 or len(np.unique(y[calibration_indices])) < 2:
        return result
    model = fit_linear(X, y, pairs, train_indices, pairwise=(method == "pairwise"))
    cal_scores = predict(model, X[calibration_indices])
    test_indices = np.where(test_mask)[0]
    test_scores = predict(model, X[test_indices])
    result.update({
        "status": "ok", "train_rows": int(len(train_indices)), "calibration_rows": int(len(calibration_indices)),
        "test_rows": int(len(test_indices)), "test_top": int(y[test_indices].sum()),
        "test_pure": int((y[test_indices] == 0).sum()), "auroc": float(roc_auc_score(y[test_indices], test_scores)),
        "pair_count_train": int(model["pair_count"]), "pairwise_counterpart_used_at_inference": False,
        "feature_count": int(X.shape[1]), "steps": STEPS,
    })
    for target in (0.01, 0.001):
        threshold = threshold_for_fpr(y[calibration_indices], cal_scores, target)
        positive = y[test_indices] == 1; negative = ~positive
        recall = float(np.mean(test_scores[positive] >= threshold)) if np.any(positive) else float("nan")
        empirical_fpr = float(np.mean(test_scores[negative] >= threshold)) if np.any(negative) else float("nan")
        result[f"threshold_at_fpr_{target}"] = threshold
        result[f"recall_at_fpr_{target}"] = recall
        result[f"empirical_fpr_at_target_{target}"] = empirical_fpr
        result[f"fpr_valid_at_target_{target}"] = bool(np.isfinite(empirical_fpr) and empirical_fpr <= target)
    return result


def metadata_probe(X: np.ndarray, y: np.ndarray, wrappers: list[str], sites: list[str]) -> list[dict[str, object]]:
    labels = np.asarray(wrappers)
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    train, test = next(splitter.split(X, labels, groups=np.asarray(sites)))
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, class_weight="balanced", multi_class="multinomial", random_state=42))
    model.fit(X[train], labels[train])
    predicted = model.predict(X[test])
    return [{"probe": "wrapper_only", "accuracy": float(accuracy_score(labels[test], predicted)),
             "macro_f1": float(f1_score(labels[test], predicted, average="macro", zero_division=0)),
             "chance_accuracy": float(1.0 / len(set(labels.tolist()))), "group": "site"}]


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
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    metadata, selection, _ = read_manifest(args.manifest)
    states = consume_events(args.events_dir, metadata)
    wrappers = sorted({str(info["wrapper"]) for info in metadata.values()})
    metric_rows = []
    probe_rows = []
    feature_cost_rows = []
    for budget in [str(value) for value in BUDGETS] + ["full"]:
        for direction in ("up", "down"):
            X_evidence, y, wrapper_values, sites, pairs, _ = rows_for_budget(states, metadata, budget, direction)
            if len(X_evidence) == 0:
                continue
            X_quality = np.column_stack((X_evidence, quality_features(X_evidence)))
            for method, X in (("absolute", X_evidence), ("pairwise", X_evidence), ("quality_state", X_quality)):
                for wrapper in wrappers:
                    row = evaluate_method(X, y, wrapper_values, sites, pairs, wrapper, method)
                    row.update({"budget": budget, "direction": direction})
                    metric_rows.append(row)
                if budget == "full":
                    probe_rows.extend(metadata_probe(X, y, wrapper_values, sites))
            feature_cost_rows.extend([
                {"budget": budget, "direction": direction, "method": "absolute", "feature_count": int(X_evidence.shape[1]), "quality_feature_count": 0, "pairwise_counterpart_used_at_inference": False},
                {"budget": budget, "direction": direction, "method": "pairwise", "feature_count": int(X_evidence.shape[1]), "quality_feature_count": 0, "pairwise_counterpart_used_at_inference": False},
                {"budget": budget, "direction": direction, "method": "quality_state", "feature_count": int(X_quality.shape[1]), "quality_feature_count": 4, "pairwise_counterpart_used_at_inference": False},
            ])
    write_csv(args.output / "minimal_comparison_metrics.csv", metric_rows)
    write_csv(args.output / "metadata_probe_metrics.csv", probe_rows)
    write_csv(args.output / "method_state_cost.csv", feature_cost_rows)
    summary = {
        "manifest": str(args.manifest), "events_dir": str(args.events_dir),
        "selection": selection, "methods": ["absolute", "pairwise", "quality_state"],
        "budgets": list(BUDGETS) + ["full"], "directions": ["up", "down"],
        "steps": STEPS, "learning_rate": LEARNING_RATE, "pair_lambda": PAIR_LAMBDA,
        "metric_rows": len(metric_rows), "probe_rows": len(probe_rows),
        "conditional_label_scope": True, "event_order": "capture_time_order",
        "arrival_order_available": False, "pairwise_counterpart_used_at_inference": False,
        "outputs": ["minimal_comparison_metrics.csv", "metadata_probe_metrics.csv", "method_state_cost.csv"],
    }
    (args.output / "minimal_comparison_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
