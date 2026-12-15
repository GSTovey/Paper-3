#!/usr/bin/env python3
"""Audit out-of-fold predictions and estimate the site-paired transfer contrasts."""

import argparse
from collections import defaultdict
import csv
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

from paper3_budgeted_transfer_baselines import DRAW_SEEDS, assert_roles, partition, scenario_rows
from paper3_budgeted_transfer_data import LABELS, file_digest, records, read_json, utc_now, write_json


FIXED = {"M0": 0, "M6": "all", "LGB-source": 0, "LGB-target": "all"}
LIMITED = ("M1", "M2", "M3", "M4", "M5", "LGB-few")
TRANSFER = ("M2", "M3", "M4", "M5")
CRITERIA = dict(bootstrap_draws=2000, bootstrap_seed=20261201, initial_gap=.05,
                reference_ber_max=.20, residual_margin=.03,
                minimum_target_sites=20, minimum_target_sites_per_fold=3,
                gate_budgets=[16, 8], replication_targets=2)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_draws(draws, pool, budgets):
    by_id = {row["attempt"]: row for row in pool}
    keys = {(row["budget"], row["repeat"]) for row in draws}
    require(len(draws) == len(keys) and keys == {(b, r) for b in budgets for r in DRAW_SEEDS},
            "Missing or duplicate budget draw")
    for repeat in DRAW_SEEDS:
        previous = []
        for d in sorted((d for d in draws if d["repeat"] == repeat), key=lambda d: d["budget"]):
            b, pairs = d["budget"], d["pairs"]
            chosen = [by_id[attempt] for attempt in d["attempts"]]
            require(len(pairs) == len(set(pairs)) == b and pairs[:len(previous)] == previous,
                    "Draws are not nested complete pair lists")
            require(len(chosen) == d["runs"] == 2 * b and len({row["attempt"] for row in chosen}) == 2 * b,
                    "Draw contains a repeated or missing run")
            require(all({row["label"] for row in chosen if row["pair"] == pair} == set(LABELS) for pair in pairs),
                    "Budget draw has a label or pair mismatch")
            sites = len({row["site"] for row in chosen})
            require(sites == d["sites"] == min(b, len({row["site"] for row in pool})),
                    "Budget draw does not maximize site coverage before revisits")
            previous = pairs


def audit_fold(scenario, fold, source, target, fits):
    stem = f"{scenario['id']}-fold{fold}"
    roles = read_json(fits / f"{stem}-roles.json")
    require((roles["scenario"], roles["fold"]) == (scenario["id"], fold), "Wrong fold receipt")
    source_train, source_eval = partition(source, fold)
    target_pool, target_eval = partition(target, fold)
    assert_roles(source_train, target_pool, target_eval)
    expected_roles = dict(source_train=source_train, target_train=target_pool,
                          source_eval=source_eval, target_eval=target_eval)
    for name, rows in expected_roles.items():
        require(roles[name] == [row["attempt"] for row in rows], f"Role membership differs: {name}")
    validate_draws(roles["budget_draws"], target_pool, scenario["budgets"])

    records_in = list(records(fits / f"{stem}-scores.jsonl.gz"))
    scores = {(row["method"], row["budget"], row["repeat"]): row for row in records_in}
    expected = ({(m, b, None) for m, b in FIXED.items()}
                | {(m, b, r) for m in LIMITED for b in scenario["budgets"] for r in DRAW_SEEDS})
    require(len(records_in) == len(scores) and scores.keys() == expected, "Missing or duplicate score arm")
    m0 = scores[("M0", 0, None)]["logits"]
    for (method, _, _), row in scores.items():
        require(len(row["logits"]) == len(target_eval) and np.isfinite(row["logits"]).all(),
                "Missing or non-finite target scores")
        if method == "M2":
            require(row["logits"] == m0 and np.isfinite(row["threshold"]), "M2 altered the source ranking")
        else:
            require(row["threshold"] == 0, "Unregistered decision threshold")
    require(roles["source_eval_logits"].keys() == {"M0", "LGB-source"}, "Unexpected source scores")
    source_scores = {}
    for method, values in roles["source_eval_logits"].items():
        require(len(values) == len(source_eval) and np.isfinite(values).all(), "Incomplete source scores")
        source_scores[(method, 0, None)] = dict(logits=values, threshold=0.)
    return dict(scores=scores, target=target_eval, source=source_eval,
                source_scores=source_scores, draws=roles["budget_draws"])


def f1_macro(actual, decisions):
    tp = np.count_nonzero(actual & decisions, axis=1)
    tn = np.count_nonzero(~actual & ~decisions, axis=1)
    errors = np.count_nonzero(decisions != actual, axis=1)
    return tp / (2 * tp + errors) + tn / (2 * tn + errors)


def cluster_draws(folds):
    rng = np.random.default_rng(CRITERIA["bootstrap_seed"])
    weights = []
    for fold in folds:
        sites, membership = np.unique([row["site"] for row in fold["target"]], return_inverse=True)
        counts = rng.multinomial(len(sites), np.full(len(sites), 1 / len(sites)), size=CRITERIA["bootstrap_draws"])
        weights.append(counts[:, membership])
    joined = np.concatenate(weights, axis=1)
    return joined / joined.sum(axis=1, keepdims=True)


