#!/usr/bin/env python3
"""Verify and combine two frozen behavior signals on admitted SYN prefixes."""

import argparse
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

import numpy as np
import pandas as pd

from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_torclue_behavior_unit_evaluate import NO_CONTEXT, signature
from paper3_torclue_behavior_units import observed_units, ratio_bin
from paper3_torclue_early_evaluate import ID, LOADS, load, matrix, role_for, studies
from paper3_torclue_early_replay import MS, approved
from paper3_torclue_r1b_replay import KEYS
from paper3_unified_recognition import fit_artifact, predictor, select_matrix, source_workpoint
from paper3_w4m_structure_events import file_digest

from paper3_torclue_complementary_metrics import policy_tables


CLOCKS = (1000, 1500, 2000, 3000, 4000, 5000, 10000)
EARLY_CLOCKS = CLOCKS[:-1]
FPR_TARGETS = (.05, .01)
FROZEN, TRAINED = "R1b-frozen", "R1b-source"
JOINT, GATED, CONTROL = "TorClue-basic", "TorClue-confirmed", "confidence-cascade"
HEAD = "lightgbm"
KEY = ["study", "source", "target", "budget_ms"]
ARCHIVED = {
    "E0": FROZEN, "E1": TRAINED, "E2": "fixed-16-events", "E3": "two-units-ordered",
    "E5": "two-units-pooled",
}


@dataclass
class Choice:
    pred: np.ndarray
    time: np.ndarray
    score: np.ndarray

    def with_early_top(self, early):
        has_exit = np.isfinite(early)
        return Choice(np.where(has_exit, 1, self.pred), np.where(has_exit, early, self.time),
                      np.full(len(early), np.nan))


def fixed_choice(score, cut, ms):
    supported = np.isfinite(score)
    return Choice(np.where(supported, (score >= cut).astype(float), np.nan),
                  np.where(supported, ms * MS, np.nan), score)


def time_limited(time, mask):
    return np.where(mask, time, np.nan)


def accepted_data(prior, behavior):
    queues, data, sources = {}, {}, []
    for name in LOADS:
        queue = queues[name] = load(prior, name)
        samples, _ = approved(behavior / f"stage1-{name}", "observations.jsonl.gz")
        originals = {row["attempt"]: row for row in records(samples) if row["position"] == "E"}
        sources.extend([queue.file, samples])
        fixed, exact, units, times = [], [], [], []
        for row in queue.rows:
            old = originals[row["attempt"]]
            if any(row[k] != old[k] for k in KEYS):
                raise ValueError("The local and global evidence have different visit identities")
            values = []
            for clock in CLOCKS:
                snap = row["fixed"][str(clock)]
                if ratio_bin(snap["counts"]) != snap["code"]:
                    raise ValueError("The fixed ratio is different from the accepted replay")
                values.append(snap["code"] if row["horizon_ns"] >= clock * MS else None)
            fixed.append(values)
            unit = row["unit"]
            if unit and unit["ready_ns"] <= row["horizon_ns"]:
                original = observed_units(old, -1)
                pair = original["k"]["2"]
                if (original["ready"][1] != unit["ready_ns"] or pair["bins"] != unit["state"]
                        or pair["event_sha256"] != unit["event_sha256"] or pair["counts"] != unit["counts"]):
                    raise ValueError("The confirmation-frame identity differs between verified runs")
                exact.append(ratio_bin(pair["equal_time"]))
                units.append(unit["state"])
                times.append(unit["ready_ns"])
            else:
                exact.append(None)
                units.append([None, None])
                times.append(None)
        data[name] = dict(zip(("fixed", "exact", "units", "time"),
                              (np.asarray(a, dtype=float) for a in (fixed, exact, units, times)), strict=True))
    return queues, data, sources


