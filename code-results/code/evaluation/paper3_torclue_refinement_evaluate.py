#!/usr/bin/env python3
"""Evaluate unchanged TorClue and native readouts on paired observation conditions."""

import argparse
from bisect import bisect_left
from collections import defaultdict
import json
from pathlib import Path
import pickle

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.metrics import roc_auc_score

from common import Packet, past_features
from paper3_a1_stage_data import NS
from paper3_budgeted_transfer_data import records, read_json, utc_now, write_json
from paper3_direction_a_mechanism_data import CONFIGURATIONS
from paper3_direction_a_refinement_features import Matrix
from paper3_structure_feasibility import byte_and_timing_features
from paper3_torclue_behavior_units import describe, ratio_bin, stats
from paper3_torclue_complementary import CLOCKS
from paper3_torclue_complementary_metrics import comparison, metrics, site_bootstrap
from paper3_torclue_early_replay import MS, unit_profile
from paper3_torclue_refinement_frozen import (ECHO, NESTTOR, echo_basis, echo_matrix, echo_policy,
                                             native_prediction, verify)
from paper3_torclue_refinement_inputs import iter_visits
from paper3_unified_recognition import predictor


SHORT = (1000, 2000, 5000)
POSITIONS = ("E", "M", "L")
TWO_SPANS = (5000, 10000)
MAIN = "as-frozen"
STRICT = "source-FPR-1%"
LOCAL = "Local Evidence"
R1B = "R1b-frozen"
NATIVE = (ECHO, NESTTOR)
LENGTH = "F3"


def past_vector(events, wire, flags, feature_names):
    flows = defaultdict(list)
    for event in events:
        pair = ("192.0.2.1", "192.0.2.2")
        source, destination = pair if event.direction == 0 else pair[::-1]
        flows[event.connection].append(Packet(event.time / NS, source, 1, destination, 1,
                                              event.payload, wire[event.frame], flags[event.frame]))
    descriptions = (past_features(flow)[0] for flow in flows.values())
    return np.mean([[fields[name] for name in feature_names] for fields in descriptions], axis=0)


def transfer_bank(models, metadata, legacy):
    with (models / "nesttor.pkl").open("rb") as stream:
        nest = pickle.load(stream)
    echo = {(x["fold"], x["budget_ms"]): (np.asarray(x["coef"]), x["intercept"])
            for x in read_json(models / "echo-linear.json")}
    points = pd.read_csv(models / "echo-workpoints.csv", float_precision="round_trip")
    edges = {fold: tuple(json.loads(group.size_bins.iloc[0])) for fold, group in points.groupby("fold")}
    echo_points = {(p.fold, p.budget_ms, p.profile): (p.confidence, p.terminal) for p in points.itertuples()}
    native_points = pd.read_csv(models / "native-workpoints.csv", float_precision="round_trip")
    native_points = native_points[(native_points.study == "site") & (native_points.method == NESTTOR)]
    nest_cut = {(p.fold, p.budget_ms, p.profile): p.threshold for p in native_points.itertuples()}
    f3 = {}
    for record in records(legacy / "minimal/models.jsonl.gz"):
        if record["method"] == LENGTH:
            param = record["parameters"]
            f3[record["fold"]] = predictor(param), tuple(param["groups"]), record["threshold"]
    if len(f3) != 5 or len(echo) != 35 or len(nest) != 35:
        raise ValueError("A frozen source fold or clock is missing")
    return dict(echo=echo, edges=edges, echo_points=echo_points, nest=nest, nest_cut=nest_cut,
                f3=f3, feature_names=metadata["features"])


def base_row(identity, position, span, global_pairs=False, local_pairs=False):
    attempt = identity["attempt"]
    return {key: identity.get(key) for key in ("attempt", "pair", "site", "fold", "carrier", "block", "task_id")} | dict(
        sample_id=attempt, label=int(identity["condition"] == "top"), position=position, observed_span_ns=span,
        global_pairs=global_pairs, local_pairs=local_pairs, feasible=True)


