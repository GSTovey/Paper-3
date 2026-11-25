#!/usr/bin/env python3
"""Read-only W4 score diagnostics and a fixed time/count morphology baseline."""
import collections
import csv
import datetime as dt
import gzip
import json
from pathlib import Path
import numpy as np
from scipy.stats import spearmanr
from sklearn.metrics import roc_auc_score
from threadpoolctl import threadpool_limits

ROOT=Path("/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112")
OUT=Path("/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workload-shortcut-20261112")
BOOTSTRAPS=500
SEED=42

def rows(path):
    opener=gzip.open if str(path).endswith(".gz") else open
    with opener(path,"rt") as f:
        for line in f:
            if line.strip():yield json.loads(line)

def write_rows(path, values):
    with Path(path).open("w") as f:
        for value in values:f.write(json.dumps(value,separators=(",",":"),allow_nan=False)+"\n")

def write_csv(path, values):
    fields=sorted({k for r in values for k in r})
    with Path(path).open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for r in values:
            writer.writerow({k:json.dumps(v) if isinstance(v,(list,dict)) else v for k,v in r.items()})

def primitive_features(features,lengths):
    """Only cached same-direction event count and IAT fields are read."""
    length=np.asarray(lengths,dtype=np.int32)
    intervals=np.expm1(np.asarray(features[:,:,2],dtype=np.float64))
    mask=np.arange(features.shape[1])[None,:]<length[:,None]
    intervals=np.where(mask,intervals,0.)
    span=intervals.sum(1)
    values=np.column_stack((np.log1p(length),np.log1p(span)))
    positive=intervals>0
    count=positive.sum(1)
    mean=span/np.maximum(count,1)
    variance=(intervals*intervals).sum(1)/np.maximum(count,1)-mean*mean
    cv=np.sqrt(np.maximum(variance,0))/np.maximum(mean,1e-12)
    return values,dict(event_count=length,span_ms=span,positive_iat_cv=cv,
                      positive_interval_count=count)

def threshold(values):
    values=np.sort(values)
    if not len(values):raise ValueError("no W1 Pure calibration sequences")
    allowed=int(np.floor(.01*len(values)))
    return float(np.nextafter(values[len(values)-allowed-1],np.inf))

def task_rows(values):
    groups=collections.defaultdict(list)
    for r in values:groups[r["task_uid"]].append(r)
    output=[]
    for task, group in groups.items():
        available=[r["score"] for r in group if r["score"] is not None]
        label=group[0]["label"]
        assert all(r["label"]==label for r in group)
        output.append(dict(task_uid=task,label=label,score=max(available) if available else None,
                           alert=any(r["alert"] for r in group),candidate_count=len(group)))
    return output

def binary_metrics(values):
    labels=np.asarray([r["label"] for r in values])
    observed=np.asarray([r["score"] is not None for r in values])
    alert=np.asarray([r["alert"] for r in values])
    negative=int((labels==0).sum());positive=int((labels==1).sum())
    available_labels=labels[observed]
    auc=(float(roc_auc_score(available_labels,[r["score"] for r in values if r["score"] is not None]))
         if len(set(available_labels))==2 else None)
    fp=int((alert&(labels==0)).sum());tp=int((alert&(labels==1)).sum())
    return dict(fp=fp,negative=negative,tp=tp,positive=positive,
        fpr=fp/negative if negative else None,recall=tp/positive if positive else None,
        auroc=auc,coverage=float(observed.mean()) if len(values) else None,
        pure_coverage=float(observed[labels==0].mean()) if negative else None,
        top_coverage=float(observed[labels==1].mean()) if positive else None,
        scored_pure=int((observed&(labels==0)).sum()),
        scored_top=int((observed&(labels==1)).sum()))

