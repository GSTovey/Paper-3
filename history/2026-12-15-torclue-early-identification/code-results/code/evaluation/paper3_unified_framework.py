"""Bind the development evidence catalogue and run the unified framework."""

import argparse
import ast
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
import shutil

import lightgbm as lgb
import numpy as np
import scipy

from paper3_a1_stage_evaluate import BOOT, BOOT_SEED, LGB_PARAMS, ROUNDS, csv_out
from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_direction_a_mechanism_data import CONFIGURATIONS
from paper3_unified_evidence import annotated, build, pair_rows, w1_observations
from paper3_unified_migration import CONFIG_HEADS, HEADS, model_bank
from paper3_w4m_structure_events import file_digest


def inputs(args):
    return dict(
        ordinary=args.prototype/"extraction/features.jsonl.gz",
        c1=args.mechanism/"c1/features.jsonl.gz",
        a1=args.a1/"preflight/window-audit.jsonl.gz",
        w1_manifest=args.rq1/"coverage/allowed-pairs.jsonl.gz",
        w1_stats=args.rq1/"extraction/features.jsonl.gz",
        rq1_metrics=args.rq1/"evaluation/budget-metrics.csv",
        old_development_scores=args.refinement/"results/predictions.csv.gz",
        old_development_identities=args.refinement/"results/observations.csv.gz",
        old_c1_scores=args.mechanism/"results/c1-predictions.jsonl.gz",
    )


def settings():
    return dict(bins=2, ordinary_heads=[list(h) for h in HEADS], c1_heads=[list(h) for h in CONFIG_HEADS],
                c1_comparisons=[list(h) for h in CONFIGURATIONS], stage_sources=["E","M","L","joint"],
                workload_sources=["W2","W4m","joint"], source_workpoint="inner site-held OOF minimum BER, ties nearest zero",
                context_fields=["observed transport","scheduled window start when present in two source levels"],
                evidence_bootstrap=BOOT, bootstrap_seed=BOOT_SEED, trees=LGB_PARAMS, lightgbm_rounds=ROUNDS)


def bindings(args):
    file = inputs(args)
    proto=read_json(args.prototype/"extraction/coverage.json")
    c1=read_json(args.mechanism/"c1/coverage.json")
    windows=read_json(args.a1/"preflight/preflight.json")
    rq1=read_json(args.rq1/"protocol.json")
    refinement=read_json(args.refinement/"results/receipt.json")
    c1_run=read_json(args.mechanism/"results/receipt.json")
    rq1_run=read_json(args.rq1/"evaluation/complete.json")
    expected=dict(
        ordinary=proto["data_sha256"], c1=c1["data_sha256"], a1=windows["ledger_sha256"],
        w1_manifest="1b0f4d9b4bb2872184df56084759a3a7d04cc67aed43c60bb68fefa9dac494ba",
        w1_stats=rq1["features_sha256"],
        old_development_scores=refinement["artifacts_sha256"]["predictions.csv.gz"],
        old_development_identities=refinement["artifacts_sha256"]["observations.csv.gz"],
        old_c1_scores=c1_run["artifacts_sha256"]["c1-predictions.jsonl.gz"],
        rq1_metrics=rq1_run["files_sha256"]["budget-metrics.csv"],
    )
    results={key:file_digest(path) for key,path in file.items()}
    if results!=expected or results["ordinary"]!=refinement["data_sha256"] or results["c1"]!=c1_run["c1_data_sha256"]:
        raise ValueError("The authorized predecessor artifacts differ from the frozen identity")
    source={name.name:file_digest(name) for name in sorted(Path(__file__).resolve().parent.glob("*.py"))}
    for older in (refinement,c1_run):
        if any(source.get(k)!=v for k,v in older["source_sha256"].items()):
            raise ValueError("Prior readouts and evidence code differ from the recorded snapshot")
    result=dict(inputs_sha256=results, source_sha256=source, plan_sha256=file_digest(args.plan),
                source_runs={name:getattr(args,name).name for name in ("prototype","mechanism","a1","refinement","rq1")})
    if args.reuse_model_bank:
        receipt=validated_bank(args.reuse_model_bank,results,source)
        result["reused_bank_run"]=receipt["run_id"]
        result["reused_bank_receipt_sha256"]=file_digest(args.reuse_model_bank/"receipt.json")
    return result


