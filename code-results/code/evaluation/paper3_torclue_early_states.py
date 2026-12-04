#!/usr/bin/env python3
"""Inspect two-unit composition, aligned views, and site-held-out proxy associations."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesRegressor

from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_torclue_behavior_unit_diagnostics import classify_context
from paper3_torclue_behavior_unit_evaluate import LOADS, PERMUTATION_SEED
from paper3_torclue_early_evaluate import STATE_SPACE, load
from paper3_torclue_early_replay import MS
from paper3_torclue_local_evaluate import W1_CARRIERS
from paper3_w4m_structure_events import file_digest


def view_coordinates(unit):
    a, b = unit["state"]
    return dict(a=a, b=b, lo=min(a, b), hi=max(a, b),
                origin_direction=unit["first_direction"], first_connection=unit["first_connection"])


def state_rows(queues, ms):
    rows = []
    for q in queues.values():
        for i, r in enumerate(q.rows):
            unit = r["unit"]
            if unit is None or unit["ready_ns"] > ms * MS:
                continue
            up, down, nu, nd = unit["counts"]
            rows.append(q.frame.iloc[i].to_dict() | view_coordinates(unit) | dict(
                pooled=[unit["pooled"]], ordered=unit["state"], unordered=sorted(unit["state"]),
                targets=[np.log(up/nu), np.log(down/nd), np.log(nu+nd), np.log(nu/nd),
                         np.log(unit["connections_at_decision"])],
                time_ns=unit["ready_ns"],
            ))
    return pd.DataFrame(rows)


def distributions(frame, ms):
    data = pd.concat([frame, frame.assign(carrier="all")], ignore_index=True)
    keys = ["workload", "carrier", "label"]
    result = []
    for name, bins in (("ordered", ["a", "b"]), ("unordered", ["lo", "hi"])):
        p = data.groupby(keys + bins).agg(
            count=("attempt", "size"), sites=("site", "nunique"), true_pairs=("pair", "nunique"),
        ).reset_index()
        p["total"] = p.groupby(keys)["count"].transform("sum")
        p["probability"] = p["count"] / p["total"]
        result.append(p.rename(columns={bins[0]:"z0",bins[1]:"z1"}).assign(budget_ms=ms, representation=name))
    return pd.concat(result, ignore_index=True)


def conditioned(frame, ms):
    rows, pairs = [], []
    data = pd.concat([frame, frame.assign(carrier="all")], ignore_index=True)
    for (workload, carrier), cell in data.groupby(["workload", "carrier"]):
        for key, group in cell.groupby(["label", "origin_direction", "first_connection", "lo", "hi"]):
            rows.append(dict(zip(["label", "origin_direction", "first_connection", "lo", "hi"],key,strict=True))
                        | dict(workload=workload,carrier=carrier,budget_ms=ms,count=len(group),sites=group.site.nunique()))
        shared = cell.groupby("pair").label.transform("nunique").eq(2)
        for (label, lo, hi), group in cell[shared].groupby(["label", "lo", "hi"]):
            pairs.append(dict(workload=workload, carrier=carrier, budget_ms=ms, label=label, lo=lo, hi=hi,
                              n_pairs=group.pair.nunique(), common_pairs=cell.loc[shared,"pair"].nunique(),
                              sites=group.site.nunique()))
    return rows,pairs


def scale_probes(frame):
    out = []
    for rep in ("pooled", "unordered"):
        x,y = np.stack(frame[rep]), np.stack(frame.targets)
        f = frame.fold.to_numpy()
        e, baseline, n = np.zeros(y.shape[1]), np.zeros(y.shape[1]), 0
        for fold in np.unique(f):
            train, test = f != fold, f == fold
            if not train.any():
                continue
            model = ExtraTreesRegressor(n_estimators=48,min_samples_leaf=12,random_state=PERMUTATION_SEED,n_jobs=1)
            pred = model.fit(x[train],y[train]).predict(x[test])
            e += ((y[test]-pred)**2).sum(axis=0)
            baseline += ((y[test]-y[train].mean(axis=0))**2).sum(axis=0)
            n += test.sum()
        fields = ("log_mean_up","log_mean_down","log_unit_events","log_dir_event_ratio","log_visible_connections")
        for i, target in enumerate(fields):
            out.append(dict(representation=rep,target=target,n=n,rmse=np.sqrt(e[i]/n) if n else np.nan,
                            r2_vs_fold_mean=1-e[i]/baseline[i] if baseline[i] else np.nan))
    return out


def environments(frame, ms):
    result = []
    for tag, data, outcome in (
        ("W4m",frame[frame.workload.eq("W4m")],"carrier"),
        ("four_carriers",frame[frame.carrier.isin(W1_CARRIERS)],"workload"),
    ):
        for scope, q in (("both",data),("pure",data[data.label.eq(0)]),("top",data[data.label.eq(1)])):
            if len(q):
                for rep in ("pooled","unordered"):
                    result.append(dict(scope=tag,budget_ms=ms,class_scope=scope,outcome=outcome,representation=rep)
                                  | classify_context(q,rep,outcome))
    return result


def by_state_carrier(frame):
    """Equal-carrier prior with add-half smooth state likelihoods on held-out sites."""
    variants = sorted(frame.carrier.unique())
    rows = []
    for label in (0,1):
        part = frame[frame.label.eq(label)]
        for fold in sorted(part.fold.unique()):
            source = part[part.fold.ne(fold)]
            test = part[part.fold.eq(fold)]
            counts = source.groupby(["carrier","lo","hi"]).size()
            totals = source.groupby("carrier").size()
            for (lo,hi), group in test.groupby(["lo","hi"]):
                likelihood = np.asarray([(counts.get((c,lo,hi),0)+.5)/(totals.get(c,0)+len(STATE_SPACE)*.5)
                                         for c in variants])
                posterior = likelihood / likelihood.sum()
                rows.append(dict(label=label,lo=lo,hi=hi,n=len(group),
                                 wrapper_guess_correct=int(group.carrier.eq(variants[int(np.argmax(posterior))]).sum()),
                                 posterior_max_sum=len(group)*posterior.max()))
    return pd.DataFrame(rows).groupby(["label","lo","hi"],as_index=False).sum()


def view_analysis(view_source, output):
    base = []
    for r in records(view_source):
        base.append({key:r[key] for key in ("attempt","pair","site","carrier","condition","alignment","view","status")}
                    | (view_coordinates(r["unit"]) if r.get("unit") else {}))
    frame = pd.DataFrame(base)
    keys = ["alignment","view","condition"]
    frame.groupby(keys).agg(
        registered=("attempt","size"), attributed=("status",lambda x:x.eq("available_capture").sum()),
        two_units=("lo","count"),
    ).reset_index().to_csv(output/"view-support.csv",index=False)

    complete = frame[frame.lo.notna()]
    views = complete.groupby(["attempt","alignment"]).view.transform("nunique")
    four = complete[views.eq(4)]
    have = four.groupby("attempt").alignment.nunique()
    across = four[four.attempt.isin(have[have.eq(2)].index)]
    pairs = across.groupby("pair").condition.nunique()
    across = across[across.pair.isin(pairs[pairs.eq(2)].index)]
    groups = []
    for scope, data in (("attributed",complete),("four_views",four),("same_true_pairs_both_origins",across)):
        f = data.groupby(keys+["lo","hi"]).size().rename("count").reset_index()
        f["total"] = f.groupby(keys)["count"].transform("sum")
        f["probability"] = f["count"]/f.total
        groups.append(f.assign(scope=scope))
    pd.concat(groups,ignore_index=True).to_csv(output/"view-state-distribution.csv",index=False)

    comparisons = []
    path_pairs = (("pre","client_outer"),("client_outer","vps_ingress"),("client_outer","vps_egress"))
    for condition,g in across.groupby("condition"):
        for a,b,tag in [
            *((g[g.view.eq(x)&g.alignment.eq(p)],g[g.view.eq(y)&g.alignment.eq(p)],f"{p}/{x}/{y}")
              for p in ("E","AP0") for x,y in path_pairs),
            *((g[g.alignment.eq("E")&g.view.eq(v)],g[g.alignment.eq("AP0")&g.view.eq(v)],f"E/AP0/{v}")
              for v in ("pre","client_outer","vps_ingress","vps_egress")),
        ]:
            m = a.merge(b,on="attempt",validate="one_to_one",suffixes=("_a","_b"))
            common = m.lo_a.eq(m.lo_b) & m.hi_a.eq(m.hi_b)
            comparisons.append(dict(condition=condition,comparison=tag,visits=len(m),state_match=common.mean(),
                                    direction_match=m.origin_direction_a.eq(m.origin_direction_b).mean()))
    pd.DataFrame(comparisons).to_csv(output/"view-state-agreement.csv",index=False)


def holdout_contribution(frame, decisions, output):
    base = frame[frame.workload.eq("W4m")]
    lookup = base[["sample_id","lo","hi","source_allowed","carrier","fold","label"]]
    d = decisions[(decisions.method.eq("E4")) & decisions["head"].eq("lightgbm") & decisions.tau_ns.le(5000*MS)]
    here = d[d.study.eq("site")][["sample_id","prediction"]].rename(columns={"prediction":"within_pred"})
    other = d[d.study.eq("carrier")][["sample_id","prediction"]].rename(columns={"prediction":"held_pred"})
    oof = lookup.merge(here,on="sample_id",validate="one_to_one").merge(other,on="sample_id",validate="one_to_one")
    contrast = []
    for (carrier,lo,hi), group in oof.groupby(["carrier","lo","hi"]):
        n = len(group)
        total = oof[oof.carrier.eq(carrier)].label.value_counts()
        positive = int(group.label.sum())
        source_odds = []
        for fold,count in group.fold.value_counts().items():
            eligible = base[base.source_allowed & base.carrier.ne(carrier) & ~base.fold.isin((fold,(fold+1)%5))]
            sizes = eligible.label.value_counts()
            c = eligible[eligible.lo.eq(lo)&eligible.hi.eq(hi)].label.value_counts()
            a,b = [(c.get(y,0)+.5)/(sizes.get(y,0)+.5*len(STATE_SPACE)) for y in (0,1)]
            source_odds += [np.log(b/a)]*count
        contrast.append(dict(
            carrier=carrier,lo=lo,hi=hi,n=n,pure=n-positive,top=positive,
            source_log_ratio=np.mean(source_odds),
            held_log_ratio=np.log((positive+.5)/(total.get(1,0)+.5*len(STATE_SPACE))) -
                           np.log((n-positive+.5)/(total.get(0,0)+.5*len(STATE_SPACE))),
            decision_flips=int(group.held_pred.ne(group.within_pred).sum()),
            within_wrong=int(group.within_pred.ne(group.label).sum()), held_wrong=int(group.held_pred.ne(group.label).sum()),
        ))
    pd.DataFrame(contrast).to_csv(output/"held-carrier-state-errors.csv",index=False)
    by_state_carrier(base).to_csv(output/"carrier-association-by-state.csv",index=False)


def verify_decisions(queues, predict, output):
    original = state_rows(queues,5000)
    selection = ["study","source","target","sample_id","head","method","fold","tau_ns","prediction"]
    d = pd.read_csv(predict,usecols=selection)
    d = d[d.method.isin(("E3","E4","S-min","S-table")) & d.tau_ns.le(5000*MS)]
    joined = d.merge(original[["sample_id","label","carrier","lo","hi","a","b"]],on="sample_id",validate="many_to_one")
    if len(joined) != len(d):
        raise ValueError("A decision has no verified two-unit state")
    matches = joined[joined.method.eq("S-min")].copy()
    matches["agrees_lower_zero"] = matches.prediction.eq(matches.lo.eq(0).astype(int))
    key = ["study","source","target","head"]
    combined = []
    for budget in (2000,5000):
        keep = matches[matches.tau_ns.le(budget*MS)]
        combined.append(keep.groupby(key).agrees_lower_zero.agg(["size","sum","mean"]).reset_index().assign(
            budget_ms=budget).rename(columns={"size":"scored","sum":"matching","mean":"agreement"}))
    pd.concat(combined,ignore_index=True).to_csv(output/"lower-bin-rule-agreement.csv",index=False)

    primary = original[original.workload.eq("W4m")]
    cases = joined[joined.study.eq("carrier") & joined["head"].eq("lightgbm")].copy()
    cases["wrong"] = cases.prediction.ne(cases.label)
    source_counts = []
    for (carrier,fold), part in cases.groupby(["carrier","fold"]):
        source = primary[primary.source_allowed & primary.carrier.ne(carrier) & ~primary.fold.isin((fold,(fold+1)%5))]
        groups = source.groupby(["a","b"]).size()
        for a,b in part[["a","b"]].drop_duplicates().itertuples(index=False):
            source_counts.append(dict(carrier=carrier,fold=fold,a=a,b=b,source_count=groups.get((a,b),0)))
    cases = cases.merge(pd.DataFrame(source_counts),on=["carrier","fold","a","b"],validate="many_to_one")
    panels = []
    for budget in (2000,5000):
        sub = cases[cases.tau_ns.le(budget*MS)]
        panels.append(sub.groupby(["carrier","a","b","lo","hi","label","method"]).agg(
            scored=("sample_id","size"), errors=("wrong","sum"),
            ordered_source_min=("source_count","min"),ordered_source_max=("source_count","max"),
        ).reset_index().assign(budget_ms=budget))
    pd.concat(panels,ignore_index=True).to_csv(output/"ordered-held-carrier-errors.csv",index=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run",type=Path)
    p.add_argument("evaluation",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--decision-audit",action="store_true")
    args = p.parse_args()
    started = utc_now()
    queues = {name:load(args.run,name) for name in LOADS}
    vdir = args.run/"replay-W4m"
    view = vdir/"views.jsonl.gz"
    predict = args.evaluation/"decisions.csv.gz"
    for path, receipt in ((view,vdir/"receipt.json"),(predict,args.evaluation/"receipt.json")):
        check = read_json(receipt)
        if check["status"] != "complete" or file_digest(path) != check["files_sha256"][path.name]:
            raise ValueError("Diagnostic input differs from the approved receipt")
    args.output.mkdir(parents=True,exist_ok=False)
    if args.decision_audit:
        verify_decisions(queues,predict,args.output)
    else:
        analyze_states(queues,predict,view,args.output)
    write_json(args.output/"receipt.json",dict(
        status="complete",started_utc=started,finished_utc=utc_now(),probe_seed=PERMUTATION_SEED,
        argv={k:str(v) for k,v in vars(args).items()},source_sha256=file_digest(Path(__file__)),
        inputs_sha256={str(f):file_digest(f) for f in [view,predict,*(q.file for q in queues.values())]},
        files_sha256={f.name:file_digest(f) for f in args.output.iterdir()},
    ))


def analyze_states(queues, predict, view, output):
    distributions_, context, scale, paired, by_condition = [],[],[],[],[]
    for ms in (2000,5000):
        rows = state_rows(queues,ms)
        distributions_.append(distributions(rows,ms))
        conn, pair = conditioned(rows,ms)
        paired.extend(pair)
        by_condition.extend(conn)
        context.extend(environments(rows,ms))
        for name, data in rows.groupby("workload"):
            scale.extend(dict(workload=name,budget_ms=ms) | r for r in scale_probes(data))
        if ms == 5000:
            rows.groupby(["workload","carrier","site","label","lo","hi"]).size().rename("count").reset_index().to_csv(
                output/"state-by-site.csv.gz",index=False,compression="gzip")
            decisions = pd.read_csv(predict,usecols=["study","sample_id","head","method","tau_ns","prediction"])
            holdout_contribution(rows,decisions,output)
    view_analysis(view,output)
    pd.concat(distributions_,ignore_index=True).to_csv(output/"state-distribution.csv",index=False)
    for name, entries in (("state-true-pairs",paired),("state-by-connection-choice",by_condition),
                          ("scale-probes",scale),("context-probes",context)):
        pd.DataFrame(entries).to_csv(output/f"{name}.csv",index=False)


if __name__ == "__main__":
    main()
