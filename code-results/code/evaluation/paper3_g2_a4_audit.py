"""Audit completed A4 metrics without changing thresholds or model selection."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path

from paper3_m0_prime_data import read_json, sha256, write_json
from paper3_frozen_checkpoint import FrozenDevelopment
from paper3_g2_a4_development import case_plan


def audit(run,base):
    protocol=read_json(run/'protocol.json')
    for name,digest in protocol['source_sha256'].items():assert sha256(Path(name))==digest
    complete=read_json(run/'complete.json')
    for name,digest in complete['outputs_sha256'].items():assert sha256(run/name)==digest
    data=FrozenDevelopment(base)
    cases=0
    for context in data.plan:
        _,_,fit,_=data.split(context)
        assert not set(fit['train'])&set(fit['expanded_calibration'])
        for case in case_plan(data,context):
            first={data.tasks[u]['raw_directory'] for u in case['target_reference']}
            second={data.tasks[u]['raw_directory'] for u in case['target_evaluation']}
            assert not first&second
            if not case['fixed']:
                assert not {data.tasks[u]['registered_domain'] for u in case['target_reference']}&{data.tasks[u]['registered_domain'] for u in case['target_evaluation']}
            cases+=1
    total=0;status=Counter();primary=Counter();global_rows={};different=matched=0
    def identity(row):return tuple(row[k] for k in ['context','seed','target','cohort','rule','scope','target_fraction','prevalence'])
    with (run/'recalibration_metrics.csv').open(newline='',encoding='utf-8') as f:
        for row in csv.DictReader(f):
            n,p,fp,tp,sn,sp=(float(row[k]) for k in ['negative','positive','fp','tp','scored_negative','scored_positive'])
            assert n.is_integer() and p.is_integer() and sn.is_integer() and sp.is_integer()
            assert 0<=fp<=sn<=n and 0<=tp<=sp<=p
            for name,num,den in [('fpr',fp,n),('recall',tp,p)]:
                if den:assert math.isclose(float(row[name]),num/den,rel_tol=1e-9,abs_tol=1e-11)
            assert int(row['repetitions'])==200
            state=row['calibration_evaluation_status'];status[state]+=1
            if row['grouping']=='global':global_rows[identity(row)]=(fp,tp)
            if row['grouping']=='carrier' and row['n_min']=='100':
                primary[state]+=1
                other=global_rows.get(identity(row))
                if other is not None:
                    matched+=1;different+=(fp,tp)!=other
            total+=1
    summary=read_json(run/'summary.json');assert total==summary['metric_rows']
    if not primary['active'] and not primary['partial']:raise ValueError('Carrier calibration did not activate')
    if matched and not different:raise ValueError('No revised grouped result differed from its pooled counterpart')
    result=dict(status='pass',verified_at=datetime.now(timezone.utc).isoformat(),run_id=run.name,
        source_sha256=sha256(Path(__file__)),metric_rows=total,source_reference_not_fitted=True,
        disjoint_target_reference_evaluation_cases=cases,row_activation_status=dict(status),
        primary_carrier_activation_status=dict(primary),comparable_group_global_rows=matched,
        differing_group_global_rows=different,counts_and_rates_consistent=True,
        development_complete_sha256=sha256(run/'complete.json'),sealed_inputs_used=False)
    write_json(run/'execution_audit.json',result)
    print(json.dumps(result),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True,type=Path);p.add_argument('--base',required=True,type=Path)
    a=p.parse_args();audit(a.run,a.base)
