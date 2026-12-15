#!/usr/bin/env python3
"""Compare restricted behavior-unit representations on frozen sites and conditions."""

import argparse
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_direction_a_mechanism_data import CONFIGURATIONS, matched_blocks
from paper3_direction_a_refinement_features import Matrix
from paper3_torclue_behavior_units import KS, POSITIONS, VALID_ACTIVITY, observed_units, ratio_bin
from paper3_torclue_local_evaluate import W1_CARRIERS, cluster_delta, describe
from paper3_unified_recognition import (
    LGB_PARAMS, ROUNDS, SHARED_L2, fit_artifact, predictor, select_matrix, source_workpoint,
)
from paper3_w4m_structure_events import file_digest


LOADS = ("W1", "W2", "W4m")
HEADS = ("logistic", "lightgbm")
PERMUTATION_SEED = 20261203
NO_CONTEXT = {"transport": None, "anchor_s": None}
IDENTITY = ("sample_id", "attempt", "pair", "site", "fold", "label", "position", "start_s", "block", "sha256")
CELL = ["study", "source", "target", "comparison", "cap", "k", "direction", "head", "position"]


@dataclass
class Queue:
    rows: list
    frame: pd.DataFrame
    file: Path


@dataclass
class Task:
    study: str
    source: str
    queue: str
    train: np.ndarray
    targets: list
    caps: tuple
    direction: int = 0
    ks: tuple = KS
    heads: tuple = HEADS
    comparison: str = ""


def load(run, name):
    directory = run / f"stage1-{name}"
    path = directory / "observations.jsonl.gz"
    receipt = read_json(directory / "receipt.json")
    if receipt["status"] != "complete" or receipt["files_sha256"][path.name] != file_digest(path):
        raise ValueError("Stage 2 requires a complete, verified observation ledger")
    rows = list(records(path))
    frame = pd.DataFrame([
        {key: r[key] for key in ("attempt", "pair", "site", "fold", "carrier", "position", "block", "sha256")}
        | dict(sample_id=f"{name}/{r['attempt']}/{r['position']}", label=int(r["condition"] == "top"),
               start_s=POSITIONS.get(r["position"], int(r["position"][2:]) if r["position"].startswith("AP") else 0))
        for r in rows
    ])
    if any(r["condition"] not in {"pure", "top"} for r in rows):
        raise ValueError("An evaluation label lies outside the accepted two classes")
    if frame.sample_id.duplicated().any() or any(frame.groupby(key).fold.nunique().max() != 1 for key in ("site", "pair", "sha256")):
        raise ValueError("An accepted identifier crosses frozen site folds")
    return Queue(rows, frame, path)


def tasks(queues):
    f = queues["W4m"].frame
    positions = f.position.isin(POSITIONS).to_numpy()
    e = f.position.eq("E").to_numpy()
    yield Task("site", "W4m-E", "W4m", e, [("W4m", "W4m", positions)], (5, 10, 20))
    yield Task("site", "W4m-mixed", "W4m", positions, [("W4m", "W4m", positions)], (5, 10, 20))
    yield Task("orientation", "W4m-mixed", "W4m", positions, [("W4m", "W4m", positions)], (10,),
               direction=1, ks=(1, 2), heads=("logistic",))
    app = f.position.str.startswith("AP").to_numpy()
    yield Task("application", "W4m-mixed", "W4m", positions,
               [("W4m", "W4m", app | f.position.isin({"E", "M", "L"}).to_numpy())], (5,), ks=(1, 2))
    for held in sorted(f.carrier.unique()):
        here = f.carrier.eq(held).to_numpy()
        yield Task("carrier", "W4m-exclude-" + held, "W4m", positions & ~here,
                   [(held, "W4m", positions & here)], (10,))
    shared = {k: (queues[k].frame.position.eq("E") & queues[k].frame.carrier.isin(W1_CARRIERS)).to_numpy()
              for k in LOADS}
    for source in LOADS:
        yield Task("workload", source, source, shared[source],
                   [(target, target, shared[target]) for target in LOADS], (5, 10))
    c1 = queues["C1"]
    for source, intervention in CONFIGURATIONS:
        blocks = {r["block"] for items in matched_blocks(c1.rows, source, intervention) for r in items}
        accepted = c1.frame.block.isin(blocks).to_numpy()
        s = accepted & c1.frame.carrier.eq(source).to_numpy()
        t = accepted & c1.frame.carrier.eq(intervention).to_numpy()
        yield Task("configuration", source, "C1", s, [(source, "C1", s), (intervention, "C1", t)],
                   (0, 5), comparison=intervention)