def prepare(visit, position, clocks, bank):
    span, events = visit["windows"][position]
    identity = visit["identity"]
    fold = identity["fold"]
    case = base_row(identity, position, span, visit.get("global_pairs", False), visit.get("local_pairs", False))
    times = [event.time for event in events]
    local = (unit_profile(events, describe(events, max(1, span))) if position in ("E", "AP") else None)
    echo = np.full((1, len(CLOCKS)), np.nan)
    for j, ms in enumerate(CLOCKS):
        if ms > max(clocks):
            break
        stop = bisect_left(times, ms * MS)
        prefix = events[:stop]
        nest = np.nan
        if span >= ms * MS and prefix:
            hist = echo_basis(prefix, visit["wire"], ms)
            time_counts, length_mass = (row[None, ...] for row in hist)
            features = echo_matrix(time_counts, length_mass, bank["edges"][fold])[0]
            weight, intercept = bank["echo"][fold, ms]
            echo[0, j] = expit(features @ weight + intercept)
            if ms in clocks:
                x = past_vector(prefix, visit["wire"], visit["flags"], bank["feature_names"])
                nest = native_prediction(bank["nest"][fold, ms], NESTTOR, x[None, :])[0]
        if ms not in clocks:
            continue

        def entry(method, profile, score, pred=np.nan, when=np.nan, **extra):
            return dict(**case, **extra, budget_ms=ms, method=method, profile=profile, score=score, prediction=pred,
                        tau_ns=when)

        for profile in (MAIN, STRICT):
            confidence, terminal = bank["echo_points"][fold, ms, profile]
            pred, wait = echo_policy(echo, j, confidence, terminal, profile)
            yield entry(ECHO, profile, echo[0, j], pred[0], wait[0])
            if np.isfinite(nest):
                yield entry(NESTTOR, profile, nest, float(nest >= bank["nest_cut"][fold, ms, profile]), ms * MS)
            else:
                yield entry(NESTTOR, profile, nest)
        if position in ("E", "AP") and ms in SHORT:
            if local and local["ready_ns"] <= ms * MS:
                minimum = min(local["state"])
                yield entry(LOCAL, MAIN, -minimum, float(minimum == 0), local["ready_ns"])
            else:
                yield entry(LOCAL, MAIN, np.nan)
        code = ratio_bin(stats(prefix)) if span >= ms * MS else None
        yield entry(R1B, MAIN, code, float(code >= 3), ms * MS) if code is not None else entry(R1B, MAIN, np.nan)
        if position == "C1":
            scorer, groups, cut = bank["f3"][fold]
            if prefix and span >= ms * MS:
                lengths = byte_and_timing_features(prefix)["timing"][5:9][None, :]
                matrix = Matrix(lengths, np.ones_like(lengths, dtype=bool), groups)
                f3 = scorer(matrix, [dict(transport="tcp", anchor_s=0)])["score"][0]
                yield entry(LENGTH, MAIN, f3, float(f3 >= cut), ms * MS)
            else:
                yield entry(LENGTH, MAIN, np.nan)


def frame_for(inputs, bank, cohort, limit):
    output = []
    for n, visit in enumerate(iter_visits(inputs), 1):
        for position in visit["windows"]:
            if cohort == "c1" or position == "AP":
                clocks = SHORT
            else:
                clocks = tuple(sorted(set(SHORT + TWO_SPANS))) if position == "E" else TWO_SPANS
            output.extend(prepare(visit, position, clocks, bank))
        if n % 200 == 0:
            print(f"Scored {n} {cohort} visits", flush=True)
        if n == limit:
            break
    return pd.DataFrame(output)


