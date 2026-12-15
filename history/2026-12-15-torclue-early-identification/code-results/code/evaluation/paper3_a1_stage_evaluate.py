#!/usr/bin/env python3
"""Registered fold-matched E/M/L readout and paired site bootstrap."""

import argparse
from collections import defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

import lightgbm as lgb
import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from paper3_a1_stage_data import EXPECTED, FAMILY, PHASE
from paper3_budgeted_transfer_data import FEATURES, read_json, records, utc_now, write_json, write_records
from paper3_w4m_structure_events import file_digest

FIT_SEED = 42
BOOT_SEED = 20261201
BOOT = 2000
DIFFERENCE = .05
EQUIVALENCE = .02
MIN_VALID_DRAWS = 1900
WORKPOINT = 0.
C = 1.
MAX_ITER = 1000
TRAIN = (*PHASE, "joint")
MODELS = ("logistic", "lightgbm")
ROUNDS = 160
LGB_PARAMS = dict(objective="binary", num_leaves=15, learning_rate=.05, min_data_in_leaf=5,
                  min_data_in_bin=1, lambda_l2=1., verbosity=-1, num_threads=1,
                  deterministic=True, force_col_wise=True, seed=FIT_SEED)


def freeze(bundle, plan, protocol):
    preflight = bundle / "preflight.json"
    ledger = bundle / "window-audit.jsonl.gz"
    evidence = read_json(preflight)
    if evidence["status"] != "coverage_preflight_complete" or file_digest(ledger) != evidence["ledger_sha256"]:
        raise ValueError("The unscored preflight is missing or its digest changed")
    sources = Path(__file__).parent
    code_hashes = {p.name: file_digest(p) for p in sorted(sources.glob("*.py"))}
    if code_hashes["paper3_a1_stage_data.py"] != evidence["source_sha256"]:
        raise ValueError("Preflight source changed before freezing")
    supports = {
        scope: [carrier for carrier, counts in evidence["cells"].items()
                if min(counts[subset + "_sites_by_fold"]) >= 2]
        for scope, subset in [("run", "common"), ("active", "witnessed")]
    }
    if not supports["run"]:
        raise ValueError("None of the carriers supports grouped fold comparisons")
    write_json(protocol, dict(
        status="frozen_pre_fit", frozen_utc=utc_now(), run_id=protocol.parent.name,
        plan_sha256=file_digest(plan), preflight_sha256=file_digest(preflight),
        data_sha256=file_digest(ledger), input_sha256=evidence["input_sha256"],
        source_sha256=code_hashes, candidates=evidence["candidates"],
        positions=evidence["positions"], window_s=evidence["window_s"], supported=supports,
        phases=list(PHASE), training=list(TRAIN), metrics=["auc", "ber", "pair_order"],
        features=list(FEATURES), model_seed=FIT_SEED, bootstrap_seed=BOOT_SEED, bootstrap=BOOT,
        min_valid_draws=MIN_VALID_DRAWS, primary_target="M", secondary_target="L",
        effect_threshold=DIFFERENCE, equivalence_tolerance=EQUIVALENCE, required_mechanisms=2,
        thresholds=dict(logit=WORKPOINT, training_weights=dict(single=1., joint_window=1/3)),
        logistic=dict(penalty="l2", C=C, solver="lbfgs", max_iter=MAX_ITER, weighted_scaler=True),
        lightgbm=dict(rounds=ROUNDS, params=LGB_PARAMS),
    ))


def check_frozen(protocol_path, plan, source, bundle):
    spec = read_json(protocol_path)
    if spec["status"] != "frozen_pre_fit" or spec["features"] != list(FEATURES):
        raise ValueError("Registration is not frozen for the current feature interface")
    binds = {
        plan: spec["plan_sha256"], bundle / "preflight.json": spec["preflight_sha256"],
        bundle / "window-audit.jsonl.gz": spec["data_sha256"],
    }
    binds.update({source / n: h for n, h in spec["source_sha256"].items()})
    for path, digest in binds.items():
        if file_digest(path) != digest:
            raise ValueError(f"Frozen input changed: {path.name}")
    return spec