class Archive:
    def __init__(self, prior):
        directory = prior / "early-evaluation"
        self.files = [directory / f for f in ("decisions.csv.gz", "source-fits.csv")]
        receipt = read_json(directory / "receipt.json")
        if (receipt["status"] != "complete" or receipt["natural_stop_used"]
                or any(file_digest(p) != receipt["files_sha256"][p.name] for p in self.files)):
            raise ValueError("Prior decisions differ from the accepted timer-only receipt")
        original = pd.read_csv(self.files[0])
        original = original[original["head"].eq(HEAD) & original.method.isin(ARCHIVED)]
        self.blocks = {key: group.set_index("sample_id", verify_integrity=True) for key, group in
                       original.groupby(["study", "source", "target", "method", "clock_ms"])}
        fits = pd.read_csv(self.files[1])
        self.fits = fits[fits["head"].eq(HEAD) & fits.method.eq("E1")].set_index(
            ["study", "source", "fold", "clock_ms"], verify_integrity=True)

    def get(self, context, target, key, ms):
        clock = ms if key in {"E0", "E1"} else 0
        df = self.blocks[(*context, key, clock)].loc[target.sample_id]
        for col in set(ID) - {"sample_id"}:
            if not np.array_equal(df[col], target[col]):
                raise ValueError(f"Archived prediction identity differs in {col}")
        live = df.tau_ns.le(ms * MS).to_numpy()
        return Choice(*(np.where(live, df[col].to_numpy(), np.nan) for col in ("prediction", "tau_ns", "score")))


def contexts(queues):
    for study in studies(queues):
        targets = [(target, name, queues[name].frame.loc[mask].reset_index(drop=True), np.flatnonzero(mask), mask)
                   for target, name, mask in study.targets]
        yield study, targets


def local_state(data, target_idx, ms):
    time = data["time"][target_idx]
    code = np.min(data["units"][target_idx], axis=1)
    observed = time <= ms * MS
    active = observed & (code == 0)
    return observed, active, time_limited(time, observed)


def evidence_overlap(queues, data, archived, output):
    tables, summaries = [], []
    for study, targets in contexts(queues):
        for name, load_name, frame, idx, _ in targets:
            context = study.name, study.display_source, name
            target_data = data[load_name]
            for ms in CLOCKS:
                observed, active, local_time = local_state(target_data, idx, ms)
                local = np.select([active, observed], ["positive", "no_positive"], default="unconfirmed")
                for method in ("E0", "E1"):
                    ref = archived.get(context, frame, method, ms)
                    both_correct = (frame.label.to_numpy() == 1) & active & (ref.pred == 1)
                    timely = active & np.isfinite(ref.time) & (local_time < ref.time)
                    ledger = frame[list(ID)].assign(
                        study=study.name, source=study.display_source, target=name, budget_ms=ms,
                        overall=ARCHIVED[method], local_state=local, local_tau_ns=local_time,
                        overall_at_local_code=np.where(observed, target_data["exact"][idx], np.nan),
                        overall_prediction=ref.pred, overall_tau_ns=ref.time,
                        time_saved_both_correct_s=np.where(both_correct, (ref.time - local_time) / 1e9, np.nan),
                        local_earlier_both_correct=both_correct & timely,
                    )
                    tables.append(ledger)
                    grouped = ledger.assign(overall_state=np.select([ref.pred == 1, ref.pred == 0],
                                                                    ["top", "pure"], default="pending"))
                    by = [*KEY, "overall", "label", "local_state", "overall_state"]
                    for rows in (grouped, grouped.assign(carrier="all")):
                        summary = rows.groupby([*by, "carrier"], as_index=False).agg(
                            visits=("sample_id", "size"), earlier_both_correct=("local_earlier_both_correct", "sum"),
                            median_saved_both_correct_s=("time_saved_both_correct_s", "median"),
                            median_local_confirmation_s=("local_tau_ns", lambda x: x.median() / 1e9),
                        )
                        summaries.append(summary)
    pd.concat(tables, ignore_index=True).to_csv(output / "joint-decisions.csv.gz", index=False)
    overlap = pd.concat(summaries, ignore_index=True)
    overlap.to_csv(output / "complementarity.csv", index=False)
    site = overlap[(overlap.study == "site") & (overlap.label == 0) & (overlap.overall == FROZEN)
                   & (overlap.carrier == "all") & overlap.budget_ms.isin(EARLY_CLOCKS)]
    added = site[site.local_state.eq("positive") & site.overall_state.ne("top")].groupby("budget_ms").visits.sum()
    pure = site.groupby("budget_ms").visits.sum()
    return bool((added / pure >= .01).any())