def archived_f3(legacy, w4m):
    values = pd.read_csv(legacy / "stability/predictions.csv.gz", float_precision="round_trip", low_memory=False)
    values = values[(values["method"] == LENGTH) & (values.family == "observation") &
                    (values.train_condition == "W4m") & (values.target_condition == "W4m")]
    late = values[values.phase.eq("L")]
    fixed = late.groupby("attempt").budget_s.nunique()
    shared = set(fixed.index[fixed == 5])
    invariant = set(late[late.attempt.isin(shared)].groupby("attempt").connections.nunique().loc[lambda x: x == 1].index)
    if (len(shared), len(invariant)) != (646, 409):
        raise ValueError("The archived five-span condition cohorts differ from the reference")
    f3_frame = w4m[(w4m.method == R1B) & w4m.budget_ms.isin(TWO_SPANS) & w4m.position.isin(POSITIONS)].copy()
    keys = ["attempt", "budget_ms", "position"]
    expected = values.assign(position=values.phase, budget_ms=values.budget_s * 1000).set_index(keys)
    ids = pd.MultiIndex.from_frame(f3_frame[keys])
    original = expected.reindex(ids)
    for key in ("label", "fold", "site"):
        keep = original.score.notna().to_numpy()
        if not np.array_equal(f3_frame[key].to_numpy()[keep], original[key].to_numpy()[keep]):
            raise ValueError(f"F3 original target {key} differs from reconstructed visits")
    f3_frame["method"] = LENGTH
    f3_frame["score"] = original.score.to_numpy()
    f3_frame["prediction"] = original.prediction.to_numpy()
    f3_frame["tau_ns"] = f3_frame.budget_ms.where(f3_frame.prediction.notna()) * MS
    return f3_frame, shared, invariant


def check_syn(new, prior):
    base = new[(new.position == "E") & new.method.isin(NATIVE)]
    count = 0
    for method, folder in zip(NATIVE, ("echo", "external"), strict=True):
        truth = pd.read_csv(prior / folder / "decisions.csv.gz", float_precision="round_trip", low_memory=False)
        truth = truth[(truth.study == "site") & (truth.method == method)]
        ids = ["attempt", "fold", "budget_ms", "method", "profile"]
        left = base[base.method == method].set_index(ids).sort_index()
        right = truth.set_index(ids).loc[left.index]
        verify(left.prediction, right.prediction, (method, "W4m replay decisions"))
        verify(left.tau_ns, right.tau_ns, (method, "W4m replay decision times"))
        if method == NESTTOR:
            verify(left.score, right.score, (method, "W4m replay score"), 1e-9)
        count += len(left)
    return count


def fold_auc(part):
    weighted = []
    for _, fold in part.dropna(subset=["score"]).groupby("fold"):
        n = (fold.label == 1).sum() * (fold.label == 0).sum()
        if n:
            weighted.append((n, roc_auc_score(fold.label, fold.score)))
    return np.average([x[1] for x in weighted], weights=[x[0] for x in weighted]) if weighted else np.nan


def describe_metrics(frame):
    result = metrics(frame)
    result["within_fold_auroc"] = fold_auc(frame)
    result["n_score"] = frame.score.notna().sum()
    return result


def ber_contrast(a, b, bootstrap):
    frame = [a, b]
    masks = [f.prediction.notna().to_numpy() for f in frame]
    labels = a.label.to_numpy()
    if any(not (mask & (labels == y)).any() for mask in masks for y in (0, 1)):
        return {}
    estimates, draws = [], []
    for current, decided in zip(frame, masks, strict=True):
        error = decided & current.prediction.ne(labels).to_numpy()
        estimates.append(.5 * sum(error[labels == y].sum() / decided[labels == y].sum() for y in (0, 1)))
        if bootstrap is not None:
            weights, sites = bootstrap

            def aggregate(values):
                return weights @ np.bincount(sites, weights=values, minlength=weights.shape[1])

            with np.errstate(divide="ignore", invalid="ignore"):
                draws.append(.5 * sum(aggregate(error & (labels == y)) / aggregate(decided & (labels == y)) for y in (0, 1)))
    result = dict(delta_ber=estimates[1] - estimates[0])
    if draws:
        result["delta_ber_lo"], result["delta_ber_hi"] = np.nanquantile(draws[1] - draws[0], [.025, .975])
    return result


