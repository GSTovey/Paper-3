#!/usr/bin/env python3
"""Compare bounded behavior readouts with groupwise, source-only fits."""

import argparse
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd

from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json, write_records
from paper3_direction_a_mechanism_data import CONFIGURATIONS, matched_blocks
from paper3_direction_a_refinement_features import Matrix
from paper3_torclue_behavioral_evidence import complete, diagnostic_ber
from paper3_torclue_local_evaluate import W1_CARRIERS, describe, stable_identity
from paper3_torclue_restricted_features import BINS, DIAGNOSTIC, LOCAL, MAIN, PERTURBATIONS
from paper3_torclue_scientific_controls import compare, observation_weights, verified
from paper3_unified_recognition import LGB_PARAMS, ROUNDS, fit_artifact, predictor, select_matrix, source_workpoint
from paper3_w4m_structure_events import file_digest


LOADS = ("W1", "W2", "W4m")
PHASES = {"E", "M", "L"}
INTERESTING_DURATIONS = {2, 5, 6, 8, 10}
SPECS = MAIN | DIAGNOSTIC | LOCAL | {"R1b-V3": MAIN["R1b"]}
NO_CONTEXT = {"transport": None, "anchor_s": None}
ID = ("sample_id", "attempt", "pair", "site", "fold", "carrier", "region", "workload", "phase", "task", "start_s",
      "budget_s", "duration_s", "window_state", "sha256")
PRIMARY = tuple(MAIN)
TRANSFER = (*PRIMARY, "R1c", "S")


@dataclass
class Queue:
    rows: list
    frame: pd.DataFrame
    source: np.ndarray


def bind_labels(rows, receipt, workload):
    """Bind frozen labels outside the feature ledger using exact scored view identities."""
    roster = {r["sample_id"]: r for r in rows}
    filename = "features.jsonl.gz" if workload == "C1" else "windows.jsonl.gz"
    field = "task_id" if workload == "C1" else "sample_id"
    seen = set()
    for source, digest in receipt["input_sha256"].items():
        path = Path(source)
        if path.name != filename:
            continue
        if file_digest(path) != digest:
            raise ValueError("Frozen label provenance differs from the replay input")
        for original in records(path):
            sample_id = original[field]
            if sample_id not in roster:
                continue
            r = roster[sample_id]
            if (sample_id in seen or original["condition"] not in {"top", "pure"}
                    or any(r[key] != original[key] for key in ("attempt", "pair", "site", "fold", "carrier", "sha256"))):
                raise ValueError("A replayed observation has conflicting frozen label provenance")
            seen.add(sample_id)
            r["condition"] = original["condition"]
    if seen != roster.keys():
        raise ValueError("Some replayed views lack frozen class labels")


def load_queue(path, workload):
    source, = verified(path, ("observations.jsonl.gz",))
    rows = list(records(source))
    bind_labels(rows, read_json(path / "receipt.json"), workload)
    frame = pd.DataFrame([{key: r[key] for key in ID} | {"label": int(r["condition"] == "top")} for r in rows])
    values = np.array([r["counts"] for r in rows])
    frame[["up_events", "down_events", "connections"]] = values[:, 2:5]
    frame["full_parent_budget"] = [r.get("full_parent_budget", False) for r in rows]
    frame["relative_joint_support"] = [all(r["values"][k] is not None for k in MAIN["R4"]) for r in rows]
    if set(frame.workload) != {workload} or frame.sample_id.duplicated().any():
        raise ValueError("Replayed cohort has conflicting workload or sample identities")
    for key,value in (("site", "fold"), ("pair", "fold"), ("sha256", "attempt")):
        if frame.groupby(key)[value].nunique().max() != 1:
            raise ValueError("Replayed rows cross frozen identity roles")
    allowed = (frame.phase == "E") & (frame.start_s + frame.duration_s <= 10)
    return Queue(rows, frame, allowed.to_numpy()), source


