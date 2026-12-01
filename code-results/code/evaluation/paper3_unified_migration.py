"""Train a portable model bank and evaluate fixed-rule transfer on registered cohorts."""

from collections import defaultdict
from hashlib import sha256
from itertools import product
import json

import numpy as np

from paper3_a1_stage_evaluate import csv_out, score_draws, site_resamples
from paper3_budgeted_transfer_data import FEATURES, write_records
from paper3_direction_a_mechanism_data import ARMS, CONFIGURATIONS, matched_blocks
from paper3_direction_a_metrics import interval_fields
from paper3_direction_a_refinement_features import AVAILABILITY_ORDER, assemble, blocks
from paper3_unified_evidence import annotated, evidence_cell, pair_rows
from paper3_unified_recognition import (
    REPRESENTATIONS, fit_artifact, predictor, select_matrix, source_workpoint,
)


PHASES = ("E","M","L")
WORKLOADS = ("W2","W4m")
HEADS = tuple(product(REPRESENTATIONS,("interaction","lightgbm")))
CONFIG_HEADS = (("V0","logistic"),("V1","logistic"),("V2+mask","interaction"),
                ("V0","lightgbm"),("V2+mask","lightgbm"))


def jobs(rows, suite):
    if suite=="stage":
        scopes,heads,field=PHASES,HEADS,"phase"
    elif suite=="workload":
        scopes,heads,field=WORKLOADS,HEADS,"workload"
    else:
        scopes,heads,field=ARMS,CONFIG_HEADS,"carrier"
    identity={r["task_id"]:i for i,r in enumerate(rows)} if suite=="configuration" else {}
    for source in (*scopes,"joint") if suite!="configuration" else scopes:
        train=[i for i,r in enumerate(rows) if source=="joint" or r[field]==source]
        targets={target:[i for i,r in enumerate(rows) if r[field]==target] for target in scopes}
        if suite=="configuration":
            targets={source:targets[source]}
            for a,b in CONFIGURATIONS:
                if a==source:
                    targets[b]=sorted(identity[r["task_id"]] for q in matched_blocks(rows,a,b) for r in q[2:])
        yield source,np.asarray(train),{k:np.asarray(v) for k,v in targets.items()},heads


def observation_id(suite,r):
    return f'{suite}/{r["region"]}/{r["attempt"]}/{r["phase"]}'


def digest_observations(suite,rows):
    identities=sorted(observation_id(suite,r) for r in rows)
    return sha256(("\n".join(identities)+"\n").encode()).hexdigest()


def train_evidence(suite,source,fold,training):
    """Describe the trained phase support and recommend the grouping only from those pairs."""
    if suite!="stage":
        return []
    pairs=list(pair_rows([annotated(r) for r in training]))
    groups=defaultdict(list)
    for p in pairs:
        groups[p["carrier"],p["phase"]].append(p)
    choices=[]
    for carrier in sorted({key[0] for key in groups}):
        phases=sorted(p for c,p in groups if c==carrier)
        names=(*FEATURES,*AVAILABILITY_ORDER,
               *(f"{d}_{metric}_{tail}" for d in ("up","down")
                 for metric in ("early_time","relative_short") for tail in ("mass","complement")))
        for feature in names:
            observations=[]
            for phase in phases:
                cell=evidence_cell(f"{carrier}/{phase}",feature,groups[carrier,phase])
                lo,hi=cell["order_low"],cell["order_high"]
                direction=1 if lo is not None and lo>.5 else -1 if hi is not None and hi<.5 else 0
                observations.append((phase,cell["pairs_valid"],direction))
            directions=[d for _,_,d in observations if d]
            recommendation=("insufficient_phase_coverage" if len(phases)<2 else
                            "condition_specific" if {-1,1}<=set(directions) else
                            "shared_direction" if len(directions)>=2 else "undetermined")
            choices.append(dict(suite=suite,source=source,fold=fold,carrier=carrier,feature=feature,
                                seen_phases="/".join(phases),supported_estimates=len(directions),recommendation=recommendation,
                                training_evidence=json.dumps(observations,separators=(",",":")),
                                source_identity_sha256=digest_observations(suite,training)))
    return choices