def validated_bank(bundle,inputs,source):
    receipt=read_json(bundle/"receipt.json")
    prior=bundle.parent/"protocol.json"
    protocol=read_json(prior)
    rechecked={"paper3_unified_framework.py","paper3_unified_evidence.py"}
    if (receipt["status"]!="complete_development_framework" or file_digest(prior)!=receipt["protocol_sha256"]
            or protocol["settings"]!=settings()
            or any(receipt["inputs_sha256"][k]!=inputs[k] for k in ("ordinary","c1"))
            or any(source.get(k)!=v for k,v in receipt["source_sha256"].items() if k not in rechecked)):
        raise ValueError("Requested reused bank has different training inputs, settings, or implementation")
    from_file=bundle.parent/"source/paper3_unified_evidence.py"
    here=Path(__file__).resolve().parent/"paper3_unified_evidence.py"
    used={"annotated","pair_rows","evidence_cell","cluster_estimates","pair_win"}

    def definitions(path):
        return {f.name:ast.dump(f) for f in ast.parse(path.read_text(encoding="utf-8")).body
                if isinstance(f,ast.FunctionDef) and f.name in used}

    if (file_digest(from_file)!=receipt["source_sha256"][from_file.name]
            or definitions(from_file)!=definitions(here) or set(definitions(here))!=used):
        raise ValueError("The source-only evidence rule differs from the validated bank")
    return receipt


def recover_bank(output,bundle):
    old=read_json(bundle/"receipt.json")
    file_for={
        "models":"models.jsonl.gz","model-index":"model-index.csv","predictions":"predictions.jsonl.gz",
        "source-oof":"source-oof.jsonl.gz","migration-ranking":"migration-ranking.csv",
        "migration-ber":"migration-ber.csv","source-evidence-rule":"source-evidence-rule.csv",
        "observation-index":"observation-index.jsonl.gz",
    }
    for name in file_for.values():
        source=bundle/name
        if file_digest(source)!=old["artifacts_sha256"][name]:
            raise ValueError(f"Reused bank checksum mismatch: {name}")
        with source.open("rb") as input_handle, (output/name).open("xb") as output_handle:
            shutil.copyfileobj(input_handle,output_handle)
    return old["model_outputs"]


def freeze(args):
    write_json(args.protocol,dict(run_id=args.run_id,git_parent=args.git_parent,status="frozen_before_fit",
                                  frozen_utc=utc_now(),settings=settings(),**bindings(args)))


def archive_index(output, history):
    with history.open(encoding="utf-8") as stream:
        data=[r for r in csv.DictReader(stream) if r["method"] in {"M0","M6"}]
    keys=("scenario","method","pair_budget","eval_runs","auroc","ber","macro_f1")
    rows=[dict(archive="budgeted_transfer_rq1",scope="Chicago complete bidirectional historical protocol",
               **{k:r[k] for k in keys}) for r in data]
    csv_out(output/"historical-migration-index.csv",rows,tuple(rows[0]))