def for_method(q, method, perturbation=None):
    layout = SPECS[method]
    if perturbation:
        source = [r.get("perturbations", {}).get(perturbation, {}) for r in q.rows]
    else:
        source = [r.get("local", {}) if method in LOCAL else r["values"] for r in q.rows]
    v = np.asarray([[values.get(k, np.nan) for k in layout] for values in source], dtype=float)
    allowed = np.isfinite(v).all(axis=1)
    if method == "R1b-matched-R4":
        allowed &= np.asarray([all(values.get(k) is not None for k in MAIN["R4"]) for values in source])
    if method in LOCAL and method != "S-local":
        allowed &= q.frame.full_parent_budget.to_numpy()
    if method in MAIN or (method in LOCAL and method != "S-local") or method == "R1b-V3":
        if np.any((v[allowed] < 0) | (v[allowed] >= BINS)):
            raise ValueError("A main model received an unbounded input")
    return Matrix(v, np.ones_like(v, dtype=bool), layout), allowed


def roles(q, source_rows, fold):
    s = q.frame.fold.to_numpy()
    validation = (fold + 1) % 5
    return np.flatnonzero(source_rows & (s != fold) & (s != validation)), np.flatnonzero(source_rows & (s == validation))


def site_check(train, valid, test, source, target):
    sites = [set(q.frame.iloc[ix].site) for q, ix in ((source, train), (source, valid), (target, test))]
    if any(a & b for a, b in combinations(sites, 2)):
        raise ValueError("Source training, source validation, or target sites overlap")


def learn(q, feature, indices, validation, head):
    m, available = feature
    fit, cal = indices[available[indices]], validation[available[validation]]
    y = q.frame.label.to_numpy()
    result = dict(fit_windows=len(fit), validation_windows=len(cal), fit_top=int(y[fit].sum()),
                  validation_top=int(y[cal].sum()), fit_visits=q.frame.iloc[fit].attempt.nunique(),
                  validation_visits=q.frame.iloc[cal].attempt.nunique(), fit_hash=stable_identity(q.rows, fit),
                  validation_hash=stable_identity(q.rows, cal))
    if len(set(y[fit])) != 2 or len(set(y[cal])) != 2:
        return result | dict(parameters=None, threshold=None, status="source_support_lacks_two_classes")
    sw = observation_weights(q.rows, fit)
    vw = observation_weights(q.rows, cal)
    parameters = fit_artifact(select_matrix(m, fit), [NO_CONTEXT] * len(fit), y[fit], sw, head)
    if parameters["levels"]:
        raise ValueError("A condition entered the behavior classifier")
    scores = predictor(parameters)(select_matrix(m, cal), [NO_CONTEXT] * len(cal))["score"]
    threshold, ber = source_workpoint(scores, y[cal], vw)
    return result | dict(parameters=parameters, threshold=threshold, status="fit", validation_ber=ber)


def score(q, feature, test, model, method, head, **condition):
    m, available = feature
    use = test[available[test]]
    values, decision = np.full(len(q.frame), np.nan), np.full(len(q.frame), np.nan)
    cut = model["threshold"]
    if len(use) and model["parameters"] is not None:
        result = predictor(model["parameters"])(select_matrix(m, use), [NO_CONTEXT] * len(use))["score"]
        if not np.isfinite(result).all():
            raise ValueError("A supported row produced an invalid score")
        values[use], decision[use] = result, result >= cut
    return q.frame.iloc[test].assign(method=method, head=head, **condition, support=available[test],
                                     score=values[test], prediction=decision[test], threshold=cut)


def w4m_test(q):
    f = q.frame
    return ((f.task != "augment") & f.budget_s.isin(INTERESTING_DURATIONS)).to_numpy()


