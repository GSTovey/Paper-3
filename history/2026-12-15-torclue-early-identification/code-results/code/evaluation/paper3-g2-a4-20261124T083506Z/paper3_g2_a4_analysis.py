"""Complete the no-training decomposition with explicit support and paired ROC intervals."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
import csv
import json
from pathlib import Path

import numpy as np

from paper3_frozen_checkpoint import FrozenDevelopment
from paper3_m0_prime_data import read_json, sha256, write_json
from paper3_g2_a4_calibration import clean, interval
from paper3_g2_a4_development import (case_plan, cached_scores, dump_csv, digest_ids,
    new_workspace, finish_workspace, development_arrays)


DATA = None


def initialize(base):
    global DATA
    DATA = FrozenDevelopment(Path(base))


def ranking_bootstrap(labels, scores, clusters, universe, weights):
    labels = np.asarray(labels, bool); scores = np.asarray(scores, float)
    positions = np.asarray([universe[c] for c in clusters])
    actual = weights[:, positions]
    positives = actual[:, labels].sum(axis=1)
    negatives = actual[:, ~labels].sum(axis=1)
    ids = np.flatnonzero(np.isfinite(scores))
    ids = ids[np.argsort(-scores[ids], kind="stable")]
    if not len(ids):
        return np.divide(np.zeros(len(weights)), positives, out=np.full(len(weights), np.nan), where=positives>0)
    end = np.flatnonzero(np.r_[scores[ids[1:]] != scores[ids[:-1]], True])
    ordered = actual[:, ids]
    fp = np.cumsum(ordered * (~labels[ids])[None, :], axis=1)[:, end]
    tp = np.cumsum(ordered * labels[ids][None, :], axis=1)[:, end]
    allowed = np.floor(.01 * negatives + 1e-12)
    best = np.where(fp <= allowed[:, None], tp, 0).max(axis=1)
    return np.divide(best, positives, out=np.full(len(weights), np.nan), where=positives>0)


def context_audit(base, run, context):
    data, run = DATA, Path(run)
    target, directory = new_workspace(run, "decomposition-audit", context)
    if directory is None:
        return context
    plan, _, fit, _ = data.split(context)
    source_context = f"site-{plan['direction']}-f{plan['fold']}"
    cases = case_plan(data, context)
    with (run / "contexts" / context / "recalibration_metrics.csv").open(newline="",encoding="utf-8") as f:
        recalibrated = list(csv.DictReader(f))
    global_records = { (r["seed"],r["target"],r["cohort"],r["scope"]):r for r in recalibrated
                      if r["grouping"]=="global" and r["rule"]=="naive" and float(r["target_fraction"])==1 and float(r["prevalence"])==.001 }
    original = [json.loads(line) for line in (run / "contexts" / context / "decomposition.jsonl").read_text().splitlines()]
    output = []
    for seed in (42,43,44):
        first = cached_scores(data,run,context,seed)
        seen = cached_scores(data,run,source_context,seed)
        arrays = development_arrays(data,0 if plan["direction"]=="up" else 1,first)
        for record in [r for r in original if r["seed"]==seed]:
            case = next(c for c in cases if c["target"]==record["target"] and c["cohort"]==record["cohort"])
            ids = np.asarray([i for uid in case["target_evaluation"] for i in data.flows_by_attempt[uid]],dtype=np.int64)
            if record["scope"].startswith("target_carrier:"):
                ids=ids[arrays["carrier"][ids]==record["scope"].split(":",1)[1]]
            seen_ids=ids
            if plan["axis"]=="site":
                seen_ids=np.asarray([i for i in fit["expanded_calibration"] if arrays["workload"][i]==record["target"]],dtype=np.int64)
                if record["scope"].startswith("target_carrier:"):
                    seen_ids=seen_ids[arrays["carrier"][seen_ids]==record["scope"].split(":",1)[1]]
            row={k:v for k,v in record.items() if k not in {"target_oracle","seen_oracle"}}
            for name in ("target_oracle","seen_oracle"):
                row.update({name+"_"+k:v for k,v in record[name].items()})
            global_row=global_records.get((str(seed),record["target"],record["cohort"],record["scope"]))
            if global_row:
                row.update(target_only_pooled_fpr=float(global_row["fpr"]) if global_row["fpr"] else None,
                           target_only_pooled_recall=float(global_row["recall"]) if global_row["recall"] else None,
                           target_only_pooled_reference=float(global_row["reference_size"]),
                           pooled_diagnostic="Experimental target-only pool, not a workload oracle inside the operational classifier")
            else:
                row.update(target_only_pooled_fpr=None,target_only_pooled_recall=None,target_only_pooled_reference=None)
            row.update(target_scorable_positive=int((arrays["top"][ids]&np.isfinite(first[ids])).sum()),
                       target_scorable_negative=int((~arrays["top"][ids]&np.isfinite(first[ids])).sum()),
                       seen_scorable_positive=int((arrays["top"][seen_ids]&np.isfinite(seen[seen_ids])).sum()),
                       seen_scorable_negative=int((~arrays["top"][seen_ids]&np.isfinite(seen[seen_ids])).sum()),
                       paired_evaluation_candidates=bool(np.array_equal(ids,seen_ids)),
                       coverage_masks_match=bool(np.array_equal(ids,seen_ids) and np.array_equal(np.isfinite(first[ids]),np.isfinite(seen[seen_ids]))))
            fit_seen=data.split(source_context)[2]["train"]
            represented={arrays["workload"][i] for i in fit_seen}
            row["seen_checkpoint_target_variant_represented"]=record["target"] in represented
            row["seen_checkpoint_target_workload_represented"]=any(v.split("/")[0]==record["target"].split("/")[0] for v in represented)
            if len(ids) and len(seen_ids) and record["scope"]=="target":
                names=sorted(set(arrays["cluster"][ids])|set(arrays["cluster"][seen_ids]))
                universe={name:i for i,name in enumerate(names)}
                weights=np.random.default_rng(42).multinomial(len(names),np.repeat(1/len(names),len(names)),size=300)
                target_boot=ranking_bootstrap(arrays["top"][ids],first[ids],arrays["cluster"][ids],universe,weights)
                seen_boot=ranking_bootstrap(arrays["top"][seen_ids],seen[seen_ids],arrays["cluster"][seen_ids],universe,weights)
                low,high=interval(target_boot-seen_boot)
                row.update(equal_fpr_recall_delta_low=low,equal_fpr_recall_delta_high=high,
                           equal_fpr_valid_bootstraps=int(np.isfinite(target_boot-seen_boot).sum()),
                           oracle_bootstrap="Shared cluster resamples; reselect the <=1% operating point inside each resample")
            output.append(clean(row))
    dump_csv(directory / "decomposition_audited.csv",output)
    finish_workspace(target,directory,["decomposition_audited.csv"],context=context,source_sha256=sha256(Path(__file__)),
                     rows=len(output),sealed_inputs_used=False)
    return context


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',required=True,type=Path);parser.add_argument('--run',required=True,type=Path)
    args=parser.parse_args();plan=read_json(args.base/'split_plan.json')
    with ProcessPoolExecutor(max_workers=8,initializer=initialize,initargs=(str(args.base),)) as executor:
        for n,future in enumerate(as_completed([executor.submit(context_audit,str(args.base),str(args.run),p['context']) for p in plan]),1):
            print('DECOMPOSITION_AUDIT',n,len(plan),future.result(),flush=True)
    records=[]
    for p in plan:
        with (args.run/'decomposition-audit'/p['context']/'decomposition_audited.csv').open(newline='',encoding='utf-8') as f:
            records.extend(csv.DictReader(f))
    dump_csv(args.run/'failure_decomposition_audited.csv',records)
    grouped=defaultdict(list)
    for row in records:
        if row['scope']=='target':grouped[(row['axis'],row['cohort'],row['target'],row['direction'])].append(row)
    summary=[]
    fields=['original_fpr','target_only_pooled_fpr','target_only_pooled_recall','recalibrated_operational_fpr',
            'calibration_coverage','target_oracle_fpr','target_oracle_recall','seen_oracle_fpr','seen_oracle_recall',
            'equal_fpr_recall_delta','target_oracle_partial_auroc','seen_oracle_partial_auroc']
    for key,rs in sorted(grouped.items()):
        row=dict(zip(['axis','cohort','target','direction'],key));row['model_specifications']=len(rs)
        for field in fields:
            vals=[float(r[field]) for r in rs if r.get(field)]
            row[field]=sum(vals)/len(vals) if vals else None
        row['scope']='Macro over frozen repeated model specifications; no extra training'
        summary.append(row)
    dump_csv(args.run/'failure_decomposition_summary.csv',summary)
    write_json(args.run/'decomposition_audit_complete.json',dict(status='complete',completed_at=datetime.now(timezone.utc).isoformat(),
        contexts=len(plan),rows=len(records),source_sha256=sha256(Path(__file__)),
        outputs_sha256={n:sha256(args.run/n) for n in ['failure_decomposition_audited.csv','failure_decomposition_summary.csv']},
        note='Pooled-target calibration and feasible carrier calibration are distinct; site-only source-calibration comparisons are not paired-candidate ranking evidence.',
        sealed_inputs_used=False))


if __name__=='__main__':main()
