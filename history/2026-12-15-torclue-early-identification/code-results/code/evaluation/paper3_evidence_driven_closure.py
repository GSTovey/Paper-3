"""Run the single registered evidence-to-interaction comparison on frozen A1 development data."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

import numpy as np

from paper3_a1_stage_evaluate import BOOT, BOOT_SEED, csv_out, score_draws, site_resamples
from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json, write_records
from paper3_direction_a_metrics import METRICS, interval_fields
from paper3_direction_a_refinement_features import assemble, blocks
from paper3_evidence_guided_readout import COORDINATES, evidence_columns, fit_masked, magnitude_columns, phase_mask
from paper3_unified_migration import digest_observations, observation_id, train_evidence
from paper3_unified_recognition import context_levels, predictor, select_matrix
from paper3_w4m_structure_events import file_digest


REPRESENTATION = "V2+mask"
MODES = ("fixed", "magnitude", "evidence")
COMPARISONS = (("evidence","magnitude"),("evidence","fixed"),("magnitude","fixed"))
PHASES = ("E","M","L")


def inputs(args):
    bank = args.parent/"results"
    receipt = read_json(bank/"receipt.json")
    if (receipt["status"]!="complete_development_framework"
            or file_digest(args.features)!=receipt["inputs_sha256"]["ordinary"]):
        raise ValueError("Frozen observation identity differs from the model bank")
    source = {f.name:file_digest(f) for f in sorted(Path(__file__).resolve().parent.glob("*.py"))}
    if any(source.get(k)!=v for k,v in receipt["source_sha256"].items()):
        raise ValueError("An inherited source implementation differs from the source bank")
    files = ("models.jsonl.gz","source-evidence-rule.csv","evidence-index.json","predictions.jsonl.gz")
    hashes = {f:file_digest(bank/f) for f in files}
    if any(receipt["artifacts_sha256"][k]!=v for k,v in hashes.items()):
        raise ValueError("A reused artifact differs from the frozen run")
    evidence = read_json(bank/"evidence-index.json")
    if len(evidence["conditions"])!=43 or len(evidence["features"])!=39:
        raise ValueError("Evidence matrix dimension changed")
    return dict(parent_run=receipt["run_id"],parent_receipt_sha256=file_digest(bank/"receipt.json"),
                features_sha256=file_digest(args.features),parent_artifacts_sha256=hashes,source_sha256=source,
                plan_sha256=file_digest(args.plan))


def design():
    return dict(variants=list(MODES),representations=list(COORDINATES),source="stage/joint",
                phases=list(PHASES),working_point=0.,lambda_l2=1.,site_folds=5,
                draws=BOOT,seed=BOOT_SEED,source_window_weight="1/3",comparison_budget="same K per fold",
                reports=["phase×carrier","phase_macro","overall_macro"])


def freeze(args):
    write_json(args.protocol,dict(status="frozen_before_fit",run_id=args.run_id,frozen_utc=utc_now(),
                                  git_parent=args.git_parent,design=design(),**inputs(args)))


def equivalent_source_evidence(training, fold, archived):
    identity = digest_observations("stage",training)
    fresh = train_evidence("stage","joint",fold,training)
    keyed = {(r["carrier"],r["feature"]):r for r in archived}
    if len(keyed)!=len(fresh):
        raise ValueError("Frozen evidence and recomputation have different coverage")
    fields = ("recommendation","training_evidence","source_identity_sha256","seen_phases","supported_estimates")
    for row in fresh:
        old = keyed[row["carrier"],row["feature"]]
        if (row["source_identity_sha256"]!=identity or any(str(row[k])!=old[k] for k in fields)):
            raise ValueError("A site-held source evidence rule could not be reproduced")
    return fresh


def evaluation_rows(rows,scores):
    resamples = site_resamples(rows)
    outputs,contrasts,all_cells = [],[],defaultdict(list)

    def report(info,arrays):
        for mode,a in arrays.items():
            row = info | {"mode":mode}
            for key,values in zip(METRICS,a,strict=True):
                row.update(interval_fields(values,key))
            outputs.append(row)
        for l,r in COMPARISONS:
            row = info | {"left":l,"right":r}
            for key,values in zip(METRICS,arrays[l]-arrays[r],strict=True):
                row.update(interval_fields(values,key+"_delta"))
            contrasts.append(row)

    for phase in PHASES:
        for carrier in sorted({r["carrier"] for r in rows}):
            ix = [np.array([i for i,r in enumerate(rows) if (r["carrier"],r["phase"],r["fold"])==
                            (carrier,phase,fold)]) for fold in range(5)]
            if any(not len(i) for i in ix):
                raise ValueError("A frozen cell lacks an expected fold")
            groups = [[rows[i] for i in indices] for indices in ix]
            arrays = {mode:np.mean([score_draws(score[i],group,resamples) for i,group in zip(ix,groups,strict=True)],
                                  axis=0) for mode,score in scores.items()}
            n = sum(len(x) for x in ix)//2
            report(dict(phase=phase,carrier=carrier,pair_windows=n),arrays)
            all_cells[phase].append((n,arrays))
    all_cells["all"] = [x for p in PHASES for x in all_cells[p]]
    for phase,entries in all_cells.items():
        arrays = {mode:np.mean([a[mode] for _,a in entries],axis=0) for mode in MODES}
        report(dict(phase=phase,carrier="macro",pair_windows=sum(n for n,_ in entries)),arrays)
    return outputs,contrasts


def run(args):
    start = utc_now()
    protocol = read_json(args.protocol)
    identity = inputs(args)
    if (protocol["status"]!="frozen_before_fit" or protocol["design"]!=design()
            or any(protocol[k]!=v for k,v in identity.items())):
        raise ValueError("Inputs or design differ from the freeze")

    bank = args.parent/"results"
    full = {r["fold"]:r for r in records(bank/"models.jsonl.gz")
            if r["suite"]=="stage" and r["source"]=="joint" and r["representation"]==REPRESENTATION and r["readout"]=="interaction"}
    if set(full)!=set(range(5)):
        raise ValueError("Expected five archived full readouts")
    with (bank/"source-evidence-rule.csv").open(encoding="utf-8") as stream:
        archived = defaultdict(list)
        for r in csv.DictReader(stream):
            if r["suite"]=="stage" and r["source"]=="joint":
                archived[int(r["fold"])].append(r)

    rows = [r for r in records(args.features) if r["phase"] in PHASES]
    if len(rows)!=3522 or len({r["pair"] for r in rows})!=587:
        raise ValueError("The six-carrier three-window cohort differs")
    matrix = assemble(blocks(rows,2),REPRESENTATION)
    if matrix.x.shape!=(len(rows),len(COORDINATES)):
        raise ValueError("The frozen representation differs")
    folds = np.asarray([r["fold"] for r in rows])
    scores = {name:np.full(len(rows),np.nan) for name in MODES}
    layouts,masks,models = [],[],[]
    full_replay_error = None
    for fold in range(5):
        train,test = folds!=fold,folds==fold
        training,testing = [[r for r,include in zip(rows,sel,strict=True) if include] for sel in (train,test)]
        if {r["site"] for r in training}&{r["site"] for r in testing}:
            raise ValueError("An evaluation site appeared in model construction")
        saved = full[fold]
        source_id = digest_observations("stage",training)
        levels = context_levels(training)
        if (saved["source_identity_sha256"]!=source_id or saved["parameters"]["levels"]!=levels
                or len(levels)!=5 or tuple(saved["parameters"]["groups"])!=matrix.groups):
            raise ValueError("Archived and current model input contracts differ")
        evidence = equivalent_source_evidence(training,fold,archived[fold])
        guided = evidence_columns(evidence)
        conventional,norm = magnitude_columns(saved["parameters"],len(guided))
        labels = np.array([int(r["condition"]=="top") for r in training])
        weights = np.full(len(labels),1/3)
        x1,x2 = select_matrix(matrix,train),select_matrix(matrix,test)
        scores["fixed"][test] = predictor(saved["parameters"])(x2,testing)["score"]
        if fold==0:
            replay,params = fit_masked(x1,labels,weights,training,levels,phase_mask(levels,range(27)))
            full_replay_error = float(np.max(np.abs(predictor(replay)(x2,testing)["score"]-scores["fixed"][test])))
            if full_replay_error>1e-10:
                raise ValueError("Full mask did not reproduce the ordinary readout")

        by_feature = defaultdict(list)
        for e in evidence:
            by_feature[e["feature"]].append({"carrier":e["carrier"],"recommendation":e["recommendation"],
                                             "phase_support":json.loads(e["training_evidence"])})
        for i,name in enumerate(COORDINATES):
            masks.append(dict(fold=fold,feature_index=i,feature=name,group=matrix.groups[i],
                              evidence_selected=i in guided,magnitude_selected=i in conventional,
                              phase_slope_norm=float(norm[i]),source_identity_sha256=source_id,
                              evidence=json.dumps(by_feature[name],separators=(",",":"))))
        for mode,sel in (("fixed",list(range(len(COORDINATES)))),("magnitude",conventional),("evidence",guided)):
            mask = phase_mask(levels,sel)
            n_parameters = 1+len(COORDINATES)+len(levels)+int(mask.sum())
            if mode!="fixed":
                params,fitted_count = fit_masked(x1,labels,weights,training,levels,mask)
                if fitted_count!=n_parameters or np.any(np.asarray(params["deviations"])[~mask]):
                    raise ValueError("Retained interaction count differs from the design")
                exported = json.loads(json.dumps(params,allow_nan=False))
                scores[mode][test] = predictor(exported)(x2,testing)["score"]
                models.append(dict(fold=fold,mode=mode,parameters=exported,source_identity_sha256=source_id,
                                   threshold=0.,phase_coordinates=[COORDINATES[i] for i in sel]))
            layouts.append(dict(fold=fold,mode=mode,phase_coordinates=len(sel),fitted_parameters=n_parameters,
                                training_sites=len({r["site"] for r in training}),testing_sites=len({r["site"] for r in testing}),
                                training_windows=len(training),testing_windows=len(testing),source_identity_sha256=source_id))

    if not all(np.isfinite(s).all() for s in scores.values()):
        raise ValueError("Evaluation has missing predictions")
    old_stage={}
    for r in records(bank/"predictions.jsonl.gz"):
        part = r["model_id"].split("/")
        if part[:4]==["stage","joint",REPRESENTATION,"interaction"]:
            old_stage[r["observation"]]=r["score"]
    if len(old_stage)!=len(rows):
        raise ValueError("Frozen baseline predictions have changed coverage")
    baseline_delta=max(abs(old_stage[observation_id("stage",r)]-s) for r,s in zip(rows,scores["fixed"],strict=True))
    if baseline_delta>1e-10:
        raise ValueError("Reopened baseline did not reproduce archived scores")

    metrics,contrasts = evaluation_rows(rows,scores)
    for name,table in (("metrics",metrics),("contrasts",contrasts),("fit-layout",layouts),("coordinate-trace",masks)):
        csv_out(args.output/(name+".csv"),table,tuple(table[0]))
    write_records(args.output/"masked-models.jsonl.gz",models)
    write_records(args.output/"predictions.jsonl.gz",(
        dict(observation=observation_id("stage",r),fold=r["fold"],site=r["site"],pair=r["pair"],
             phase=r["phase"],carrier=r["carrier"],condition=r["condition"],mode=mode,score=float(s))
        for mode,values in scores.items() for r,s in zip(rows,values,strict=True)
    ))
    write_json(args.output/"receipt.json",dict(
        status="complete_development_closure",run_id=protocol["run_id"],started_utc=start,completed_utc=utc_now(),
        protocol_sha256=file_digest(args.protocol),site_folds=5,visits=1174,observations=len(rows),paired_visits=587,
        fitted_models=len(models),baseline_reused=5,source_rule_rows_verified=len(masks)*6,
        prediction_rows=len(rows)*len(MODES),full_mask_replay_max_error=full_replay_error,
        archived_baseline_max_error=float(baseline_delta),**identity,
        artifacts_sha256={p.name:file_digest(p) for p in sorted(args.output.iterdir()) if p.is_file()},
    ))
    print("Completed 10 masked fits and verified 5 archived baselines",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    for mode in ("freeze","run"):
        command=sub.add_parser(mode)
        for argument in ("parent","features","plan","protocol"):
            command.add_argument("--"+argument,type=Path,required=True)
        if mode=="freeze":
            command.add_argument("--run-id",required=True)
            command.add_argument("--git-parent",required=True)
        else:
            command.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    {"freeze":freeze,"run":run}[args.command](args)


if __name__=="__main__":
    main()
