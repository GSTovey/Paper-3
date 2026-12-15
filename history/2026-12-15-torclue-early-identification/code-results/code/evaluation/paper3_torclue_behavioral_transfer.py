#!/usr/bin/env python3
"""Evaluate fixed behavior readouts under site-isolated carrier, load and window changes."""

import argparse
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from paper3_budgeted_transfer_data import records, utc_now
from paper3_torclue_behavioral_evidence import (FEATURE_SETS, SINGLE, complete, feature_profiles, fit_one, frame_from_rows,
                                                matrices, metrics, relative_matrices, scopes, score_frame, split_nodes,
                                                write_run)
from paper3_torclue_local_evaluate import W1_CARRIERS, evaluation_rows
from paper3_torclue_scientific_controls import column_slice, compare, verified


ABSOLUTE = ("F1-rule", "F1-tree", "Q:down_log_size_mean", "F3", "F7")
BUDGETS = {2, 5, 6, 8, 10}
LOADS = ("W1", "W2", "W4m")
PHASES = {"E", "M", "L", "A13", "A24", "A43"}
SAME_LOAD = "workload"
LOCO = "carrier"
OBSERVATION = "observation"
RELATIVE_NAMES = ("up_byte_share", "log_mean_ratio", "up_fraction_below_mean", "down_fraction_below_mean")


@dataclass
class Queue:
    rows: list
    frame: pd.DataFrame
    features: dict
    source: np.ndarray


def prepare(path, name, extra=None, relative=False):
    rows, _, _ = evaluation_rows([path], None if name == "W4m" else W1_CARRIERS)
    if name == "W4m":
        rows = [r for r in rows if r["frozen_tcp"]]
        if extra is not None:
            extension, _, _ = evaluation_rows([extra])
            if not {r["attempt"] for r in extension} <= {r["attempt"] for r in rows} or any(
                    not r["frozen_tcp"] or r["budget_s"] not in {6, 8} or r["phase"] not in {"M", "L"} for r in extension):
                raise ValueError("Supplementary windows do not match the frozen W4m visit roster")
            rows.extend(extension)
    rows = [r for r in rows if r["phase"] in PHASES and r["transport"] == "tcp"
            and (r["task"] in {"fixed", "augment", "regression"})]
    frame, values = frame_from_rows(rows), matrices(rows)
    if relative:
        values.update(relative_matrices(rows, values["F3"]))
    sources = ((frame.phase == "E") & (frame.start_s + frame.duration_s <= 10))
    if name == "W4m":
        sources &= (frame.task == "regression") | (frame.budget_s < 10)
    if frame.sample_id.duplicated().any() or set(frame.workload) != {name}:
        raise ValueError(f"Repeated window IDs or changed workload in {path}")
    return Queue(rows, frame, values, sources.to_numpy())


def test_mask(frame, name):
    canonical_ten = (frame.budget_s == 10) & frame.phase.isin({"E", "M", "L"})
    if name == "W4m":
        return ((frame.task == "regression") | ((frame.task == "fixed") & ~canonical_ten)) & frame.budget_s.isin(BUDGETS)
    return (frame.task == "fixed") & frame.budget_s.isin({1, 2, 5, 10})


def roles(q, mask, fold):
    assignments = q.frame.fold.to_numpy()
    valid_fold = (fold + 1) % 5
    return (np.flatnonzero(q.source & mask & (assignments != fold) & (assignments != valid_fold)),
            np.flatnonzero(q.source & mask & (assignments == valid_fold)))


def verify_roles(train, valid, test, source, target):
    site_sets = [set(frame.iloc[ix].site) for frame, ix in ((source, train), (source, valid), (target, test))]
    if any(left & right for left, right in combinations(site_sets, 2)):
        raise ValueError("Training, source validation and target sites overlap")


