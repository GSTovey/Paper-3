#!/usr/bin/env python3
"""Validate regional routing and actual intervention evidence before formal jobs."""
import fcntl
import json
from pathlib import Path
import time

from paper3_regional_plan import ROOT, V3, C1


def verify():
    lock = (ROOT/'runtime/regional-readiness.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX)
    destination = V3/'regions/metadata/regional_readiness.json'
    if destination.exists():
        report = json.loads(destination.read_text())
        if not report['passed']:
            raise RuntimeError('regional intervention validation failed')
        return report
    nodes = json.loads((V3/'registry/regional_nodes.json').read_text())['proxy_nodes']
    report = {'created_epoch':time.time(),'scope':'routing, four capture views and intervention actuation; no model scores','regions':{}}
    for region,node in nodes.items():
        history = V3/'regions'/region/'connectivity/metadata/attempts.jsonl'
        if not history.exists():
            raise RuntimeError('regional connectivity results unavailable')
        successes = {row['task_id']:row for row in (json.loads(line) for line in history.read_text().splitlines()) if row.get('eligible')}
        if len(successes)!=64:
            raise RuntimeError('regional connectivity success slots incomplete: '+region)
        checks = {'all_four_views':True,'actual_proxy_identity':True,'tor_route':True}
        interventions = {}
        for row in successes.values():
            directory = Path(row['raw_directory'])
            checks['all_four_views'] &= len(list(directory.glob('*.pcap')))==4 and all(row['quality_checks'].values())
            api = (row.get('http') or {}).get('tor_check',{})
            if row['condition']=='pure':
                checks['actual_proxy_identity'] &= api.get('IP')==node['ip'] and api.get('IsTor') is False
            else:
                checks['tor_route'] &= api.get('IsTor') is True
            carrier = row['carrier_id']
            if carrier not in C1 or row['condition']!='pure':
                continue
            evidence = row['outer_evidence']
            if carrier.startswith('anytls-pad-'):
                prefixes = [flow['up_tls_application_record_lengths'][:8] for flow in evidence['connections'].values() if flow['connection_role']=='target_lifetime']
                valid = bool(prefixes)
                log = (directory/'client.log').read_text(errors='replace')
                if carrier=='anytls-pad-off':
                    valid &= any(len(prefix)>1 and prefix[1]==51 for prefix in prefixes) and 'Update padding succeed' in log
                elif carrier=='anytls-pad-shift':
                    valid &= any(any(1117<=n<=1417 for n in prefix[2:]) for prefix in prefixes) and 'Update padding succeed' in log
                else:
                    valid &= any(any(417<=n<=1017 for n in prefix[2:]) for prefix in prefixes)
                interventions[carrier] = {'passed':valid,'record_prefixes':prefixes,'attempt_id':row['attempt_id']}
            elif carrier=='hy2-salamander':
                interventions[carrier] = {'passed':evidence['quic_long_headers']==0,'attempt_id':row['attempt_id']}
            else:
                valid = evidence['quic_long_headers']>0
                if carrier=='hy2-cc-alt':
                    valid &= '[brutal]' in (directory/'client.log').read_text(errors='replace')
                interventions[carrier] = {'passed':valid,'attempt_id':row['attempt_id']}
        checks['six_interventions'] = len(interventions)==6 and all(value['passed'] for value in interventions.values())
        report['regions'][region] = {'checks':checks,'interventions':interventions,'successful_pilot_slots':len(successes)}
    report['passed'] = all(all(value['checks'].values()) for value in report['regions'].values())
    with destination.open('x') as handle:
        json.dump(report,handle,indent=2)
    if not report['passed']:
        raise RuntimeError('regional routing or intervention evidence failed')
    return report


if __name__=='__main__':
    print(json.dumps(verify()))