def contrast(left, right):
    a, b = (part.sort_values("sample_id").reset_index(drop=True) for part in (left, right))
    boot = site_bootstrap(a)
    result = comparison(a, b, boot) | ber_contrast(a, b, boot)
    x, y = a.score.to_numpy(), b.score.to_numpy()
    both = np.isfinite(x) & np.isfinite(y)
    result.update(score_pairs=int(both.sum()), delta_within_fold_auroc=fold_auc(b) - fold_auc(a))
    for label in (0, 1):
        mask = both & a.label.eq(label).to_numpy()
        result[f"median_score_change_{label}"] = np.median(y[mask] - x[mask]) if mask.any() else np.nan
        before = a.loc[a.label.eq(label), "prediction"].fillna(-1).to_numpy()
        after = b.loc[b.label.eq(label), "prediction"].fillna(-1).to_numpy()
        for d1, name1 in ((-1, "pending"), (0, "pure"), (1, "top")):
            for d2, name2 in ((-1, "pending"), (0, "pure"), (1, "top")):
                result[f"true_{label}_{name1}_to_{name2}"] = int(((before == d1) & (after == d2)).sum())
    return result


def available_ids(frame, conditions, methods, group):
    legal = frame[frame.prediction.notna() & frame.method.isin(methods)].groupby(group).size()
    return legal.index[legal == conditions * len(methods)]


def add_panels(frame, identity, metrics_out):
    for (position, budget, method, profile), part in frame.groupby(["position", "budget_ms", "method", "profile"]):
        if part.label.nunique() == 2:
            metrics_out.append(dict(**identity, position=position, budget_ms=budget, method=method, profile=profile,
                                    **describe_metrics(part)))


def add_contrast(left, right, identity, out):
    for (method, profile), a in left.groupby(["method", "profile"]):
        b = right[(right.method == method) & (right.profile == profile)]
        if a.label.nunique() == 2:
            out.append(dict(**identity, method=method, profile=profile, **contrast(a, b), n=len(a)))