def folds_for_queues(queues):
    sites, physical = {}, {}
    for q in queues.values():
        for row in q.frame[["site", "fold", "sha256", "attempt"]].drop_duplicates().itertuples(index=False):
            if sites.setdefault(row.site, row.fold) != row.fold or physical.setdefault(row.sha256, (row.attempt, row.fold)) != (row.attempt, row.fold):
                raise ValueError("A site or underlying capture crosses workload-specific fold roles")


class Evaluation:
    def __init__(self, queues, methods):
        self.queues = queues
        self.features = {key: {name: for_method(q, name) for name in methods} for key, q in queues.items()}
        self.predictions, self.models = [], []

    def task(self, study, source_id, source_label, selection, targets, heads, transfer_arm=""):
        q = self.queues[source_id]
        for fold in range(5):
            fit, valid = roles(q, selection, fold)
            panels = []
            for target_id, target_label, mask in targets:
                target = self.queues[target_id]
                test = np.flatnonzero(mask & (target.frame.fold.to_numpy() == fold))
                site_check(fit, valid, test, q, target)
                panels.append((target_id, target_label, test))
            for name, head in heads:
                model = learn(q, self.features[source_id][name], fit, valid, head)
                row = dict(model, method=name, head=head, study=study, source=source_label, source_fold=fold, intervention=transfer_arm)
                self.models.append(row)
                for target_id, target_label, test in panels:
                    if not len(test):
                        continue
                    other = self.queues[target_id]
                    self.predictions.append(score(other, self.features[target_id][name], test, row, name, head,
                        study=study, source=source_label, target=target_label, intervention=transfer_arm))
            print(f"{study} {source_label}/{transfer_arm} fold {fold + 1}/5", flush=True)


def heads(names, lr=()):
    return [(name, "lightgbm") for name in names] + [(name, "logistic") for name in lr]


def observational(work, args):
    q = work.queues["W4m"]
    work.task("observation", "W4m", "W4m", q.source, [("W4m", "W4m", w4m_test(q))],
              heads((*PRIMARY, *DIAGNOSTIC), PRIMARY))
    selected = (q.frame.phase.isin({"M", "L"}) & (q.frame.budget_s == 5) & (q.frame.task == "fixed")).to_numpy()
    bank = {(r["method"], r["source_fold"]): r for r in work.models if r["head"] == "lightgbm"}
    for variation in PERTURBATIONS:
        for name in ("R1a", "R1b", "R2", "R3", "R4"):
            feature = for_method(q, name, variation)
            for fold in range(5):
                indices = np.flatnonzero(selected & (q.frame.fold.to_numpy() == fold))
                work.predictions.append(score(q, feature, indices, bank[name, fold], name, "lightgbm", study="perturbed",
                                              source="W4m", target="W4m", intervention=variation))


def conditional(work, args):
    if args.experiment == "load":
        folds_for_queues(work.queues)
        targets = []
        for load, q in work.queues.items():
            f = q.frame
            target = ((f.phase == "E") & (f.budget_s == 5) & (f.task == "fixed") & f.carrier.isin(W1_CARRIERS)).to_numpy()
            targets.append((load, load, target))
        for load, q in work.queues.items():
            work.task("workload", load, load, q.source & q.frame.carrier.isin(W1_CARRIERS).to_numpy(), targets,
                      heads(TRANSFER, ("R1a", "R1b")))
    elif args.experiment == "carrier":
        q = work.queues["W4m"]
        for held in sorted(set(q.frame.carrier)):
            target = q.frame.carrier.eq(held).to_numpy()
            scoring = w4m_test(q) & target & (q.frame.budget_s.to_numpy() == 5)
            work.task("carrier", "W4m", held, q.source & ~target, [("W4m", held, scoring)], heads(TRANSFER))
    else:
        q = work.queues["C1"]
        for source, intervention in CONFIGURATIONS:
            blocks = matched_blocks(q.rows, source, intervention)
            identities = {r["task_id"] for block in blocks for r in block}
            selected = q.frame.sample_id.isin(identities).to_numpy()
            arms = [("C1", a, selected & q.frame.carrier.eq(a).to_numpy()) for a in (source, intervention)]
            work.task("C1", "C1", source, arms[0][2], arms, heads(TRANSFER), transfer_arm=intervention)