def interval(values):
    return np.quantile(values, [.025, .975]).tolist()


def arm_measurement(folds, key, repeats, weights=None, side="target"):
    method, budget = key
    wrong, fold_aucs, sizes = [], [], []
    labels, decisions = [], []
    for fold in folds:
        y = np.asarray([LABELS[row["label"]] for row in fold[side]], dtype=bool)
        source = fold["scores" if side == "target" else "source_scores"]
        rows = [source[(method, budget, r)] for r in repeats]
        z = np.asarray([row["logits"] for row in rows])
        pred = z >= np.asarray([row["threshold"] for row in rows])[:, None]
        wrong.append(pred != y)
        fold_aucs.append([roc_auc_score(y, column) for column in z])
        sizes.append(len(y))
        labels.append(y)
        decisions.append(pred)
    values = np.concatenate(wrong, axis=1)
    y = np.concatenate(labels)[None, :]
    pred = np.concatenate(decisions, axis=1)
    rep_ber = values.mean(axis=1)
    rep_auc = np.average(fold_aucs, axis=0, weights=sizes)
    rep_f1 = f1_macro(y, pred)
    series = dict(ber=float(rep_ber.mean()), auroc=float(rep_auc.mean()), macro_f1=float(rep_f1.mean()),
                  repeat_ber_sd=float(np.std(rep_ber, ddof=1)) if len(rep_ber) > 1 else None,
                  fold_ber=[float(arm.mean()) for arm in wrong], eval_runs=int(sum(sizes)))
    boot = None
    if weights is not None:
        boot = weights @ values.mean(axis=0)
        series["ber_ci95"] = interval(boot)
    return series, boot, rep_ber, np.stack([f.mean(axis=1) for f in wrong])


def contrast(point, samples):
    return dict(point=float(point), ci95=interval(samples))


def curve_area(rows):
    x = np.log2([row["budget"] for row in rows])
    y = [1 - row["ber"] for row in rows]
    return float(np.trapezoid(y, x=x) / (x[-1] - x[0])) if len(rows) > 1 else None


def decide(scenario, measures, gap, sites_by_fold):
    support = (sum(sites_by_fold) >= CRITERIA["minimum_target_sites"]
               and min(sites_by_fold) >= CRITERIA["minimum_target_sites_per_fold"])
    q1 = gap["point"] >= CRITERIA["initial_gap"] and gap["ci95"][0] > 0
    q2 = measures[("M6", "all")]["ber"] <= CRITERIA["reference_ber_max"]
    budget = next((b for b in CRITERIA["gate_budgets"] if b in scenario["budgets"]), None)
    gaps = {m: measures[(m, budget)]["remaining_gap"] for m in LIMITED} if budget is not None else {}
    enough = [method for method, value in gaps.items() if value["ci95"][1] <= CRITERIA["residual_margin"]]
    residual = bool(gaps) and all(g["ci95"][0] > CRITERIA["residual_margin"] for g in gaps.values())
    if not support:
        status = "limited_site_support"
    elif not q1:
        status = "initial_gap_below_margin" if gap["point"] < CRITERIA["initial_gap"] else "initial_gap_uncertain"
    elif not q2:
        status = "weak_mlp_reference"
    elif enough:
        status = "ordinary_baseline_reaches_reference"
    else:
        status = "remaining_gap_supported" if residual else "remaining_gap_uncertain"
    return dict(status=status, support=support, q1_gap_supported=q1, q2_reference_adequate=q2,
                q3_gate_budget=budget, q3_methods_reaching_reference=enough,
                q3_all_ordinary_gaps_supported=residual)


