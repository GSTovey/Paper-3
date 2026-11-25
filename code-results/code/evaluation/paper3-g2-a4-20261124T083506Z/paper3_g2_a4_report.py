"""Summarize the completed holdout using unique candidates and explicit support."""

import argparse
from collections import Counter,defaultdict
import csv
from datetime import datetime,timezone
import gzip
import hashlib
import json
from pathlib import Path
import uuid

import numpy as np


def read_json(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def rows(path):
    with Path(path).open(encoding='utf-8') as f:
        for line in f:
            if line.strip():yield json.loads(line)


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def dump(path,records):
    fields=list(dict.fromkeys(k for r in records for k in r))
    with Path(path).open('x',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(records)


def carrier(task):
    name=task['wrapper']
    return 'anytls' if name.startswith('anytls-') else 'hysteria2' if name.startswith('hy2-') else name


def pop(task):return 'confirmation_W1' if task['workload_type']=='W1' else 'C6_'+task['workload_type']


def main(run):
    frozen=read_json(run/'frozen-opening/method_freeze.json');opening=run/'sealed-opening'
    complete=read_json(opening/'opening_receipt.json')
    assert complete['status']=='complete' and complete['sealed_inputs_used'] is True
    assert complete['method_freeze_sha256']==sha(run/'frozen-opening/method_freeze.json')
    canonical=run/'reporting'
    if (canonical/'reporting_receipt.json').exists():
        previous=read_json(canonical/'reporting_receipt.json')
        assert all(sha(canonical/name)==expected for name,expected in previous['output_sha256'].items())
        print('FORMAL_REPORT_REUSED',flush=True)
        return
    destination=run/'workspaces/reporting'/uuid.uuid4().hex;destination.mkdir(parents=True)
    tasks={r['attempt_uid']:r for r in rows(opening/'extracted/task_manifest.jsonl')}
    flows=list(rows(opening/'extracted/flow_manifest.jsonl'))
    primary_support={};source_details={}
    for path in sorted((opening/'calibrators').glob('*.jsonl.gz')):
        with gzip.open(path,'rt',encoding='utf-8') as handle:
            for line in handle:
                instance=json.loads(line)
                if not instance['primary']:continue
                for name,record in instance['groups'].items():
                    key=(instance['context'],instance['seed'],instance['population'],name)
                    if key not in primary_support:
                        primary_support[key]=np.zeros(200,dtype=bool)
                        source_details[key]=[]
                    primary_support[key][instance['repetition']]=record['calibrated']
                    source_details[key].append(record['sample_count'])
    with (run/'frozen-opening/reference_precheck.csv').open(newline='',encoding='utf-8') as f:
        projected={(r['population'],r['carrier'],int(r['fold'])):r for r in csv.DictReader(f)}
    support=[]
    for (context,seed,population,name),active in sorted(primary_support.items()):
        fold=int(context.rsplit('f',1)[-1]);pre=projected[(population,name,fold)]
        counts=source_details[(context,seed,population,name)]
        assert len(counts)==200
        support.append(dict(context=context,direction='up' if '-up-' in context else 'down',seed=seed,
            population=population,carrier=name,fold=fold,reference_min=min(counts),reference_max=max(counts),
            active_repetitions=int(active.sum()),repetitions=200,
            status='active' if active.all() else 'inactive' if not active.any() else 'partial',
            metadata_capture_flow_projection=int(pre['capture_flow_upper_bound_primary']),
            metadata_projection_exceeded=max(counts)>int(pre['capture_flow_upper_bound_primary'])))
    dump(destination/'actual_reference_support.csv',support)
    auc=defaultdict(list)
    with (opening/'opening_metrics.csv').open(newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['primary']=='True' and r['unit']=='flow' and r.get('auroc'):
                auc[(r['population'],r['direction'],int(r['seed']),r['scope'])].append(float(r['auroc']))
    observed=[]
    for direction in ['up','down']:
        methods=[m for m in frozen['models'] if m['direction']==direction]
        for population in sorted({pop(t) for t in tasks.values()}):
            ids=np.asarray([i for i,r in enumerate(flows) if pop(tasks[r['attempt_uid']])==population],dtype=np.int64)
            positions={int(i):p for p,i in enumerate(ids)}
            strata={'ALL':np.arange(len(ids),dtype=np.int64)}
            subsets=defaultdict(list)
            for local,index in enumerate(ids):
                task=tasks[flows[int(index)]['attempt_uid']]
                subsets['carrier:'+carrier(task)].append(local)
                subsets['region:'+task['region']].append(local)
                if task['workload_type']=='W1':subsets['partition:'+str(task['site_partition'])].append(local)
                if task['workload_type']=='W7':subsets['conditional_support:'+str(task['conditional_request_supported'])].append(local)
            strata.update({key:np.asarray(values,dtype=np.int64) for key,values in subsets.items()})
            top=np.asarray([flows[int(i)]['condition']=='top' for i in ids])
            for seed in [42,43,44]:
                predictions=np.zeros((200,len(ids)),dtype=bool);original=np.zeros(len(ids),dtype=bool)
                supported=np.zeros_like(predictions);scores=np.full(len(ids),np.nan);filled=np.zeros(len(ids),bool)
                for method in methods:
                    with np.load(opening/'evaluation'/method['context']/'primary_predictions.npz') as saved:
                        key=f'{seed}:{population}'
                        if key not in saved:continue
                        selected=saved[key+':index'];local=np.asarray([positions[int(i)] for i in selected])
                        assert not filled[local].any();filled[local]=True
                        predictions[:,local]=saved[key];original[local]=saved[key+':source'];scores[local]=saved[key+':score']
                        for name in {carrier(tasks[flows[int(i)]['attempt_uid']]) for i in selected}:
                            subset=local[np.asarray([carrier(tasks[flows[int(i)]['attempt_uid']])==name for i in selected])]
                            active=primary_support[(method['context'],seed,population,name)]
                            supported[:,subset]=active[:,None]
                assert filled.all()
                for scope,selected in strata.items():
                    labels=top[selected];negative=int((~labels).sum());positive=int(labels.sum())
                    fp=predictions[:,selected][:,~labels].sum(axis=1);tp=predictions[:,selected][:,labels].sum(axis=1)
                    scope_key='target' if scope=='ALL' else 'target_carrier:'+scope.split(':',1)[1] if scope.startswith('carrier:') else scope
                    auc_values=auc[(population,direction,seed,scope_key)]
                    observed.append(dict(population=population,direction=direction,seed=seed,scope=scope,
                        negative=negative,positive=positive,
                        original_fp=int((original[selected]&~labels).sum()),original_tp=int((original[selected]&labels).sum()),
                        original_fpr=float((original[selected]&~labels).sum()/negative) if negative else None,
                        original_recall=float((original[selected]&labels).sum()/positive) if positive else None,
                        fp_median=float(np.median(fp)),fp_low=float(np.quantile(fp,.025)),fp_high=float(np.quantile(fp,.975)),
                        tp_median=float(np.median(tp)),tp_low=float(np.quantile(tp,.025)),tp_high=float(np.quantile(tp,.975)),
                        fpr=float(np.median(fp)/negative) if negative else None,
                        recall=float(np.median(tp)/positive) if positive else None,
                        coverage=float(np.isfinite(scores[selected]).mean()),
                        calibration_coverage=float(np.median(supported[:,selected].mean(axis=1))),
                        within_model_auroc=sum(auc_values)/len(auc_values) if auc_values else None,
                        model_specifications_with_auroc=len(auc_values)))
    dump(destination/'unique_candidate_metrics.csv',observed)
    primary=[]
    for population in sorted({r['population'] for r in observed}):
        for direction in ['up','down']:
            selected=[r for r in observed if r['population']==population and r['direction']==direction and r['scope']=='ALL']
            by_carrier=defaultdict(list)
            for r in observed:
                if r['population']==population and r['direction']==direction and r['scope'].startswith('carrier:'):
                    by_carrier[r['scope']].append(r)
            def avg(rows,field):
                values=[r[field] for r in rows if r[field] is not None]
                return sum(values)/len(values) if values else None
            carriers=[{field:avg(values,field) for field in ['fpr','recall','original_fpr','original_recall','within_model_auroc']}
                      for _,values in sorted(by_carrier.items())]
            row=dict(population=population,direction=direction,negative_per_seed=selected[0]['negative'],
                positive_per_seed=selected[0]['positive'],carriers=len(carriers),model_seeds=len(selected),
                original_fp_by_seed=json.dumps([r['original_fp'] for r in selected]),
                original_tp_by_seed=json.dumps([r['original_tp'] for r in selected]),
                fp_median_by_seed=json.dumps([r['fp_median'] for r in selected]),
                tp_median_by_seed=json.dumps([r['tp_median'] for r in selected]))
            for field in ['fpr','recall','original_fpr','original_recall','coverage','calibration_coverage','within_model_auroc']:
                row[field]=avg(selected,field)
            for field in ['fpr','recall']:
                vals=[r[field] for r in carriers if r[field] is not None]
                row['carrier_macro_'+field]=sum(vals)/len(vals) if vals else None
                row['carrier_worst_'+field]=(max(vals) if field=='fpr' else min(vals)) if vals else None
            primary.append(row)
    dump(destination/'primary_population_summary.csv',primary)
    (destination/'reporting_receipt.json').write_text(json.dumps(dict(status='complete',completed_at=datetime.now(timezone.utc).isoformat(),
        opening_receipt_sha256=sha(opening/'opening_receipt.json'),method_freeze_sha256=sha(run/'frozen-opening/method_freeze.json'),
        input_scores_reused=True,new_model_inference=False,reference_support_rows=len(support),
        metadata_projection_violations=sum(r['metadata_projection_exceeded'] for r in support),
        whole_population='Each evaluation candidate appears once per seed; source and calibrated counts use identical candidates.',
        auroc='Computed within each frozen model specification; pooled logits from different models are not used for the reported AUROC.',
        uncertainty='Reference-mixture intervals and 300 cluster bootstrap intervals remain separate in frozen opening outputs; three seeds are not independent datasets.',
        output_sha256={name:sha(destination/name) for name in ['actual_reference_support.csv','unique_candidate_metrics.csv','primary_population_summary.csv']}),indent=2)+'\n',encoding='utf-8')
    if canonical.exists():raise ValueError('A previous uncommitted report needs reconciliation')
    canonical.symlink_to(destination.resolve(),target_is_directory=True)
    print(json.dumps(dict(status='reported',primary=primary,metadata_projection_violations=sum(r['metadata_projection_exceeded'] for r in support))),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--run',required=True,type=Path);main(parser.parse_args().run)
