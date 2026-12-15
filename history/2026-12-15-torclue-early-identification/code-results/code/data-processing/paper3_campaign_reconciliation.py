#!/usr/bin/env python3
"""Record superseded pilots and the actual Singapore prior-anchor shortfall."""
import json
from pathlib import Path
import time

from paper3_region_worker import write_atomic
from paper3_regional_plan import V3


def main():
    for region in ['chicago','tokyo','singapore']:
        metadata = V3/'regions'/region/'workload-pilot/metadata'
        status = metadata/'status.json'
        if not status.exists():
            continue
        policy = metadata/'usage_policy.json'
        if policy.exists():
            continue
        prior = json.loads(status.read_text())
        with policy.open('x') as handle:
            json.dump({'epoch':time.time(),'use':'diagnostic_only','superseded_by':['workload-transport-validation','paced-streaming-validation'],
                       'original_status':prior,'formal_completion_goal':False},handle,indent=2)
        prior.update(state='diagnostic_only',reason='superseded technical pilot; excluded from formal campaign completion')
        write_atomic(status,prior)
    before = V3/'regions/singapore/anchor-before/metadata/attempts.jsonl'
    c1 = V3/'regions/singapore/c1-intervention/metadata/attempts.jsonl'
    anchor = [json.loads(line) for line in before.read_text().splitlines()]
    intervention = [json.loads(line) for line in c1.read_text().splitlines()]
    started = min(row['start_epoch'] for row in intervention)
    prior = [row for row in anchor if row.get('eligible') and row['end_epoch']<=started]
    record = {'id':'singapore-prior-anchor-shortfall','recorded_epoch':time.time(),'region':'singapore',
              'planned_prior_anchor_success_slots':80,'actual_prior_anchor_success_slots':len(prior),
              'missing_prior_anchor_slots':80-len(prior),'c1_first_start_epoch':started,
              'cause':'control metadata SSH timeout ended the anchor worker; the parent proceeded to C1',
              'policy':'retain actual successful C1 data with this context; never label post-C1 captures as prior anchors',
              'later_evidence':'planned after-anchor and fresh cross-region reference groups remain available',
              'scope':'protocol deviation in supporting time-drift evidence; packet quality gates unchanged'}
    destination = V3/'regions/singapore/c1-intervention/metadata/protocol_deviation.json'
    if not destination.exists():
        with destination.open('x') as handle:
            json.dump(record,handle,indent=2)
    print(json.dumps(record))


if __name__=='__main__':
    main()
