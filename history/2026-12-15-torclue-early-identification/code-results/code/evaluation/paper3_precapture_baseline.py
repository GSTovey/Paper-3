#!/usr/bin/env python3
"""Runnable development baselines for the post-recapture Paper#3 protocol.

The runner separates model selection, source-domain calibration, and held-out
wrapper confirmation.  Target-wrapper labels are never used before the final
confirmation stage.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
from pathlib import Path

import hashlib

import numpy as np

from paper3_event_replay import DEFAULT_BUDGETS, OBSERVATION_VIEWS, replay_events
from paper3_precapture_contract import file_sha256, read_manifest, validate_split_integrity, write_json
from paper3_sequential_metrics import wilson_interval


BASE_FEATURES = (
    "event_count", "payload_event_count", "frame_bytes", "payload_bytes",
    "payload_mean", "payload_std", "iat_mean_ms", "iat_std_ms",
    "observed_span_ms", "fin_seen", "rst_seen",
)
CAUSAL_FEATURES = (
    "event_count", "payload_event_count", "frame_bytes", "payload_bytes",
    "payload_mean", "iat_mean_ms", "observed_span_ms",
)
QUALITY_FIELDS = ("budget_reached", "event_errors", "capture_integrity_timestamp_error")


def _float(value: object, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _quantile(values: np.ndarray, q: float) -> float:
    return float(np.quantile(values, q)) if len(values) else float("nan")


def _sigmoid(values: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(values, -50.0, 50.0)))


def _log_loss(y: np.ndarray, scores: np.ndarray) -> float:
    scores = np.clip(scores, 1e-7, 1.0 - 1e-7)
    return float(-np.mean(y * np.log(scores) + (1.0 - y) * np.log(1.0 - scores)))


def _binary_auc(y: np.ndarray, scores: np.ndarray) -> float:
    positives = scores[y == 1]; negatives = scores[y == 0]
    if len(positives) == 0 or len(negatives) == 0:
        return float("nan")
    ordered = np.argsort(scores)
    ranks = np.empty(len(scores), dtype=float); ranks[ordered] = np.arange(1, len(scores) + 1)
    return float((np.sum(ranks[y == 1]) - len(positives) * (len(positives) + 1) / 2.0) / (len(positives) * len(negatives)))


def _average_precision(y: np.ndarray, scores: np.ndarray) -> float:
    positives = int(np.sum(y == 1))
    if positives == 0:
        return float("nan")
    order = np.argsort(-scores); sorted_y = y[order]
    cumulative = np.cumsum(sorted_y)
    return float(np.sum((cumulative / np.arange(1, len(y) + 1)) * sorted_y) / positives)


def threshold_for_fpr(y: np.ndarray, scores: np.ndarray, target_fpr: float) -> float:
    negatives = scores[y == 0]
    if len(negatives) == 0:
        return float("nan")
    # Conservative empirical threshold: no more than target_fpr negatives in
    # the calibration sample are accepted, subject to finite sample limits.
    allowed_fp = int(math.floor(target_fpr * len(negatives)))
    ordered = np.sort(negatives)
    index = max(0, len(ordered) - allowed_fp - 1)
    return float(ordered[index])


def _metrics(y: np.ndarray, scores: np.ndarray, threshold: float) -> dict[str, object]:
    positives = y == 1
    negatives = y == 0
    accepted = scores >= threshold if np.isfinite(threshold) else np.zeros(len(scores), dtype=bool)
    tp = int(np.sum(accepted & positives)); fp = int(np.sum(accepted & negatives))
    p = int(np.sum(positives)); n = int(np.sum(negatives))
    fpr = fp / n if n else float("nan")
    recall = tp / p if p else float("nan")
    ci_low, ci_high = wilson_interval(fp, n)
    result: dict[str, object] = {
        "tp_count": tp, "positive_count": p, "fp_count": fp, "negative_count": n,
        "empirical_fpr": fpr, "recall": recall,
        "fpr_ci95_low": ci_low, "fpr_ci95_high": ci_high,
    }
    if len(np.unique(y)) == 2:
        result["auroc"] = _binary_auc(y, scores)
        result["auprc"] = _average_precision(y, scores)
    else:
        result["auroc"] = float("nan"); result["auprc"] = float("nan")
    return result


def _split_indices(indices: np.ndarray, groups: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    unique_groups = sorted(set(str(groups[index]) for index in indices), key=lambda value: hashlib.sha256(f"{seed}:{value}".encode()).hexdigest())
    if len(indices) < 6 or len(unique_groups) < 3:
        return indices, np.empty(0, dtype=int), np.empty(0, dtype=int)
    holdout_count = max(2, int(round(len(unique_groups) * 0.4)))
    holdout_groups = set(unique_groups[:holdout_count])
    train = np.asarray([index for index in indices if str(groups[index]) not in holdout_groups], dtype=int)
    holdout = np.asarray([index for index in indices if str(groups[index]) in holdout_groups], dtype=int)
    holdout_groups = sorted(holdout_groups, key=lambda value: hashlib.sha256(f"{seed + 1}:{value}".encode()).hexdigest())
    select_groups = set(holdout_groups[: max(1, len(holdout_groups) // 2)])
    select = np.asarray([index for index in holdout if str(groups[index]) in select_groups], dtype=int)
    calibration = np.asarray([index for index in holdout if str(groups[index]) not in select_groups], dtype=int)
    return train, select, calibration


def _fit_logistic(X: np.ndarray, y: np.ndarray, c: float) -> object:
    mean = np.mean(X, axis=0); std = np.std(X, axis=0); std = np.where(std < 1e-8, 1.0, std)
    Z = (X - mean) / std
    weight = np.where(y == 1, 0.5 / max(np.mean(y == 1), 1e-8), 0.5 / max(np.mean(y == 0), 1e-8))
    w = np.zeros(Z.shape[1], dtype=float); b = 0.0
    l2 = 1.0 / max(c, 1e-8)
    for step in range(1800):
        scores = Z @ w + b; probs = _sigmoid(scores)
        grad = (probs - y) * weight / max(np.sum(weight), 1.0)
        lr = 0.08 / (1.0 + 0.0005 * step)
        w -= lr * (Z.T @ grad + 2e-4 * l2 * w)
        b -= lr * float(np.sum(grad))
    return {"mean": mean, "std": std, "w": w, "b": b}


def _fit_pairwise(X: np.ndarray, y: np.ndarray, pair_ids: np.ndarray, indices: np.ndarray) -> dict[str, object]:
    X_train = X[indices]
    mean = np.mean(X_train, axis=0); std = np.std(X_train, axis=0); std = np.where(std < 1e-8, 1.0, std)
    Z = (X_train - mean) / std
    yy = y[indices].astype(float)
    w = np.zeros(Z.shape[1], dtype=float); b = 0.0
    lookup: dict[str, dict[int, int]] = {}
    for local, global_index in enumerate(indices.tolist()):
        lookup.setdefault(str(pair_ids[global_index]), {})[int(y[global_index])] = local
    pairs = [(values[1], values[0]) for values in lookup.values() if 1 in values and 0 in values]
    for step in range(1500):
        scores = Z @ w + b
        probs = 1.0 / (1.0 + np.exp(-np.clip(scores, -50, 50)))
        grad = (probs - yy) / max(len(Z), 1)
        if pairs:
            top = np.asarray([a for a, _ in pairs], dtype=int); pure = np.asarray([b_ for _, b_ in pairs], dtype=int)
            pair_prob = 1.0 / (1.0 + np.exp(np.clip(scores[top] - scores[pure], -50, 50)))
            grad[top] -= pair_prob / len(pairs)
            grad[pure] += pair_prob / len(pairs)
        w -= (0.05 / (1.0 + step * 0.0005)) * (Z.T @ grad + 2e-4 * w)
        b -= (0.05 / (1.0 + step * 0.0005)) * float(np.sum(grad))
    return {"mean": mean, "std": std, "w": w, "b": b, "pair_count": len(pairs)}


def _predict(model: object, X: np.ndarray, quality_ok: np.ndarray | None = None) -> np.ndarray:
    scores = _sigmoid(((X - model["mean"]) / model["std"]) @ model["w"] + model["b"])
    if quality_ok is not None:
        scores = np.where(quality_ok, scores, 0.0)
    return scores


def _select_model(X: np.ndarray, y: np.ndarray, pair_ids: np.ndarray, train: np.ndarray, select: np.ndarray, method: str) -> tuple[object, dict[str, object]]:
    if method == "pairwise":
        model = _fit_pairwise(X, y, pair_ids, train)
        return model, {"selected_configuration": "pairwise_fixed", "pair_count": model["pair_count"]}
    candidates = [(c, _fit_logistic(X[train], y[train], c)) for c in (0.1, 1.0, 10.0)]
    if len(select) and len(np.unique(y[select])) == 2:
        scored = [(c, model, _log_loss(y[select], _predict(model, X[select]))) for c, model in candidates]
        best_c, model, loss = min(scored, key=lambda value: value[2])
        return model, {"selected_configuration": f"logistic_C={best_c}", "selection_log_loss": loss}
    return candidates[1][1], {"selected_configuration": "logistic_C=1.0", "selection_status": "selection_split_unavailable"}


def _feature_matrix(rows: list[dict[str, object]], method: str) -> tuple[np.ndarray, list[str]]:
    fields = CAUSAL_FEATURES if method == "causal_prefix" else BASE_FEATURES
    return np.asarray([[float(row.get(field, 0.0) or 0.0) for field in fields] for row in rows], dtype=float), list(fields)


def _quality_ok(rows: list[dict[str, object]]) -> np.ndarray:
    return np.asarray([
        int(float(row.get("budget_reached", 0) or 0)) == 1
        and int(float(row.get("event_errors", 0) or 0)) == 0
        and int(float(row.get("capture_integrity_timestamp_error", 0) or 0)) == 0
        for row in rows
    ], dtype=bool)


def _protocol_masks(metadata: list[dict[str, object]], protocol: str, test_value: str | None) -> tuple[np.ndarray, np.ndarray, str]:
    values = np.asarray([str(row.get("wrapper", "")) for row in metadata])
    transports = np.asarray([str(row.get("transport", "")) for row in metadata])
    sites = np.asarray([str(row.get("site", "")) for row in metadata])
    servers = np.asarray([str(row.get("server_id", "")) for row in metadata])
    if protocol in {"wrapper_loo", "same_transport_wrapper_loo", "cross_transport_wrapper_loo"}:
        if not test_value:
            raise ValueError("test_value is required for wrapper protocols")
        test = values == test_value
        if protocol == "same_transport_wrapper_loo":
            test_transport = transports[test][0] if np.any(test) else ""
            dev = (~test) & (transports == test_transport)
        elif protocol == "cross_transport_wrapper_loo":
            test_transport = transports[test][0] if np.any(test) else ""
            dev = (~test) & (transports != test_transport)
        else:
            dev = ~test
        return dev, test, f"{protocol}:{test_value}"
    if protocol == "website_holdout":
        test = sites == str(test_value)
        return ~test, test, f"website_holdout:{test_value}"
    if protocol == "server_holdout":
        test = servers == str(test_value)
        return ~test, test, f"server_holdout:{test_value}"
    raise ValueError(f"unsupported protocol={protocol}")


def run(args: argparse.Namespace) -> dict[str, object]:
    metadata_map, manifest_report = read_manifest(args.manifest, dataset_id=args.dataset_id)
    if manifest_report["errors"]:
        raise ValueError("invalid manifest: " + "; ".join(manifest_report["errors"][:5]))
    split_errors = validate_split_integrity(metadata_map)
    if split_errors:
        raise ValueError("split integrity errors: " + "; ".join(split_errors[:5]))
    if args.result_status in {"formal_confirmation", "formal_rq1_baseline"}:
        invalid = [row for row in metadata_map.values() if row["flow_label_status"] != "valid_flow"]
        if invalid:
            raise ValueError("formal_confirmation requires every row to have flow_label_status=valid_flow")
    candidate_ids = list(metadata_map)
    directions = [value.strip() for value in args.directions.split(",") if value.strip()]
    budgets = tuple(int(value) for value in args.budgets.split(",") if value.strip())
    replay_by_direction = {direction: replay_events(args.events_dir, candidate_ids, direction=direction, budgets=budgets, order_mode=args.order_mode, observation_view=args.observation_view) for direction in directions}
    all_rows: list[dict[str, object]] = []
    for direction in directions:
        for candidate_id, result in replay_by_direction[direction].items():
            info = metadata_map[candidate_id]
            for budget, snapshot in result["snapshots"].items():
                all_rows.append({**snapshot, **info, "candidate_id": candidate_id, "label": int(info["condition"] == "top"), "budget": budget, "direction": direction})
    methods = [value.strip() for value in args.methods.split(",") if value.strip()]
    wrappers = sorted({str(row["wrapper"]) for row in all_rows})
    metric_rows: list[dict[str, object]] = []
    if args.prediction_output:
        args.prediction_output.parent.mkdir(parents=True, exist_ok=True)
    prediction_handle = gzip.open(args.prediction_output, "wt", encoding="utf-8") if args.prediction_output else None
    for direction in directions:
        for budget in [str(value) for value in budgets] + ["full"]:
            rows = [row for row in all_rows if row["direction"] == direction and row["budget"] == budget]
            if not rows:
                continue
            for protocol in args.protocols.split(","):
                protocol = protocol.strip()
                test_values = wrappers if protocol.endswith("wrapper_loo") else sorted({str(row.get("site" if protocol == "website_holdout" else "server_id", "")) for row in rows})
                for test_value in test_values:
                    dev_mask, test_mask, protocol_name = _protocol_masks(rows, protocol, test_value)
                    dev = np.where(dev_mask)[0]; test = np.where(test_mask)[0]
                    if len(test) < 2 or len(dev) < 6 or len(np.unique([rows[i]["label"] for i in test])) < 2 or len(np.unique([rows[i]["label"] for i in dev])) < 2:
                        continue
                    y = np.asarray([int(row["label"]) for row in rows], dtype=int)
                    groups = np.asarray([str(row.get("split_group", row.get("session_id", row["candidate_id"]))) for row in rows])
                    pair_ids = np.asarray([str(row.get("pair_id", "")) for row in rows])
                    train, select, calibration = _split_indices(dev, groups, args.seed)
                    if len(calibration) == 0 or len(np.unique(y[train])) < 2 or len(np.unique(y[calibration])) < 2:
                        continue
                    for method in methods:
                        X, feature_names = _feature_matrix(rows, method)
                        model, selection = _select_model(X, y, pair_ids, train, select, method)
                        quality_ok = _quality_ok(rows) if method == "quality_separated" else None
                        calibration_scores = _predict(model, X[calibration], quality_ok[calibration] if quality_ok is not None else None)
                        threshold = threshold_for_fpr(y[calibration], calibration_scores, args.target_fpr)
                        test_scores = _predict(model, X[test], quality_ok[test] if quality_ok is not None else None)
                        metrics = _metrics(y[test], test_scores, threshold)
                        if prediction_handle is not None:
                            for local_index, global_index in enumerate(test.tolist()):
                                source_row = rows[global_index]
                                prediction_handle.write(json.dumps({
                                    "candidate_id": source_row["candidate_id"],
                                    "wrapper": source_row.get("wrapper", ""),
                                    "transport": source_row.get("transport", ""),
                                    "direction": direction,
                                    "budget": budget,
                                    "method": method,
                                    "protocol": protocol_name,
                                    "label": int(y[global_index]),
                                    "score": float(test_scores[local_index]),
                                    "threshold": float(threshold),
                                    "prediction": int(test_scores[local_index] >= threshold),
                                    "coverage_status": "quality_invalid" if quality_ok is not None and not quality_ok[global_index] else "covered",
                                    "split_group": source_row.get("split_group", ""),
                                    "site": source_row.get("site", ""),
                                    "server_id": source_row.get("server_id", ""),
                                    "pair_id": source_row.get("pair_id", ""),
                                    "condition": source_row.get("condition", ""),
                                }, ensure_ascii=False, separators=(",", ":")) + "\n")
                        metrics.update({
                            "method": method, "protocol": protocol_name, "direction": direction, "budget": budget,
                            "train_rows": len(train), "selection_rows": len(select), "calibration_rows": len(calibration), "confirmation_rows": len(test),
                            "threshold": threshold, "target_fpr": args.target_fpr, "feature_names": ",".join(feature_names),
                            "pairwise_counterpart_used_at_inference": False, "selection": selection,
                            "result_status": args.result_status, "label_scope": args.label_scope,
                            "quality_gate_applied": method == "quality_separated",
                            "quality_invalid_test_rows": int(np.sum(~quality_ok[test])) if quality_ok is not None else 0,
                        })
                        metric_rows.append(metrics)
    if prediction_handle is not None:
        prediction_handle.close()
    summary = {
        "dataset_id": args.dataset_id, "manifest": str(args.manifest), "manifest_sha256": file_sha256(args.manifest),
        "events_dir": str(args.events_dir), "order_mode": args.order_mode, "observation_view": args.observation_view, "arrival_order_available": args.order_mode == "arrival_order",
        "methods": methods, "protocols": [value.strip() for value in args.protocols.split(",")], "directions": directions,
        "budgets": list(budgets) + ["full"], "target_fpr": args.target_fpr, "metric_rows": len(metric_rows),
        "result_status": args.result_status,
        "formal_dataset": args.result_status in {"formal_confirmation", "formal_rq1_baseline"},
        "independent_confirmation_consumed": args.result_status == "formal_confirmation",
        "prediction_output": str(args.prediction_output) if args.prediction_output else "",
        "old_data_formal_use": False, "manifest_report": manifest_report,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "baseline_metrics.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = sorted({key for row in metric_rows for key in row if key != "selection"})
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader()
        for row in metric_rows:
            writer.writerow({key: value for key, value in row.items() if key != "selection"})
    write_json(args.output / "baseline_summary.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--events-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset-id", default="Paper3-Dataset-v1")
    parser.add_argument("--directions", default="up,down")
    parser.add_argument("--budgets", default=",".join(str(v) for v in DEFAULT_BUDGETS))
    parser.add_argument("--methods", default="absolute,causal_prefix,pairwise,quality_separated")
    parser.add_argument("--protocols", default="wrapper_loo,same_transport_wrapper_loo,cross_transport_wrapper_loo")
    parser.add_argument("--order-mode", choices=("capture_order_replay", "arrival_order"), default="capture_order_replay")
    parser.add_argument("--observation-view", choices=OBSERVATION_VIEWS, default="packet_direction")
    parser.add_argument("--target-fpr", type=float, default=0.01)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--label-scope", default="controlled_recapture")
    parser.add_argument("--result-status", choices=("development_diagnostic", "formal_rq1_baseline", "formal_confirmation"), default="development_diagnostic")
    parser.add_argument("--prediction-output", type=Path, default=None)
    args = parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        raise FileExistsError(f"refusing to overwrite non-empty output: {args.output}")
    print(json.dumps(run(args), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
