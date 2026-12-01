"""Audit frozen E-only context, reuse archived OOF scores, and time actual readouts."""

from collections import defaultdict
import csv
import gzip
import os
from time import perf_counter_ns

import numpy as np

from paper3_a1_stage_evaluate import csv_out, score_draws, site_resamples
from paper3_budgeted_transfer_data import read_json, records, write_json
from paper3_direction_a_frozen_readouts import fit_frozen
from paper3_direction_a_metrics import METRICS, interval_fields, score_cells
from paper3_direction_a_readout import context_columns
from paper3_direction_a_refinement_features import assemble, blocks
from paper3_w4m_structure_events import file_digest


CANDIDATE = ("V2+mask", "interaction")
STRONG_BASELINES = (("V0", "lightgbm"), ("V1", "lightgbm"), ("V2+mask", "lightgbm"))
AUDITED = (("V0", "interaction"), ("V1", "interaction"), CANDIDATE, *STRONG_BASELINES)
TIMED = (CANDIDATE, *STRONG_BASELINES)
LATENCY_REPEATS = 160
LATENCY_WARMUP = 20


def archived_context(previous, feature_ledger, rows):
    receipt = read_json(previous / "results/receipt.json")
    protocol = read_json(previous / "protocol.json")
    required = {"metrics.csv", "predictions.csv.gz", "observations.csv.gz"}
    if (receipt["status"] != "complete_development_evaluation" or receipt["protocol_sha256"] != file_digest(previous / "protocol.json")
            or receipt["data_sha256"] != file_digest(feature_ledger)
            or receipt["data_sha256"] != protocol["data_sha256"]
            or protocol["settings"]["bins"] != 2
            or protocol["settings"]["representations"]["V2+mask"] != ["availability", "G1"]):
        raise ValueError("Candidate does not match the archived frozen experiment")
    for name in required:
        if receipt["artifacts_sha256"][name] != file_digest(previous / "results" / name):
            raise ValueError(f"Archived result digest mismatch: {name}")

    with gzip.open(previous / "results/observations.csv.gz", "rt", encoding="utf-8") as handle:
        identities = list(csv.DictReader(handle))
    if len(identities) != len(rows):
        raise ValueError("Frozen visit identities changed")
    for i, (row, archived) in enumerate(zip(rows, identities, strict=True)):
        keys = ("attempt", "pair", "site", "fold", "condition", "carrier", "phase")
        if int(archived["observation"]) != i or any(str(row[k]) != archived[k] for k in keys):
            raise ValueError("Frozen OOF identity cannot be recovered")

    scores = {}
    with gzip.open(previous / "results/predictions.csv.gz", "rt", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            model = row["representation"], row["readout"]
            if row["control"] != "main" or model not in AUDITED:
                continue
            trial = tuple(row[k] for k in ("dataset", "mode", "training"))
            by_model = scores.setdefault(trial, {})
            values = by_model.setdefault(model, np.full(len(rows), np.nan))
            i = int(row["observation"])
            if not np.isnan(values[i]):
                raise ValueError("Duplicate archived prediction")
            values[i] = float(row["score"])
    return scores


def strong_comparison(rows, scores, output):
    details, contrasts = [], []
    for (dataset, mode, training), predictions in scores.items():
        available = [i for i, row in enumerate(rows) if (row["phase"] == "full") == (dataset == "full")]
        selected = [rows[i] for i in available]
        subset = {model: values[available] for model, values in predictions.items()}
        if set(subset) != set(AUDITED) or not all(np.isfinite(v).all() for v in subset.values()):
            raise ValueError("Missing predecessor comparator predictions")
        sampled = site_resamples(selected)
        context = dict(dataset=dataset, mode=mode, training=training)
        aggregate = defaultdict(list)

        def report(info, draws, positive_rates, pairs):
            for (representation, head), values in draws.items():
                r = info | {"representation": representation, "readout": head, "pairs": pairs,
                            "predicted_top_fraction": positive_rates[representation, head]}
                for metric, vector in zip(METRICS, values, strict=True):
                    r.update(interval_fields(vector, metric))
                details.append(r)
            for model in AUDITED:
                if model == CANDIDATE:
                    continue
                comparison = info | {"candidate": "/".join(CANDIDATE), "comparator": "/".join(model), "pairs": pairs}
                for metric, vector in zip(METRICS, draws[CANDIDATE] - draws[model], strict=True):
                    comparison.update(interval_fields(vector, metric+"_delta"))
                contrasts.append(comparison)

        for (scope, workload, phase, carrier), ids, n in score_cells(selected):
            if scope != "all":
                continue
            folds = [[i for i in ids if selected[i]["fold"] == j] for j in range(5)]
            folds = [ids for ids in folds if ids]
            draws = {model: np.mean([score_draws(v[f], [selected[i] for i in f], sampled)
                                     for f in folds], axis=0)
                     for model, v in subset.items()}
            positive = {model: float(np.mean([np.mean(v[f] >= 0) for f in folds])) for model, v in subset.items()}
            report(context | dict(workload=workload, phase=phase, carrier=carrier), draws, positive, n//2)
            aggregate[workload, phase].append((draws, positive, n//2))
            aggregate["all", "all"].append((draws, positive, n//2))
        for (workload, phase), entries in aggregate.items():
            draws = {m: np.mean([a[m] for a, _, _ in entries], axis=0) for m in AUDITED}
            positive = {m: float(np.mean([r[m] for _, r, _ in entries])) for m in AUDITED}
            report(context | dict(workload=workload, phase=phase, carrier="macro"),
                   draws, positive, sum(n for _, _, n in entries))

    for name, table in (("strong-baselines.csv", details), ("strong-baseline-differences.csv", contrasts)):
        csv_out(output / name, table, tuple(table[0]))


def slice_matrix(matrix, selected):
    return type(matrix)(matrix.x[selected], matrix.available[selected], matrix.groups)


def timing_audit(rows, scores, output):
    phases = np.asarray([r["phase"] for r in rows])
    folds = np.asarray([r["fold"] for r in rows])
    labels = np.asarray([int(r["condition"] == "top") for r in rows])
    parts = blocks(rows, 2)
    matrices = {rep: assemble(parts, rep) for rep, _ in TIMED}
    old_scores = scores["window", "outer", "E"]
    evidence, latency = [], []
    original_cores = os.sched_getaffinity(0)
    cpu = min(original_cores)
    os.sched_setaffinity(0, {cpu})
    try:
        for fold in range(5):
            train = (folds != fold) & (phases == "E")
            test = (folds == fold) & (phases != "full")
            train_rows = [r for r, used in zip(rows, train, strict=True) if used]
            test_rows = [r for r, used in zip(rows, test, strict=True) if used]
            c_train, c_test = context_columns(train_rows, test_rows, "outer")
            for context, records_ in ((c_train, train_rows), (c_test, test_rows)):
                expected = np.asarray([[r["transport"] == t for t in ("tcp","udp")] for r in records_])
                if not np.array_equal(context, expected):
                    raise ValueError("E-only model used a condition other than observed TCP/UDP")
            evidence.append(dict(fold=fold, training_visits=len(train_rows), scored_windows=len(test_rows),
                                 train_anchor_levels=sorted({r["anchor_s"] for r in train_rows}),
                                 score_anchor_levels=sorted({r["anchor_s"] for r in test_rows}),
                                 model_context=["TCP", "UDP"], phase_columns=0))
            available = np.flatnonzero(np.asarray([r["phase"] in {"M","L"} for r in test_rows]))
            pick = np.random.default_rng(20261201+fold).choice(available, size=64, replace=False)
            for name, head in TIMED:
                matrix = matrices[name]
                predictor, size = fit_frozen(slice_matrix(matrix, train), labels[train], np.ones(train.sum()), c_train, head)
                hold = slice_matrix(matrix, test)
                reproduced = predictor(hold, c_test)
                max_error = float(np.max(np.abs(reproduced-old_scores[name, head][test])))
                if max_error > 1e-10:
                    raise ValueError("Benchmark fit differs from the archived E-only scores")
                for batch in (1,64):
                    items = [(slice_matrix(hold, i), c_test[i]) for i in
                             ([pick[j:j+1] for j in range(64)] if batch==1 else [pick])]
                    for i in range(LATENCY_WARMUP):
                        predictor(*items[i % len(items)])
                    times = []
                    for i in range(LATENCY_REPEATS):
                        mx, cx = items[i % len(items)]
                        begin = perf_counter_ns()
                        predictor(mx, cx)
                        times.append((perf_counter_ns()-begin)/1000)
                    p50,p95 = np.quantile(times,[.5,.95]).tolist()
                    latency.append(dict(fold=fold, representation=name, readout=head, batch=batch,
                                        p50_us_per_call=p50, p95_us_per_call=p95, p50_us_per_visit=p50/batch,
                                        repetitions=LATENCY_REPEATS, max_oof_logit_reproduction_error=max_error, **size))
    finally:
        os.sched_setaffinity(0, original_cores)
    model_name = next((line.split(":",1)[1].strip() for line in open("/proc/cpuinfo", encoding="utf-8")
                       if line.startswith("model name")), "unknown")
    write_json(output / "E-observation-and-timing.json", dict(
        tested_folds=evidence, cpu_model=model_name, pinned_cpu=cpu, warmup_calls=LATENCY_WARMUP,
        timing_scope="numeric feature and context matrices to raw score including fold scaling, masking, and the existing prediction API",
        batches=[1,64], environment_threads=1,
        observation="E-only source fits score all E/M/L with just the transport context and shared terms",
    ))
    csv_out(output / "inference-timing.csv", latency, tuple(latency[0]))


def method_audit(previous, feature_ledger, output):
    rows = list(records(feature_ledger))
    scores = archived_context(previous, feature_ledger, rows)
    strong_comparison(rows, scores, output)
    timing_audit(rows, scores, output)
