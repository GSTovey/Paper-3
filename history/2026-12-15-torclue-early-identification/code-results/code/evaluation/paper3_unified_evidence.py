"""Construct and query a sparse paired behavioral evidence matrix."""

import argparse
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

from paper3_a1_stage_evaluate import csv_out
from paper3_budgeted_transfer_data import CORE, CORE_JOB, FEATURES, W1_JOB, V3, read_json, records, write_json, write_records
from paper3_direction_a_mechanism_data import CONFIGURATIONS
from paper3_direction_a_mechanism_evaluate import measurement_values
from paper3_w4m_structure_events import file_digest


SEED = 20261201
DRAWS = 2000
BASE_DIR = "docs/summaries/history/"
ORIGIN_DOCS = {
    "workload": BASE_DIR+"2026-12-01-paper3-connection-composition-review.md",
    "stage": BASE_DIR+"2026-12-01-paper3-A1-stage-dependence-report.md",
    "configuration": "docs/summaries/2026-12-01-paper3-direction-A-mechanism-validation-report.md",
}


def w1_observations(root, allowlist, extraction):
    """Recover authorized outer counts from receipts, plus the archived Chicago statistics."""
    previous = {r["attempt"]:r for r in records(extraction) if "/W1/" in r["cell"]}
    accepted = [r for r in records(allowlist) if "/W1/" in r["cell"]]
    if len(accepted) != 2534 or len(previous) != 1716:
        raise ValueError("W1 evidence differs from the audited development scope")
    for r in accepted:
        region,carrier,workload,job = r["cell"].split("/")
        if (job != r["source_job"] or job not in {CORE_JOB,W1_JOB}
                or r["pair_status"]!="included" or r["status"]!="eligible" or r["session_mode"]!="fresh"):
            raise ValueError("W1 evidence outside the frozen allowlist")
        directory = root / (CORE if job==CORE_JOB else V3/"regions"/region/W1_JOB) / "raw" / r["attempt"]
        path=directory/"result.json"
        if Path(r["pcap"]) != directory/"client_outer.pcap" or path.resolve(strict=True) != path:
            raise ValueError("W1 receipt path differs from its frozen physical identity")
        if file_digest(path)!=r["receipt_sha256"]:
            raise ValueError(f"W1 receipt changed: {r['attempt']}")
        receipt=read_json(path)
        endpoint=[r["outer_ip"],int(r["outer_port"])]
        flows=receipt["views"]["client_outer"]["flows"]
        n=sum(f["transport"]=="tcp" and endpoint in (f["endpoint_a"],f["endpoint_b"])
              and sum(f.get("payload") or [])>0 for f in flows)
        if n<1:
            raise ValueError("An accepted W1 visit has no attributable loaded TCP connection")
        values={"connections":n}
        old=previous.get(r["attempt"])
        if old is not None:
            if old["pair"]!=r["pair"] or old["sha256"]!=r["sha256"]:
                raise ValueError("Historical W1 statistics refer to a different pair")
            values.update(dict(zip(FEATURES,old["features"],strict=True)))
        yield dict(attempt=r["attempt"], carrier=carrier, fold=r["fold"], site=r["site"], region=region,
                   pair=r["pair"], condition=r["label"], transport="tcp", workload="W1", phase="full",
                   sha256=r["sha256"], capture_receipt_sha256=r["receipt_sha256"], values=values)


def annotated(row):
    values=measurement_values(row)
    for label in ("up","down"):
        for name in ("early_time","relative_short"):
            value=values[f"{label}_{name}_mass"]
            values[f"{label}_{name}_complement"] = None if value is None else 1-value
    return dict(row,values=values)


def pair_rows(rows):
    groups=defaultdict(dict)
    for r in rows:
        key=(r["carrier"],r["workload"],r["phase"],r["pair"])
        if r["condition"] in groups[key]:
            raise ValueError("The evidence ledger repeats a class within a pair")
        groups[key][r["condition"]]=r
    for pair in groups.values():
        top,pure=pair["top"],pair["pure"]
        keys=("pair","site","fold","carrier","workload","phase","region","transport")
        if any(top[k]!=pure[k] for k in keys):
            raise ValueError("The standardized pair crosses a known condition")
        delta={k:top["values"][k]-pure["values"][k] for k in sorted(top["values"].keys() & pure["values"].keys())
               if top["values"][k] is not None and pure["values"][k] is not None}
        yield {k:top[k] for k in keys} | {
            "block":top.get("block"),
            "top":top["sha256"],"pure":pure["sha256"],"deltas":delta,
        }


def condition_index(workload, c1):
    bunches=defaultdict(list)
    for pair in pair_rows(workload):
        axis="stage" if pair["phase"]!="full" else "workload"
        prefix=f'{axis}/{pair["workload"]}/{pair["phase"]}'
        bunches[prefix+"/"+pair["carrier"]].append(pair)
        if axis=="workload" and pair["transport"]=="tcp":
            bunches[prefix+"/tcp"].append(pair)
    for pair in pair_rows(c1):
        bunches[f'configuration/{pair["carrier"]}/full'].append(pair)
    return dict(sorted(bunches.items()))