def local_eval(work, args):
    q = work.queues["W4m"]
    parents = (q.frame.budget_s.to_numpy() == 10) & w4m_test(q)
    tasks = [("local", "W4m", "W4m", np.ones(len(q.frame), bool), [("W4m", "W4m", parents)])]
    for held in sorted(set(q.frame.carrier)):
        mask = q.frame.carrier.eq(held).to_numpy()
        tasks.append(("local-carrier", "W4m", held, ~mask, [("W4m", held, parents & mask)]))
    folds_for_queues(work.queues)
    load_targets = []
    for target, other in work.queues.items():
        f = other.frame
        take = ((f.phase == "E") & (f.budget_s == 10) & f.task.isin({"fixed", "regression"}) & f.carrier.isin(W1_CARRIERS)).to_numpy()
        load_targets.append((target, target, take))
    for source, other in work.queues.items():
        tasks.append(("local-workload", source, source, other.frame.carrier.isin(W1_CARRIERS).to_numpy(), load_targets))
    for study, source, label, mask, targets in tasks:
        source_queue = work.queues[source]
        both_slots = work.features[source]["L3"][1]
        early_parent = source_queue.source & (source_queue.frame.budget_s.to_numpy() == 10) & mask
        work.task(study, source, label, early_parent & both_slots, targets, heads(n for n in LOCAL if n != "S-local"))
        work.task(study, source, label, early_parent, targets, heads(("S-local",)))
        work.task(study, source, label, source_queue.source & mask, targets, heads(("R1b-V3",)))


def scopes(cell):
    bi = (cell.up_events > 0) & (cell.down_events > 0)
    both = complete(cell[cell.connections == 1])
    matched = complete(cell)
    equal = matched.groupby(["pair", "start_s"])[["up_events", "down_events"]].transform("nunique").eq(1).all(axis=1)
    both_equal = matched.loc[equal]
    subset = {"all": cell, "full_budget": cell[cell.window_state.isin({"full_budget", "original_frozen", "complete_target_lifetime"})],
              "both_one": both, "paired_bidir": complete(cell[bi]), "both_one_bidir": complete(both[(both.up_events > 0) & (both.down_events > 0)]),
              "equal_direction_counts": both_equal, "both_one_equal_counts": complete(both_equal[both_equal.connections == 1]),
              "R4_observable": cell[cell.relative_joint_support]}
    return subset


def covered_metrics(frame):
    scored = frame[frame.prediction.notna()].copy()
    if len(scored):
        scored["prediction"] = scored.prediction.astype(int)
        values = describe(scored)
        values["target_diagnostic_ber"] = diagnostic_ber(scored)
    else:
        values = dict(observations=0, sites=0, pure=0, top=0, paired=0, tp=0, tn=0, fp=0, fn=0)
    n0, n1 = int((frame.label == 0).sum()), int((frame.label == 1).sum())
    coverage = len(scored) / len(frame) if len(frame) else np.nan
    c0, c1 = (values["pure"] / n0 if n0 else np.nan, values["top"] / n1 if n1 else np.nan)
    lower = .5 * (values["fp"] / n0 + values["fn"] / n1) if n0 and n1 else np.nan
    return dict(**values, eligible_total=len(frame), eligible_top=n1, eligible_pure=n0, mathematically_supported=int(frame.support.sum()),
                unavailable_total=len(frame) - len(scored), coverage=coverage, coverage_pure=c0, coverage_top=c1,
                full_ber_best=lower, full_ber_worst=lower + .5 * (2 - c0 - c1))