def bootstrap_auc(values,task_ids,draws):
    """Task-cluster bootstrap shares resampling across all model seeds/folds."""
    index={key:i for i,key in enumerate(task_ids)}
    positive=[r for r in values if r["label"]==1 and r["score"] is not None]
    negative=[r for r in values if r["label"]==0 and r["score"] is not None]
    if not positive or not negative:return np.full(len(draws),np.nan)
    ps=np.asarray([r["score"] for r in positive]);ns=np.asarray([r["score"] for r in negative])
    pairs=(ps[:,None]>ns[None,:]).astype(float)+.5*(ps[:,None]==ns[None,:])
    wp=draws[:,[index[r["task_uid"]] for r in positive]]
    wn=draws[:,[index[r["task_uid"]] for r in negative]]
    numerator=((wp@pairs)*wn).sum(1)
    denominator=wp.sum(1)*wn.sum(1)
    result=np.full(len(draws),np.nan)
    np.divide(numerator,denominator,out=result,where=denominator>0)
    return result

def main():
    threadpool_limits(2)
    OUT.mkdir(parents=True,exist_ok=True)
    protocol=dict(run_id="paper3-workload-shortcut-20261112",
        registered_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
        score_source=str(ROOT/"ws6_stress"),
        primary_workload="W4",primary_view="request_offset32",budget=256,
        morphology_score="z(log1p(same-direction observed event count)) + z(log1p(observed span ms))",
        coefficients=[1.,1.],calibration="M0 W1 source Pure calibration fold only",
        component_controls=["event_count","observed_span"],
        model_training=False,new_classifier_fit=False,length_features_used=False,
        bootstrap_unit="task_uid",bootstrap_repetitions=BOOTSTRAPS,bootstrap_seed=SEED,
        no_score_handling="unresolved, included in risk denominator, excluded from AUROC with classwise coverage",
        conclusion_scope="ordering/threshold and morphology association diagnostics")
    (OUT/"protocol.json").write_text(json.dumps(protocol,indent=2)+"\n")
    meta=list(rows(ROOT/"flow_manifest.jsonl"))
    eval_meta=list(rows(ROOT/"ws6_stress/flow_manifest.jsonl"))
    eval_map={r["candidate_id"]:r for r in eval_meta}
    raw=np.load(ROOT/"features.npy",mmap_mode="r")
    lengths=np.load(ROOT/"lengths.npy",mmap_mode="r")
    eraw=np.load(ROOT/"ws6_stress/features.npy",mmap_mode="r")
    elengths=np.load(ROOT/"ws6_stress/lengths.npy",mmap_mode="r")
    source_primitives=[];evaluation_primitives=[];primitive_details=[]
    for d in range(2):
        value,details=primitive_features(raw[:,d],lengths[:,d])
        source_primitives.append(value)
        evalue,edetails=primitive_features(eraw[:,d],elengths[:,d])
        evaluation_primitives.append(evalue);primitive_details.append(edetails)
    eval_index={r["candidate_id"]:i for i,r in enumerate(eval_meta)}
    model_groups=collections.defaultdict(dict)
    per_spec=[];morph_groups=collections.defaultdict(dict)
    morphology_records=[];calibration_records=[]
    for marker in sorted((ROOT/"ws6_stress").glob("*/complete.json")):
        context=marker.parent
        if not (context/"predictions.jsonl.gz").exists():continue
        spec_rows=collections.defaultdict(list)
        for r in rows(context/"predictions.jsonl.gz"):
            if r["workload_type"]!="W4":continue
            spec_rows[(r["method"],r["direction"],r["heldout_wrapper"],r["fold"],r["seed"])].append(r)
        if not spec_rows:continue
        first=next(iter(spec_rows))
        direction=first[1];wrapper=first[2];fold=first[3];d=0 if direction=="up" else 1
        for (method,_,_,_,seed),values in spec_rows.items():
            metric=binary_metrics(values);task_metric=binary_metrics(task_rows(values))
            per_spec.append(dict(method=method,direction=direction,wrapper=wrapper,fold=fold,seed=seed,
                **metric,task_auroc=task_metric["auroc"],task_fpr=task_metric["fpr"],
                task_recall=task_metric["recall"],task_pure_coverage=task_metric["pure_coverage"],
                task_top_coverage=task_metric["top_coverage"]))
            model_groups[(method,direction,wrapper)][(fold,seed)]=values
        split=json.loads((ROOT/"contexts"/context.name/"split.json").read_text())
        source=[i for i in split["calibration"] if meta[i]["condition"]=="pure" and lengths[i,d]>0]
        assert source
        mu=source_primitives[d][source].mean(0)
        sd=np.maximum(source_primitives[d][source].std(0),.1)
        w4_ids=[i for i,r in enumerate(eval_meta) if r["wrapper"]==wrapper and r["workload_type"]=="W4"]
        zcal=(source_primitives[d][source]-mu)/sd
        ztest=(evaluation_primitives[d]-mu)/sd
        for name,source_scores,test_scores in (
            ("shape_count_time",zcal.sum(1),ztest.sum(1)),
            ("event_count_only",zcal[:,0],ztest[:,0]),
            ("observed_span_only",zcal[:,1],ztest[:,1])):
            cutoff=threshold(source_scores)
            values=[]
            for i in w4_ids:
                item=eval_meta[i]
                score=float(test_scores[i]) if elengths[i,d]>0 else None
                values.append(dict(candidate_id=item["candidate_id"],task_uid=item["task_uid"],
                    label=int(item["condition"]=="top"),region=item["region"],
                    score=score,alert=bool(score is not None and score>=cutoff)))
                morphology_records.append(dict(method=name,direction=direction,wrapper=wrapper,fold=fold,
                    candidate_id=item["candidate_id"],task_uid=item["task_uid"],label=int(item["condition"]=="top"),
                    source_threshold=cutoff,score=score,alert=bool(score is not None and score>=cutoff)))
            morph_groups[(name,direction,wrapper)][(fold,0)]=values
            metric=binary_metrics(values);tm=binary_metrics(task_rows(values))
            per_spec.append(dict(method=name,direction=direction,wrapper=wrapper,fold=fold,seed=0,
                **metric,task_auroc=tm["auroc"],task_fpr=tm["fpr"],task_recall=tm["recall"],
                task_pure_coverage=tm["pure_coverage"],task_top_coverage=tm["top_coverage"]))
            calibration_records.append(dict(method=name,direction=direction,wrapper=wrapper,fold=fold,
                pure_source_sequences=len(source),mean=mu.tolist(),std=sd.tolist(),
                cutoff=cutoff,beta=.01,source_fold=(fold+1)%5))
        print("CONTEXT",context.name,flush=True)
    write_csv(OUT/"w4_per_spec.csv",per_spec)
    write_rows(OUT/"shape_calibration.jsonl",calibration_records)
    write_rows(OUT/"shape_predictions.jsonl",morphology_records)
    combined=dict(model_groups);combined.update(morph_groups)
    primary=[]
    for (method,direction,wrapper),specs in sorted(combined.items()):
        task_ids=sorted({r["task_uid"] for values in specs.values() for r in values})
        draws=np.random.default_rng(SEED).multinomial(len(task_ids),np.ones(len(task_ids))/len(task_ids),size=BOOTSTRAPS)
        metrics=[];aucs=[];task_aucs=[]
        correlations=[]
        for _,values in sorted(specs.items()):
            task_values=task_rows(values);fm=binary_metrics(values);tm=binary_metrics(task_values)
            metrics.append(dict(fm,task_auroc=tm["auroc"],task_fpr=tm["fpr"],task_recall=tm["recall"],
                task_pure_coverage=tm["pure_coverage"],task_top_coverage=tm["top_coverage"],
                negative_tasks=tm["negative"],positive_tasks=tm["positive"]))
            aucs.append(bootstrap_auc(values,task_ids,draws));task_aucs.append(bootstrap_auc(task_values,task_ids,draws))
            d=0 if direction=="up" else 1
            for label in (0,1):
                scored=[r for r in values if r["label"]==label and r["score"] is not None]
                if len(scored)>2:
                    indices=[eval_index[r["candidate_id"]] for r in scored]
                    shape=evaluation_primitives[d][indices].sum(1)
                    scores=np.asarray([r["score"] for r in scored])
                    if len(set(scores))>1 and len(set(shape))>1:
                        correlation=float(spearmanr(shape,scores).statistic)
                        correlations.append((label,correlation))
        result=dict(method=method,direction=direction,wrapper=wrapper,model_specifications=len(specs),
            unique_tasks=len(task_ids),unique_negative_flows=metrics[0]["negative"],
            unique_positive_flows=metrics[0]["positive"],negative_tasks=metrics[0]["negative_tasks"],
            positive_tasks=metrics[0]["positive_tasks"],auroc_ci95=np.nanquantile(np.nanmean(aucs,axis=0),[.025,.975]).tolist(),
            task_auroc_ci95=np.nanquantile(np.nanmean(task_aucs,axis=0),[.025,.975]).tolist())
        for key in ("auroc","task_auroc","fpr","recall","coverage","pure_coverage","top_coverage",
                    "task_fpr","task_recall","task_pure_coverage","task_top_coverage"):
            valid=[r[key] for r in metrics if r[key] is not None]
            result["mean_"+key]=float(np.mean(valid)) if valid else None
        for label in (0,1):
            valid=[v for y,v in correlations if y==label]
            result["shape_rank_correlation_"+("pure" if label==0 else "top")]=float(np.mean(valid)) if valid else None
        primary.append(result)
    write_csv(OUT/"w4_by_carrier.csv",primary)
    aggregate=[]
    by_method=collections.defaultdict(list)
    for r in primary:by_method[(r["method"],r["direction"])].append(r)
    for (method,direction),values in sorted(by_method.items()):
        r=dict(method=method,direction=direction,carrier_count=len(values))
        for key in ("mean_auroc","mean_task_auroc","mean_fpr","mean_recall","mean_coverage",
                    "mean_pure_coverage","mean_top_coverage","mean_task_fpr","mean_task_recall"):
            valid=[x[key] for x in values if x[key] is not None]
            r["macro_"+key.removeprefix("mean_")]=float(np.mean(valid)) if valid else None
        aggregate.append(r)
    # Timing/regularity descriptions use the cached IAT column only.
    descriptions=[]
    for d,direction in enumerate(("up","down")):
        detail=primitive_details[d]
        for wrapper in sorted({r["wrapper"] for r in eval_meta if r["workload_type"]=="W4"}):
            for condition in ("pure","top"):
                indices=[i for i,r in enumerate(eval_meta) if r["wrapper"]==wrapper and
                         r["workload_type"]=="W4" and r["condition"]==condition and elengths[i,d]>0]
                descriptions.append(dict(direction=direction,wrapper=wrapper,condition=condition,
                    scorable_flows=len(indices),
                    median_event_count=float(np.median(detail["event_count"][indices])) if indices else None,
                    median_span_ms=float(np.median(detail["span_ms"][indices])) if indices else None,
                    median_positive_iat_cv=float(np.median(detail["positive_iat_cv"][indices])) if indices else None))
    write_csv(OUT/"w4_time_count_descriptions.csv",descriptions)
    summary=dict(status="complete",run_id=protocol["run_id"],completed_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
        source_run="paper3-m0-20261112",workload="W4",aggregates=aggregate,
        per_carrier=primary,protocol=protocol,model_training_runs=0,
        artifact_files=["w4_per_spec.csv","w4_by_carrier.csv","shape_calibration.jsonl",
                        "shape_predictions.jsonl","w4_time_count_descriptions.csv"],
        no_score_policy=protocol["no_score_handling"],bootstrap_notes="same task resample shared across model folds/seeds",
        permitted_use="diagnostic_only",confirmation_used=False,
        causal_status="association and shift diagnosis; baseline features do not identify protocol-specific mechanisms")
    (OUT/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print(json.dumps(dict(status="complete",aggregates=aggregate)),flush=True)

if __name__=="__main__":main()

