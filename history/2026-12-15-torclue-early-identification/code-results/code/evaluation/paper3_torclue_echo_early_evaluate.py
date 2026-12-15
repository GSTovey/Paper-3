#!/usr/bin/env python3
"""Run paper ECHO's size-bin HO and two-sided early exit on W4m SYN prefixes."""

import argparse
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from subprocess import check_output

import numpy as np
import optuna
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold

from Models.model_configuration import ModelConfigurations
from Tools.representations_tools import dist
from paper3_a1_stage_data import NS, initiator
from paper3_budgeted_transfer_data import read_json, utc_now, write_json
from paper3_torclue_behavior_units import replay, samples, stats
from paper3_torclue_complementary import CLOCKS, FPR_TARGETS, Choice, add_trial, cap_cut, load, role_for, studies
from paper3_torclue_complementary_metrics import CANDIDATES, SEED, policy_tables
from paper3_torclue_early_native_views import frame_views
from paper3_torclue_early_evaluate import LOADS, Study
from paper3_torclue_early_replay import MS
from paper3_torclue_local_observations import bind
from paper3_torclue_r1b_replay import KEYS
from paper3_w4m_structure_events import file_digest


METHOD = "ECHO-dist-LR"
REVISION = "3d2de27445bf15342761f2a2fc58d353635b3e92"
SIZE_MAX = 1500
SIDE_BINS = 10
TUNE_MS = 5000
TRIALS = 200
EPSILON = .05
MAX_ITER = ModelConfigurations().max_iter
UNIFORM = np.linspace(0, SIZE_MAX, SIDE_BINS + 1, dtype=int)


def coarsen(time_counts, cumulative, edges):
    lengths = np.diff(cumulative[:, edges], axis=1)
    return np.stack((time_counts[:, :, 0], lengths[:, :, 0], time_counts[:, :, 1], lengths[:, :, 1]), axis=2
                    ).reshape(len(time_counts), SIDE_BINS * 4)


def extract_visit(args, item, accepted):
    declaration, archived, old, _, register, folds = item
    row = accepted[old["attempt"]]
    raw, _, outer, _, identity = bind(args.root, args.workload, declaration, register, folds, archived)
    if any(identity[k] != row[k] for k in KEYS) or not initiator(outer[0][0], outer[0][1]):
        raise ValueError("The ECHO input does not match the accepted outer SYN")
    anchor = outer[0][0].time
    horizon = row["horizon_ns"]
    events = replay(outer, [packet.time for packet, _, _ in outer], anchor, anchor + min(horizon, 10 * NS))
    if not events:
        return row["attempt"], {}
    wire, _ = frame_views(raw / "client_outer.pcap", {event.frame for event in events}, set())
    event_times = [event.time for event in events]
    times = np.asarray(event_times, dtype=float) / NS
    sizes = np.array([wire[event.frame] for event in events]).clip(60, SIZE_MAX)
    directions = np.array([1 - event.direction for event in events])
    views = {}
    for ms in CLOCKS:
        stop = bisect_left(event_times, ms * MS)
        if stats(events[:stop]) != row["fixed"][str(ms)]["counts"]:
            raise ValueError("ECHO observed a different set of SYN-prefix events")
        if horizon < ms * MS or stop == 0:
            continue
        t, s, directions_ = times[:stop], sizes[:stop], directions[:stop]
        time_counts = np.stack([np.histogram(t[directions_ == i], SIDE_BINS, (0, ms / 1000))[0]
                                for i in (0, 1)], axis=1)
        native_sizes = np.stack([np.bincount(s[directions_ == i].clip(0, SIZE_MAX - 1), minlength=SIZE_MAX)
                                 for i in (0, 1)], axis=1)
        cumulative = np.vstack((np.zeros((1, 2), dtype=np.int32), native_sizes.cumsum(axis=0, dtype=np.int32)))
        official = dist(t, s, directions_, SIDE_BINS, ms / 1000, SIZE_MAX, True, "all")
        if not np.array_equal(coarsen(time_counts[None], cumulative[None], UNIFORM)[0], official.ravel()):
            raise ValueError("The vectorized early representation disagrees with the official ECHO histogram")
        views[ms] = time_counts, cumulative
    return row["attempt"], views


def extraction(prior, workload, queue, workers):
    receipt = read_json(prior / f"replay-{workload}/receipt.json")
    args = argparse.Namespace(workload=workload, **{key: Path(receipt["argv"][key])
                                                  for key in ("prior", "root", "short", "w1", "a1", "c1")})
    requested, _, _ = samples(args)
    accepted = {r["attempt"]: r for r in queue.rows}
    requested = [item for item in requested if item[2]["attempt"] in accepted]
    bank = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, (attempt, values) in enumerate(pool.map(lambda row: extract_visit(args, row, accepted), requested), 1):
            bank[attempt] = values
            if i % 200 == 0:
                print(f"ECHO {workload} view {i}/{len(requested)}", flush=True)
    empty = np.zeros((SIDE_BINS, 2), dtype=int), np.zeros((SIZE_MAX + 1, 2), dtype=np.int32)
    design = {}
    for ms in CLOCKS:
        available = np.array([ms in bank[key] for key in queue.frame.attempt])
        times, sums = (np.stack(v) for v in zip(*(bank[key].get(ms, empty) for key in queue.frame.attempt), strict=True))
        design[ms] = times, sums, available
    return design