def shuffled(values, identity):
    seed = sha256(f"{PERMUTATION_SEED}/{identity}".encode()).digest()
    return np.random.default_rng(int.from_bytes(seed[:8], "big")).permutation(values)


def design(queue, cap, k, direction, peak=False):
    structured = "B2" if k == 1 else "B4"
    methods = {
        "B0": 1, "B0-frozen": 1, "B1": 1, "B3": 1, structured: k,
        "B-time": 1, "B-time-connection": 1, "B0-unit-cohort": 1,
    }
    if k > 1:
        methods.update({"B5": k, "B-sorted": k})
    if peak:
        methods = {"B-max": 1}
    n = len(queue.rows)
    x = {m: np.zeros((n, width), dtype=float) for m, width in methods.items()}
    delays = {m: np.full(n, np.nan) for m in methods}
    verified = np.zeros(n, dtype=bool)
    observable = np.zeros(n, dtype=bool)
    for i, r in enumerate(queue.rows):
        if r["status"] != "available_capture":
            continue
        fixed = r["fixed"][str(cap)]
        span = fixed["span"]
        verified[i] = r["activity"][str(cap)] in VALID_ACTIVITY
        unit = observed_units(r, direction)
        record = unit["k"].get(str(k))
        # A visit-wide label is used for evaluation only. The endpoint must confirm within the cap.
        reached = record is not None and unit["ready"][k - 1] < span
        observable[i] = reached
        if peak:
            if reached:
                x["B-max"][i] = [max(record["bins"])]
                delays["B-max"][i] = unit["ready"][k - 1] / 10**9
            continue
        fixed_bin = ratio_bin(fixed["counts"])
        fixed_full = not cap or span == cap * 10**9 or r["natural_end"]
        budget_event = r["event_budget"].get(str(k))
        values = {}
        if fixed_full and fixed_bin is not None:
            values["B0"] = values["B0-frozen"] = ([fixed_bin], span)
        if budget_event and budget_event["ready"] < span:
            code = ratio_bin(budget_event["counts"])
            if code is not None:
                values["B1"] = ([code], budget_event["ready"])
        if reached:
            wait = unit["ready"][k - 1]
            if record["counts"] != list(map(sum, zip(*record["units"], strict=True))) or not record["event_sha256"]:
                raise ValueError("The same-event comparison lost its original event membership")
            values["B3"] = ([ratio_bin(record["counts"])], wait)
            values[structured] = (record["bins"], wait)
            values["B-time"] = ([ratio_bin(record["equal_time"])], wait)
            values["B-time-connection"] = ([ratio_bin(record["equal_time_connection"])], wait)
            if fixed_full and fixed_bin is not None:
                values["B0-unit-cohort"] = ([fixed_bin], span)
            if k > 1:
                values["B5"] = (shuffled(record["bins"], queue.frame.sample_id.iat[i]), wait)
                values["B-sorted"] = (sorted(record["bins"]), wait)
        for method, (vector, delay) in values.items():
            x[method][i] = vector
            delays[method][i] = delay / 10**9
    matrices = {m: Matrix(a, np.ones(a.shape, dtype=bool), tuple(f"r{j}" for j in range(a.shape[1])))
                for m, a in x.items()}
    same = ["B3", structured, "B-time", "B-time-connection"] + (["B5", "B-sorted"] if k > 1 else [])
    if not peak and any(not np.array_equal(delays[m], delays[structured], equal_nan=True) for m in same):
        raise ValueError("Same-event and equal-time comparisons have different availability")
    return matrices, delays, verified, observable


def weights(queue, indices):
    attempts = queue.frame.attempt.iloc[indices]
    return (1. / attempts.map(attempts.value_counts())).to_numpy()


def signature(queue, indices):
    ids = sorted(queue.frame.sample_id.iloc[indices])
    return sha256("\n".join(ids).encode()).hexdigest()


def fit(queue, matrix, usable, train, cal, head):
    train, cal = train[usable[train]], cal[usable[cal]]
    y = queue.frame.label.to_numpy()
    status = dict(
        fit=len(train), cal=len(cal), fit_pure=int((y[train] == 0).sum()), cal_pure=int((y[cal] == 0).sum()),
        fit_hash=signature(queue, train), cal_hash=signature(queue, cal), fitted=False,
    )
    if len(np.unique(y[train])) < 2 or len(np.unique(y[cal])) < 2:
        return None, np.nan, status
    model = fit_artifact(select_matrix(matrix, train), [NO_CONTEXT] * len(train), y[train], weights(queue, train), head)
    if model["levels"]:
        raise ValueError("A metadata feature entered the behavior classifier")
    score = predictor(model)
    v = score(select_matrix(matrix, cal), [NO_CONTEXT] * len(cal))["score"]
    threshold, ber = source_workpoint(v, y[cal], weights(queue, cal))
    return score, threshold, status | dict(fitted=True, threshold=threshold, validation_ber=ber)


