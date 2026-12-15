#!/usr/bin/env python3
"""A4: replace missing C3 count slots with traceable frozen-pool visits."""
import argparse
from collections import Counter, defaultdict
import copy
import fcntl
import hashlib
import json
from pathlib import Path
import random
import time

from paper3_regional_plan import ROOT, V3
from paper3_workload_round import freeze, rows, sha

POLICY = V3/'registry/c3_success_fill_amendment.json'
JOB = 'c3-success-fill'
REGIONS = ('chicago', 'tokyo', 'singapore')


def make_region(region, schedule, records, development, seed=42):
    successful = {row['task_id']: row for row in records if row.get('eligible') and row.get('pcap_retained', True)}
    missing = [task for task in schedule if task['task_id'] not in successful]
    if not missing:
        return {'goal': len(schedule), 'base_successes': len(successful), 'tasks': [], 'donor_pools': {}}
    attempts = Counter((row.get('carrier_id', row.get('wrapper')), row.get('condition'), row.get('domain'))
                       for row in records)
    support = Counter((row.get('carrier_id', row.get('wrapper')), row.get('condition'), row.get('domain'))
                      for row in successful.values())
    pools = defaultdict(dict)
    from paper3_interactive_workloads import same_site_resource
    for row in successful.values():
        domain = row.get('domain')
        if domain not in development:
            continue
        # Preserve the development target boundary when a website redirects.
        final_url = (row.get('http') or {}).get('url', 'https://'+domain)
        if not same_site_resource(domain, final_url):
            continue
        carrier = row.get('carrier_id', row['wrapper'])
        key = carrier+'|'+row['condition']
        count_key = (carrier, row['condition'], domain)
        site = dict(development[domain])
        site.update(source_attempt_id=row['attempt_id'],
                    previous_successes=support[count_key], previous_attempts=attempts[count_key],
                    previous_success_rate=support[count_key]/attempts[count_key])
        pools[key][domain] = site
    pools = {key: sorted(sites.values(), key=lambda site: site['domain']) for key, sites in pools.items()}
    rng = random.Random(seed)
    ordered = copy.deepcopy(missing)
    rng.shuffle(ordered)
    usage = Counter()
    tasks = []
    for index, original in enumerate(ordered, 1):
        carrier = original.get('carrier_id', original['wrapper'])
        key = carrier+'|'+original['condition']
        candidates = [site for site in pools.get(key, []) if site['domain'] != original['domain']]
        if not candidates:
            raise RuntimeError('no successful development donor for '+region+' '+key)
        desired = original.get('site_partition')
        if desired not in ('train', 'cal', 'dev_v3'):
            desired = 'train'
        candidates.sort(key=lambda site: (
            site['site_partition'] != desired,
            -site['previous_success_rate'], usage[(key, site['domain'])],
            site['previous_successes'],
            hashlib.sha256(f'{seed}:{original["task_id"]}:{site["domain"]}'.encode()).hexdigest(),
        ))
        donor = candidates[0]
        usage[(key, donor['domain'])] += 1
        task = {
            'region': region, 'task_id': f'{region}-{JOB}-i{index:05d}-{carrier}-{original["condition"]}',
            'pair_id': f'{region}-{JOB}-slot{index:05d}', 'pairing_status': 'single_condition_count_fill',
            'ordinal': index, 'rank': index, 'campaign_id': JOB,
            'wrapper': carrier, 'protocol': original.get('protocol', carrier), 'carrier_id': carrier,
            'condition': original['condition'], 'repeat': index,
            'domain': donor['domain'], 'registered_domain': donor['registered_domain'],
            'site_partition': donor['site_partition'], 'site_fold': donor.get('site_fold'),
            'session_mode': 'fresh', 'workload_type': 'W1', 'permitted_use': 'dev_train',
            'sampling_amendment': 'A4', 'amendment_id': 'A4',
            'fills_original_task_id': original['task_id'], 'original_domain': original['domain'],
            'original_site_partition': original.get('site_partition'),
            'original_pair_id': original.get('pair_id'),
            'donor_source_attempt_id': donor['source_attempt_id'],
            'planned_donor_domain': donor['domain'],
        }
        tasks.append(task)
    return {
        'goal': len(schedule), 'base_successes': len(successful),
        'base_success_attempt_ids': [row['attempt_id'] for row in successful.values()],
        'original_missing_task_ids': [task['task_id'] for task in missing],
        'tasks': tasks, 'donor_pools': pools,
        'planned_by_carrier_condition': dict(Counter(task.get('carrier_id', task['wrapper'])+'|'+task['condition'] for task in schedule)),
    }