def logistic():
    return LogisticRegression(max_iter=MAX_ITER)


def tune(design, labels, sites, indices, fold):
    times, sizes, supported = design[TUNE_MS]
    idx = indices[supported[indices]]
    roles = list(GroupKFold(n_splits=5).split(idx, labels[idx], sites[idx]))
    rng = np.random.default_rng(SEED + fold)
    order = np.arange(SIDE_BINS - 1)

    def objective(trial):
        if trial.number % 25 == 0:
            rng.shuffle(order)
        edges = np.array([0] + [-1] * (SIDE_BINS - 1) + [SIZE_MAX])
        for k in order:
            lower = np.flatnonzero(edges[:k + 1] >= 0)[-1]
            upper = k + 1 + np.flatnonzero(edges[k + 1:] >= 0)[0]
            edges[k + 1] = trial.suggest_int(f"bin{k}", int(edges[lower] + k + 1 - lower),
                                            int(edges[upper] - upper + k + 1))
        x = coarsen(times[idx], sizes[idx], edges)
        accuracy = [logistic().fit(x[tr], labels[idx[tr]]).score(x[val], labels[idx[val]]) for tr, val in roles]
        return float(np.mean(accuracy))

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=SEED + fold))
    study.enqueue_trial({f"bin{k}": int(UNIFORM[k + 1]) for k in range(SIDE_BINS - 1)})
    study.optimize(objective, n_trials=TRIALS)
    best = np.array([0, *[study.best_params[f"bin{k}"] for k in range(SIDE_BINS - 1)], SIZE_MAX])
    return best, study.best_value, study.trials_dataframe()


def get_probabilities(designs, edges, y, fit, source):
    probabilities = {name: [] for name in designs}
    for ms in CLOCKS:
        times, sums, supported = designs[source][ms]
        features = coarsen(times, sums, edges)
        tr = fit[supported[fit]]
        estimator = logistic().fit(features[tr], y[tr]) if np.unique(y[tr]).size == 2 else None
        for name, design in designs.items():
            time_target, sums_target, ready = design[ms]
            score = np.full(len(ready), np.nan)
            if estimator is not None and ready.any():
                feature_target = features if name == source else coarsen(time_target, sums_target, edges)
                score[ready] = estimator.predict_proba(feature_target[ready])[:, 1]
            probabilities[name].append(score)
    return {name: np.column_stack(values) for name, values in probabilities.items()}


def exit_at(scores, threshold, t, main):
    decision = np.full(len(scores), np.nan)
    time = np.full(len(scores), np.nan)
    for k, clock in enumerate(CLOCKS[:t]):
        p = scores[:, k]
        confident = np.maximum(p, 1 - p)
        selected = np.isnan(decision) & (confident > threshold if main else confident >= threshold)
        decision[selected] = (p[selected] > .5).astype(int)
        time[selected] = clock * MS
    return decision, time


def fold_run(study, fold, queues, designs):
    src = study.source_queue
    queue = queues[src]
    targets = [(title, name, mask & queues[name].frame.fold.eq(fold).to_numpy()) for title, name, mask in study.targets]
    fit, cal = role_for(queue, [(title, queues[name], target) for title, name, target in targets], study.source_mask, fold)
    labels = queue.frame.label.to_numpy()
    edges, inner, trials = tune(designs[src], labels, queue.frame.site.to_numpy(), fit, fold)
    learned = get_probabilities(designs, edges, labels, fit, src)
    uniform = get_probabilities({src: designs[src]}, UNIFORM, labels, fit, src)[src]
    rows, cuts = [], []
    for n, clock in enumerate(CLOCKS):
        base = uniform[cal, n]
        supported = np.isfinite(base)
        uniform_accuracy = np.mean((base[supported] > .5) == labels[cal][supported])
        orig_cut = np.round(uniform_accuracy - EPSILON, 2)
        earlier_positive = np.where(np.isfinite(learned[src][cal, :n]), learned[src][cal, :n], -np.inf)
        earlier_positive = earlier_positive.max(axis=1, initial=-np.inf)
        for alpha in (None, *FPR_TARGETS):
            profile = "as-frozen" if alpha is None else f"source-FPR-{alpha:.0%}"
            early_cut = orig_cut
            if alpha is not None:
                early_cut, _, _ = cap_cut(earlier_positive, labels[cal], np.zeros(len(cal), dtype=bool), alpha / 2)
                early_cut = max(.5, early_cut)
            early, _ = exit_at(learned[src][cal], early_cut, n, alpha is None)
            end_scores = np.where(np.isfinite(early), np.nan, learned[src][cal, n])
            end_cut = np.nextafter(.5, 1.)
            if alpha is not None:
                end_cut, _, _ = cap_cut(end_scores, labels[cal], early == 1, alpha)
            source_fp = int(np.sum((labels[cal] == 0) & ((early == 1) | (np.isfinite(end_scores) & (end_scores >= end_cut)))))
            if alpha is not None and source_fp > int(np.floor(alpha * np.sum(labels[cal] == 0) + 1e-9)):
                raise ValueError("ECHO exceeded the full-denominator source FPR cap")
            cuts.append(dict(study=study.name, source=study.display_source, fold=fold, budget_ms=clock,
                             profile=profile, confidence=early_cut, terminal=end_cut,
                             source_false_positive=source_fp, n_pure=int(np.sum(labels[cal] == 0)),
                             uniform_source_accuracy=uniform_accuracy, inner_cv_accuracy=inner, size_bins=edges.tolist()))
            for title, name, target in targets:
                if not target.any():
                    continue
                y, wait = exit_at(learned[name][target], early_cut, n, alpha is None)
                final = learned[name][target, n]
                legal = np.isnan(y) & np.isfinite(final)
                y[legal] = (final[legal] >= end_cut).astype(int)
                wait[legal] = clock * MS
                choice = Choice(y, wait, np.full(len(y), np.nan))
                add_trial(rows, queues[name].frame.loc[target], (study.name, study.display_source, title),
                          clock, METHOD, profile, choice)
    print(f"ECHO {study.display_source} source fold {fold}: {TRIALS} binning trials complete", flush=True)
    return rows, cuts, trials.assign(study=study.name, source=study.display_source, fold=fold)