def call(score, matrix, delays, indices, threshold):
    use = np.isfinite(delays[indices])
    values = np.full(len(indices), np.nan)
    if score is not None and use.any():
        ii = indices[use]
        values[use] = score(select_matrix(matrix, ii), [NO_CONTEXT] * len(ii))["score"]
    decision = np.where(np.isfinite(values), (values >= threshold).astype(float), np.nan)
    return values, decision, delays[indices]


def evaluate(queues, selected, mode):
    bank, out, fits = {}, [], []
    for task in tasks(queues):
        if selected and (task.study, task.source) != ("site", "W4m-E"):
            continue
        if mode in ("earliest", "peak"):
            if task.study == "orientation":
                continue
            task = replace(task, direction=-1)
        if mode == "peak":
            caps = (0,) if task.study == "configuration" else task.caps
            task = replace(task, caps=caps, ks=(2,))
        source = queues[task.queue]
        s_fold = source.frame.fold.to_numpy()
        for cap in task.caps[:1] if selected else task.caps:
            for k in task.ks[:1] if selected else task.ks:
                for name in {task.queue, *(q for _, q, _ in task.targets)}:
                    key = (name, cap, k, task.direction)
                    if key not in bank:
                        bank[key] = design(queues[name], cap, k, task.direction, peak=mode == "peak")
                sx, sd, source_verified, _ = bank[task.queue, cap, k, task.direction]
                cell = dict(study=task.study, source=task.source, comparison=task.comparison,
                            cap=cap, k=k, direction=task.direction)
                for fold in range(5):
                    validation = (fold + 1) % 5
                    train = np.flatnonzero(task.train & (s_fold != fold) & (s_fold != validation))
                    cal = np.flatnonzero(task.train & (s_fold == validation))
                    tst = []
                    for name, q, mask in task.targets:
                        target = queues[q]
                        ii = np.flatnonzero(mask & target.frame.fold.eq(fold).to_numpy())
                        protected = [set(source.frame.iloc[j].site) for j in (train, cal)]
                        if any(s & set(target.frame.iloc[ii].site) for s in protected) or (
                            set(source.frame.iloc[np.r_[train, cal]].sha256) & set(target.frame.iloc[ii].sha256)
                        ):
                            raise ValueError("A target site or capture entered a source role")
                        tst.append((name, q, ii))
                    for head in task.heads:
                        for method in sx:
                            if method == "B0-frozen":
                                score, cut = lambda m, _: {"score": m.x[:, 0]}, 3
                            else:
                                available = np.isfinite(sd[method]) & source_verified
                                score, cut, status = fit(source, sx[method], available, train, cal, head)
                                fits.append(cell | dict(fold=fold, method=method, head=head) | status)
                            for name, q, ii in tst:
                                mx, ds, verified, observable = bank[q, cap, k, task.direction]
                                scores, decision, wait = call(score, mx[method], ds[method], ii, cut)
                                out.append(queues[q].frame.iloc[ii][list(IDENTITY)].assign(
                                    **cell, target=name, method=method, head=head, verified=verified[ii],
                                    unit_support=observable[ii], score=scores, prediction=decision, wait=wait,
                                ))
                print(f"{task.study}/{task.source} cap={cap} k={k} direction={task.direction}", flush=True)
    fits = pd.DataFrame(fits)
    shared = fits[fits.method.isin({"B3", "B2", "B4", "B5", "B-sorted", "B-time", "B-time-connection"})]
    groups = ["study", "source", "comparison", "cap", "k", "direction", "head", "fold"]
    if not shared.empty and (shared.groupby(groups)[["fit_hash", "cal_hash"]].nunique() != 1).any().any():
        raise ValueError("The matched methods used different source or validation identities")
    return pd.concat(out, ignore_index=True), fits


def points(part):
    if len(part):
        return describe(part.assign(prediction=part.prediction.astype(np.int8)))
    return dict(ber=np.nan, auroc=np.nan, macro_f1=np.nan, recall=np.nan, fpr=np.nan,
                paired_ordering=np.nan, observations=0, paired=0, sites=0,
                tn=0, fp=0, fn=0, tp=0, pure=0, top=0)