def feature_rows(rows, phases):
    x = np.asarray([row["windows"][phase]["features"] for phase in phases for row in rows], dtype=float)
    if x.shape != (len(rows) * len(phases), len(FEATURES)) or not np.isfinite(x).all():
        raise ValueError("Feature table is not the registered 13-dimensional input")
    return x


def fit_scores(model, training, testing, train_phase):
    phases = PHASE if train_phase == "joint" else (train_phase,)
    x_train = feature_rows(training, phases)
    y_train = np.asarray([int(row["condition"] == "top") for row in training] * len(phases))
    weights = np.full(len(y_train), 1. / len(phases))
    x_test = feature_rows(testing, PHASE)
    if model == "logistic":
        scaler = StandardScaler().fit(x_train, sample_weight=weights)
        fit = LogisticRegression(penalty="l2", C=C, solver="lbfgs", max_iter=MAX_ITER, random_state=FIT_SEED)
        fit.fit(scaler.transform(x_train), y_train, sample_weight=weights)
        pred = fit.decision_function(scaler.transform(x_test))
        if fit.n_iter_.max() >= MAX_ITER:
            raise ValueError("The registered logistic fit failed to converge")
    else:
        fit = lgb.train(LGB_PARAMS, lgb.Dataset(x_train, label=y_train, weight=weights),
                        num_boost_round=ROUNDS)
        pred = fit.predict(x_test, raw_score=True, num_threads=1)
    if not np.isfinite(pred).all():
        raise ValueError("Nonfinite out-of-fold score")
    return pred.reshape(len(PHASE), len(testing))


def site_resamples(rows):
    rng = np.random.default_rng(BOOT_SEED)
    site_weights = {}
    for fold in range(5):
        sites = sorted({row["site"] for row in rows if row["fold"] == fold})
        draws = rng.integers(len(sites), size=(BOOT, len(sites)))
        for i, name in enumerate(sites):
            site_weights[name] = np.r_[1, (draws == i).sum(axis=1)]
    return site_weights


def aligned_pairs(testing):
    sides = defaultdict(dict)
    for i, row in enumerate(testing):
        key = row["pair"]
        if row["condition"] in sides[key]:
            raise ValueError("Duplicate class in an evaluation pair")
        sides[key][row["condition"]] = i
    if any(set(v) != {"pure", "top"} for v in sides.values()):
        raise ValueError("Incomplete evaluation pair")
    labels = list(sides.values())
    return np.asarray([v["top"] for v in labels]), np.asarray([v["pure"] for v in labels])


def score_draws(scores, testing, weights):
    pos, neg = aligned_pairs(testing)
    p, n = scores[pos], scores[neg]
    balance = np.asarray([weights[row["site"]] for row in testing]).T
    w = balance[:, pos]
    if not np.array_equal(w, balance[:, neg]):
        raise ValueError("Cluster resampling split a True/Pure pair")
    total = w.sum(axis=1)
    ranks = (p[:, None] > n).astype(float) + .5 * (p[:, None] == n)
    pair_win = (p > n).astype(float) + .5 * (p == n)
    err = .5 * ((p < WORKPOINT).astype(float) + (n >= WORKPOINT))
    with np.errstate(divide="ignore", invalid="ignore"):
        auc = ((w @ ranks) * w).sum(axis=1) / total**2
        ber = (w @ err) / total
        same = (w @ pair_win) / total
    return np.stack([auc, ber, same])


def interval(values):
    other = values[1:][np.isfinite(values[1:])]
    lo, hi = np.quantile(other, [.025, .975]).tolist() if len(other) >= MIN_VALID_DRAWS else (None, None)
    return float(values[0]), lo, hi, len(other)


def csv_out(path, rows, fields):
    with path.open("x", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fields)
        writer.writeheader()
        writer.writerows(rows)


def combine(rows, average_axes):
    return {k: np.mean([rows[x] for x in keys], axis=0) for k, keys in average_axes.items()}