def set_fold_inputs(queues, designs):
    global fold_inputs
    fold_inputs = queues, designs


def fit_fold(job):
    return fold_run(*job, *fold_inputs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("prior", "internal", "upstream", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--fold-workers", type=int, default=5)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--held-carrier", choices=("ss",))
    scope.add_argument("--workloads", action="store_true")
    args = parser.parse_args()
    rev = check_output(["git", "-C", str(args.upstream), "rev-parse", "HEAD"], text=True).strip()
    if rev != REVISION:
        raise ValueError("The ECHO upstream revision changed")
    started = utc_now()
    names = LOADS if args.workloads else ("W4m",)
    queues = {name: load(args.prior, name) for name in names}
    selected = [study for study in studies(queues) if study.name == "workload"] if args.workloads else [next(studies(queues))]
    if args.held_carrier:
        mask = queues["W4m"].frame.carrier.eq(args.held_carrier).to_numpy()
        selected = [Study("carrier", "W4m-exclude-" + args.held_carrier, "W4m", ~mask, [(args.held_carrier, "W4m", mask)])]
    designs = {name: extraction(args.prior, name, queues[name], args.workers) for name in names}
    print("ECHO native representations match the upstream histogram", flush=True)
    args.output.mkdir()
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    jobs = [(study, fold) for study in selected for fold in range(5)]
    # Fork after extraction so workers share the immutable histograms without
    # serializing them or contending for the TPE sampler's Python interpreter.
    with ProcessPoolExecutor(max_workers=args.fold_workers, mp_context=get_context("fork"),
                             initializer=set_fold_inputs, initargs=(queues, designs)) as pool:
        results = list(pool.map(fit_fold, jobs))
    values = pd.concat([v for result, _, _ in results for v in result], ignore_index=True)
    values.to_csv(args.output / "decisions.csv.gz", index=False)
    pd.DataFrame([row for _, cuts, _ in results for row in cuts]).to_csv(args.output / "source-workpoints.csv", index=False)
    pd.concat([trials for _, _, trials in results]).to_csv(args.output / "source-binning-trials.csv", index=False)
    internal = args.internal / "policy-decisions.csv.gz"
    if file_digest(internal) != read_json(args.internal / "receipt.json")["files_sha256"][internal.name]:
        raise ValueError("The internal reference decision ledger changed")
    controls = pd.read_csv(internal)
    controls = controls[controls.study.eq(selected[0].name) & controls.source.isin(study.display_source for study in selected)
                        & controls.method.isin((*CANDIDATES, "R1b-source"))]
    policy_tables(pd.concat([values, controls], ignore_index=True), args.output, native_only=True, external_methods=(METHOD,))
    write_json(args.output / "receipt.json", dict(
        status="complete", started_utc=started, finished_utc=utc_now(), upstream=rev, bins=SIDE_BINS,
        study=selected[0].name, sources=[study.display_source for study in selected],
        common_clocks_ms=CLOCKS, selected_bins_clock_ms=TUNE_MS, trials_per_fold=TRIALS, inner_site_folds=5,
        source_seed=SEED, optimum="mean inner site-held-out LR accuracy", confidence_epsilon=EPSILON,
        lr_max_iter=MAX_ITER, optuna=optuna.__version__, source_sha256=file_digest(Path(__file__)),
        internal_sha256=file_digest(internal), anchor_input_sha256={name: file_digest(queue.file) for name, queue in queues.items()},
        files_sha256={p.name: file_digest(p) for p in args.output.iterdir()},
    ))


if __name__ == "__main__":
    main()