def fit_suite(suite,rows):
    features=blocks(rows,2)
    matrices={rep:assemble(features,rep) for rep in REPRESENTATIONS}
    labels=np.asarray([int(row["condition"]=="top") for row in rows])
    folds=np.asarray([row["fold"] for row in rows])
    output,index,models,screening,threshold_data=[],[],[],[],[]
    scores,decisions={},{}
    for source,train_scope,targets,heads in jobs(rows,suite):
        weights=np.full(len(rows),1/3 if suite=="stage" and source=="joint" else 1.)
        for fold in range(5):
            outer_train=train_scope[folds[train_scope]!=fold]
            t_rows=[rows[i] for i in outer_train]
            t_sites={r["site"] for r in t_rows}
            evaluation={target:ids[folds[ids]==fold] for target,ids in targets.items()}
            if any(rows[i]["site"] in t_sites for ids in evaluation.values() for i in ids):
                raise ValueError("Source fit shares a site with target evaluation")
            membership=digest_observations(suite,t_rows)
            screening.extend(train_evidence(suite,source,fold,t_rows))
            for rep,head in heads:
                matrix=matrices[rep]
                nested=np.full(len(outer_train),np.nan)
                count=0
                for split in sorted({r["fold"] for r in t_rows}):
                    held=folds[outer_train]==split
                    source_fit,source_val=outer_train[~held],outer_train[held]
                    val_rows=[rows[i] for i in source_val]
                    if {rows[i]["site"] for i in source_fit} & {r["site"] for r in val_rows}:
                        raise ValueError("Source-workpoint split crosses sites")
                    model=fit_artifact(select_matrix(matrix,source_fit),[rows[i] for i in source_fit],
                                       labels[source_fit],weights[source_fit],head)
                    nested[held]=predictor(model)(select_matrix(matrix,source_val),val_rows)["score"]
                    count+=1
                cut,cv_ber=source_workpoint(nested,labels[outer_train],weights[outer_train])
                artifact=fit_artifact(select_matrix(matrix,outer_train),t_rows,labels[outer_train],weights[outer_train],head)
                model_id=f"{suite}/{source}/{rep}/{head}/{fold}"
                threshold_data.extend(dict(model_id=model_id,observation=observation_id(suite,rows[i]),
                                           fold=int(folds[i]),condition=rows[i]["condition"],
                                           weight=float(weights[i]),score=float(s))
                                      for i,s in zip(outer_train,nested,strict=True))
                meta=dict(model_id=model_id,suite=suite,source=source,fold=fold,representation=rep,readout=head,
                          source_visits=len(t_rows),source_sites=len(t_sites),source_identity_sha256=membership,
                          threshold_zero=0.,threshold_source_cv=cut,source_cv_ber=cv_ber,inner_fits=count,
                          condition_levels=json.dumps(artifact["levels"],separators=(",",":")))
                index.append(meta)
                saved=meta|{"parameters":artifact}
                models.append(saved)
                evaluate=predictor(json.loads(json.dumps(saved,allow_nan=False))["parameters"])
                for target,ids in evaluation.items():
                    if len(ids)==0:
                        continue
                    trial=source,target,rep,head
                    raw=evaluate(select_matrix(matrix,ids),[rows[i] for i in ids])["score"]
                    if not np.isfinite(raw).all():
                        raise ValueError("Nonfinite prediction from the reopened classifier")
                    scores.setdefault(trial,np.full(len(rows),np.nan))[ids]=raw
                    decisions.setdefault(trial,np.full(len(rows),np.nan))[ids]=raw-cut
                    output.extend(dict(model_id=model_id,target=target,observation=observation_id(suite,rows[i]),
                                       score=float(v),decision_zero=int(v>=0),decision_source_cv=int(v>=cut))
                                  for i,v in zip(ids,raw,strict=True))
    return models,index,output,threshold_data,scores,decisions,screening


def summarize(suite,rows,scores,decisions):
    rankings,bers=[],[]
    site_draws=site_resamples(rows)
    for (src,dst,rep,head),values in sorted(scores.items()):
        selected=np.flatnonzero(np.isfinite(values))
        carriers=sorted({rows[i]["carrier"] for i in selected})
        macro=[]
        for carrier in carriers:
            use=[i for i in selected if rows[i]["carrier"]==carrier]
            folds=[[i for i in use if rows[i]["fold"]==f] for f in range(5)]
            base=[]; changed=[]
            for ids in folds:
                if ids:
                    cohort=[rows[i] for i in ids]
                    base.append(score_draws(values[ids],cohort,site_draws))
                    changed.append(score_draws(decisions[src,dst,rep,head][ids],cohort,site_draws)[1])
            rep_score=np.mean(base,axis=0)
            cv_ber=np.mean(changed,axis=0)
            macro.append((rep_score,cv_ber,len(use)//2))
            key=dict(suite=suite,source=src,target=dst,representation=rep,readout=head,carrier=carrier,
                     pairs=len(use)//2,sites=len({rows[i]["site"] for i in use}))
            add_metrics(rankings,bers,key,rep_score,cv_ber)
        if suite!="configuration":
            key=dict(suite=suite,source=src,target=dst,representation=rep,readout=head,carrier="macro",
                     pairs=sum(z[2] for z in macro),sites=len({rows[i]["site"] for i in selected}))
            add_metrics(rankings,bers,key,np.mean([z[0] for z in macro],axis=0),np.mean([z[1] for z in macro],axis=0))
    return rankings,bers


def add_metrics(rankings,bers,key,ranks,cv_ber):
    rankings.append(key | interval_fields(ranks[0],"auc") | interval_fields(ranks[2],"pair_order"))
    bers.append(key | interval_fields(ranks[1],"ber_zero") | interval_fields(cv_ber,"ber_source_cv")
                | interval_fields(cv_ber-ranks[1],"source_cv_minus_zero"))


def model_bank(output,ordinary,c1):
    parts={"stage":[r for r in ordinary if r["phase"]!="full"],
           "workload":[r for r in ordinary if r["phase"]=="full"],"configuration":c1}
    outputs={key:[] for key in ("models","model-index","predictions","source-oof","migration-ranking",
                                 "migration-ber","source-evidence-rule","observation-index")}
    for suite,rows in parts.items():
        results=fit_suite(suite,rows)
        models,index,pred,threshold,scores,decisions,screen=results
        ranks,bers=summarize(suite,rows,scores,decisions)
        tags=("attempt","carrier","phase","workload","fold","region","pair","site","condition")
        obs=[dict(observation=observation_id(suite,r),suite=suite,**{k:r[k] for k in tags}) for r in rows]
        for key,data in zip(outputs,(models,index,pred,threshold,ranks,bers,screen,obs),strict=True):
            outputs[key].extend(data)
        print(suite,len(models),"outer models",sum(r["inner_fits"] for r in index),"source-only inner fits",flush=True)
    for name,rows in outputs.items():
        if name in {"models","predictions","source-oof","observation-index"}:
            write_records(output/(name+".jsonl.gz"),rows)
        else:
            csv_out(output/(name+".csv"),rows,tuple(rows[0]))
    return {key:len(x) for key,x in outputs.items()}