def summary(frame):
    valid = frame[frame.verified]
    scored = valid[valid.prediction.notna()]
    p = points(scored)
    pure = int((valid.label == 0).sum())
    top = int((valid.label == 1).sum())
    p_unobserved = (pure - p["pure"]) / pure if pure else np.nan
    t_unobserved = (top - p["top"]) / top if top else np.nan
    fpr = p["fp"] / pure if pure else np.nan
    tpr = p["tp"] / top if top else np.nan
    lower = .5 * (fpr + p["fn"] / top) if pure and top else np.nan
    return p | dict(
        candidates=len(frame), verified_pure=pure, verified_top=top,
        pure_coverage=1 - p_unobserved, top_coverage=1 - t_unobserved,
        abstentions=len(valid) - len(scored),
        coverage_pure_all=p["pure"] / max(1, int((frame.label == 0).sum())),
        coverage_top_all=p["top"] / max(1, int((frame.label == 1).sum())),
        support_pure=valid.loc[valid.label.eq(0), "wait"].notna().sum(),
        support_top=valid.loc[valid.label.eq(1), "wait"].notna().sum(),
        confirmed_fpr=fpr, confirmed_recall=tpr, best_budget_ber=lower,
        worst_budget_ber=lower + .5 * (p_unobserved + t_unobserved),
        wait_p50=scored.wait.median(), wait_p90=scored.wait.quantile(.9),
    )


def contrasts(groups, cell, peak=False):
    structured = "B-max" if peak else "B2" if cell["k"] == 1 else "B4"
    for before, after in (
        ("B0-frozen", structured), ("B0", "B1"), ("B0", structured), ("B0-unit-cohort", structured),
        ("B-time", "B3"), ("B-time", structured), ("B-time-connection", structured),
        ("B3", structured), ("B5", structured), ("B-sorted", structured), ("B4", "B-max"),
    ):
        if before not in groups or after not in groups:
            continue
        x, y = (groups[m].loc[groups[m].verified & groups[m].prediction.notna()].set_index("sample_id")
                for m in (before, after))
        intersection = x.index.intersection(y.index)
        xx, yy = x.loc[intersection].reset_index(), y.loc[intersection].reset_index()
        if not xx[list(IDENTITY)].equals(yy[list(IDENTITY)]):
            raise ValueError("A paired comparison lost common target identities")
        p, q = points(xx), points(yy)
        metrics = ("ber", "auroc", "macro_f1", "recall", "fpr", "paired_ordering")
        record = cell | dict(reference=before, method=after, observations=len(intersection),
                             sites=p["sites"], pure=p["pure"], top=p["top"], paired=p["paired"],
                             ref_wait_p50=xx.wait.median(), method_wait_p50=yy.wait.median())
        record.update({f"ref_{m}": p[m] for m in metrics})
        record.update({f"method_{m}": q[m] for m in metrics})
        record.update({f"delta_{m}": q[m] - p[m] for m in metrics})
        if (p["sites"] > 2 and p["pure"] and p["top"] and before in {"B3", "B5", "B0", "B-time"}
                and cell["position"] in {"E", "M", "L"}
                and ((cell["study"] in {"site", "configuration"} and cell["cap"] in {0, 10})
                     or (cell["study"] in {"carrier", "workload", "application"} and cell["k"] == 2))):
            record.update(cluster_delta(xx.assign(prediction=xx.prediction.astype(int)),
                                        yy.assign(prediction=yy.prediction.astype(int))))
        yield record


def report(predictions, output, candidates=None):
    metrics, deltas = [], []
    for values, frame in predictions.groupby(CELL, sort=True):
        tags = dict(zip(CELL, values, strict=True))
        groups = dict(tuple(frame.groupby("method")))
        for method, group in groups.items():
            if candidates is None or method in candidates:
                metrics.append(tags | dict(method=method) | summary(group))
        deltas.extend(contrasts(groups, tags, peak=candidates is not None))
    pd.DataFrame(metrics).to_csv(output / "metrics.csv", index=False)
    pd.DataFrame(deltas).to_csv(output / "contrasts.csv", index=False)

    interventions = []
    data = predictions[predictions.study.eq("configuration")]
    for source, intervention in CONFIGURATIONS:
        cell = data[data.source.eq(source) & data.comparison.eq(intervention)]
        for (cap, k, direction, head, method), group in cell.groupby(["cap", "k", "direction", "head", "method"]):
            if candidates is not None and method not in candidates:
                continue
            both = group[group.prediction.notna()].groupby("block").size()
            common = group[group.block.isin(both[both == 4].index)]
            before, after = (points(common[common.target.eq(a)]) for a in (source, intervention))
            interventions.append(dict(source=source, target=intervention, cap=cap, k=k, direction=direction,
                                      head=head, method=method, joint_blocks=len(common) // 4,
                                      baseline_ber=before["ber"], target_ber=after["ber"],
                                      delta_ber=after["ber"] - before["ber"],
                                      baseline_pair_order=before["paired_ordering"], target_pair_order=after["paired_ordering"]))
    pd.DataFrame(interventions).to_csv(output / "configuration-contrasts.csv", index=False)