def contrasts(average, level):
    comparisons = [
        ("stage", "E", "E"),
        ("transfer", "E", None),
        ("joint_gap", "joint", None),
    ]
    rows = []
    for scope, owner, model in sorted({(s, c, m) for s, c, m, _, _ in average}):
        get = lambda train, window: average[(scope, owner, model, train, window)][0]
        for target in ("M", "L"):
            for name, train, evaluation in comparisons:
                a = (get(train, evaluation) - get(target, target) if name == "stage"
                     else get(target, target) - get(train, target))
                b = None
                val, lo, hi, count = interval(a)
                if lo is not None:
                    if name == "joint_gap":
                        b = "within_tolerance" if hi <= EQUIVALENCE else (
                            "remaining_gap" if lo > EQUIVALENCE else "inconclusive")
                    elif val >= DIFFERENCE and lo > 0:
                        b = "substantial_positive"
                    elif val <= -DIFFERENCE and hi < 0:
                        b = "substantial_negative"
                    elif lo > -DIFFERENCE and hi < DIFFERENCE:
                        b = "inside_material_bounds"
                    else:
                        b = "inconclusive"
                rows.append(dict(
                    scope=scope, level=level, owner=owner, model=model, target=target,
                    contrast=name, estimate=val, ci_low=lo, ci_high=hi, valid_bootstraps=count,
                    interpretation=b or "site_support_insufficient",
                ))
    return rows