def arbitrary_matrix(values):
    # Reuse the original standardization/export layout without adding missingness features.
    return matrix([None if np.isnan(row).any() else (row, 0) for row in values], values.shape[1])[0]


def state_inputs(data, clock):
    code = data["fixed"][:, CLOCKS.index(clock)]
    local = data["time"] <= clock * MS
    return code, local, np.column_stack((code, data["units"]))


def cap_cut(score, label, early, alpha):
    """Choose a source-only cut for the remaining integer false-alarm budget."""
    pure = label == 0
    limit = int(np.floor(alpha * pure.sum() + 1e-9))
    used = int((pure & early).sum())
    remaining = np.sort(score[pure & ~early & np.isfinite(score)])[::-1]
    if pure.sum() == 0 or used > limit:
        return np.nan, limit, used
    slack = limit - used
    cut = np.nextafter(remaining[slack], np.inf) if slack < len(remaining) else -np.inf
    return cut, limit, used


def cascade_view(times, scores, ms):
    eligible = np.isfinite(times) & (times <= ms * MS)
    eligible[:, 1:] &= times[:, 1:] < ms * MS
    return np.where(eligible, scores, np.nan)


def cascade_choice(times, scores, cut):
    first = np.min(np.where(np.isfinite(scores) & (scores >= cut), times, np.inf), axis=1)
    return np.where(np.isfinite(first), first, np.nan)


def check_archive_cut(archived, study, queue, fold, ms, fit, cal, supported, values):
    tr, vl = fit[supported[fit]], cal[supported[cal]]
    saved = archived.fits.loc[study.name, study.display_source, fold, ms]
    if (signature(queue, tr), signature(queue, vl)) != (saved.fit_hash, saved.cal_hash):
        raise ValueError("The R1b calibration refit changed the archived source identity")
    if np.isfinite(values[vl]).all() and np.unique(queue.frame.label.iloc[vl]).size == 2:
        cut, _ = source_workpoint(values[vl], queue.frame.label.iloc[vl].to_numpy(), np.ones(len(vl)))
        if not np.isclose(cut, saved.threshold, rtol=0, atol=1e-9):
            raise ValueError("The R1b source threshold did not reproduce")
    elif saved.fitted:
        raise ValueError("Archived R1b reported a fitted two-class model")


def add_trial(panels, frame, context, ms, method, profile, choice, feasible=True):
    panels.append(frame[[*ID]].assign(study=context[0], source=context[1], target=context[2], budget_ms=ms,
                                     method=method, profile=profile, prediction=choice.pred, tau_ns=choice.time,
                                     score=choice.score, feasible=feasible))


def default_from_archive(archived, frame, idx, context, ms, data, panels, gated):
    observed, active, time = local_state(data, idx, ms)
    local = Choice(np.where(observed, active.astype(float), np.nan), time, np.full(len(idx), np.nan))
    for original, method in ARCHIVED.items():
        choice = archived.get(context, frame, original, ms)
        add_trial(panels, frame, context, ms, method, "as-frozen", choice)
        if method == FROZEN:
            expected = fixed_choice(data["fixed"][idx, CLOCKS.index(ms)], 3, ms)
            if not all(np.array_equal(a, b, equal_nan=True) for a, b in
                       ((expected.pred, choice.pred), (expected.time, choice.time))):
                raise ValueError("The exact 0.6 rule failed to reproduce archived decisions")
            add_trial(panels, frame, context, ms, JOINT, "as-frozen", choice.with_early_top(time_limited(time, active)))
            if gated:
                enabled = active & (data["exact"][idx] >= 3)
                add_trial(panels, frame, context, ms, GATED, "as-frozen", choice.with_early_top(time_limited(time, enabled)))
        if method == TRAINED:
            add_trial(panels, frame, context, ms, JOINT, "source-BER-end", choice.with_early_top(time_limited(time, active)))
    add_trial(panels, frame, context, ms, "two-units-minimum", "as-frozen", local)