def evaluate_scenario(scenario, by_cell, fit_path):
    source, target = scenario_rows(scenario, by_cell)
    folds = [audit_fold(scenario, f, source, target, fit_path) for f in range(5)]
    weights = cluster_draws(folds)
    keys = list(FIXED.items()) + [(m, b) for b in scenario["budgets"] for m in LIMITED]
    measured, distributions, repeat_ber, fold_repeat_ber = {}, {}, {}, {}
    for method, budget in keys:
        key = method, budget
        repeats = (None,) if method in FIXED else DRAW_SEEDS
        metrics, draws, reps, fold_reps = arm_measurement(folds, key, repeats, weights)
        measured[key] = dict(method=method, budget=budget, repeats=len(repeats), **metrics)
        distributions[key], repeat_ber[key], fold_repeat_ber[key] = draws, reps, fold_reps
    ref = ("M6", "all")
    for key, row in measured.items():
        method, budget = key
        row["remaining_gap"] = contrast(row["ber"] - measured[ref]["ber"], distributions[key] - distributions[ref])
        if method in LIMITED:
            used = [d["sites"] for fold in folds for d in fold["draws"] if d["budget"] == budget]
            row["target_label_runs"] = 2 * budget
            row["target_label_sites_min_median_max"] = [min(used), float(np.median(used)), max(used)]
        if method in TRANSFER:
            target_only = "M1", budget
            row["transfer_gain"] = contrast(measured[target_only]["ber"] - row["ber"],
                                            distributions[target_only] - distributions[key])
            negative = repeat_ber[key] > repeat_ber[target_only] + 1e-12
            negative_folds = fold_repeat_ber[key] > fold_repeat_ber[target_only] + 1e-12
            row["negative_repeats"] = [int(negative.sum()), negative.size]
            row["negative_fold_repeats"] = [int(negative_folds.sum()), negative_folds.size]

    budget_summary = {}
    for method in LIMITED:
        rows = [measured[(method, b)] for b in scenario["budgets"]]
        budget_summary[method] = dict(
            point_pairs=next((r["budget"] for r in rows if r["remaining_gap"]["point"] <= CRITERIA["residual_margin"]), None),
            interval_pairs=next((r["budget"] for r in rows if r["remaining_gap"]["ci95"][1] <= CRITERIA["residual_margin"]), None),
            area_full_log2=curve_area(rows), area_b2_to_b8_log2=curve_area([r for r in rows if r["budget"] <= 8])
            if 8 in scenario["budgets"] else None,
        )
    sites_by_fold = [len({r["site"] for r in fold["target"]}) for fold in folds]
    gap = measured[("M0", 0)]["remaining_gap"]
    source_readout = {name: arm_measurement(folds, (name, 0), (None,), side="source")[0]
                      for name in ("M0", "LGB-source")}
    return dict(scenario=scenario, target_sites_by_fold=sites_by_fold, source_in_domain=source_readout,
                initial_gap=gap, budget_summary=budget_summary, measures=list(measured.values()),
                decision=decide(scenario, measured, gap, sites_by_fold))


def write_metrics_csv(path, results):
    fields = ("scenario", "method", "pair_budget", "target_label_runs", "target_sites_min", "target_sites_median",
              "target_sites_max", "eval_runs", "repeats", "ber", "auroc", "macro_f1", "ber_low", "ber_high",
              "gap", "gap_low", "gap_high", "transfer_gain", "gain_low", "gain_high", "negative_repeats",
              "negative_fold_repeats")
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        for result in results:
            for row in result["measures"]:
                gap, gain = row["remaining_gap"], row.get("transfer_gain", dict(point=None, ci95=(None, None)))
                writer.writerow([result["scenario"]["id"], row["method"], row["budget"], row.get("target_label_runs"),
                                 *row.get("target_label_sites_min_median_max", (None,) * 3), row["eval_runs"],
                                 row["repeats"], row["ber"], row["auroc"], row["macro_f1"], *row["ber_ci95"],
                                 gap["point"], *gap["ci95"], gain["point"], *gain["ci95"],
                                 "/".join(map(str, row.get("negative_repeats", []))),
                                 "/".join(map(str, row.get("negative_fold_repeats", [])))])


def run(args):
    started = utc_now()
    protocol, fit = read_json(args.protocol), read_json(args.fits / "fit-receipt.json")
    require(protocol["criteria"] == CRITERIA and file_digest(args.features) == protocol["features_sha256"],
            "Evaluation criteria or feature table changed after registration")
    require(fit["protocol_sha256"] == file_digest(args.protocol) and fit["status"] == "completed_oof_scoring",
            "Fit outputs lack a matching completion receipt")
    require(all(file_digest(args.fits / name) == hashed for name, hashed in fit["files_sha256"].items()),
            "Fit evidence failed digest verification")
    by_cell = defaultdict(list)
    for row in records(args.features):
        by_cell[row["cell"]].append(row)
    results = [evaluate_scenario(s, by_cell, args.fits) for s in protocol["scenarios"]]
    remaining = {r["scenario"]["target_cell"] for r in results if r["decision"]["status"] == "remaining_gap_supported"}
    args.output.mkdir()
    summary = args.output / "metrics.json"
    table = args.output / "budget-metrics.csv"
    write_json(summary, dict(run_id=protocol["run_id"], criteria=CRITERIA, scenarios=results,
                             distinct_targets_with_supported_residual_gap=sorted(remaining),
                             rq1_promotes_to_targeted_research=len(remaining) >= CRITERIA["replication_targets"]))
    write_metrics_csv(table, results)
    write_json(args.output / "complete.json", dict(
        run_id=protocol["run_id"], status="completed_development_rq1", started_utc=started,
        finished_utc=utc_now(), protocol_sha256=file_digest(args.protocol),
        fit_receipt_sha256=file_digest(args.fits / "fit-receipt.json"),
        audit=dict(scenarios=len(results), folds=5 * len(results), prediction_vectors=sum(
                   job["score_vectors"] for job in fit["jobs"]), model_fits=sum(job["model_fits"] for job in fit["jobs"]),
                   threshold_fits=sum(job["threshold_fits"] for job in fit["jobs"])),
        files_sha256={p.name: file_digest(p) for p in (summary, table)},
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("features", "protocol", "fits", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
