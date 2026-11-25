"""Run the frozen M0-prime matrix using the archived M0 BCE GRU implementation."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
import torch

import run_m0_baselines as m0
from paper3_m0_prime_data import read_json, rows, sha256, write_json, write_rows
from paper3_m0_prime_protocol import (
    FIXED_EVENTS, LABELS, MATCH_SEED, matrix, split,
)
from summarize_m0_prime import summarize


KIND = "bce_gru"
EPOCHS = 12
BATCH_SIZE = 256
BOOTSTRAPS = 300
MODES = ("no_iat", "fixed16", "fixed16_no_iat_or_end_flags")


def digest_indices(*lists):
    return hashlib.sha256(json.dumps(lists, separators=(",", ":")).encode()).hexdigest()


def observed_view(raw, lengths, mode):
    if mode == "base":
        return raw, lengths
    fixed = mode.startswith("fixed")
    if fixed:
        raw = raw[:, :FIXED_EVENTS].copy()
        lengths = np.where(lengths >= FIXED_EVENTS, FIXED_EVENTS, 0)
    else:
        raw = raw.copy()
    if mode in {"no_iat", "fixed16_no_iat_or_end_flags"}:
        raw[:, :, 2] = 0
    if mode == "fixed16_no_iat_or_end_flags":
        raw[:, :, 3:] = 0
    return raw, lengths


def fit_models(raw, lengths, ids, cal, mode, direction, flows, labels, device, run, hidden_grid):
    key = f"{direction}-{mode}-{digest_indices(ids, cal, list(hidden_grid))}"
    directory = run / "fits" / key
    directory.mkdir(parents=True, exist_ok=True)
    saved = directory / "selected.json"
    if saved.exists():
        bundle = read_json(saved)
        mean, std = (np.asarray(bundle[key], dtype=np.float32) for key in ("mean", "std"))
        selection = bundle["models"]
        normalized = torch.as_tensor(np.asarray(raw).copy(), device=device)
        normalized[:, :, :3] = ((normalized[:, :, :3] - torch.as_tensor(mean, device=device))
                                / torch.as_tensor(std, device=device))
        return normalized, bundle["hidden"], selection
    normalized, mean, std = m0.normalization(raw, lengths, ids, device)
    records = [
        m0.train_one(KIND, hidden, seed, normalized, lengths, ids, cal, labels, flows,
                     directory, EPOCHS, BATCH_SIZE, device)
        for hidden in hidden_grid for seed in m0.SEEDS
    ]
    hidden = min(hidden_grid, key=lambda candidate: (
        np.mean([record["best_calibration_loss"] for record in records if record["hidden"] == candidate]),
        candidate))
    selection = [record for record in records if record["hidden"] == hidden]
    write_json(saved, dict(mode=mode, hidden=hidden, mean=mean.tolist(), std=std.tolist(),
                          models=selection, train=len(ids), calibration=len(cal)))
    return normalized, hidden, selection


def shape_features(raw):
    durations = np.log1p(np.cumsum(np.expm1(raw[:, :, 2]), axis=1))
    counts = np.broadcast_to(np.log1p(np.arange(1, raw.shape[1] + 1, dtype=np.float32)), durations.shape)
    return np.stack((durations, counts), axis=-1)


def shape_models(shapes, lengths, train, wanted, labels, flows):
    for method, columns in (("span_only", [0]), ("event_count_only", [1]), ("span_and_count", [0, 1])):
        values = shapes[train, lengths[train] - 1][:, columns]
        weights = m0.flow_weights(train, flows)
        center = values.mean(axis=0)
        scale = np.maximum(values.std(axis=0), .1)
        model = LogisticRegression(C=1.0, max_iter=1000, random_state=42).fit(
            (values - center) / scale, labels[train], sample_weight=weights / weights.mean())
        selected = (shapes[wanted][:, :, columns] - center) / scale
        traces = selected @ model.coef_[0] + model.intercept_[0]
        traces[np.arange(shapes.shape[1])[None, :] >= lengths[wanted, None]] = -np.inf
        scores = np.full(len(flows), np.nan)
        scores[wanted] = np.max(traces, axis=1)
        yield method, scores


def explanation(shapes, lengths, cal, scores):
    selected = np.flatnonzero(lengths > 0)
    design = np.column_stack((np.ones(len(selected)), shapes[selected, lengths[selected] - 1]))
    calibration = np.column_stack((np.ones(len(cal)), shapes[cal, lengths[cal] - 1]))
    coefficients = np.linalg.lstsq(calibration, scores[cal], rcond=None)[0]
    prediction = np.full(len(lengths), np.nan)
    prediction[selected] = design @ coefficients
    return prediction


def ranked_win(task_rows, values):
    grouped = defaultdict(lambda: defaultdict(list))
    for row, value in zip(task_rows, values):
        if row.get("pair_key"):
            grouped[row["pair_key"]][row["condition"]].append(value)
    observed_pairs = [
        (pair["pure"][0], pair["top"][0]) for pair in grouped.values()
        if set(pair) == LABELS and len(pair["pure"]) == len(pair["top"]) == 1
    ]
    complete = [(pure, top) for pure, top in observed_pairs if np.isfinite(pure) and np.isfinite(top)]
    win = sum(float(top > pure) + .5 * float(top == pure) for pure, top in complete)
    return dict(registered_pairs=len(observed_pairs), scored_pairs=len(complete),
                pair_win=float(win / len(complete)) if complete else None)


def cluster_intervals(records, outcomes, labels):
    by_cluster = defaultdict(lambda: np.zeros(4, dtype=np.int32))
    for row, alert, top in zip(records, outcomes, labels):
        if row["workload_type"] == "C4":
            cluster = row.get("session_id_steady") or row["task_uid"]
        elif row["target_stratum"] == "fixed":
            cluster = row.get("pair_key") or row["task_uid"]
        else:
            cluster = row["registered_domain"]
        by_cluster[cluster][0 if top else 2] += bool(alert)
        by_cluster[cluster][1 if top else 3] += 1
    totals = np.asarray(list(by_cluster.values()))
    if len(totals) < 2:
        return len(totals), [None, None], [None, None]
    selection = np.random.default_rng(42).integers(0, len(totals), (BOOTSTRAPS, len(totals)))
    sampled = totals[selection].sum(axis=1)

    def interval(numerator, denominator):
        valid = sampled[:, denominator] > 0
        ratios = sampled[valid, numerator] / sampled[valid, denominator]
        return np.quantile(ratios, [.025, .975]).tolist() if len(ratios) else [None, None]

    return len(totals), interval(2, 3), interval(0, 1)


def score_metrics(records, values, threshold):
    top = np.asarray([row["condition"] == "top" for row in records], dtype=bool)
    scored = np.isfinite(values)
    alerts = scored & (values >= threshold)
    positive, negative = int(top.sum()), int((~top).sum())
    tp, fp = int((alerts & top).sum()), int((alerts & ~top).sum())
    n_positive = int((scored & top).sum())
    n_negative = int((scored & ~top).sum())
    clusters, f_interval, r_interval = cluster_intervals(records, alerts, top)
    return dict(positive=positive, negative=negative, tp=tp, fp=fp, clusters=clusters,
                scored_positive=n_positive, scored_negative=n_negative,
                fpr=fp / negative if negative else None, recall=tp / positive if positive else None,
                fpr_scored=fp / n_negative if n_negative else None,
                recall_scored=tp / n_positive if n_positive else None,
                fpr_low=f_interval[0], fpr_high=f_interval[1],
                recall_low=r_interval[0], recall_high=r_interval[1],
                coverage=float(scored.mean()) if len(records) else None,
                auroc=float(roc_auc_score(top[scored], values[scored])) if n_positive and n_negative else None)


def arrange_tests(evaluations, tasks, flows_by_attempt):
    groups = []
    for cohort, identifiers in sorted(evaluations.items()):
        strata = defaultdict(list)
        for uid in identifiers:
            row = tasks[uid]
            environment = row["workload_type"], row["workload_variant"]
            strata[(*environment, "ALL")].append(uid)
            strata[(*environment, row["carrier_id"])].append(uid)
        for (workload, variant, carrier), subset in sorted(strata.items()):
            groups.append((dict(cohort=cohort, workload=workload, variant=variant, carrier_id=carrier),
                           [tasks[uid] for uid in subset], [flows_by_attempt[uid] for uid in subset]))
    return groups


def evaluations(groups, flows, scores, threshold, metadata, explanation_values=None):
    for stratum, task_rows, flow_groups in groups:
        ids = [index for group in flow_groups for index in group]
        observed = [np.nanmax(scores[group]) if np.isfinite(scores[group]).any() else np.nan
                    for group in flow_groups]
        values = np.asarray(observed)
        yield dict(**metadata, **stratum, unit="session" if stratum["workload"] == "C4" else "visit",
                   **score_metrics(task_rows, values, threshold), **ranked_win(task_rows, values))
        if not ids:
            continue
        records = [flows[index] for index in ids]
        values = scores[ids]
        r_squared = None
        if explanation_values is not None:
            valid = np.isfinite(values)
            if valid.sum() > 2 and values[valid].var() > 0:
                residual = values[valid] - explanation_values[np.asarray(ids)[valid]]
                r_squared = float(1 - np.mean(residual**2) / values[valid].var())
        yield dict(**metadata, **stratum, unit="flow",
                   **score_metrics(records, values, threshold), source_shape_r2_on_target=r_squared)


def cutoffs(scores, ids, full_ids, flows):
    seen = [index for index in ids if flows[index]["condition"] == "pure"]
    expanded = [index for index in full_ids if flows[index]["condition"] == "pure"]
    yield "common_source", m0.threshold(scores[seen]), len(seen)
    if seen != expanded:
        yield "all_source_pure", m0.threshold(scores[expanded]), len(expanded)


def run_context(context, choices, tests, arrays, run, tasks, flows, flows_by_attempt, labels, device):
    raw, lengths, shapes = arrays
    directory = run / "contexts" / context.name
    directory.mkdir(parents=True)
    groups = arrange_tests(tests, tasks, flows_by_attempt)
    open_test = sorted({index for _, _, subsets in groups for ids in subsets for index in ids})
    log, predictions, training = [], {}, {}
    for arm, (train, calibration, expanded, missing) in choices.items():
        print("M0PRIME_ARM", context.name, arm, "fit", len(train), "cal", len(calibration), flush=True)
        metadata = dict(context=context.name, axis=context.axis, heldout=context.heldout,
                        fold=context.fold, direction=context.direction, arm=arm)
        training[arm] = dict(train=train, calibration=calibration, expanded_calibration=expanded,
                             matching_shortfalls=missing)
        suite = ("base", *MODES) if arm in {"m0_prime_full", "transfer_source"} else ("base",)
        selected_hidden = None
        for mode in suite:
            active_raw, active_lengths = observed_view(raw, lengths, mode)
            ids = [index for index in train if active_lengths[index] > 0]
            cal = [index for index in calibration if active_lengths[index] > 0]
            alt = [index for index in expanded if active_lengths[index] > 0]
            if any({flows[index]["condition"] for index in part} != LABELS for part in (ids, cal)):
                if mode == "base":
                    raise ValueError(f"{context.name}/{arm} has no class support")
                training[arm][mode] = dict(status="insufficient_source_support", train=len(ids), calibration=len(cal))
                continue
            grid = m0.HIDDENS if mode == "base" else (selected_hidden,)
            x, hidden, selection = fit_models(active_raw, active_lengths, ids, cal, mode,
                                              context.direction, flows, labels, device, run, grid)
            training[arm][mode] = dict(status="complete", hidden=hidden, train=len(ids), calibration=len(cal),
                                      models=[row["checkpoint"] for row in selection])
            if mode == "base":
                selected_hidden = hidden
            wanted = sorted(set(cal + alt + [index for index in open_test if active_lengths[index] > 0]))
            for record in selection:
                trace = m0.neural_traces(record, x, active_lengths, wanted, device, BATCH_SIZE)
                scores = np.full(len(flows), np.nan)
                scores[wanted] = [np.max(trace[index]) for index in wanted]
                if not np.isfinite(scores[wanted]).all():
                    raise ValueError(f"{context.name}/{arm}/{mode} produced nonfinite scores")
                fit = dict(**metadata, method=KIND, view=mode, hidden=hidden, seed=record["seed"])
                pred = explanation(shapes, active_lengths, cal, scores) if mode == "base" else None
                for source, threshold, count in cutoffs(scores, cal, alt if mode == "base" else cal, flows):
                    log.extend(evaluations(groups, flows, scores, threshold,
                                           dict(fit, threshold_source=source, threshold=threshold,
                                                calibration_pure=count), pred))
                predictions[f"{arm}:{mode}:{record['seed']}"] = scores[open_test].astype(np.float32)
            del x
        wanted = sorted(set(calibration + [index for index in open_test if lengths[index] > 0]))
        for method, scores in shape_models(shapes, lengths, train, wanted, labels.cpu().numpy(), flows):
            source, threshold, count = next(cutoffs(scores, calibration, calibration, flows))
            log.extend(evaluations(
                groups, flows, scores, threshold, dict(**metadata, method=method, view="base",
                                                       seed=42, hidden=None, threshold_source=source,
                                                       threshold=threshold, calibration_pure=count)))
            predictions[f"{arm}:{method}"] = scores[open_test].astype(np.float32)
    write_json(directory / "split.json", dict(evaluations=tests, training=training))
    write_rows(directory / "metrics.jsonl", log)
    np.savez_compressed(directory / "score_arrays.npz", index=np.asarray(open_test), **predictions)
    write_json(directory / "complete.json", dict(status="complete", context=context.name, metrics=len(log)))
    print("M0PRIME_CONTEXT_COMPLETE", context.name, len(log), flush=True)


def run_campaign(run, validate_only=False):
    snapshot = run / "snapshot"
    receipt = read_json(run / "snapshot.json")
    for name, digest in receipt["files_sha256"].items():
        if sha256(snapshot / name) != digest:
            raise ValueError(f"Snapshot hash mismatch: {name}")
    tasks = {row["attempt_uid"]: row for row in rows(snapshot / "task_manifest.jsonl")}
    flows = list(rows(snapshot / "flow_manifest.jsonl"))
    if any(row.get("sealed") or row["workload_type"] not in {"W1", "W2", "W3", "W4", "W5", "C4"}
           for row in tasks.values()):
        raise ValueError("Snapshot contains a non-development payload")
    features = np.load(snapshot / "features.npy", mmap_mode="r")
    lengths = np.load(snapshot / "lengths.npy", mmap_mode="r")
    flows_by_attempt = defaultdict(list)
    for index, row in enumerate(flows):
        flows_by_attempt[row["attempt_uid"]].append(index)
    contexts = list(matrix())
    coordinates = {"up": 0, "down": 1}
    plan = []
    for context in contexts:
        fits, tests = split(context, tasks, flows, lengths[:, coordinates[context.direction]])
        plan.append(dict(
            **asdict(context), context=context.name,
            tests={cohort: dict(visits=len(ids), digest=digest_indices(ids)) for cohort, ids in tests.items()},
            arms={model: dict(
                fit=len(tr), calibration=len(ca), full_source_calibration=len(ex),
                fingerprint=digest_indices(tr, ca, ex), matching_shortfalls=missing,
                training_workloads=dict(Counter(flows[index]["workload_type"] for index in tr)),
                training_visits=len({flows[index]["attempt_uid"] for index in tr}),
            ) for model, (tr, ca, ex, missing) in fits.items()}))
    print("M0PRIME_MATRIX_VERIFIED", len(contexts), "contexts", flush=True)
    if validate_only:
        return
    source_hashes = {str(path.relative_to(run)): sha256(path) for path in run.glob("source/**/*")
                     if path.is_file()}
    write_json(run / "split_plan.json", plan)
    protocol = dict(
        status="frozen", source_hashes=source_hashes, snapshot_sha256=receipt["snapshot_sha256"],
        split_plan_sha256=sha256(run / "split_plan.json"), context_count=len(contexts),
        framework=dict(python=sys.version, torch=torch.__version__, cuda=torch.version.cuda,
                       device=torch.cuda.get_device_name(0)),
        backbone=KIND, hidden_grid=list(m0.HIDDENS), training_seeds=list(m0.SEEDS), match_seed=MATCH_SEED,
        epochs=EPOCHS, batch_size=BATCH_SIZE, beta=.01, learning_rate=.001, weight_decay=.0001,
        mask_view="request_offset32", max_events=256, online_policy="ever_alert",
        prefix_control_events=FIXED_EVENTS, shape_units="observed-prefix span and event count only",
        public_site_calibration="W1 common when allowed; full-source Pure threshold sensitivity",
        fixed_target_fold=0, stress_seeds_and_folds="separate repeated model specifications",
        bootstraps=BOOTSTRAPS, heldout_C6_S0_S1_used=False)
    write_json(run / "protocol.json", protocol)
    device = torch.device("cuda:0")
    labels = torch.as_tensor([int(row["condition"] == "top") for row in flows], dtype=torch.float32, device=device)
    shapes = {direction: shape_features(features[:, coordinate]) for direction, coordinate in coordinates.items()}
    for order, context in enumerate(contexts, 1):
        index = coordinates[context.direction]
        fits, tests = split(context, tasks, flows, lengths[:, index])
        print("M0PRIME_CONTEXT", order, "/", len(contexts), context.name, flush=True)
        run_context(context, fits, tests, (features[:, index], lengths[:, index], shapes[context.direction]),
                    run, tasks, flows, flows_by_attempt, labels, device)
    summarize(run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    run_campaign(args.run, args.validate_only)


if __name__ == "__main__":
    main()