def same_scoring_ids(frame, methods):
    ids = [set(frame[(frame.method == method) & frame.prediction.notna()].sample_id) for method in methods]
    return set.intersection(*ids)


def contrast(before, after, study, support, phase, budget):
    if not before.empty and any(before.groupby("fold").label.nunique() == 2) and len(before) == len(after):
        try:
            return compare(before.assign(prediction=before.prediction.astype(int)), after.assign(prediction=after.prediction.astype(int)),
                           study, support, phase, budget)
        except ValueError as error:
            if "comparison lost" in str(error):
                raise
            if not (before.label.nunique() == 2 and after.label.nunique() == 2):
                return None
            raise
    return None


def historical_predictions(args, predictions):
    if args.experiment not in {"observation", "load", "carrier"}:
        return pd.DataFrame(), []
    source = args.prior
    candidates = {"observation": {"minimal": {"F8": "U0", "F3": "U1", "F0": "U2", "F7": "D3"},
                                  "relative": {"P2": "U3"}},
                  "load": {"stability": {"F3": "U1", "F7": "D3"}, "relative": {"P2": "U3"},
                           "relative-components": {"P2-bidirectional": "historical-dual"}},
                  "carrier": {"stability": {"F3": "U1", "F7": "D3"}, "relative": {"P2": "U3"}}}[args.experiment]
    result, files = [], []
    study = {"observation": "observation", "load": "workload", "carrier": "carrier"}[args.experiment]
    target_key = ["study", "source", "target", "sample_id"]
    base = predictions[predictions.study.eq(study)].drop_duplicates(target_key).drop(columns=[
        "method", "head", "score", "prediction", "threshold", "support"])
    for experiment, aliases in candidates.items():
        path, = verified(source / experiment, ("predictions.csv.gz",))
        files.append(path)
        f = pd.read_csv(path, float_precision="round_trip")
        if "family" in f:
            f = f[f.family.eq(study)].rename(columns={"train_condition": "source", "target_condition": "target"})
        else:
            f = f.assign(source="W4m", target="W4m")
        f = f[f.method.isin(aliases)].assign(study=study)
        saved = f[[*target_key, "label", "fold", "method", "score", "prediction", "threshold"]]
        matched = saved.merge(base, on=target_key, suffixes=("_historical", ""), validate="many_to_one")
        if not matched[["label_historical", "fold_historical"]].set_axis(["label", "fold"], axis=1).equals(matched[["label", "fold"]]):
            raise ValueError("A historical reference changed its held-out population labels")
        result.append(matched.drop(columns=["label_historical", "fold_historical"]).assign(
            method=lambda r: r.method.map(aliases), head="archive", support=True))
    return pd.concat(result, ignore_index=True), files


def build_tables(predictions):
    core, differences = [], []
    group = ["study", "source", "target", "intervention", "phase", "budget_s"]
    for key, frame in predictions.groupby(group):
        meta = dict(zip(group, key, strict=True))
        branches = {(name, head): f for (name, head), f in frame.groupby(["method", "head"])}
        for (name, head), f in branches.items():
            for k, part in scopes(f).items():
                if k == "R4_observable" and name not in {"R1b", "R4", "R1b-matched-R4", "U1", "U3"}:
                    continue
                core.append(dict(**meta, method=name, head=head, scope=k, **covered_metrics(part)))
        if meta["budget_s"] != 5 and not (meta["study"].startswith("local") or meta["study"] == "C1"):
            continue
        if meta["study"].startswith("local"):
            specs = [("L0", "L1"), ("L0", "L2"), ("L0", "L3"), ("L0", "L4"), ("L0", "R1b-V3"), ("L3", "L4")]
        else:
            specs = [("R1a", "R1b"), ("R1b-matched-R4", "R4"), ("U1", "R1b"), ("U3", "R1b")]
        for before, after in specs:
            x, y = [branches.get((name, "lightgbm"), branches.get((name, "archive"))) for name in (before, after)]
            if x is None or y is None:
                continue
            common = set(x[x.prediction.notna()].sample_id) & set(y[y.prediction.notna()].sample_id)
            if meta["study"].startswith("local"):
                common &= same_scoring_ids(frame, ("L0", "L1", "L2", "L3", "L4", "R1b-V3"))
            left, right = (part[part.sample_id.isin(common)] for part in (x, y))
            for scope in ("all", "both_one"):
                a, b = scopes(left)[scope], scopes(right)[scope]
                if len(a):
                    for name, f in ((before, a), (after, b)):
                        core.append(dict(**meta, method=name, head="common", scope=scope, matched_with=after if name == before else before,
                                         **covered_metrics(f)))
                    result = contrast(a, b, meta["study"], scope, meta["phase"], meta["budget_s"])
                    if result:
                        differences.append(dict(**meta, **{n: value for n, value in result.items() if n not in meta}))
    return core, differences