def assign_donor(task, records, policy):
    result = dict(task)
    previous = [row for row in records if row.get('task_id') == task['task_id']]
    if not previous:
        return result
    key = task['carrier_id']+'|'+task['condition']
    candidates = policy['regions'][task['region']]['donor_pools'][key]
    failed_domains = {row['domain'] for row in previous if not row.get('eligible')}
    choices = [site for site in candidates if site['domain'] not in failed_domains
               and site['domain'] != task['original_domain']]
    if not choices:
        raise RuntimeError('development donor pool exhausted for '+task['task_id'])
    usage = Counter((row.get('carrier_id'), row.get('condition'), row.get('domain')) for row in records)
    choices.sort(key=lambda site: (
        site['site_partition'] != task['site_partition'], -site['previous_success_rate'],
        usage[(task['carrier_id'], task['condition'], site['domain'])],
        hashlib.sha256(f'{task["task_id"]}:{len(previous)}:{site["domain"]}'.encode()).hexdigest(),
    ))
    donor = choices[0]
    result.update(domain=donor['domain'], registered_domain=donor['registered_domain'],
                  site_partition=donor['site_partition'], site_fold=donor.get('site_fold'),
                  donor_source_attempt_id=donor['source_attempt_id'], donor_assignment_number=len(previous)+1)
    return result


def create_policy():
    if POLICY.exists():
        return json.loads(POLICY.read_text())
    site_rows = json.loads((V3/'c5-workload-train/registry/development_sites.json').read_text())['sites']
    # Use the existing frozen train/cal and accepted dev_v3 pool only.
    old = json.loads((V3/'registry/existing_site_partition.json').read_text())['sites']
    allowed = {domain: part for domain, part in old.items() if part in ('train', 'cal')}
    accepted = json.loads((V3/'reports/site_prescreen_v3.json').read_text())['accepted_sites']
    allowed.update({site['domain']: 'dev_v3' for site in accepted if site['partition'] == 'dev_v3'})
    development = {site['domain']: dict(site, site_partition=allowed[site['domain']])
                   for site in site_rows if site['domain'] in allowed}
    policy = {
        'amendment_id': 'A4', 'authorized_date': '2026-11-13', 'seed': 42,
        'authorization': 'user permits additional successful C3 visits from the frozen development pool',
        'source_pool': 'existing_site_partition train/cal plus accepted dev_v3; existing WS0 site folds',
        'count_goal': 'original successful C3 tasks plus successful count-fill slots per region/carrier/condition',
        'actual_partition_rule': 'retain actual development partition and source failed-slot partition separately',
        'original_failed_records': 'retained; original PCAP retention and labels unchanged',
        'donor_rule': 'previously successful same-region same-carrier same-condition development targets; rotate failed donor',
        'retry_limit_per_fill_slot': 9, 'regions': {}, 'created_epoch': time.time(),
    }
    for region in REGIONS:
        base = V3/'regions'/region/'c3-carrier-family'
        records=rows(base/'metadata/attempts.jsonl')
        for record in records:
            if record.get('eligible') and record.get('pcap_retained',True):
                directory=Path(record['raw_directory'])
                if not all((directory/(view+'.pcap')).exists() and (directory/(view+'.pcap')).stat().st_size>24
                           for view in ['pre','client_outer','vps_ingress','vps_egress']):
                    raise RuntimeError('original successful C3 task has incomplete PCAP files')
        policy['regions'][region] = make_region(region, json.loads((base/'metadata/schedule.json').read_text()),
                                                records, development)
    freeze(POLICY, policy)
    return policy


