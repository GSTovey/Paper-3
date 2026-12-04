#!/usr/bin/env python3
"""Measure four-view organization and residual size, availability, and context signals."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score

from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_torclue_behavior_unit_evaluate import LOADS, PERMUTATION_SEED, load, points
from paper3_torclue_behavior_units import KS, NS, VALID_ACTIVITY, observed_units, ratio_bin
from paper3_torclue_local_evaluate import W1_CARRIERS
from paper3_w4m_structure_events import file_digest


def log_ratio(counts):
    if counts is None or min(counts) <= 0:
        return np.nan
    up, down, n_up, n_down = counts
    return np.log(up / n_up) - np.log(down / n_down)


def paired(frame, column):
    pivot = frame.pivot(index="pair", columns="condition", values=column).dropna()
    if len(pivot) and {"top", "pure"} <= set(pivot.columns):
        d = pivot.top - pivot.pure
        return len(d), float((d.gt(0) + .5 * d.eq(0)).mean()), float(d.mean())
    return 0, np.nan, np.nan


def view_tables(file, output, earliest):
    rows = list(records(file))
    unit_key = "first_any_unit" if earliest else "first_unit"
    frame = pd.DataFrame([{
        **{k: r[k] for k in ("attempt", "pair", "condition", "site", "position", "view", "status")},
        "switches": r.get("switches"), "connections": r.get("connections"), "up_units": r.get("up_units"),
        "down_units": r.get("down_units"), "matches": r.get("outer_switch_matches_50ms"),
        "primary_units": r.get("earliest_units") if earliest else r.get("up_units"),
        "fixed_r": log_ratio(r.get("counts")), "unit_r": log_ratio(r.get(unit_key)),
        "unit_q": ratio_bin(r[unit_key]) if r.get(unit_key) else np.nan,
    } for r in rows])
    available = frame[frame.status.eq("available_capture")]
    support = frame.groupby(["position", "view", "condition"]).agg(
        candidates=("attempt", "size"), attributed=("status", lambda x: x.eq("available_capture").sum()),
        first_up=("up_units", lambda x: x.ge(1).sum()), second_up=("up_units", lambda x: x.ge(2).sum()),
        first_down=("down_units", lambda x: x.ge(1).sum()), median_switches=("switches", "median"),
        primary_first=("primary_units", lambda x: x.ge(1).sum()),
        primary_second=("primary_units", lambda x: x.ge(2).sum()),
        median_connections=("connections", "median"),
    ).reset_index()
    support.to_csv(output / "view-support.csv", index=False)
    comparison, ordering = [], []
    for position, rows in available.groupby("position"):
        coverage = rows.groupby("attempt").view.nunique()
        common = rows[rows.attempt.isin(coverage[coverage == 4].index)]
        complete_units = common.groupby("attempt").unit_q.count()
        common_units = common[common.attempt.isin(complete_units[complete_units == 4].index)]
        for scope, group in (("attributed", rows), ("four_views", common), ("four_complete_units", common_units)):
            for view, sub in group.groupby("view"):
                for column in ("fixed_r", "unit_r", "unit_q"):
                    n, order, delta = paired(sub, column)
                    ordering.append(dict(position=position, view=view, support=scope, coordinate=column, pairs=n,
                                         pair_order=order, mean_pair_difference=delta, visits=len(sub)))

        for label, sub in rows.groupby("condition"):
            client = sub[sub.view.eq("client_outer")].set_index("attempt")
            for view in ("pre", "vps_ingress", "vps_egress"):
                other = sub[sub.view.eq(view)].set_index("attempt")
                ids = client.index.intersection(other.index)
                if not len(ids):
                    continue
                a, b = client.loc[ids], other.loc[ids]
                d = b.switches - a.switches
                unit = a.unit_q.notna() & b.unit_q.notna()
                by_unit = a.loc[unit, "unit_q"], b.loc[unit, "unit_q"]
                rho = spearmanr(*by_unit).statistic if min(v.nunique() for v in by_unit) > 1 else np.nan
                common_count = float(b.matches.sum())
                comparison.append(dict(
                    position=position, view=view, condition=label, visits=len(ids), common_unit=int(unit.sum()),
                    same_support=float(a.unit_q.notna().eq(b.unit_q.notna()).mean()),
                    other_has_fewer=float(d.lt(0).mean()), other_has_more=float(d.gt(0).mean()),
                    median_switch_diff=d.median(), unit_q_spearman=rho,
                    matched_client_switches=common_count / max(1, a.switches.sum()),
                    matched_other_switches=common_count / max(1, b.switches.sum()),
                ))
    pd.DataFrame(comparison).to_csv(output / "view-organization.csv", index=False)
    pd.DataFrame(ordering).to_csv(output / "view-pair-ordering.csv", index=False)


def prep(queues, cap, k, direction):
    support, complete = [], []
    for name, queue in queues.items():
        for i, r in enumerate(queue.rows):
            if r["status"] != "available_capture" or r["activity"][str(cap)] not in VALID_ACTIVITY:
                continue
            fixed = r["fixed"][str(cap)]
            unit = observed_units(r, direction)
            n = sum(t < fixed["span"] for t in unit["ready"])
            identity = queue.frame.iloc[i].to_dict()
            meta = identity | dict(workload=name, n=min(n, 4), has_unit=int(n >= 1), has_k=int(n >= k),
                                   connections=fixed["connections"])
            support.append(meta)
            if n < k:
                continue
            current = unit["k"][str(k)]
            up, down, n_up, n_down = current["counts"]
            complete.append(meta | dict(pooled=[ratio_bin(current["counts"])], ordered=current["bins"],
                                        exact=[log_ratio(v) for v in current["units"]],
                                        target=[np.log(up / n_up), np.log(down / n_down),
                                                np.log(n_up+n_down), np.log(n_up / n_down)]))
    return pd.DataFrame(support), pd.DataFrame(complete)


def regress(frame, representation):
    x, y = np.stack(frame[representation]), np.stack(frame.target)
    folds = frame.fold.to_numpy()
    error, reference, n = np.zeros(y.shape[1]), np.zeros(y.shape[1]), 0
    for fold in sorted(set(folds)):
        src, test = folds != fold, folds == fold
        if not src.any():
            continue
        model = ExtraTreesRegressor(n_estimators=48, min_samples_leaf=12, random_state=PERMUTATION_SEED, n_jobs=1)
        pred = model.fit(x[src], y[src]).predict(x[test])
        reference += ((y[test] - y[src].mean(axis=0)) ** 2).sum(axis=0)
        error += ((y[test] - pred) ** 2).sum(axis=0)
        n += int(test.sum())
    if n == 0:
        return
    coordinates = ("log_mean_up", "log_mean_down", "log_event_total", "log_direction_count_ratio")
    for j, outcome in enumerate(coordinates):
        yield dict(outcome=outcome, heldout=n, r2_vs_fold_mean=1 - error[j] / reference[j] if reference[j] else np.nan,
                   rmse=np.sqrt(error[j] / n), baseline_rmse=np.sqrt(reference[j] / n))


def classify_context(frame, feature, outcome):
    x, y = np.stack(frame[feature]), frame[outcome].to_numpy()
    folds = frame.fold.to_numpy()
    kept, outputs = [], []
    for fold in sorted(set(folds)):
        src, test = folds != fold, folds == fold
        if set(y[test]) - set(y[src]) or len(set(y[src])) < 2:
            continue
        clf = ExtraTreesClassifier(n_estimators=48, min_samples_leaf=12, class_weight="balanced",
                                   random_state=PERMUTATION_SEED, n_jobs=1)
        outputs.extend(clf.fit(x[src], y[src]).predict(x[test]))
        kept.extend(y[test])
    if not kept:
        return dict(heldout=0, classes=0, balanced_accuracy=np.nan, nominal_chance=np.nan)
    return dict(heldout=len(kept), classes=len(set(kept)), balanced_accuracy=balanced_accuracy_score(kept, outputs),
                nominal_chance=1 / len(set(kept)))


def support_signal(frame, feature):
    x, y = frame[[feature]].to_numpy(), frame.label.to_numpy()
    f = frame.fold.to_numpy()
    outputs = []
    for fold in sorted(set(f)):
        train, test = f != fold, f == fold
        if len(set(y[train])) < 2:
            continue
        model = LogisticRegression(C=1.0, class_weight="balanced", random_state=PERMUTATION_SEED)
        score = model.fit(x[train], y[train]).decision_function(x[test])
        outputs.append(frame.iloc[np.flatnonzero(test)].assign(score=score, prediction=score >= 0))
    return points(pd.concat(outputs)) if outputs else points(frame.iloc[:0])


def probes(queues, output, direction):
    sizes, environments, supports, structure = [], [], [], []
    for k in KS:
        for cap in (10, 20):
            support, has = prep(queues, cap, k, direction)
            w = has[has.workload.eq("W4m")]
            for pos in ("E", "M", "L"):
                cell = w[w.position.eq(pos)]
                if len(cell):
                    for rep in ("pooled", "ordered", "exact"):
                        for summary in regress(cell, rep):
                            sizes.append(dict(position=pos, cap=cap, k=k, representation=rep) | summary)
            for stage, frame, field in (
                ("W4m-E", w[w.position.eq("E")], "carrier"),
                ("W4m-M", w[w.position.eq("M")], "carrier"),
                ("W4m-L", w[w.position.eq("L")], "carrier"),
                ("shared-E", has[has.workload.isin(LOADS) & has.carrier.isin(W1_CARRIERS)
                                 & has.position.eq("E")], "workload"),
            ):
                for label, subset in (("both", frame), ("pure", frame[frame.label.eq(0)]), ("top", frame[frame.label.eq(1)])):
                    if len(subset):
                        for rep in ("pooled", "ordered"):
                            summary = classify_context(subset, rep, field)
                            environments.append(dict(scope=stage, outcome=field, class_scope=label, cap=cap, k=k,
                                                     representation=rep) | summary)
            for (workload, pos), group in support.groupby(["workload", "position"]):
                if workload == "C1" or pos.startswith("AP"):
                    continue
                for feature in ("has_k", "n"):
                    result = support_signal(group, feature)
                    supports.append(dict(workload=workload, position=pos, feature=feature, cap=cap, k=k) | result)
                bins = group.assign(connection_scope=np.where(group.connections > 1, "multiple",
                                                              np.where(group.connections == 1, "one", "none")))
                for (scope, label), layer in bins.groupby(["connection_scope", "label"]):
                    structure.append(dict(workload=workload, position=pos, connection_scope=scope, label=label,
                                          cap=cap, k=k, verified=len(layer), supported=layer.has_k.sum(),
                                          coverage=layer.has_k.mean()))
    for name, table in (("size-probes", sizes), ("context-probes", environments),
                        ("support-probes", supports), ("connection-support", structure)):
        pd.DataFrame(table).to_csv(output / f"{name}.csv", index=False)


def orientation_support(queues, output):
    records_ = []
    for workload, queue in queues.items():
        for r in queue.rows:
            for cap in (5, 10, 20, 0):
                span = r["fixed"][str(cap)]["span"] if r["status"] == "available_capture" else 0
                for direction in (0, 1, -1):
                    unit = observed_units(r, direction) if span else {"ready": []}
                    for k in KS:
                        reached = len(unit["ready"]) >= k and unit["ready"][k - 1] < span
                        records_.append(dict(workload=workload, position=r["position"], cap=cap, direction=direction,
                                             k=k, condition=r["condition"], pair=r["pair"], carrier=r["carrier"],
                                             reached=reached, wait_s=unit["ready"][k - 1] / NS if reached else np.nan))
    f = pd.DataFrame(records_)
    f = pd.concat([f, f.assign(carrier="all")], ignore_index=True)
    keys = ["workload", "position", "carrier", "cap", "direction", "k"]
    f.groupby(keys + ["condition"]).agg(
        candidates=("reached", "size"), supported=("reached", "sum"), coverage=("reached", "mean"),
        wait_p50=("wait_s", "median"), wait_p90=("wait_s", lambda x: x.quantile(.9)),
    ).reset_index().to_csv(output / "orientation-coverage.csv", index=False)
    pairs = f.pivot_table(index=keys + ["pair"], columns="condition", values="reached", aggfunc="max").dropna()
    pairs["joint"] = pairs.pure.astype(bool) & pairs.top.astype(bool)
    pairs.groupby(keys).joint.agg(["size", "sum", "mean"]).reset_index().rename(
        columns={"size": "pairs", "sum": "joint_pairs", "mean": "joint_coverage"}
    ).to_csv(output / "orientation-joint-support.csv", index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--earliest", action="store_true")
    parser.add_argument("--view-replay", type=Path)
    args = parser.parse_args()
    started = utc_now()
    queues = {name: load(args.run, name) for name in (*LOADS, "C1")}
    stage1 = args.view_replay or args.run / "stage1-W4m"
    view_file = stage1 / "views.jsonl.gz"
    if read_json(stage1 / "receipt.json")["files_sha256"][view_file.name] != file_digest(view_file):
        raise ValueError("The four-view ledger failed its source receipt")
    args.output.mkdir(parents=True, exist_ok=False)
    view_tables(view_file, args.output, args.earliest)
    probes(queues, args.output, -1 if args.earliest else 0)
    if args.earliest:
        orientation_support(queues, args.output)
    write_json(args.output / "receipt.json", dict(
        status="complete", started_utc=started, finished_utc=utc_now(), auxiliary_seed=PERMUTATION_SEED,
        argv={k: str(v) for k, v in vars(args).items()},
        source_sha256=file_digest(Path(__file__)),
        inputs_sha256={str(p): file_digest(p) for p in [view_file, *(q.file for q in queues.values())]},
        files_sha256={p.name: file_digest(p) for p in args.output.iterdir()},
    ))


if __name__ == "__main__":
    main()