def cluster_estimates(values, sites):
    """Each row is a paired or block-level statistic. Resample actual sites."""
    unique=sorted(set(sites))
    summed=np.asarray([values[np.asarray(sites)==i].sum(axis=0) for i in unique])
    count=np.asarray([sites.count(site) for site in unique])
    sampled=np.random.default_rng(SEED).integers(len(unique),size=(DRAWS,len(unique)))
    # Arrays have one row per site, so repeated visits always travel together.
    draws=summed[sampled].sum(axis=1)/count[sampled].sum(axis=1)[:,None]
    return values.mean(axis=0),np.quantile(draws,[.025,.975],axis=0)


def pair_win(values):
    return (values>0)+.5*(values==0)


def evidence_cell(condition, feature, pairs):
    covered=[pair for pair in pairs if feature in pair["deltas"]]
    row=dict(condition=condition, feature=feature, status="observed" if covered else "feature_unavailable",
             pairs_total=len(pairs), pairs_valid=len(covered), sites_valid=len({p["site"] for p in covered}),
             coverage=len(covered)/len(pairs))
    names=("top_greater","pure_greater","ties","pair_order","direction","strength","mean_top_minus_pure",
           "order_low","order_high","mean_low","mean_high")
    if not covered:
        return row | dict.fromkeys(names)
    x=np.asarray([p["deltas"][feature] for p in covered],dtype=float)
    wins=pair_win(x)
    p,ci=cluster_estimates(np.column_stack((wins,x)),[r["site"] for r in covered])
    return row | dict(zip(names,(int((x>0).sum()),int((x<0).sum()),int((x==0).sum()),float(p[0]),
                                 float(2*p[0]-1),float(max(p[0],1-p[0])),float(p[1]),
                                 float(ci[0,0]),float(ci[1,0]),float(ci[0,1]),float(ci[1,1])),strict=True))


def comparable_index(a,b):
    left,right=a.split("/"),b.split("/")
    if a==b or left[0]!=right[0]:
        return None
    if left[0]=="stage" and left[1]==right[1] and left[-1]==right[-1]:
        return "same_visits"
    if left[0]=="workload" and left[-1]==right[-1]:
        return "site_carrier_overlap"
    if left[0]=="configuration" and left[1].split("-")[0]==right[1].split("-")[0]:
        return "matched_configuration_block"
    return None


def shared_comparison(index,a,b,feature):
    basis=comparable_index(a,b)
    row=dict(source=a,target=b,feature=feature,basis=basis,status="unsupported_comparison",
             common_blocks=0,common_sites=0,source_pairs=0,target_pairs=0)
    fields=("source_order","source_low","source_high","target_order","target_low","target_high",
            "order_change","change_low","change_high","empirical_reversal","interval_supported_reversal")
    row.update(dict.fromkeys(fields))
    if a not in index or b not in index:
        return row | {"status":"condition_unobserved"}
    if basis is None:
        return row
    if basis=="same_visits":
        key=lambda p:(p["region"],p["pair"])
    elif basis=="matched_configuration_block":
        key=lambda p:p["block"]
    else:
        key=lambda p:(p["region"],p["carrier"],p["site"])

    def supported_groups(rows):
        groups=defaultdict(list)
        for p in rows:
            if feature in p["deltas"]:
                groups[key(p)].append(p)
        return groups

    left,right=(supported_groups(index[c]) for c in (a,b))
    joint=sorted(left.keys() & right.keys())
    if not joint:
        return row | {"status":"no_shared_feature_support"}
    sites=[]
    data=[]
    for item in joint:
        related=left[item]+right[item]
        found={r["site"] for r in related}
        if len(found)!=1:
            raise ValueError("A shared evidence block crosses actual sites")
        sites.append(found.pop())
        s,t=[float(pair_win(np.asarray([p["deltas"][feature] for p in x])).mean())
             for x in (left[item],right[item])]
        data.append((s,t,t-s))
    point,ci=cluster_estimates(np.asarray(data),sites)
    src,dst,delta=map(float,point)
    l,h=ci
    return row | dict(status="supported",common_blocks=len(joint),common_sites=len(set(sites)),
                      source_pairs=sum(len(left[i]) for i in joint),target_pairs=sum(len(right[i]) for i in joint),
                      source_order=src,source_low=float(l[0]),source_high=float(h[0]),
                      target_order=dst,target_low=float(l[1]),target_high=float(h[1]),
                      order_change=delta,change_low=float(l[2]),change_high=float(h[2]),
                      empirical_reversal=(src-.5)*(dst-.5)<0,
                      interval_supported_reversal=bool(h[0]<.5<l[1] or h[1]<.5<l[0]))


def registered_contrasts(index):
    for a,b in combinations(index,2):
        if comparable_index(a,b) in {"same_visits","site_carrier_overlap"}:
            if a.startswith("workload/"):
                order={"W1":0,"W2":1,"W4m":2}
                if order[a.split("/")[1]]>order[b.split("/")[1]]:
                    a,b=b,a
            yield a,b
    yield from ((f"configuration/{a}/full",f"configuration/{b}/full") for a,b in CONFIGURATIONS)