def tables(w4m, c1, L, invariant):
    results, effects, supports = [], [], []
    for cohort, methods in (("global", (*NATIVE, R1B)), ("local", (*NATIVE, R1B, LOCAL))):
        source = w4m[w4m[f"{cohort}_pairs"] & w4m.budget_ms.isin(SHORT) & w4m.position.isin(["E", "AP"])
                     & w4m.method.isin(methods)]
        for ms, cell in source.groupby("budget_ms"):
            common = available_ids(cell[cell.profile.eq(MAIN)], 4, methods, "pair")
            supports.append(dict(study="alignment", cohort=cohort, budget_ms=ms, registered=cell.pair.nunique(),
                                 common=len(common), unit="true-pair"))
            for support, data in (("registered", cell), ("common", cell[cell.pair.isin(common)])):
                info = dict(study="alignment", cohort=cohort, support=support)
                add_panels(data, info, results)
                add_contrast(data[data.position == "E"], data[data.position == "AP"],
                             info | dict(before="E", after="AP", budget_ms=ms), effects)

    for cohort, attempts in (("late-all", L), ("late-constant-connections", invariant)):
        methods = (*NATIVE, R1B, LENGTH)
        source = w4m[w4m.attempt.isin(attempts) & w4m.position.isin(POSITIONS) &
                     w4m.budget_ms.isin(TWO_SPANS) & w4m.method.isin(methods)]
        common = available_ids(source[source.profile.eq(MAIN)], len(POSITIONS) * len(TWO_SPANS), methods, "attempt")
        supports.append(dict(study="position-span", cohort=cohort, registered=len(attempts), common=len(common), unit="visit"))
        for support, data in (("registered", source), ("common", source[source.attempt.isin(common)])):
            info = dict(study="position-span", cohort=cohort, support=support)
            add_panels(data, info, results)
            for position, subset in data.groupby("position"):
                add_contrast(subset[subset.budget_ms == 5000], subset[subset.budget_ms == 10000],
                             info | dict(position=position, before="5 s", after="10 s", budget_ms=10000), effects)
            for ms, subset in data.groupby("budget_ms"):
                for position in ("M", "L"):
                    add_contrast(subset[subset.position == "E"], subset[subset.position == position],
                                 info | dict(before="E", after=position, budget_ms=ms), effects)

    for default, changed in CONFIGURATIONS[:2]:
        pair = c1[c1.carrier.isin([default, changed])]
        blocks = pair.groupby("block").attempt.nunique().loc[lambda x: x == 4].index
        pair = pair[pair.block.isin(blocks)]
        expect = 360 if changed.endswith("off") else 359
        if len(blocks) != expect:
            raise ValueError(f"C1 {changed} registered supports changed from {expect}")
        for ms, cell in pair.groupby("budget_ms"):
            methods = (*NATIVE, R1B, LENGTH)
            common = available_ids(cell[cell.profile.eq(MAIN)], 4, methods, "block")
            supports.append(dict(study="configuration", cohort=changed, budget_ms=ms, registered=expect,
                                 common=len(common), unit="matched-block"))
            for support, values in (("registered", cell), ("common", cell[cell.block.isin(common)])):
                info = dict(study="configuration", cohort=changed, support=support)
                data = values.assign(position=values.carrier, carrier="AnyTLS", sample_id=values.block + "/" + values.label.astype(str))
                add_panels(data, info, results)
                add_contrast(data[data.position == default], data[data.position == changed],
                             info | dict(before=default, after=changed, budget_ms=ms), effects)
    return pd.DataFrame(results), pd.DataFrame(effects), pd.DataFrame(supports)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "prior", "legacy", "bundle", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--limit", type=int)
    args = p.parse_args()
    start = utc_now()
    args.output.mkdir()
    metadata = read_json(args.bundle / "nesttor/model_closed_PAST-Extended-HGB.json")
    models = args.run / "frozen-models"
    bank = transfer_bank(models, metadata, args.legacy)
    for name in ("w4m", "c1"):
        origin = read_json(args.run / f"{name}.json")
        if origin["status"] != "complete" or origin["visits"] != origin["expected"]:
            raise ValueError(f"Incomplete {name} replay")
    w4m = frame_for(args.run / "w4m.pkl", bank, "w4m", args.limit)
    parity = check_syn(w4m, args.prior)
    c1 = frame_for(args.run / "c1.pkl", bank, "c1", args.limit)
    if args.limit is not None:
        print(f"Pilot scored {len(w4m)} W4m and {len(c1)} C1 policy rows, plus {parity} checked SYN rows")
        return
    f3, late, invariant = archived_f3(args.legacy, w4m)
    w4m = pd.concat([w4m, f3], ignore_index=True)
    if w4m.duplicated(["attempt", "position", "method", "budget_ms", "profile"]).any():
        raise ValueError("Repeated reconstructed W4m result")
    metrics_, contrasts, supports = tables(w4m, c1, late, invariant)
    w4m.to_csv(args.output / "w4m-decisions.csv.gz", index=False)
    c1.to_csv(args.output / "c1-decisions.csv.gz", index=False)
    metrics_.to_csv(args.output / "mechanism-metrics.csv", index=False)
    contrasts.to_csv(args.output / "mechanism-contrasts.csv", index=False)
    supports.to_csv(args.output / "mechanism-support.csv", index=False)
    write_json(args.output / "receipt.json", dict(status="complete", started_utc=start, finished_utc=utc_now(), seed=13,
               site_bootstrap_replicates=2000, w4m_policy_rows=len(w4m), c1_policy_rows=len(c1),
               archived_syn_policy_rows_matched=parity, original_w4m=str(args.prior), f3_origin=str(args.legacy),
               new_inputs=str(args.run), positions_s=dict(E=0, M=30, L=50), budgets_ms=SHORT,
               position_budgets_ms=TWO_SPANS))


if __name__ == "__main__":
    main()
