#!/usr/bin/env python3
"""Restore the original source estimators from their archived inputs and verify their outputs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import pickle
from shutil import copyfile

import numpy as np
import pandas as pd
from scipy.special import logit
from sklearn import __version__ as sklearn_version
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from paper3_budgeted_transfer_data import read_json, utc_now, write_json
from paper3_torclue_behavior_unit_evaluate import signature
from paper3_torclue_complementary import CLOCKS, FPR_TARGETS, cap_cut, contexts, role_for
from paper3_torclue_early_evaluate import LOADS, load, studies
from paper3_torclue_early_replay import MS
from paper3_torclue_refinement_inputs import iter_visits
from paper3_unified_recognition import source_workpoint


SIZE_BINS = 10
SIZE_MAX = 1500
ECHO = "ECHO-dist-LR"
NESTTOR = "NestTor-PAST-HGB"
ETBERT = "ET-BERT-pooled"
KEY = ["study", "source", "fold", "budget_ms", "method", "profile"]


def verify(left, right, what, tolerance=0.):
    if not np.allclose(left, right, atol=tolerance, rtol=0, equal_nan=True):
        raise ValueError(f"Archived parity failed for {what}")


def echo_basis(events, wire, ms):
    times = np.asarray([event.time for event in events], dtype=np.float64) / 1e9
    sizes = np.clip(np.asarray([wire[event.frame] for event in events]), 60, SIZE_MAX - 1)
    direction = np.asarray([1 - event.direction for event in events])
    tc = np.stack([np.histogram(times[direction == i], SIZE_BINS, (0, ms / 1000))[0] for i in (0, 1)], axis=1)
    mass = np.stack([np.bincount(sizes[direction == i], minlength=SIZE_MAX) for i in (0, 1)], axis=1)
    return tc, np.vstack((np.zeros((1, 2), dtype=np.int32), mass.cumsum(axis=0, dtype=np.int32)))


def echo_matrix(time_counts, cumulative, edges):
    lengths = np.diff(cumulative[:, edges], axis=1)
    return np.stack((time_counts[:, :, 0], lengths[:, :, 0], time_counts[:, :, 1], lengths[:, :, 1]), axis=2
                    ).reshape(len(time_counts), SIZE_BINS * 4)


def echo_policy(scores, idx, confidence, terminal, profile):
    guess = np.full(len(scores), np.nan)
    wait = np.full(len(scores), np.nan)
    for i, ms in enumerate(CLOCKS[:idx]):
        p = scores[:, i]
        certainty = np.maximum(p, 1 - p)
        exits = np.isnan(guess) & (certainty > confidence if profile == "as-frozen" else certainty >= confidence)
        guess[exits], wait[exits] = p[exits] > .5, ms * MS
    final_score = scores[:, idx]
    final = np.isnan(guess) & np.isfinite(final_score)
    guess[final], wait[final] = final_score[final] >= terminal, CLOCKS[idx] * MS
    return guess, wait


def echo_inputs(path, queue):
    design = {ms: {} for ms in CLOCKS}
    for row in iter_visits(path):
        attempt = row["identity"]["attempt"]
        span, events = row["windows"]["E"]
        for ms in CLOCKS:
            prefix = [event for event in events if event.time < ms * MS]
            if span >= ms * MS and prefix:
                design[ms][attempt] = echo_basis(prefix, row["wire"], ms)
    empty = np.zeros((SIZE_BINS, 2), dtype=int), np.zeros((SIZE_MAX + 1, 2), dtype=np.int32)
    return {ms: (*map(np.stack, zip(*(parts.get(idx, empty) for idx in queue.frame.attempt), strict=True)),
                 np.array([idx in parts for idx in queue.frame.attempt])) for ms, parts in design.items()}


def restore_echo(prior, early, inputs, output):
    reference = read_json(prior / "echo/receipt.json")
    cuts = pd.read_csv(prior / "echo/source-workpoints.csv", float_precision="round_trip")
    truth = pd.read_csv(prior / "echo/decisions.csv.gz", float_precision="round_trip").set_index(
        ["fold", "budget_ms", "profile", "sample_id"])
    queue = load(early, "W4m")
    design = echo_inputs(inputs, queue)
    source = next(studies({"W4m": queue}))
    uniform = np.linspace(0, SIZE_MAX, SIZE_BINS + 1, dtype=int)
    labels = queue.frame.label.to_numpy()
    estimators, linear = {}, []
    tested = 0
    for fold, rows in cuts.groupby("fold"):
        held = queue.frame.fold.eq(fold).to_numpy()
        fit, cal = role_for(queue, [("W4m", queue, held)], source.source_mask, fold)
        edges, = {tuple(json.loads(val)) for val in rows.size_bins}
        score = np.full((len(labels), len(CLOCKS)), np.nan)
        default_accuracy = {}
        for idx, ms in enumerate(CLOCKS):
            tc, mass, legal = design[ms]
            train = fit[legal[fit]]
            x = echo_matrix(tc, mass, edges)
            original = LogisticRegression(max_iter=reference["lr_max_iter"]).fit(x[train], labels[train])
            score[legal, idx] = original.predict_proba(x[legal])[:, 1]
            estimators[fold, ms] = original
            linear.append(dict(fold=fold, budget_ms=ms, coef=original.coef_[0].tolist(), intercept=float(original.intercept_[0])))
            x0 = echo_matrix(tc, mass, uniform)
            old_default = LogisticRegression(max_iter=reference["lr_max_iter"]).fit(x0[train], labels[train])
            calibration = cal[legal[cal]]
            default_accuracy[ms] = np.mean((old_default.predict_proba(x0[calibration])[:, 1] > .5) == labels[calibration])
        for point in rows.itertuples(index=False):
            ms, profile = point.budget_ms, point.profile
            idx = CLOCKS.index(ms)
            verify(default_accuracy[ms], point.uniform_source_accuracy, ("uniform ECHO", fold, ms), 1e-15)
            if profile == "as-frozen":
                confidence, terminal = np.round(default_accuracy[ms] - reference["confidence_epsilon"], 2), np.nextafter(.5, 1.)
            else:
                alpha = float(profile.removeprefix("source-FPR-").removesuffix("%")) / 100
                earlier_top = np.where(np.isfinite(score[cal, :idx]), score[cal, :idx], -np.inf).max(axis=1, initial=-np.inf)
                confidence = max(.5, cap_cut(earlier_top, labels[cal], np.zeros(len(cal), dtype=bool), alpha / 2)[0])
                early_guess, early_wait = echo_policy(score[cal], idx, confidence, np.inf, profile)
                exited = early_wait < ms * MS
                final = np.where(exited, np.nan, score[cal, idx])
                terminal = cap_cut(final, labels[cal], exited & (early_guess == 1), alpha)[0]
            verify([confidence, terminal], [point.confidence, point.terminal], ("ECHO source cuts", fold, ms, profile), 1e-13)
            cal_pred, _ = echo_policy(score[cal], idx, point.confidence, point.terminal, profile)
            verify((labels[cal] == 0).sum(), point.n_pure, ("ECHO source Pure", fold, ms))
            verify(((cal_pred == 1) & (labels[cal] == 0)).sum(), point.source_false_positive, ("ECHO source FP", fold, ms))
            pred, wait = echo_policy(score[held], idx, point.confidence, point.terminal, profile)
            saved = truth.loc[[(fold, ms, profile, sid) for sid in queue.frame.loc[held, "sample_id"]]]
            verify(pred, saved.prediction, ("ECHO decisions", fold, ms, profile))
            verify(wait, saved.tau_ns, ("ECHO times", fold, ms, profile))
            tested += len(pred)
        print(f"ECHO original fold {fold}: identical source rules, held-out decisions and times", flush=True)
    trials = pd.read_csv(prior / "echo/source-binning-trials.csv")
    duration = pd.to_timedelta(trials.duration).dt.total_seconds()
    dump(output / "echo.pkl", estimators)
    write_json(output / "echo-linear.json", linear)
    copyfile(prior / "echo/source-workpoints.csv", output / "echo-workpoints.csv")
    return dict(estimators=len(estimators), matched_decisions=tested, replayed_binning_trials=0,
                original_optuna_trials=len(trials), logged_total_trial_worker_seconds=float(duration.sum()),
                logged_trial_seconds_by_fold=duration.groupby(trials.fold).sum().to_dict())


def native_prediction(model, method, x):
    if method == NESTTOR:
        return logit(np.clip(model.predict_proba(x)[:, 1], 1e-7, 1 - 1e-7))
    return model.decision_function(x)


def distribution(scores, labels, **identity):
    point = []
    for label in (0, 1):
        subset = scores[(labels == label) & np.isfinite(scores)]
        quantiles = np.quantile(subset, [.05, .25, .5, .75, .95]) if len(subset) else [np.nan] * 5
        point.append(dict(**identity, label=label, scored=len(subset), **dict(zip(
            ("q05", "q25", "q50", "q75", "q95"), quantiles, strict=True))))
    return point


def native_job(job, queues, mapping, matrices, metadata, cuts, truth):
    from run_confirmatory_classic_fsnet import hgb
    from run_residual_hgb_probe import balanced_group_weights

    study, targets, fold = job
    q = queues[study.source_queue]
    held = [(title, queues[name], mask & queues[name].frame.fold.eq(fold).to_numpy())
            for title, name, _, _, mask in targets]
    fit, cal = role_for(q, held, study.source_mask, fold)
    comparisons, iters, distributions, score_ledger, models = 0, [], [], [], {}
    methods = (NESTTOR, ETBERT) if study.name == "site" else (ETBERT,)
    for ms in CLOCKS:
        locations = mapping[study.source_queue, ms]
        train = fit[locations[fit] >= 0]
        labels = q.frame.label.to_numpy()
        groups = np.array([f"{carrier}:{label}" for carrier, label in zip(q.frame.carrier.iloc[train], labels[train], strict=True)])
        for method in methods:
            x = matrices[method]
            identity = dict(study=study.name, source=study.display_source, fold=fold, budget_ms=ms, method=method)
            estimator = None
            if np.unique(labels[train]).size == 2:
                if method == NESTTOR:
                    estimator = hgb(metadata).fit(x[locations[train]], labels[train], sample_weight=balanced_group_weights(groups))
                else:
                    estimator = LogisticRegression(class_weight="balanced", max_iter=1000, random_state=13)
                    estimator.fit(x[locations[train]], labels[train])
                    iters.append(dict(**identity, n_iter=int(estimator.n_iter_[0]), limit=estimator.max_iter,
                                      train_scored=len(train)))
            if study.name == "site":
                models[method, fold, ms] = estimator

            def scores(rows):
                value = np.full(len(rows), np.nan)
                ready = rows >= 0
                if ready.any() and estimator is not None:
                    value[ready] = native_prediction(estimator, method, x[rows[ready]])
                return value

            src = scores(locations[cal])
            valid = np.isfinite(src)
            standard = np.nan
            if np.unique(labels[cal][valid]).size == 2:
                standard = source_workpoint(src[valid], labels[cal][valid], np.ones(valid.sum()))[0]
            if method == ETBERT and study.name == "site":
                distributions.extend(distribution(src, labels[cal], **identity, role="source-calibration"))
                score_ledger.extend(dict(**identity, role="source-calibration", score=val, label=y)
                                    for val, y in zip(src, labels[cal], strict=True))
            for alpha in (None, *FPR_TARGETS):
                profile = "as-frozen" if alpha is None else f"source-FPR-{alpha:.0%}"
                point = cuts.loc[tuple(identity[field] for field in KEY[:-1]) + (profile,)]
                if (point.fit_hash, point.cal_hash) != (signature(q, train), signature(q, cal)):
                    raise ValueError(f"Original {method} source membership changed")
                chosen = standard if alpha is None else cap_cut(src, labels[cal], np.zeros(len(cal), dtype=bool), alpha)[0]
                verify(chosen, point.threshold, (method, fold, ms, profile, "source threshold"), 1e-10)
                if bool(point.feasible):
                    verify(((src >= point.threshold) & valid & (labels[cal] == 0)).sum(), point.cal_false_alarms,
                           (method, fold, ms, profile, "source FP"))
                for title, name, frame, indices, _ in targets:
                    use = frame.fold.eq(fold).to_numpy()
                    if not use.any():
                        continue
                    result = scores(mapping[name, ms][indices[use]]) if point.feasible else np.full(int(use.sum()), np.nan)
                    key = tuple(identity[field] for field in KEY[:-1]) + (profile, title)
                    saved = truth.loc[[(*key, sid) for sid in frame.loc[use, "sample_id"]]]
                    verify(result, saved.score, (*key, "holdout scores"), 1e-9)
                    verify(np.where(np.isfinite(result), result >= point.threshold, np.nan), saved.prediction,
                           (*key, "holdout decisions"))
                    comparisons += len(result)
                    if method == ETBERT and study.name == "site" and profile == "as-frozen":
                        target_label = frame.label.to_numpy()[use]
                        distributions.extend(distribution(result, target_label, **identity, role="target-holdout"))
                        score_ledger.extend(dict(**identity, role="target-holdout", score=val, label=y)
                                            for val, y in zip(result, target_label, strict=True))
    return models, iters, distributions, score_ledger, comparisons


def restore_native(prior, early, bundle, output):
    from paper3_torclue_early_native_evaluate import accepted_native, registry

    reference = read_json(prior / "external/receipt.json")
    if reference["scikit_learn"] != sklearn_version:
        raise ValueError("Native estimator recovery requires the archived sklearn runtime")
    path = bundle / "nesttor/model_closed_PAST-Extended-HGB.json"
    index, matrices, _ = accepted_native(prior / "native-views", path, bundle / "torverse/origins.json")
    metadata, queues = read_json(path), {name: load(early, name) for name in LOADS}
    mapping = registry(queues, index)
    cut_path = prior / "external/source-workpoints.csv"
    cuts = pd.read_csv(cut_path, float_precision="round_trip").set_index(KEY).sort_index()
    truth = pd.read_csv(prior / "external/decisions.csv.gz", float_precision="round_trip").set_index(
        [*KEY, "target", "sample_id"]).sort_index()
    jobs = [(study, targets, fold) for study, targets in contexts(queues) for fold in range(5)]
    fitted, iterations, profiles, values, n_scores = {}, [], [], [], 0
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = pool.map(lambda job: native_job(job, queues, mapping, matrices, metadata, cuts, truth), jobs)
        for idx, (models, iters, distributions, ledger, n) in enumerate(results, 1):
            fitted.update(models)
            iterations.extend(iters)
            profiles.extend(distributions)
            values.extend(ledger)
            n_scores += n
            if idx % 5 == 0:
                print(f"Native original scores reproduced for {idx}/{len(jobs)} study-folds", flush=True)
    for method, filename in ((NESTTOR, "nesttor.pkl"), (ETBERT, "etbert.pkl")):
        dump(output / filename, {(fold, ms): model for (name, fold, ms), model in fitted.items() if name == method})
    score_frame = pd.DataFrame(values)
    summary = []
    for (ms, role), part in score_frame.groupby(["budget_ms", "role"]):
        valid = part.dropna(subset=["score"])
        summary.extend(distribution(part.score.to_numpy(), part.label.to_numpy(), budget_ms=ms, role=role,
                                    target_or_calibration_auroc=roc_auc_score(valid.label, valid.score)))
    pd.DataFrame(profiles).to_csv(output / "etbert-score-distributions-by-fold.csv", index=False)
    pd.DataFrame(summary).to_csv(output / "etbert-score-distributions.csv", index=False)
    pd.DataFrame(iterations).to_csv(output / "etbert-iterations.csv", index=False)
    copyfile(cut_path, output / "native-workpoints.csv")
    return dict(estimators=len(fitted), matched_score_rows=n_scores, archived_etbert_fits=len(iterations),
                etbert_at_limit=sum(row["n_iter"] == row["limit"] for row in iterations))


def dump(path, values):
    with path.open("xb") as stream:
        pickle.dump(values, stream, protocol=5)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("method", choices=("echo", "native"))
    p.add_argument("prior", type=Path)
    p.add_argument("early", type=Path)
    p.add_argument("bundle", type=Path)
    p.add_argument("inputs", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    start = utc_now()
    args.output.mkdir(exist_ok=True)
    if args.method == "echo":
        audit = restore_echo(args.prior, args.early, args.inputs, args.output)
    else:
        audit = restore_native(args.prior, args.early, args.bundle, args.output)
    write_json(args.output / f"{args.method}-receipt.json", dict(status="complete", started_utc=start,
               completed_utc=utc_now(), sklearn=sklearn_version, source=str(args.prior), source_seed=13, **audit))


if __name__ == "__main__":
    main()