def previous_peak_controls(previous, predictions, fits):
    receipt = read_json(previous / "receipt.json")
    files = [previous / n for n in ("predictions.csv.gz", "source-fits.csv")]
    if receipt["status"] != "complete" or any(file_digest(p) != receipt["files_sha256"][p.name] for p in files):
        raise ValueError("Peak control requires the completed earliest-unit comparison")
    prior_fits = pd.read_csv(files[1], keep_default_na=False)
    ref_fits = prior_fits[(prior_fits.k == 2) & prior_fits.method.eq("B4")]
    keys = ["study", "source", "comparison", "cap", "k", "direction", "head", "fold"]
    matched = fits.merge(ref_fits[keys + ["fit_hash", "cal_hash"]], on=keys, validate="one_to_one")
    if len(matched) != len(fits) or any(not matched[f"{key}_x"].equals(matched[f"{key}_y"])
                                        for key in ("fit_hash", "cal_hash")):
        raise ValueError("Peak and ordered controls used different training events")
    cells = predictions[CELL].drop_duplicates()
    prior = [predictions]
    for frame in pd.read_csv(files[0], chunksize=250000, keep_default_na=False, na_values=[""]):
        selected = frame[frame.k.eq(2) & frame.method.isin({"B0", "B0-frozen", "B3", "B4", "B-sorted", "B-time"})]
        frame = selected.assign(comparison=selected.comparison.fillna("")).merge(cells, on=CELL, validate="many_to_one")
        prior.append(frame)
    all_predictions = pd.concat(prior, ignore_index=True)
    match_on = [*CELL, "sample_id"]
    reference = all_predictions[all_predictions.method.eq("B4")]
    pair = predictions.merge(reference[match_on + ["wait", "verified"]], on=match_on, validate="one_to_one")
    if (len(pair) != len(predictions) or not pair.verified_x.equals(pair.verified_y)
            or not np.allclose(pair.wait_x, pair.wait_y, rtol=0, atol=1e-12, equal_nan=True)):
        raise ValueError("Peak and ordered controls differ in confirmation time or test support")
    return all_predictions, files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--mode", choices=("fixed", "earliest", "peak"), default="fixed")
    args = parser.parse_args()
    started = utc_now()
    queues = {name: load(args.run, name) for name in (*LOADS, "C1")}
    args.output.mkdir(parents=True, exist_ok=False)
    predictions, source = evaluate(queues, args.pilot, args.mode)
    source.to_csv(args.output / "source-fits.csv", index=False)
    predictions.to_csv(args.output / "predictions.csv.gz", index=False, compression="gzip")
    controls = []
    if args.mode == "peak":
        paired, controls = previous_peak_controls(args.run / "stage2-3-earliest", predictions, source)
        report(paired, args.output, candidates={"B-max"})
    else:
        report(predictions, args.output)
    write_json(args.output / "receipt.json", dict(
        status="pilot" if args.pilot else "complete", started_utc=started, finished_utc=utc_now(),
        permutation_seed=PERMUTATION_SEED, lgb_rounds=ROUNDS, lgb_parameters=LGB_PARAMS, lightgbm=lgb.__version__,
        lr_l2=SHARED_L2, fit_role="test fold j, validation (j+1)%5, fit remaining sites",
        source_sha256=file_digest(Path(__file__)), prediction_rows=len(predictions), source_fit_rows=len(source),
        argv={k: str(v) for k, v in vars(args).items()},
        inputs_sha256={str(p): file_digest(p) for p in [*(q.file for q in queues.values()), *controls]},
        files_sha256={p.name: file_digest(p) for p in args.output.iterdir()},
    ))


if __name__ == "__main__":
    main()
