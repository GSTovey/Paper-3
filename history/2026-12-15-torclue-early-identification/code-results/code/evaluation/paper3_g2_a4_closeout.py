"""Audit the consumed holdout and record completion without changing any rule."""

import argparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
import csv
import gzip
import json
import math
from pathlib import Path

from paper3_m0_prime_data import read_json,sha256,write_json
from sealed_stage_runtime import validate_stage


def main(run):
    source=Path(__file__).parent
    frozen=read_json(run/'frozen-opening/method_freeze.json')
    freeze_receipt=read_json(run/'frozen-opening/freeze_receipt.json')
    output=Path(frozen['opening_directory'])
    opened=read_json(output/'opening_receipt.json')
    assert opened['status']=='complete' and opened['sealed_inputs_used'] is True
    assert opened['method_freeze_sha256']==freeze_receipt['method_freeze_sha256']==sha256(run/'frozen-opening/method_freeze.json')
    for name,digest in frozen['source_sha256'].items():assert sha256(Path(name))==digest,name
    for stage in range(2,8):
        validate_stage(output,stage)
        assert sha256(output/f'stage_{stage}.json')==opened['stages_sha256'][str(stage)]
    for name,digest in opened['outputs_sha256'].items():assert sha256(output/name)==digest
    count=0;activation=Counter();group_support=defaultdict(Counter)
    with (output/'opening_metrics.csv').open(newline='',encoding='utf-8') as f:
        for row in csv.DictReader(f):
            n,p,fp,tp,sn,sp=(float(row[k]) for k in ['negative','positive','fp','tp','scored_negative','scored_positive'])
            assert n.is_integer() and p.is_integer() and 0<=fp<=sn<=n and 0<=tp<=sp<=p
            if n:assert math.isclose(float(row['fpr']),fp/n,rel_tol=1e-9,abs_tol=1e-11)
            if p:assert math.isclose(float(row['recall']),tp/p,rel_tol=1e-9,abs_tol=1e-11)
            assert int(row['repetitions'])==200
            if row['primary']=='True':activation[(row['population'],row['unit'],row['calibration_evaluation_status'])]+=1
            count+=1
    with (output/'opening_group_support.csv').open(newline='',encoding='utf-8') as f:
        for row in csv.DictReader(f):
            state=row['scope'];n=int(row['sample_count']);active=row['calibrated']=='True'
            assert state in ['group','source']
            assert active==(state=='group')
            assert (n>=100)==active
            group_support[row['population']][state]+=1
    # Every fitted instance is checked, rather than treating identical fallback
    # metrics as evidence of a successful group fit.
    fitted=0
    for path in sorted((output/'calibrators').glob('*.jsonl.gz')):
        with gzip.open(path,'rt',encoding='utf-8') as f:
            for line in f:
                item=json.loads(line)
                for name,group in item['groups'].items():
                    assert group['scope'] in ['source','group']
                    assert group['calibrated']==(group['scope']=='group')
                    assert group['calibrated']==(group['sample_count']>=item['n_min'])
                    if group['scope']=='source':assert group['threshold']==item['source_threshold']
                fitted+=1
    # Correctly scoped counts for the immutable development metrics.
    primary=Counter();supported=Counter()
    with (run/'recalibration_metrics.csv').open(newline='',encoding='utf-8') as f:
        for row in csv.DictReader(f):
            if row['grouping']=='carrier' and row['n_min']=='100' and row['rule']=='naive':
                primary[row['calibration_evaluation_status']]+=1
                if row['scope']=='target' and float(row['target_fraction'])==1 and float(row['prevalence'])==.001:
                    supported[(row['axis'],row['target'],row['direction'],row['calibration_evaluation_status'])]+=1
    audit=dict(status='pass',completed_at=datetime.now(timezone.utc).isoformat(),run_id=run.name,
        source_sha256=sha256(Path(__file__)),opening_receipt_sha256=sha256(output/'opening_receipt.json'),
        method_freeze_sha256=sha256(run/'frozen-opening/method_freeze.json'),metric_rows=count,
        fitted_instances=fitted,source_fallback_exact=True,group_threshold_support_verified=True,
        actual_primary_group_support={k:dict(v) for k,v in group_support.items()},
        primary_metric_activation=[dict(population=k[0],unit=k[1],status=k[2],rows=n) for k,n in activation.items()],
        development_primary_naive_n100_activation=dict(primary),
        development_target_only_support=[dict(axis=k[0],target=k[1],direction=k[2],status=k[3],model_specifications=n) for k,n in supported.items()],
        old_audit_counter_note='execution_audit.primary_carrier_activation_status includes all rules; the explicitly naive-only counts are reported here.',
        consumed_final_holdout=True,sealed_inputs_used=True,training_performed=False,deleted_files=0)
    write_json(run/'all_complete.json',audit)
    print(json.dumps(dict(status='complete',metric_rows=count,fitted_instances=fitted,
        actual_primary_group_support=audit['actual_primary_group_support'])),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True,type=Path);main(p.parse_args().run)