def origin_records(workload,c1,a1):
    audit={r["capture_receipt_sha256"]:r for r in a1}
    by_sha={}
    for rows,suite in ((workload,"development"),(c1,"configuration")):
        for r in rows:
            digest=r["sha256"]
            record=by_sha.setdefault(digest,dict(
                physical_outer_sha256=digest, attempt=r["attempt"], region=r["region"],
                carrier=r["carrier"], condition=r["condition"], suite=suite,
                capture_receipt_sha256=r["capture_receipt_sha256"], windows={},
            ))
            r1=audit.get(r["capture_receipt_sha256"])
            if r1 is not None and r["phase"] in ("E","M","L"):
                w=r1["windows"][r["phase"]]
                record["view_digests"]=r1["view_sha256"]
                record["windows"][r["phase"]] = {
                    "target_state":w["target_state"],"witnessed":r1["witnessed"],
                    "source_note":"A1 four-view linkage with conservative timing intervals",
                }
            if suite=="configuration":
                record.update(registered_views=r["view_count"],configuration_sha256=r["configuration_sha256"],
                              warmup_streams_excluded=r["warmup_streams"],
                              source_note="C1 accepted four-view receipts and target-lifetime outer replay")
    return list(by_sha.values())


def build(output,workload,c1,a1):
    index=condition_index(workload,c1)
    names=sorted({feature for group in index.values() for p in group for feature in p["deltas"]})
    cells=[evidence_cell(c,f,group) for c,group in index.items() for f in names]
    contrasts=[shared_comparison(index,a,b,f) for a,b in registered_contrasts(index) for f in names]
    csv_out(output/"evidence-matrix.csv",cells,tuple(cells[0]))
    csv_out(output/"evidence-comparisons.csv",contrasts,tuple(contrasts[0]))
    write_records(output/"evidence-pairs.jsonl.gz",(dict(p,evidence_condition=c) for c,v in index.items() for p in v))
    origin=origin_records(workload,c1,a1)
    write_records(output/"evidence-origins.jsonl.gz",origin)
    conditions=[]
    for c,group in index.items():
        axis=c.split("/")[0]
        conditions.append(dict(condition=c,axis=axis, workload=group[0]["workload"], phase=group[0]["phase"],
                               carriers=sorted({p["carrier"] for p in group}),transport=group[0]["transport"],
                               pairs=len(group),sites=len({p["site"] for p in group}),
                               provenance_document=ORIGIN_DOCS[axis]))
    write_json(output/"evidence-index.json",dict(conditions=conditions, features=names,
               scope="development",origins=len(origin),statistics=["direction","strength","support","uncertainty"]))
    return dict(conditions=len(index),features=len(names),cells=len(cells),
                observed=sum(c["status"]=="observed" for c in cells),
                comparisons=len(contrasts),supported_comparisons=sum(c["status"]=="supported" for c in contrasts),
                empirical_reversals=sum(bool(c["empirical_reversal"]) for c in contrasts),
                interval_supported_reversals=sum(bool(c["interval_supported_reversal"]) for c in contrasts))


def query(args):
    import csv,json
    catalog=read_json(args.bundle/"evidence-index.json")
    index=defaultdict(list)
    for r in records(args.bundle/"evidence-pairs.jsonl.gz"):
        index[r["evidence_condition"]].append(r)
    if args.command=="compare":
        rows=shared_comparison(index,args.condition,args.target,args.feature)
    elif args.command=="reversals":
        with (args.bundle/"evidence-comparisons.csv").open() as stream:
            rows=[r for r in csv.DictReader(stream) if r["empirical_reversal"]=="True"
                  and (args.feature is None or r["feature"]==args.feature)]
    elif args.condition not in index:
        rows={"status":"condition_unobserved","condition":args.condition}
    elif args.command=="cell":
        rows=evidence_cell(args.condition,args.feature,index[args.condition])
    else:
        rows=next(r for r in catalog["conditions"] if r["condition"]==args.condition)
        rows=dict(rows)
        if args.attempt:
            digests={p[side] for p in index[args.condition] for side in ("top","pure")}
            rows["origins"]=[r for r in records(args.bundle/"evidence-origins.jsonl.gz")
                             if r["attempt"]==args.attempt and r["physical_outer_sha256"] in digests]
    print(json.dumps(rows,indent=2,ensure_ascii=False,allow_nan=False))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle",required=True,type=Path)
    commands=p.add_subparsers(dest="command",required=True)
    for name in ("cell","compare","reversals","trace"):
        sub=commands.add_parser(name)
        if name!="reversals":
            sub.add_argument("--condition",required=True)
        if name=="compare":
            sub.add_argument("--target",required=True)
        if name!="trace":
            sub.add_argument("--feature",required=name!="reversals")
        else:
            sub.add_argument("--attempt")
    query(p.parse_args())