def score_transfer(queues, archived, relative):
    methods = ("P2", "P3") if relative else ABSOLUTE
    all_scores, all_models = [], []
    w4m = queues["W4m"]
    w4frame = w4m.frame
    ids = w4frame.fold.to_numpy()
    carrier_skips = set(w4frame.carrier)
    if len(carrier_skips) != 5:
        raise ValueError("W4m needs the same five TCP carriers")
    for fold in range(5):
        all_allowed = np.ones(len(w4frame), dtype=bool)
        train, valid = roles(w4m, all_allowed, fold)
        anchor_tests = np.flatnonzero(test_mask(w4frame, "W4m") & (ids == fold))
        verify_roles(train, valid, anchor_tests, w4frame, w4frame)
        if relative:
            anchor_bank = {name: fit_one(name, w4m.features[name], w4m.rows, w4frame.label.to_numpy(), train, valid)
                           for name in methods}
            all_models.extend(dict(model, family=OBSERVATION, train_condition="W4m", fold=fold)
                              for model in anchor_bank.values())
        else:
            anchor_bank = {name: archived[name, fold] for name in (*methods, "F0", "F8")}
        for name, model in anchor_bank.items():
            all_scores.append(score_frame(w4frame, w4m.rows, w4m.features[name], anchor_tests, name, model,
                                          family=OBSERVATION, train_condition="W4m", target_condition="W4m"))
        for held in sorted(carrier_skips):
            target = np.flatnonzero((w4frame.task == "fixed") & (w4frame.budget_s == 5) & w4frame.phase.isin(PHASES) &
                                    (w4frame.carrier == held) & (ids == fold))
            train, valid = roles(w4m, w4frame.carrier.to_numpy() != held, fold)
            verify_roles(train, valid, target, w4frame, w4frame)
            if any(held in set(w4frame.iloc[role].carrier) for role in (train, valid)):
                raise ValueError("Target carrier appears in a source role")
            for name in methods:
                model = fit_one(name, w4m.features[name], w4m.rows, w4frame.label.to_numpy(), train, valid)
                all_models.append(dict(model, family=LOCO, train_condition=held, fold=fold))
                all_scores.append(score_frame(w4frame, w4m.rows, w4m.features[name], target, name, model,
                                              family=LOCO, train_condition=held, target_condition=held))
        for train_load, queue in queues.items():
            f = queue.frame
            train, valid = roles(queue, f.carrier.isin(W1_CARRIERS).to_numpy(), fold)
            fitted = {name: fit_one(name, queue.features[name], queue.rows, f.label.to_numpy(), train, valid) for name in methods}
            all_models.extend(dict(model, family=SAME_LOAD, train_condition=train_load, fold=fold) for model in fitted.values())
            for test_load, target_queue in queues.items():
                t = target_queue.frame
                target = np.flatnonzero((t.fold == fold) & t.carrier.isin(W1_CARRIERS) & (t.phase == "E") &
                                        test_mask(t, test_load))
                verify_roles(train, valid, target, f, t)
                for name, model in fitted.items():
                    all_scores.append(score_frame(t, target_queue.rows, target_queue.features[name], target, name, model,
                                                  family=SAME_LOAD, train_condition=train_load, target_condition=test_load))
        print(f"Site fold {fold + 1}/5 evaluated", flush=True)
    return pd.concat(all_scores), all_models


def settings(frame, sparse=False):
    outcome = scopes(frame, sparse=sparse)
    full = frame[frame.window_state.isin({"full_budget", "original_frozen"})]
    outcome["full_budget"] = full
    outcome["full_budget_both_one"] = scopes(full)["both_one"]
    outcome["bidir_pairs"] = complete(frame[(frame.up_events > 0) & (frame.down_events > 0)])
    outcome["within_direction_pairs"] = complete(frame[(frame.up_events >= 2) & (frame.down_events >= 2)])
    return outcome