def run_control(queues, data, archived, output, gated):
    results, workpoints = [], []
    for study, targets in contexts(queues):
        source = queues[study.source_queue]
        inputs = data[study.source_queue]
        for name, load_name, frame, idx, _ in targets:
            context = study.name, study.display_source, name
            for ms in CLOCKS:
                default_from_archive(archived, frame, idx, context, ms, data[load_name], results, gated)
        for fold in range(5):
            test = [(name, load_name, f[f.fold == fold], idx[f.fold == fold])
                    for name, load_name, f, idx, _ in targets]
            fit, cal = role_for(source, [(target, queues[name], mask & queues[name].frame.fold.eq(fold).to_numpy())
                                          for target, name, _, _, mask in targets],
                                study.source_mask, fold)
            use = {name: np.asarray(sorted(set(chain.from_iterable(
                idx for _, q, _, idx in test if q == name
            )) | (set(cal) if name == study.source_queue else set())), dtype=int)
                   for name in {study.source_queue, *(q for _, q, _, _ in test)}}
            # Train the ordinary and expanded heads on the source only. All targets use
            # those fitted parameters; only the archived R1b decisions skip rescoring.
            def get_scores(values_by_queue, *, train_allowed=None, archive_rule=False):
                src = values_by_queue[study.source_queue]
                bank = arbitrary_matrix(src)
                observed = np.isfinite(src).all(axis=1)
                tr = fit[observed[fit]]
                if train_allowed is not None:
                    tr = tr[train_allowed[tr]]
                y = source.frame.label.to_numpy()
                cal_supported = cal[observed[cal]]
                if np.unique(y[tr]).size != 2 or (archive_rule and np.unique(y[cal_supported]).size != 2):
                    return {name: np.full(len(data[name]["time"]), np.nan) for name in use}
                model = predictor(fit_artifact(select_matrix(bank, tr), [NO_CONTEXT] * len(tr), y[tr],
                                               np.ones(len(tr)), HEAD))
                result = {}
                for name, ids in use.items():
                    arr = values_by_queue[name]
                    ix = ids[np.isfinite(arr[ids]).all(axis=1)]
                    result[name] = np.full(len(arr), np.nan)
                    if len(ix):
                        result[name][ix] = model(select_matrix(arbitrary_matrix(arr), ix), [NO_CONTEXT] * len(ix))["score"]
                return result

            globals_ = {ms: get_scores({name: data[name]["fixed"][:, [i]] for name in use}, archive_rule=True)
                        for i, ms in enumerate(CLOCKS)}
            for i, ms in enumerate(CLOCKS):
                v = globals_[ms][study.source_queue]
                bank = inputs["fixed"][:, i]
                check_archive_cut(archived, study, source, fold, ms, fit, cal, np.isfinite(bank), v)
                for target, name, frame, idx in test:
                    if len(idx):
                        old = archived.get((study.name, study.display_source, target), frame, "E1", ms)
                        if not np.allclose(globals_[ms][name][idx], old.score, rtol=0, atol=1e-9, equal_nan=True):
                            raise ValueError("The refitted source R1b differs from archived target scores")
            event = get_scores({name: np.column_stack((data[name]["exact"], data[name]["units"])) for name in use},
                               train_allowed=inputs["time"] <= max(EARLY_CLOCKS) * MS)
            composition = {ms: get_scores({
                name: np.where(is_local[:, None], values, np.nan)
                for name in use for _, is_local, values in [state_inputs(data[name], ms)]})
                           for ms in EARLY_CLOCKS}
            cascade = {}
            for name in use:
                t = np.column_stack([data[name]["time"], *[np.full(len(data[name]["time"]), ms * MS)
                                                           for ms in EARLY_CLOCKS]])
                values = np.column_stack([event[name], *[
                    np.where(np.isfinite(composition[ms][name]), composition[ms][name], globals_[ms][name])
                    for ms in EARLY_CLOCKS
                ]])
                cascade[name] = t, values
            for ms in CLOCKS:
                run_clock(study, source, data, test, cal, ms, globals_[ms], cascade, fold, gated, results, workpoints)
        print(f"{study.name}/{study.display_source}: joined and scored all source folds", flush=True)
    pd.DataFrame(workpoints).to_csv(output / "source-workpoints.csv", index=False)
    return pd.concat(results, ignore_index=True)


def early_choices(data, idx, ms, cascade, confidence_cut, gated):
    _, active, time = local_state(data, idx, ms)
    choices = {TRAINED: np.full(len(idx), np.nan), JOINT: time_limited(time, active)}
    if gated:
        choices[GATED] = time_limited(time, active & (data["exact"][idx] >= 3))
    t, scores = (part[idx] for part in cascade)
    choices[CONTROL] = cascade_choice(t, cascade_view(t, scores, ms), confidence_cut)
    return choices