def initialize():
    policy=json.loads(POLICY.read_text()) if POLICY.exists() else create_policy()
    amendment_path = V3/'registry/protocol_amendments.json'
    with (ROOT/'runtime/protocol_amendments.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(amendment_path.read_text())
        if not any(record['id'] == 'A4' for record in data['records']):
            freeze(V3/'registry/protocol_amendments_before_A4.json', data)
            data['records'].append({
                'id': 'A4', 'source': 'regions/*/'+JOB, 'permitted_use': 'dev_train',
                'reason': 'user authorized frozen-development-pool C3 success-count fill',
                'policy': str(POLICY), 'policy_sha256': sha(POLICY),
                'confirmation_scope': 'original confirmation gaps retained; count-fill samples carry actual development tags',
            })
            temporary = amendment_path.with_suffix('.A4-writing')
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2))
            temporary.replace(amendment_path)
            amendment_path.with_suffix('.json.sha256').write_text(sha(amendment_path)+'\n')
    for region, frame in policy['regions'].items():
        base = V3/'regions'/region/'c3-carrier-family/metadata'
        path = base/'status.json'
        value = json.loads(path.read_text())
        value.update(state='closed_with_success_fill', reason='A4 count-fill cohort owns remaining successful count',
                     count_fill_campaign=JOB, original_failed_slots=len(frame['tasks']),
                     original_successes_at_A4=frame['base_successes'],successful_tasks=frame['base_successes'],
                     retained_valid_pcap_files=frame['base_successes']*4,pending_tasks=len(frame['tasks']))
        temporary = path.with_suffix('.A4-writing')
        temporary.write_text(json.dumps(value, indent=2));temporary.replace(path)
    return policy


def summarize():
    policy = json.loads(POLICY.read_text())
    result = {'amendment_id': 'A4', 'updated_epoch': time.time(), 'regions': {}, 'complete': True}
    for region, frame in policy['regions'].items():
        candidates = rows(V3/'regions'/region/JOB/'metadata/attempts.jsonl')
        successful = {row['task_id']: row for row in candidates if row.get('eligible') and row.get('pcap_retained',True)
                      and all((Path(row['raw_directory'])/(view+'.pcap')).is_file()
                              and (Path(row['raw_directory'])/(view+'.pcap')).stat().st_size>24
                              for view in ['pre','client_outer','vps_ingress','vps_egress'])}
        count = frame['base_successes']+len(successful)
        result['regions'][region] = {'original_successes': frame['base_successes'],
            'additional_successes': len(successful), 'combined_successes': count, 'goal': frame['goal'],
            'remaining': frame['goal']-count, 'valid_pcap_files': count*4,
            'original_site_coverage_gaps': len(frame['tasks']),
            'additional_partitions': dict(Counter(row['site_partition'] for row in successful.values()))}
        if count==frame['goal']:
            manifest=V3/'regions'/region/JOB/'metadata/eligible_manifest.jsonl'
            if not manifest.exists():
                selected=[]
                for row in successful.values():
                    item={key:row.get(key) for key in ['attempt_id','task_id','fills_original_task_id',
                        'original_domain','original_site_partition','domain','registered_domain','site_partition',
                        'carrier_id','condition','sampling_amendment','permitted_use','raw_directory']}
                    selected.append(item)
                temporary=manifest.with_suffix('.writing')
                temporary.write_text(''.join(json.dumps(item,ensure_ascii=False)+'\n' for item in selected))
                temporary.replace(manifest)
        result['complete'] &= count == frame['goal']
    path = V3/'regions/metadata/c3_count_fill_status.json'
    temporary = path.with_suffix('.writing');temporary.write_text(json.dumps(result, indent=2));temporary.replace(path)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser();parser.add_argument('--initialize', action='store_true')
    args = parser.parse_args()
    print(json.dumps(initialize() if args.initialize else summarize(), ensure_ascii=False))