def recover_previous(output,paths):
    model={r["model_id"]:r for r in records(output/"models.jsonl.gz")}
    obs={r["observation"]:r for r in records(output/"observation-index.jsonl.gz")}
    stage={};c1={}
    for s in records(output/"predictions.jsonl.gz"):
        ident=model[s["model_id"]]
        o=obs[s["observation"]]
        rep,head,source=ident["representation"],ident["readout"],ident["source"]
        common=(rep,head,o["attempt"],o["region"],o["phase"])
        if ident["suite"]=="stage" and source in {"E","joint"}:
            stage[("window",source,*common)]=s["score"]
        if ident["suite"]=="workload" and source=="joint":
            stage[("full","full",*common)]=s["score"]
        if ident["suite"]=="configuration":
            c1[(source,*common[:4])]=s["score"]
    with gzip.open(paths["old_development_identities"],"rt",encoding="utf-8") as stream:
        identities={r["observation"]:r for r in csv.DictReader(stream)}
    seen_stage=set(); max_error=0.
    with gzip.open(paths["old_development_scores"],"rt",encoding="utf-8") as stream:
        for r in csv.DictReader(stream):
            if r["mode"]!="outer" or r["control"]!="main":
                continue
            o=identities[r["observation"]]
            key=(r["dataset"],r["training"],r["representation"],r["readout"],o["attempt"],o["region"],o["phase"])
            if key in stage:
                max_error=max(max_error,abs(stage[key]-float(r["score"])))
                seen_stage.add(key)
    seen_c1=set()
    for r in records(paths["old_c1_scores"]):
        key=tuple(r[k] for k in ("fit_arm","representation","readout","attempt","region"))
        if key in c1:
            max_error=max(max_error,abs(c1[key]-r["score"]))
            seen_c1.add(key)
    if seen_stage!=stage.keys() or seen_c1!=c1.keys() or max_error>1e-10:
        raise ValueError("The serialized bank does not reproduce overlapping archived logits")
    return dict(development_logits=len(seen_stage), c1_logits=len(seen_c1), max_absolute_logit_error=max_error)


def run(args):
    start=utc_now()
    original=read_json(args.protocol)
    bound=bindings(args)
    if (original["status"]!="frozen_before_fit" or original["settings"]!=settings()
            or any(original[k]!=v for k,v in bound.items())):
        raise ValueError("Source, settings or authorized data differ from the freeze")
    paths=inputs(args)
    original_b=[*records(paths["ordinary"])]
    c1=[*records(paths["c1"])]
    a1=[*records(paths["a1"])]
    if len(original_b)!=5424 or len(c1)!=4314 or len(a1)!=1192:
        raise ValueError("Frozen input coverage changed")
    w1=list(w1_observations(args.root,paths["w1_manifest"],paths["w1_stats"]))
    deltas=[p["deltas"]["connections"] for p in pair_rows(w1)]
    counts=Counter(int(d>0)-int(d<0) for d in deltas)
    if counts!={1:433,0:634,-1:200}:
        raise ValueError("W1 reconstructed connection counts differ from the published scope audit")
    loaded=w1+[annotated(r) for r in original_b]
    evidence=build(args.output,loaded,[annotated(r) for r in c1],a1)
    print("Evidence",evidence,flush=True)
    if args.reuse_model_bank:
        sizes=recover_bank(args.output,args.reuse_model_bank)
        print("Reused the validated fitted bank",flush=True)
    else:
        sizes=model_bank(args.output,original_b,c1)
    archive_index(args.output,paths["rq1_metrics"])
    replay=recover_previous(args.output,paths)
    print("Replayed archive",replay,flush=True)
    write_json(args.output/"receipt.json",dict(
        run_id=original["run_id"],status="complete_development_framework",
        git_parent=original["git_parent"],started_utc=start,finished_utc=utc_now(),
        protocol_sha256=file_digest(args.protocol),evidence=evidence,model_outputs=sizes,replay=replay,
        runtime={"numpy":np.__version__,"scipy":scipy.__version__,"lightgbm":lgb.__version__},
        artifacts_sha256={p.name:file_digest(p) for p in sorted(args.output.iterdir()) if p.is_file()},**bound,
    ))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    for name in ("freeze","run"):
        cli=sub.add_parser(name)
        for option in ("root","prototype","mechanism","a1","rq1","refinement","plan","protocol"):
            cli.add_argument("--"+option,required=True,type=Path)
        cli.add_argument("--reuse-model-bank",type=Path)
        if name=="freeze":
            cli.add_argument("--run-id",required=True)
            cli.add_argument("--git-parent",required=True)
        else:
            cli.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    {"freeze":freeze,"run":run}[args.command](args)


if __name__=="__main__":
    main()