def provenance_and_support(queues, paths):
    flags, durations = [], []
    sites, pairs, captures = {}, {}, {}
    for name, q in queues.items():
        frame = q.frame
        for r in q.rows:
            for mapping, key, value in ((sites, r["site"], r["fold"]), (pairs, r["pair"], r["fold"]),
                                        (captures, r["sha256"], (r["attempt"], r["fold"]))):
                if mapping.setdefault(key, value) != value:
                    raise ValueError("An across-load site, pair or physical capture crosses folds or identities")
        for (phase, budget), g in frame[test_mask(frame, name)].groupby(["phase", "budget_s"]):
            for carrier, chunk in [("all", g), *list(g.groupby("carrier"))]:
                for scope, sub in settings(chunk).items():
                    flags.append(dict(workload=name, phase=phase, budget_s=budget, carrier=carrier, scope=scope,
                                      observations=len(sub), top=int(sub.label.sum()), pure=int((sub.label == 0).sum()),
                                      pairs=len(complete(sub)) // 2, sites=sub.site.nunique()))
        allowed = set(frame.carrier)
        visits = pd.DataFrame([r for r in records(paths[name] / "visits.jsonl.gz") if r["carrier"] in allowed
                               and (name != "W4m" or r["frozen_tcp"])])
        for (carrier, label), group in visits.groupby(["carrier", "condition"]):
            for start in (0, 13, 24, 30, 43, 50):
                durations.append(dict(workload=name, carrier=carrier, condition=label, start_s=start, visits=len(group),
                                      full_5s=int((group.usable_capture_s >= start + 5).sum()),
                                      before_app_completion=int((group.application_complete_s > start).sum()),
                                      observed_natural_ends_before=int((group.natural_duration_s <= start).sum())))
    return flags, durations


def nested_window_rows(predictions):
    cell = predictions[(predictions.family == OBSERVATION) & predictions.phase.isin({"M", "L"})]
    summaries, changes, deltas = [], [], []
    for phase, group in cell.groupby("phase"):
        roster = group.drop_duplicates(["attempt", "budget_s"])
        ids = roster.groupby("attempt").budget_s.nunique()
        common = roster[roster.attempt.isin(ids.index[ids == len(BUDGETS)])]
        counts = common.groupby("attempt").connections.nunique()
        for support, attempts in (("all_budgets", counts.index), ("same_connection_count", counts.index[counts == 1]),
                                  ("changed_connection_count", counts.index[counts > 1])):
            part = group[group.attempt.isin(attempts)]
            for (budget, name), method in part.groupby(["budget_s", "method"]):
                summaries.append(dict(family=OBSERVATION, train_condition="W4m", target_condition="W4m", phase=phase,
                                      budget_s=budget, method=name, scope=support, **metrics(method)))
            if support == "all_budgets" and "F3" in set(part.method):
                for name in ("F3", "F7", "F0"):
                    f = part[part.method == name]
                    if f.empty:
                        continue
                    earlier = f[f.budget_s == 5].assign(sample_id=lambda g: g.attempt)
                    for budget in (6, 8, 10):
                        later = f[f.budget_s == budget].assign(sample_id=lambda g: g.attempt)
                        deltas.append(dict(from_budget=5, to_budget=budget, **compare(earlier, later, "nested_budget", support, phase, budget)))
        variables = ["connections", "up_events", "down_events", "up_bytes", "down_bytes"]
        for budget in (5, 6, 8, 10):
            a = common[common.budget_s == 2].set_index("attempt").sort_index()
            b = common[common.budget_s == budget].set_index("attempt").sort_index()
            if not a.index.equals(b.index):
                raise ValueError("Nested windows do not have identical visit identities")
            for label in (0, 1):
                key = a.label == label
                diff = b.loc[key, variables] - a.loc[key, variables]
                changes.append(dict(phase=phase, from_budget=2, budget_s=budget, label=label, attempts=len(diff),
                                    added_up_support=int(((a.loc[key].up_events == 0) & (b.loc[key].up_events > 0)).sum()),
                                    added_down_support=int(((a.loc[key].down_events == 0) & (b.loc[key].down_events > 0)).sum()),
                                    **{f"median_delta_{name}": diff[name].median() for name in variables},
                                    **{f"increased_{name}": int((diff[name] > 0).sum()) for name in variables}))
    return summaries, changes, deltas


def tables(predictions, queues, relative):
    summaries, profiles, contrasts = [], [], []
    for (family, train, test, phase, budget), group in predictions.groupby([
            "family", "train_condition", "target_condition", "phase", "budget_s"]):
        key = dict(family=family, train_condition=train, target_condition=test, phase=phase, budget_s=budget)
        if relative:
            compare_groups = ("P2", "P3")
        else:
            compare_groups = ()
        for name, cell in group.groupby("method"):
            if name.startswith("Q:"):
                continue
            for scope, sub in settings(cell).items():
                summaries.append(dict(**key, method=name, scope=scope, **metrics(sub)))
        if relative:
            main = (budget == 5 and (family != OBSERVATION or phase in {"M", "L"}) and (family != LOCO or phase in {"M", "L"}))
            if main:
                left = settings(group[group.method == "F3"])
                for name in compare_groups:
                    right = settings(group[group.method == name])
                    for scope in ("all", "both_one", "bidir_pairs", "within_direction_pairs"):
                        a, b = left[scope], right[scope]
                        if a.label.nunique() != 2 or not (a.groupby("fold").label.nunique() == 2).any():
                            continue
                        contrasts.append(dict(**key, **{k: v for k, v in compare(a, b, "relative_vs_absolute", scope, phase, budget).items()
                                                        if k not in {"phase", "budget_s"}}))
        else:
            rows = queues["W4m" if family == LOCO else test].rows
            profiles.extend(feature_profiles(group, rows, {n: SINGLE[n] for n in ("up_log_size_mean", "down_log_size_mean")},
                                             **key, carrier=test if family == LOCO else "all"))
            if family == SAME_LOAD and budget == 5:
                for carrier, sub in group.groupby("carrier"):
                    profiles.extend(feature_profiles(sub, rows, {n: SINGLE[n] for n in ("up_log_size_mean", "down_log_size_mean")},
                                                     **key, carrier=carrier))
    return summaries, profiles, contrasts


def relative_components(args, queues, inputs, started):
    """Test the two predefined parts of P2 on its key matched observations."""
    baseline, = verified(args.relative_components, ("predictions.csv.gz",))
    baseline_scores = pd.read_csv(baseline, float_precision="round_trip")
    baseline_scores = baseline_scores[(baseline_scores.budget_s == 5) & (baseline_scores.method == "P2") & (
        ((baseline_scores.family == OBSERVATION) & baseline_scores.phase.isin({"M", "L"})) |
        ((baseline_scores.family == SAME_LOAD) & (baseline_scores.train_condition == "W4m")))]
    w4m = queues["W4m"]
    labels = w4m.frame.label.to_numpy()
    all_carriers = np.ones(len(w4m.frame), dtype=bool)
    common_carriers = w4m.frame.carrier.isin(W1_CARRIERS).to_numpy()
    models, panels, effects = [], [], []
    components = {"P2-bidirectional": [0, 1], "P2-within": [2, 3]}
    for fold in range(5):
        for family, carriers, targets in ((OBSERVATION, all_carriers, ("W4m",)), (SAME_LOAD, common_carriers, LOADS)):
            train, valid = roles(w4m, carriers, fold)
            for method, columns in components.items():
                model = fit_one(method, column_slice(w4m.features["P2"], columns), w4m.rows, labels, train, valid)
                models.append(dict(model, family=family, fold=fold, train_condition="W4m"))
                for target in targets:
                    q = queues[target]
                    wanted = baseline_scores[(baseline_scores.family == family) & (baseline_scores.fold == fold) &
                                             (baseline_scores.target_condition == target)].sample_id
                    test = np.flatnonzero(q.frame.sample_id.isin(wanted))
                    verify_roles(train, valid, test, w4m.frame, q.frame)
                    panels.append(score_frame(q.frame, q.rows, column_slice(q.features["P2"], columns), test, method, model,
                                              family=family, train_condition="W4m", target_condition=target))
    predictions = pd.concat([baseline_scores, *panels], ignore_index=True)
    summaries, contrasts = [], []
    for (family, target, phase), g in predictions.groupby(["family", "target_condition", "phase"]):
        base = g[g.method == "P2"]
        key = dict(family=family, target_condition=target, phase=phase)
        for name, f in g.groupby("method"):
            cells = settings(f, sparse=True)
            for scope in ("all", "full_budget", "both_one", "both_bidir", "both_relative_shape"):
                sub = cells[scope]
                summaries.append(dict(**key, method=name, scope=scope, **metrics(sub)))
                if (name != "P2" and scope in {"all", "both_one"} and sub.label.nunique() == 2
                        and (sub.groupby("fold").label.nunique() == 2).any()):
                    a = settings(base, sparse=True)[scope]
                    contrasts.append(dict(**key, **{k: v for k, v in compare(a, sub, "relative_components", scope, phase, 5).items()
                                                    if k != "phase"}))
        q = queues[target]
        indices = np.flatnonzero(q.frame.sample_id.isin(base.sample_id))
        registered = q.frame.iloc[indices]
        relative = q.features["P2"]
        for j, variable in enumerate(RELATIVE_NAMES):
            available = registered.loc[relative.available[indices, j]].assign(value=relative.x[indices[relative.available[indices, j]], j])
            for scope in ("all", "both_one"):
                pair = complete(available if scope == "all" else available[available.connections == 1])
                w = pair.pivot(index=["pair", "start_s"], columns="label", values="value")
                if not len(w):
                    continue
                effect = np.sign(w[1] - w[0]).mean()
                effects.append(dict(**key, variable=variable, scope=scope, pairs=len(w), sites=pair.site.nunique(),
                                    signed_effect=effect, theta=(1 + effect) / 2, pure_median=w[0].median(), top_median=w[1].median()))
    write_run(args.output, started, [baseline, *inputs], {
        "component-metrics.csv": summaries, "component-contrasts.csv": contrasts, "component-effects.csv": effects,
        "predictions.csv.gz": predictions,
    }, models, fitted_models=len(models), feature_groups=components,
              argv={key: str(value) for key, value in vars(args).items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for key in ("minimal", "w1", "w2", "w4m", "extra"):
        parser.add_argument(f"--{key}", required=True, type=Path)
    optional = parser.add_mutually_exclusive_group()
    optional.add_argument("--relative", type=Path, help="Absolute transfer run for the matched relative comparison.")
    optional.add_argument("--relative-components", type=Path, help="Relative transfer run for the matched component analysis.")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    started = utc_now()
    paths = {name: getattr(args, name.lower()) for name in LOADS}
    inputs = [p / "windows.jsonl.gz" for p in (*paths.values(), args.extra)]
    queues = {name: prepare(p, name, args.extra if name == "W4m" else None, bool(args.relative or args.relative_components))
              for name, p in paths.items()}
    flags, durations = provenance_and_support(queues, paths)
    if args.relative_components:
        relative_components(args, queues, inputs, started)
        return
    model_path, = verified(args.minimal, ("models.jsonl.gz",))
    bank = {(r["method"], r["fold"]): r for r in records(model_path)}
    predictions, models = score_transfer(queues, bank, bool(args.relative))
    if args.relative:
        absolute_path, = verified(args.relative, ("predictions.csv.gz",))
        baseline = pd.read_csv(absolute_path, float_precision="round_trip").query('method in ["F3", "F7", "F8", "F0"]')
        predictions = pd.concat([baseline, predictions], ignore_index=True)
        inputs.append(absolute_path)
    combined, profiles, contrasts = tables(predictions, queues, bool(args.relative))
    nested, changes, budget_contrasts = nested_window_rows(predictions)
    outputs = {"metrics.csv": combined + nested, "contrasts.csv": contrasts + budget_contrasts,
               "predictions.csv.gz": predictions}
    if not args.relative:
        outputs.update({"feature-profiles.csv": profiles, "support.csv": flags, "window-availability.csv": durations,
                        "nested-change.csv": changes,
                        "carrier-length-splits.csv": [r | {"heldout_carrier": held} for held in sorted(set(queues["W4m"].frame.carrier))
                            for r in split_nodes([m for m in models if m["family"] == LOCO and m["train_condition"] == held],
                                                 FEATURE_SETS, "carrier_holdout")]})
    write_run(args.output, started, [model_path, *inputs], outputs, models, fitted_models=len(models),
              score_rows=len(predictions), regime="test k; source validation (k+1)%5; source fit remaining",
              workload_scope="only shared SS/Trojan/VMess/VLESS, fixed E; include natural-complete and full-budget separately",
              source_view_scope="E views within nominal first 10 s; unit total weight per visit",
              relative_terms=("up_byte_share", "log_ratio_arithmetic_direction_means", "up_fraction_below_mean",
                              "down_fraction_below_mean") if args.relative else None,
              argv={key: str(value) for key, value in vars(args).items()})


if __name__ == "__main__":
    main()