def write_results(destination, args, started, inputs, tables, models):
    destination.mkdir(parents=True, exist_ok=False)
    for name, data in tables.items():
        pd.DataFrame(data).to_csv(destination / name, index=False)
    if models:
        write_records(destination / "models.jsonl.gz", models)
    write_json(destination / "receipt.json", dict(status="complete", started_utc=started, finished_utc=utc_now(),
        python=sys.version, lightgbm=lgb.__version__, numpy=np.__version__, source_sha256=file_digest(Path(sys.argv[0]).resolve()),
        writer_sha256=file_digest(Path(__file__)), files_sha256={p.name: file_digest(p) for p in destination.iterdir()},
        input_sha256={str(p): file_digest(p) for p in inputs}, source_roles="test k, validation k+1 modulo 5, remaining fit",
        bootstrap=dict(seed=13, replicates=2000, unit="paired site"), lightgbm_params=LGB_PARAMS, lightgbm_rounds=ROUNDS,
        source_weights="eligible V3 or parents, each included visit weight 1", fitted_models=sum(m["status"] == "fit" for m in models),
        skipped_fits=sum(m["status"] != "fit" for m in models), argv={k: str(v) for k, v in vars(args).items()}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("experiment", choices=("observation", "load", "carrier", "C1", "local"))
    p.add_argument("output", type=Path)
    p.add_argument("--run-root", required=True, type=Path)
    p.add_argument("--prior", required=True, type=Path)
    args = p.parse_args()
    if args.output.exists():
        p.error("Choose a fresh evaluation directory")
    started = utc_now()
    names = LOADS if args.experiment in {"load", "local"} else ("C1",) if args.experiment == "C1" else ("W4m",)
    loaded = {name: load_queue(args.run_root / f"data-{name}", name) for name in names}
    queues = {key: value[0] for key, value in loaded.items()}
    features = (*LOCAL, "R1b-V3") if args.experiment == "local" else tuple(MAIN | DIAGNOSTIC)
    work = Evaluation(queues, features)
    if args.experiment == "observation":
        observational(work, args)
    elif args.experiment == "local":
        local_eval(work, args)
    else:
        conditional(work, args)
    predictions = pd.concat(work.predictions, ignore_index=True)
    history, prior_files = historical_predictions(args, predictions)
    if not history.empty:
        predictions = pd.concat([predictions, history], ignore_index=True)
    if predictions.duplicated(["study", "source", "target", "intervention", "sample_id", "method", "head"]).any():
        raise ValueError("Duplicated fold-out score rows")
    metrics, contrasts = build_tables(predictions)
    write_results(args.output, args, started, [*(value[1] for value in loaded.values()), *prior_files], {
        "predictions.csv.gz": predictions, "metrics.csv": metrics, "contrasts.csv": contrasts,
        "source-fits.csv": [{k: value for k, value in r.items() if k != "parameters"} for r in work.models],
    }, work.models)


if __name__ == "__main__":
    main()