def run(protocol, plan, bundle, output):
    if any(output.iterdir()):
        raise ValueError("Scores must be written to a new results directory")
    started = utc_now()
    spec = check_frozen(protocol, plan, Path(__file__).parent, bundle)
    all_rows = list(records(bundle / "window-audit.jsonl.gz"))
    if len(all_rows) != spec["candidates"] or len({r["attempt"] for r in all_rows}) != len(all_rows):
        raise ValueError("Candidate identities disagree with the frozen coverage table")
    rows = [r for r in all_rows if r["common"] and r["carrier"] in spec["supported"]["run"]]
    weights = site_resamples(rows)
    folds = defaultdict(list)
    metrics, predictions, fold_points, fit_log = [], [], [], []
    attributes = ("attempt", "site", "pair", "condition", "region", "carrier", "fold", "family")
    for carrier in EXPECTED:
        selected = [r for r in rows if r["carrier"] == carrier]
        if not selected:
            continue
        for fold in range(5):
            train = [r for r in selected if r["fold"] != fold]
            test = [r for r in selected if r["fold"] == fold]
            if {r["site"] for r in train} & {r["site"] for r in test}:
                raise ValueError("A site crossed the frozen fold boundary")
            aligned_pairs(train)
            aligned_pairs(test)
            active = [i for i, r in enumerate(test) if r["witnessed"]]
            for model in MODELS:
                for training in TRAIN:
                    score = fit_scores(model, train, test, training)
                    fit_log.append(dict(carrier=carrier, fold=fold, model=model, train_phase=training,
                                        training_runs=len(train), eval_runs=len(test),
                                        training_windows=len(train) * (3 if training == "joint" else 1),
                                        training_weight_sum=len(train),
                                        train_site_sha256=sha256("\n".join(sorted({r["site"] for r in train})).encode()).hexdigest()))
                    for i, target in enumerate(PHASE):
                        for j, row in enumerate(test):
                            window = row["windows"][target]
                            predictions.append({key: row[key] for key in attributes} | dict(
                                model=model, train_phase=training, eval_phase=target, logit=float(score[i, j]),
                                predicted="top" if score[i, j] >= WORKPOINT else "pure",
                                target_state=window["target_state"], witnessed_pair=row["witnessed"],
                                event_count=window["event_count"], payload_bytes=window["payload_bytes"],
                                connection_count=window["connection_count"],
                            ))
                        scope_inputs = [("run", test, score[i])]
                        if carrier in spec["supported"]["active"]:
                            scope_inputs.append(("active", [test[j] for j in active], score[i, active]))
                        for scope, subset, logits in scope_inputs:
                            key = (scope, carrier, model, training, target)
                            draws = score_draws(logits, subset, weights)
                            folds[key].append(draws)
                            fold_points.append(dict(
                                scope=scope, carrier=carrier, model=model, train_phase=training,
                                eval_phase=target, fold=fold, n=len(subset),
                                auc=float(draws[0, 0]), ber=float(draws[1, 0]), pair_order=float(draws[2, 0]),
                            ))

    average = {key: np.mean(values, axis=0) for key, values in folds.items()}
    for (scope, carrier, model, training, evaluation), values in sorted(average.items()):
        subset = [r for r in rows if r["carrier"] == carrier and (scope == "run" or r["witnessed"])]
        summaries = [interval(a) for a in values]
        scores_by_condition = {
            label: np.quantile([r["logit"] for r in predictions if
                               (r["carrier"], r["model"], r["train_phase"], r["eval_phase"], r["condition"])
                               == (carrier, model, training, evaluation, label)
                               and (scope == "run" or r["witnessed_pair"])], [.1, .5, .9]).tolist()
            for label in ("pure", "top")
        }
        row = dict(scope=scope, carrier=carrier, family=FAMILY[carrier], model=model,
                   train_phase=training, eval_phase=evaluation, pairs=len(subset)//2,
                   sites=len({r["site"] for r in subset}),
                   pure_score_p10_p50_p90=" ".join(f"{v:.8g}" for v in scores_by_condition["pure"]),
                   top_score_p10_p50_p90=" ".join(f"{v:.8g}" for v in scores_by_condition["top"]))
        for name, (val, lo, hi, n) in zip(("auc", "ber", "pair_order"), summaries, strict=True):
            row.update({name:val, name+"_low":lo, name+"_high":hi, name+"_bootstrap_n":n})
        metrics.append(row)

    keys = defaultdict(list)
    for key in average:
        scope, carrier, model, train, test = key
        keys[(scope, FAMILY[carrier], model, train, test)].append(key)
    families = combine(average, keys)
    contrasts_out = contrasts(average, "carrier") + contrasts(families, "mechanism")
    decisions = {}
    for model in MODELS:
        main = [r for r in contrasts_out if r["level"] == "mechanism" and r["model"] == model
                and r["target"] == spec["primary_target"] and r["scope"] == "run"]
        selection = lambda name, state: sorted(r["owner"] for r in main
                                               if r["contrast"] == name and r["interpretation"] == state)
        transfers = set(selection("transfer", "substantial_positive"))
        decisions[model] = dict(
            stage_earlier_better=selection("stage", "substantial_positive"),
            stage_later_better=selection("stage", "substantial_negative"),
            transfer_gap=sorted(transfers),
            joint_recovery=sorted(transfers & set(selection("joint_gap", "within_tolerance"))),
            joint_remaining=sorted(transfers & set(selection("joint_gap", "remaining_gap"))),
        )

    matrix_file = output / "cross-stage-matrix.csv"
    contrast_file = output / "phase-contrasts.csv"
    points_file = output / "fold-metrics.csv"
    score_file = output / "predictions.jsonl.gz"
    csv_out(matrix_file, metrics, list(metrics[0]))
    csv_out(contrast_file, contrasts_out, list(contrasts_out[0]))
    csv_out(points_file, fold_points, list(fold_points[0]))
    write_records(score_file, predictions)
    write_json(output / "fit-layout.json", fit_log)
    receipt = dict(
        status="completed_registered_A1", run_id=spec["run_id"], started_utc=started, finished_utc=utc_now(),
        frozen_protocol_sha256=file_digest(protocol), plan_sha256=file_digest(plan),
        preflight_sha256=spec["preflight_sha256"], source_sha256=spec["source_sha256"],
        data_sha256=spec["data_sha256"], fit_seed=FIT_SEED, bootstrap_seed=BOOT_SEED,
        bootstrap_draws=BOOT, fits=len(fit_log), predictions=len(predictions),
        input_sha256=spec["input_sha256"], fitted_runs=len(rows), scope_decisions=decisions,
        python=sys.version.split()[0], numpy=np.__version__, sklearn=sklearn.__version__,
        lightgbm=lgb.__version__, artifacts_sha256={p.name:file_digest(p) for p in (
            matrix_file, contrast_file, points_file, score_file, output / "fit-layout.json"
        )},
    )
    write_json(output / "receipt.json", receipt)
    print(json.dumps({"fits":len(fit_log), "predictions":len(predictions), "evidence":decisions}, sort_keys=True))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("action", choices=("freeze", "run"))
    cli.add_argument("--preflight", type=Path, required=True)
    cli.add_argument("--plan", type=Path, required=True)
    cli.add_argument("--protocol", type=Path, required=True)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if args.action == "freeze":
        freeze(args.preflight, args.plan, args.protocol)
    else:
        if args.output is None:
            cli.error("--output is required for scoring")
        run(args.protocol, args.plan, args.preflight, args.output)


if __name__ == "__main__":
    main()
