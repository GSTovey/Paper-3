"""Rehearse, freeze, and open the preauthorized M0-prime/G2-A4 evaluation once."""

import argparse
from collections import defaultdict, Counter
from datetime import datetime, timezone
import csv
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

import paper3_g2_a4_sealed as sealed
from paper3_frozen_checkpoint import FrozenDevelopment
from paper3_m0_prime_data import read_json, rows, sha256, write_json, write_rows, register_sites
from paper3_g2_a4_development import (now, dump_csv, new_workspace, finish_workspace)
from run_m0_prime import arrange_tests, evaluations


def cli(freeze_path, expected=0):
    freeze=read_json(freeze_path)
    command=[sys.executable,freeze['entrypoint'],'--freeze',str(freeze_path),'--manifest',freeze['task_manifest'],
             '--out',freeze['opening_directory']]
    result=subprocess.run(command,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    print(result.stdout,end='',flush=True)
    if (result.returncode==0)!=(expected==0):
        raise RuntimeError('Opening CLI result differed: '+str(result.returncode))
    return dict(returncode=result.returncode,output_tail=result.stdout[-1000:])


def verify_baseline_replay(base, freeze, output):
    data=FrozenDevelopment(base)
    tasks,flows,_,_,by_attempt=sealed.load_target(output)
    original={t['original_attempt_uid']:uid for uid,t in tasks.items()}
    checked=0
    fields=('fp','tp','negative','positive','scored_negative','scored_positive')
    for method in freeze['models']:
        if method['fold']!=0:continue
        tests=data.split(method['context'])[3]
        ids=[original[uid] for uid in tests['heldout_site'] if uid in original]
        groups=arrange_tests({'heldout_site':ids},tasks,by_attempt)
        expected={}
        for row in rows(base/'contexts'/method['context']/'metrics.jsonl'):
            if row['arm']=='m0_prime_full' and row['view']=='base' and row['method']=='bce_gru' and row['threshold_source']=='common_source' and row['cohort']=='heldout_site' and row['workload'] in {'W1','W4'}:
                expected[(row['seed'],row['workload'],row['variant'],row['carrier_id'],row['unit'])]=row
        with np.load(output/'model_scores'/(method['context']+'.npz')) as scores:
            for seed in (42,43,44):
                meta=dict(context=method['context'],seed=seed,direction=method['direction'])
                for row in evaluations(groups,flows,scores[str(seed)],method['thresholds'][str(seed)]['w1_common'],meta):
                    key=(seed,row['workload'],row['variant'],row['carrier_id'],row['unit'])
                    assert key in expected,key
                    assert all(row[k]==expected[key][k] for k in fields),(method['context'],key,{k:(row[k],expected[key][k]) for k in fields})
                    checked+=1
    if checked!=336:raise ValueError('The baseline regression scope changed')
    return dict(status='pass',integer_cells=checked,fields=list(fields))


def test_rejections(path, root):
    frozen=read_json(path);results=[]
    # Mutation fixtures are new JSON records, never edits to frozen source/PCAPs.
    missing=root/'absent-freeze.json'
    command=[sys.executable,frozen['entrypoint'],'--freeze',str(missing),'--manifest',frozen['task_manifest'],
             '--out',str(root/'missing-output')]
    result=subprocess.run(command,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    assert result.returncode!=0;results.append(dict(test='missing_freeze',status='pass'))
    bad=dict(frozen,source_sha256={**frozen['source_sha256'],frozen['entrypoint']:'0'*64},opening_directory=str(root/'source-mismatch-output'))
    p=root/'source-mismatch-freeze.json';write_json(p,bad)
    results.append(dict(test='source_hash_mismatch',status='pass',**cli(p,1)))
    candidate=next(t for t in rows(Path(frozen['task_manifest'])) if t['workload_type']=='W4' and sealed.canonical_carrier(t)=='ss')
    wrong=dict(candidate,pcap_sha256={'client_outer.pcap':'0'*64})
    manifest=root/'pcap-mismatch-tasks.jsonl';write_rows(manifest,[wrong])
    bad=dict(frozen,raw_path_rehearsal=True,task_manifest=str(manifest),task_manifest_sha256=sha256(manifest),
             opening_directory=str(root/'pcap-mismatch-output'))
    p=root/'pcap-mismatch-freeze.json';write_json(p,bad)
    result=cli(p,1)
    if 'PCAP hash mismatch' not in result['output_tail']:raise AssertionError(result)
    results.append(dict(test='pcap_hash_mismatch_before_extraction',status='pass',**result))
    results.append(dict(test='successful_receipt_refuses_repeat',status='pass',**cli(path,1)))
    return results


def preview(base,run):
    frozen_path=sealed.prepare_rehearsal(base,run,run)
    frozen=read_json(frozen_path);root=frozen_path.parent;output=Path(frozen['opening_directory'])
    if not (output/'opening_receipt.json').exists():cli(frozen_path)
    regression=verify_baseline_replay(base,frozen,output)
    negatives=test_rejections(frozen_path,root)
    # Existing immutable crash-recovery checks apply to the unchanged owner and
    # publication runtime. New stage dependencies are exercised by this full CLI.
    previous=base.parent.parent/'diagnostics/paper3-m1-20261123T090709Z-g4-rehearsal/crash_recovery_validation.json'
    prior=read_json(previous)
    assert prior['status']=='pass'
    runtime_hash=sha256(Path(importlib.import_module('sealed_stage_runtime').__file__))
    assert runtime_hash in prior['source_sha256'].values()
    summary=read_json(output/'opening_summary.json')
    active=0
    with (output/'opening_metrics.csv').open(newline='',encoding='utf-8') as f:
        for row in csv.DictReader(f):
            if row['unit']=='flow' and row['primary']=='True' and float(row['calibration_coverage'] or 0)>0:active+=1
    if not active:raise ValueError('Calibration did not activate in the development rehearsal')
    receipt=dict(status='pass',completed_at=now(),regression=regression,negative_tests=negatives,
        calibration_stage_active_rows=active,unchanged_crash_runtime_sha256=runtime_hash,
        previous_crash_recovery_validation_sha256=sha256(previous),
        opening_receipt_sha256=sha256(output/'opening_receipt.json'),
        frozen_source_sha256=frozen['source_sha256'],sealed_inputs_used=False)
    write_json(root/'validation.json',receipt)
    target=run/'rehearsal/pipeline'
    finish_workspace(target,root,['method_freeze.json','manifest.jsonl','validation.json','output/opening_receipt.json'],
                     calibration_validated=True,sealed_inputs_used=False)
    print('G2_A4_REHEARSAL_VALIDATED',regression['integer_cells'],active,flush=True)


def canonical_roles(base,run):
    original=run/'metadata/sealed'
    receipt=read_json(original/'complete.json')
    assert all(sha256(original/name)==digest for name,digest in receipt['outputs_sha256'].items())
    canonical,protected,_,_=register_sites()
    v3=sealed.V3
    partitions={}
    for domain,part in read_json(v3/'registry/existing_site_partition.json')['sites'].items():
        if part.lower() in sealed.PROTECTED:partitions[canonical(domain)]=part
    for row in read_json(v3/'registry/site_partition_v3.json')['sites']:
        if row['partition'].lower() in sealed.PROTECTED:partitions[row['registered_domain']]=row['partition']
    output=[];changes=[]
    for row in rows(original/'tasks.jsonl'):
        task=dict(row)
        if task['workload_type']=='W1' and task['registered_domain'] in partitions:
            registered=partitions[task['registered_domain']]
            if registered!=task['site_partition']:
                changes.append(dict(attempt_uid=task['attempt_uid'],original_partition=task['site_partition'],
                                    effective_registered_domain=task['registered_domain'],effective_partition=registered))
                task['original_site_partition']=task['site_partition'];task['site_partition']=registered
                task['partition_basis']='frozen registry of the effective destination; original metadata retained'
        output.append(task)
    return output,changes


def freeze_real(base,run):
    validation=read_json(run/'rehearsal/pipeline/validation.json')
    assert validation['status']=='pass' and validation['sealed_inputs_used'] is False
    for name,digest in validation['frozen_source_sha256'].items():
        if sha256(Path(name))!=digest:raise ValueError('Validated production source changed')
    if not (run/'decomposition_audit_complete.json').exists():raise ValueError('Development decomposition audit is incomplete')
    tasks,changes=canonical_roles(base,run)
    root=run/'frozen-opening';root.mkdir()
    manifest=root/'sealed_tasks.jsonl';write_rows(manifest,tasks)
    write_rows(root/'partition_normalization.jsonl',changes)
    metadata_receipt=read_json(run/'metadata/sealed/complete.json')
    for name,digest in metadata_receipt['source_metadata_sha256'].items():
        if sha256(Path(name))!=digest:raise ValueError('Registered capture metadata changed')
    # Capture-level flows bound the possible support but never certify usable
    # post-offset flow scores. Insufficient/unknown groups keep source policy.
    quantities=[]
    groups=defaultdict(list)
    for task in tasks:groups[(sealed.population(task),sealed.canonical_carrier(task))].append(task)
    for (population,carrier),members in sorted(groups.items()):
        for fold in range(5):
            ref=[t for t in members if t['site_fold']!=fold]
            pure_upper=sum(t['capture_flow_metadata_count'] for t in ref if t['condition']=='pure')
            pop_ref=[t for t in tasks if sealed.population(t)==population and t['site_fold']!=fold and t['condition']=='pure']
            global_upper=sum(t['capture_flow_metadata_count'] for t in pop_ref)
            upper=pure_upper+int(global_upper*.001/(1-.001))
            quantities.append(dict(population=population,carrier=carrier,fold=fold,
                reference_visits=len(ref),reference_pure_visits=sum(t['condition']=='pure' for t in ref),
                capture_flow_upper_bound_primary=upper,scorable_reference_count=None,
                support_status='guaranteed_insufficient' if upper<100 else 'unknown_until_frozen_scoring',
                policy_if_below_100='source threshold; recalibration prediction not testable'))
    dump_csv(root/'reference_precheck.csv',quantities)
    preview_freeze=read_json(run/'rehearsal/pipeline/method_freeze.json')
    frozen={k:v for k,v in preview_freeze.items() if k not in ['verified_development_pcap_receipt','verified_development_pcap_receipt_sha256']}
    frozen.update(mode='sealed',status='frozen',opening_authorized=True,frozen_at=now(),
        opening_directory=str(run/'sealed-opening'),task_manifest=str(manifest),task_manifest_sha256=sha256(manifest),
        source_sha256=sealed.code_hashes(),metadata_registration_sha256=sha256(run/'metadata/sealed/complete.json'),
        support_precheck_sha256=sha256(root/'reference_precheck.csv'),
        rehearsal_validation_sha256=sha256(run/'rehearsal/pipeline/validation.json'),
        development_results_sha256=sha256(run/'complete.json'),
        decomposition_audit_sha256=sha256(run/'decomposition_audit_complete.json'),
        replacement_open_condition="User-approved M0-prime/G2-A4 method freeze supersedes the old M1-named condition; original capture seal is unchanged.",
        authorization='User explicitly requested implementation of the approved freeze-then-open plan',
        baseline_prediction_comparators=dict(W6='known W4 ny_fixed source-threshold development reference',
                                             W7='known W1 source-threshold development reference',
                                             confirmation_W1='known W1 source-threshold development reference'))
    write_json(root/'method_freeze.json',frozen)
    write_json(root/'freeze_receipt.json',dict(status='frozen',frozen_at=frozen['frozen_at'],
        method_freeze_sha256=sha256(root/'method_freeze.json'),task_manifest_sha256=sha256(manifest),
        tasks=len(tasks),by_workload=dict(Counter(t['workload_type'] for t in tasks)),
        groups_guaranteed_insufficient=sum(r['support_status']=='guaranteed_insufficient' for r in quantities),
        groups_needing_postfreeze_support_check=sum(r['support_status']=='unknown_until_frozen_scoring' for r in quantities),
        pcap_content_read_before_freeze=False,model_features_read_before_freeze=False))
    print('G2_A4_METHOD_FROZEN',len(tasks),flush=True)
    return root/'method_freeze.json'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase',choices=('rehearse','freeze','open'))
    parser.add_argument('--base',type=Path,required=True);parser.add_argument('--run',type=Path,required=True)
    args=parser.parse_args()
    if args.phase=='rehearse':preview(args.base,args.run)
    elif args.phase=='freeze':freeze_real(args.base,args.run)
    else:cli(args.run/'frozen-opening/method_freeze.json')
