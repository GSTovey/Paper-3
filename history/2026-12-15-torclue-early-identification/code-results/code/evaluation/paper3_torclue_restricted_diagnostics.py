#!/usr/bin/env python3
"""Measure joint information recovery, class-conditional visibility, and window drift."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import balanced_accuracy_score, mean_absolute_error, r2_score
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

from paper3_budgeted_transfer_data import utc_now
from paper3_direction_a_mechanism_data import CONFIGURATIONS, matched_blocks
from paper3_torclue_behavioral_evidence import complete
from paper3_torclue_restricted_evaluate import (LOADS, covered_metrics, folds_for_queues, load_queue, scopes,
                                                write_results, contrast)
from paper3_torclue_scientific_controls import verified


COMPARISONS = ("R1a", "R1b", "R1c", "R2", "R3", "R4")
LAYOUT = ("byte_share", "mean_share", "up_span", "down_span", "gap_contrast", "exact_byte_share", "exact_mean_logratio")
TREE = dict(max_depth=3, min_samples_leaf=10, random_state=42)
BUDGETS = (2, 5, 6, 8, 10)


def samples(queues, names, phase, budget):
    result = []
    for name in names:
        q = queues[name]
        f = q.frame
        keep = (f.phase == phase) & (f.budget_s == budget) & f.task.isin({"fixed", "regression"})
        if len(names) > 1:
            keep &= f.carrier.isin({"ss", "trojan", "vmess", "vless"})
        result.extend(q.rows[i] for i in np.flatnonzero(keep))
    return result


def target_columns(rows):
    b0, b1, n0, n1, c = np.array([r["counts"] for r in rows], dtype=float).T
    means = np.asarray([r["mean_bytes"] for r in rows], dtype=float)
    ratio = np.full(len(rows), np.nan)
    both = (n0 > 0) & (n1 > 0)
    ratio[both] = np.log(n0[both] / n1[both])
    return {
        "up_mean_bytes": ("log_continuous", np.log1p(means[:, 0])),
        "down_mean_bytes": ("log_continuous", np.log1p(means[:, 1])),
        "total_bytes": ("log_continuous", np.log1p(b0 + b1)),
        "events": ("log_continuous", np.log1p(n0 + n1)),
        "direction_event_logratio": ("continuous", ratio),
        "connections_1_2_3plus": ("category", np.minimum(c, 3).astype(int)),
        "carrier": ("category", np.asarray([r["carrier"] for r in rows])),
        "workload": ("category", np.asarray([r["workload"] for r in rows])),
    }


def decode(labels, x, train, test, task):
    y = labels[train]
    if task == "category":
        if x is None or len(np.unique(y)) == 1:
            values, counts = np.unique(y, return_counts=True)
            return np.repeat(values[counts.argmax()], len(test))
        return DecisionTreeClassifier(**TREE, class_weight="balanced").fit(x[train], y).predict(x[test])
    if x is None:
        return np.repeat(y.mean(), len(test))
    return DecisionTreeRegressor(**TREE).fit(x[train], y).predict(x[test])


def recover(rows, panel, local):
    labels = np.asarray([r["condition"] for r in rows])
    folds = np.asarray([r["fold"] for r in rows])
    targets = target_columns(rows)
    if len(set(targets["workload"][1])) == 1:
        targets.pop("workload")
    raw = np.asarray([r["u0"] for r in rows], dtype=float)
    result = []
    specs = {"L3": ("first_mean_share", "second_mean_share"), "L4": ("pooled_mean_share", "local_spread")} if local else {
        "R1a": ("byte_share",), "R1b": ("mean_share",), "R1c": ("byte_share", "mean_share"),
        "R2": ("up_span", "down_span"), "R3": ("gap_contrast",), "R4": ("mean_share", "up_span", "down_span", "gap_contrast"),
    }
    key = "local" if local else "values"
    for name, fields in specs.items():
        x = np.asarray([[r[key][k] for k in fields] for r in rows], dtype=float)
        available = np.isfinite(x).all(axis=1)
        if local:
            available &= np.asarray([r["full_parent_budget"] for r in rows])
        for stratum in ("all", "pure", "top"):
            condition = np.ones(len(rows), bool) if stratum == "all" else labels == stratum
            for target, (task, y) in targets.items():
                support = available & condition
                if task != "category":
                    support &= np.isfinite(y)
                panels = {name: [], "constant": [], "U0": []}
                actual = []
                for fold in range(5):
                    valid = (fold + 1) % 5
                    train = np.flatnonzero(support & (folds != fold) & (folds != valid))
                    test = np.flatnonzero(support & (folds == fold))
                    if not train.size or not test.size:
                        continue
                    for feature, values in ((name, x), ("constant", None), ("U0", raw)):
                        prediction = decode(y, values, train, test, task)
                        panels[feature].extend(prediction.tolist())
                    actual.extend(y[test].tolist())
                actual = np.asarray(actual)
                for method, predictions in panels.items():
                    row = dict(panel=panel, candidate=name, method=method, stratum=stratum, target=target,
                               task=task, observations=len(actual), sites=len({rows[i]["site"] for i in np.flatnonzero(support)}),
                               unique_values=len(np.unique(actual)))
                    if len(actual) and task == "category":
                        guess = np.asarray(predictions)
                        row["balanced_accuracy"] = balanced_accuracy_score(actual, guess) if len(np.unique(actual)) >= 2 else np.nan
                    if len(actual) and task != "category":
                        guess = np.asarray(predictions)
                        row["r2"] = r2_score(actual, guess) if len(actual) >= 2 and np.std(actual) > 0 else np.nan
                        row["mae_log"] = mean_absolute_error(actual, guess)
                        row["mae_units"] = mean_absolute_error(np.expm1(actual), np.expm1(guess)) if task == "log_continuous" else np.nan
                    result.append(row)
    return result


def signed_results(queue, selector, **meta):
    frame = queue.frame.loc[selector].copy()
    core = scopes(frame)
    out = []
    for field in LAYOUT:
        for subset in ("all", "both_one", "both_one_equal_counts", "R4_observable"):
            f = core[subset]
            data = [queue.rows[i]["values"][field] for i in f.index]
            avail = f.assign(value=data).dropna(subset="value")
            pairs = complete(avail).pivot(index=["pair", "start_s"], columns="label", values="value")
            sign = np.sign(pairs[1] - pairs[0]).mean() if len(pairs) else np.nan
            out.append(dict(**meta, field=field, scope=subset, original_observations=len(f), observations=len(avail),
                            pairs=len(pairs), theta=(1 + sign) / 2, tie_rate=(pairs[1] == pairs[0]).mean() if len(pairs) else np.nan))
    return out


def ratio_reports(rows, **meta):
    output = []
    for label in ("all", "pure", "top"):
        group = [r["ratio_audit"] for r in rows if r["ratio_audit"] is not None and (label == "all" or label == r["condition"])]
        n = len(group)
        if n:
            widths = [r["interval_logwidth"] for r in group if r["finite_interval"]]
            output.append(dict(**meta, stratum=label, observations=n, recovery_max_error=max(r["exact_error"] for r in group),
                               coarse_finite_fraction=len(widths) / n, coarse_median_finite_log_width=np.median(widths) if widths else np.nan,
                               coarse_strict_direction_fraction=sum(r["strict_ratio_direction"] for r in group) / n))
    return output


def configuration_effects(queue):
    out = []
    for first, second in CONFIGURATIONS:
        blocks = matched_blocks(queue.rows, first, second)
        for key in LAYOUT:
            eligible = [g for g in blocks if all(r["values"][key] is not None for r in g)]
            if not eligible:
                out.append(dict(source=first, intervention=second, field=key, matched_blocks=len(blocks), supported_blocks=0))
                continue
            v = np.array([[r["values"][key] for r in g] for g in eligible])
            a, b = (np.sign(v[:, 0] - v[:, 1]) + 1) / 2, (np.sign(v[:, 2] - v[:, 3]) + 1) / 2
            sites, idx = np.unique([g[0]["site"] for g in eligible], return_inverse=True)
            draws = np.random.default_rng(13).integers(len(sites), size=(2000, len(sites)))
            size = np.bincount(idx)[draws].sum(axis=1)
            delta = np.bincount(idx, weights=b - a)[draws].sum(axis=1) / size
            low, high = np.quantile(delta, [.025, .975])
            out.append(dict(source=first, intervention=second, field=key, matched_blocks=len(blocks), supported_blocks=len(eligible),
                            theta_source=a.mean(), theta_target=b.mean(), theta_delta=(b - a).mean(), low=low, high=high))
    return out


def nested_data(args, queues):
    path, = verified(args.run_root / "observation", ("predictions.csv.gz",))
    predictions = pd.read_csv(path, float_precision="round_trip")
    f = predictions[predictions.study.eq("observation") & predictions.phase.isin({"M", "L"}) & predictions.budget_s.isin(BUDGETS)]
    audit, contrasts, changes = [], [], []
    for phase, p in f.groupby("phase"):
        roster = p.drop_duplicates("sample_id")
        budget_n = roster.groupby("attempt").budget_s.nunique()
        common = set(budget_n.index[budget_n == len(BUDGETS)])
        if len(common) != {"M": 656, "L": 646}[phase]:
            raise ValueError("The preregistered common window support changed")
        by_visit = roster[roster.attempt.isin(common)].groupby("attempt").connections.nunique()
        same_conn = set(by_visit.index[by_visit == 1])
        for (method, head), scored in p.groupby(["method", "head"]):
            if head == "logistic" or method not in {*COMPARISONS, "S", "R1b-matched-R4", "U3"}:
                continue
            stable = scored[scored.prediction.notna()].groupby("attempt").budget_s.nunique()
            fixed = set(stable.index[stable == len(BUDGETS)])
            panels = {"original_common_visits": common, "scorable_at_all_budgets": common & fixed, "same_connection_count": same_conn}
            for scope, visits in panels.items():
                subset = scored[scored.attempt.isin(visits)]
                for budget in BUDGETS:
                    raw = subset[subset.budget_s == budget]
                    audit.append(dict(phase=phase, method=method, head=head, budget_s=budget, scope=scope, **covered_metrics(raw)))
                if scope == "scorable_at_all_budgets" and method in {"R1a", "R1b", "R4"}:
                    before = subset[subset.budget_s == 5].assign(sample_id=lambda s: s.attempt)
                    for budget in (8, 10):
                        after = subset[subset.budget_s == budget].assign(sample_id=lambda s: s.attempt)
                        delta = contrast(before, after, "same_visits_duration", scope, phase, budget)
                        if delta:
                            contrasts.append(dict(from_duration=5, to_duration=budget, **delta))
        q = queues["W4m"]
        source = q.frame[q.frame.attempt.isin(common) & (q.frame.phase == phase) & q.frame.budget_s.isin(BUDGETS)]
        for budget in BUDGETS:
            ids = source[source.budget_s == budget].index
            for result in signed_results(q, q.frame.index.isin(ids), phase=phase, budget_s=budget):
                changes.append(result)
    return dict(**{"nested-metrics.csv": audit, "nested-contrasts.csv": contrasts, "nested-direction.csv": changes}), path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("probe", "nested"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--run-root", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh diagnostics directory")
    started = utc_now()
    datasets = (*LOADS, "C1") if args.mode == "probe" else ("W4m",)
    loaded = {name: load_queue(args.run_root / f"data-{name}", name) for name in datasets}
    queues = {name: q for name, (q, _) in loaded.items()}
    inputs = [v[1] for v in loaded.values()]
    if args.mode == "probe":
        folds_for_queues({name: queues[name] for name in LOADS})
        outputs, signs, ratios = [], [], []
        early = samples(queues, LOADS, "E", 5)
        outputs.extend(recover(early, "shared_E5", False))
        for phase in ("M", "L"):
            current = samples(queues, ("W4m",), phase, 5)
            outputs.extend(recover(current, f"W4m_{phase}5", False))
            outputs.extend(recover(samples(queues, ("W4m",), phase, 10), f"W4m_{phase}10_slots", True))
        for name in LOADS:
            q = queues[name]
            for phase in ("E", "M", "L") if name == "W4m" else ("E",):
                mask = (q.frame.phase == phase) & (q.frame.budget_s == 5) & (q.frame.task == "fixed")
                signs.extend(signed_results(q, mask, workload=name, phase=phase, condition="all"))
                ratios.extend(ratio_reports([q.rows[i] for i in np.flatnonzero(mask)], workload=name, phase=phase))
        tables = {"auxiliary-recovery.csv": outputs, "representation-direction.csv": signs, "joint-recovery.csv": ratios,
                  "configuration-direction.csv": configuration_effects(queues["C1"])}
    else:
        tables, pred = nested_data(args, queues)
        inputs.append(pred)
    write_results(args.output, args, started, inputs, tables, [])


if __name__ == "__main__":
    main()
