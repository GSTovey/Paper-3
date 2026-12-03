#!/usr/bin/env python3
"""Confirm the bounded mean-ratio rule and matched one-coordinate precision controls."""

import argparse
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import numpy as np
import pandas as pd

from paper3_budgeted_transfer_data import records, utc_now
from paper3_direction_a_mechanism_data import CONFIGURATIONS, matched_blocks
from paper3_direction_a_refinement_features import Matrix
from paper3_torclue_local_evaluate import W1_CARRIERS
from paper3_torclue_restricted_evaluate import (Evaluation, LOADS, MAIN, NO_CONTEXT, contrast, covered_metrics,
                                              folds_for_queues, load_queue, scopes, w4m_test, write_results)
from paper3_torclue_restricted_features import BINS
from paper3_torclue_scientific_controls import verified
from paper3_unified_recognition import predictor


def rule_bank(path):
    models, predictions_path = verified(path, ("models.jsonl.gz", "predictions.csv.gz"))
    unit = np.arange(BINS, dtype=float).reshape(-1, 1)
    all_bins = Matrix(unit, np.ones_like(unit, bool), MAIN["R1b"])
    decisions, timers, rules = [], [], []
    for model in records(models):
        if model["method"] != "R1b" or model["head"] != "logistic":
            continue
        reader = predictor(model["parameters"])
        out = reader(all_bins, [NO_CONTEXT] * BINS)["score"]
        bins = out >= model["threshold"]
        monotone = 0 < bins.sum() < BINS and not np.any(np.diff(bins.astype(int)) < 0)
        first = int(np.flatnonzero(bins)[0]) if monotone else None
        decisions.append(dict(source=model["source"], fold=model["source_fold"], first_top_bin=first,
                              normalized_mean_share_cut=first / BINS if first is not None else None,
                              original_mean_ratio_cut=first / (BINS - first) if first is not None else None,
                              bin_decisions="".join(str(int(value)) for value in bins),
                              source_validation_ber=model["validation_ber"]))
        rules.append((model, bins))
        for size in (1, 64):
            given = Matrix(np.resize(unit, (size, 1)), np.ones((size, 1), bool), all_bins.groups)
            context = [NO_CONTEXT] * size
            for _ in range(32):
                reader(given, context)
            measurement = []
            for _ in range(150):
                begin = perf_counter_ns()
                reader(given, context)
                measurement.append((perf_counter_ns() - begin) / 1000)
            timers.append(dict(source=model["source"], fold=model["source_fold"], batch=size,
                               median_us=median(measurement), p95_us=np.quantile(measurement, .95)))
    if len(rules) != 15:
        raise ValueError("The three-load rule bank does not include all source-fold fits")
    return decisions, timers, rules, predictions_path, models


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--run-root", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh candidate output directory")
    started = utc_now()
    data = {name: load_queue(args.run_root / f"data-{name}", name) for name in (*LOADS, "C1")}
    queues = {name: pair[0] for name, pair in data.items()}
    folds_for_queues({name: queues[name] for name in LOADS})
    found, timers, rules, prediction_path, original_bank = rule_bank(args.run_root / "load")
    originals = pd.read_csv(prediction_path, float_precision="round_trip", low_memory=False)
    originals = originals[originals.method.eq("R1b") & originals["head"].eq("logistic")].fillna({"intervention": ""})
    ids = {name: {r["sample_id"]: r["values"]["mean_share"] for r in queues[name].rows} for name in LOADS}
    exact_matches = 0
    for model, bins in rules:
        g = originals[(originals.source == model["source"]) & (originals.fold == model["source_fold"]) & originals.support]
        actual = bins[np.asarray([ids[r.target][r.sample_id] for r in g.itertuples()], int)]
        if not np.array_equal(actual, g.prediction.to_numpy()):
            raise ValueError("The finite-input LR rule does not replay the original decisions")
        exact_matches += len(g)
    e = Evaluation(queues, ("R1b", "R1b-exact"))
    targets = []
    for load in LOADS:
        q = queues[load]
        f = q.frame
        keep = ((f.phase == "E") & (f.task == "fixed") & (f.budget_s == 5) & f.carrier.isin(W1_CARRIERS)).to_numpy()
        targets.append((load, load, keep))
    for source in LOADS:
        q = queues[source]
        e.task("workload", source, source, q.source & q.frame.carrier.isin(W1_CARRIERS).to_numpy(), targets,
               [("R1b-exact", "logistic")])
    q = queues["W4m"]
    for held in sorted(set(q.frame.carrier)):
        target = q.frame.carrier.eq(held).to_numpy()
        keep = w4m_test(q) & target & (q.frame.budget_s.to_numpy() == 5)
        e.task("carrier", "W4m", held, q.source & ~target, [("W4m", held, keep)], [("R1b", "logistic")])
    q = queues["C1"]
    for first, last in CONFIGURATIONS:
        ids = {r["task_id"] for group in matched_blocks(q.rows, first, last) for r in group}
        keep = q.frame.sample_id.isin(ids).to_numpy()
        tasks = [("C1", name, keep & q.frame.carrier.eq(name).to_numpy()) for name in (first, last)]
        e.task("C1", "C1", first, tasks[0][2], tasks, [("R1b", "logistic")], transfer_arm=last)
    scored = pd.concat([originals, *e.predictions], ignore_index=True)
    result, differences = [], []
    conditions = ["study", "source", "target", "intervention", "phase", "budget_s"]
    for keys, panel in scored.groupby(conditions):
        group = dict(zip(conditions, keys, strict=True))
        for name, frame in panel.groupby("method"):
            by_scope = scopes(frame)
            for scope in ("all", "full_budget", "both_one"):
                result.append(dict(**group, method=name, scope=scope, **covered_metrics(by_scope[scope])))
        if group["study"] == "workload":
            exact = panel[(panel.method == "R1b-exact") & panel.prediction.notna()]
            coarse = panel[(panel.method == "R1b") & panel.prediction.notna()]
            delta = contrast(exact, coarse, "matched_mean_ratio_precision", "all", group["phase"], group["budget_s"])
            if delta:
                differences.append(dict(**group, **{name: value for name, value in delta.items() if name not in group}))
    for row in found:
        row["all_bank_decisions_verified"] = exact_matches
    write_results(args.output, args, started, [original_bank, prediction_path, *(x[1] for x in data.values())], {
        "rule-by-source-fold.csv": found, "numeric-readout-timing.csv": timers, "candidate-metrics.csv": result,
        "candidate-contrasts.csv": differences, "predictions.csv.gz": scored,
    }, e.models)


if __name__ == "__main__":
    main()