def run_clock(study, source, data, test, cal, ms, final_scores, cascade, fold, gated, results, workpoints):
    src = study.source_queue
    labels = source.frame.label.iloc[cal].to_numpy()
    source_times, source_scores = (part[cal] for part in cascade[src])
    best_early = np.max(np.nan_to_num(cascade_view(source_times, source_scores, ms), nan=-np.inf), axis=1)
    for alpha in (None, *FPR_TARGETS):
        # At historical final workpoints the ordinary cascade spends 5% at its
        # early exits. The stricter comparisons calibrate the whole path.
        early_fraction = .05 if alpha is None else alpha / 2
        confidence_cut, _, _ = cap_cut(best_early, labels, np.zeros(len(cal), dtype=bool), early_fraction)
        proposals = early_choices(data[src], cal, ms, cascade[src], confidence_cut, gated)
        profile = "as-frozen" if alpha is None else f"source-FPR-{alpha:.0%}"
        for method, early in proposals.items():
            if alpha is None and method != CONTROL:
                continue
            if alpha is None:
                cut, limit, used = 3., None, int(np.sum((labels == 0) & np.isfinite(early)))
                score = data[src]["fixed"][cal, CLOCKS.index(ms)]
            else:
                score = final_scores[src][cal]
                cut, limit, used = cap_cut(score, labels, np.isfinite(early), alpha)
            feasible = not np.isnan(cut)
            source_fp = int(np.sum((labels == 0) & (np.isfinite(early) | (np.isfinite(score) & (score >= cut)))))
            if alpha is not None and feasible and source_fp > limit:
                raise ValueError("A calibrated policy exceeded its source false-positive budget")
            workpoints.append(dict(study=study.name, source=study.display_source, budget_ms=ms, fold=fold,
                                   method=method, profile=profile, source_cal_hash=signature(source, cal),
                                   sample_pure=int(np.sum(labels == 0)), sample_top=int(np.sum(labels == 1)),
                                   max_false_positives=limit, early_false_positives=used, union_false_positives=source_fp,
                                   confidence_cut=confidence_cut if method == CONTROL else np.nan, final_cut=cut,
                                   feasible=feasible))
            for target, name, frame, idx in test:
                if not len(idx):
                    continue
                target_score = data[name]["fixed"][idx, CLOCKS.index(ms)] if alpha is None else final_scores[name][idx]
                best = early_choices(data[name], idx, ms, cascade[name], confidence_cut, gated)[method]
                policy = fixed_choice(target_score, cut, ms)
                if method != TRAINED:
                    policy = policy.with_early_top(best)
                if not feasible:
                    policy = Choice(*(np.full(len(idx), np.nan) for _ in range(3)))
                add_trial(results, frame, (study.name, study.display_source, target), ms, method, profile,
                          policy, feasible)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("behavior", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    started = utc_now()
    queues, data, inputs = accepted_data(args.prior, args.behavior)
    archive = Archive(args.prior)
    args.output.mkdir()
    gated = evidence_overlap(queues, data, archive, args.output)
    print(f"Complementarity table complete. Tested gate: {gated}", flush=True)
    decisions = run_control(queues, data, archive, args.output, gated)
    decisions.to_csv(args.output / "policy-decisions.csv.gz", index=False)
    policy_tables(decisions, args.output)
    write_json(args.output / "receipt.json", dict(
        status="complete", started_utc=started, finished_utc=utc_now(), clock_ms=CLOCKS, seed=13,
        cluster_bootstraps=2000, fpr_caps=FPR_TARGETS, confirmation_tested=gated,
        anchors={key: len(queue.frame) for key, queue in queues.items()},
        previous_studies=[args.prior.name, args.behavior.name], methods=sorted(decisions.method.unique().tolist()),
        source_sha256=file_digest(Path(__file__)),
        inputs_sha256={str(path): file_digest(path) for path in [*inputs, *archive.files]},
        files_sha256={path.name: file_digest(path) for path in args.output.iterdir()},
    ))


if __name__ == "__main__":
    main()
