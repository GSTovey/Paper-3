"""Shared, qualified W2 sites and paired coverage for all ten carriers."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from contextlib import contextmanager
import argparse
import copy
import fcntl
from functools import lru_cache
import hashlib
from ipaddress import ip_address
import json
import os
from pathlib import Path
import random
import time
from urllib.parse import urlparse, urlunparse

from paper3_regional_plan import ROOT, V3, BASE
from paper3_workload_round import ROUND, REGIONS, freeze, rows
from paper3_capture_closeout import accepted_c2, decision as closeout_decision


DIRECTORY = V3/'c2-w2-site-coverage'
CONFIG = DIRECTORY/'registry/execution.json'
STATE = DIRECTORY/'metadata/site_qualification.json'
SITES = DIRECTORY/'registry/shared_sites.json'
INTERLEAVED = DIRECTORY/'registry/interleaved_schedules.json'
JOB = 'c2-w2-site-coverage'
PRESCREEN_JOB = 'c2-w2-shared-prescreen'


def read(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name+f'.writing-{os.getpid()}')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    temporary.replace(path)


@lru_cache(maxsize=1)
def config():
    return read(CONFIG, {})


def enabled():
    return CONFIG.exists() and config().get('authorized', False)


@contextmanager
def locked_state():
    with (ROOT/'runtime/w2-shared-sites.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = read(STATE, {})
        yield state
        state['updated_epoch'] = time.time()
        save(STATE, state)


def normalized_url(url):
    value = urlparse(url)
    return urlunparse((value.scheme.lower(), value.netloc.lower(), value.path or '/',
                       value.params, value.query, ''))


def valid_views(row):
    directory = Path(row['raw_directory'])
    return all((directory/(view+'.pcap')).is_file()
               and (directory/(view+'.pcap')).stat().st_size > 24
               for view in ['pre', 'client_outer', 'vps_ingress', 'vps_egress'])


def collect_sources(development):
    """Use actual destination identity and reject destinations outside development."""
    from paper3_interactive_workloads import registered
    candidates = []
    redirects = {}
    support = Counter()
    for region in REGIONS:
        all_records = [row for path in (V3/'regions'/region).glob('*/metadata/attempts.jsonl')
                       for row in rows(path)]
        starts = sorted(row['start_epoch'] for row in all_records if row.get('start_epoch') is not None)
        history = rows(V3/'regions'/region/'c2-workload-stress/metadata/attempts.jsonl')
        for row in history + rows(V3/'regions'/region/'w2-development-fill/metadata/attempts.jsonl'):
            if row.get('workload_type') != 'W2' or not row.get('eligible'):
                continue
            url = (row.get('http') or {}).get('url', '')
            destination = registered(urlparse(url).hostname or '')
            if destination and destination != row['domain']:
                redirects[row['domain']] = destination
            if destination in development:
                support[destination] += 1
        for first, second in zip(history, history[1:]):
            pair = [first, second]
            if not (first.get('workload_type') == second.get('workload_type') == 'W2'
                    and first.get('pair_id') == second.get('pair_id')
                    and first.get('carrier_id') == second.get('carrier_id')
                    and {row.get('condition') for row in pair} == {'pure', 'top'}
                    and all(row.get('eligible') and row.get('pcap_retained', True) for row in pair)):
                continue
            urls = [normalized_url(row['http']['url']) for row in pair]
            if urls[0] != urls[1]:
                continue
            domain = registered(urlparse(urls[0]).hostname or '')
            if domain not in development:
                continue
            if bisect_left(starts, second['start_epoch']) != bisect_right(starts, first['end_epoch']):
                continue
            if not all(valid_views(row) for row in pair):
                continue
            candidates.append({'domain': domain, 'url': urls[0], 'region': region,
                               'carrier_id': first['carrier_id'],
                               'gap_seconds': second['start_epoch']-first['end_epoch'],
                               'records': pair})
    variants = defaultdict(lambda: defaultdict(set))
    for candidate in candidates:
        variants[candidate['domain']][candidate['url']].add(candidate['carrier_id'])
    preferred = {domain: min(values, key=lambda url: (-len(values[url]), url))
                 for domain, values in variants.items()}
    selected = {}
    for candidate in candidates:
        domain = candidate['domain']
        if candidate['url'] != preferred[domain]:
            continue
        key = (candidate['carrier_id'], domain, candidate['region'])
        if key not in selected or candidate['gap_seconds'] < selected[key]['gap_seconds']:
            selected[key] = candidate
    return list(selected.values()), redirects, dict(support), preferred


def is_w2_website(site):
    for host in (site['domain'], site.get('registered_domain'), urlparse(site.get('url') or '').hostname):
        if not host:
            continue
        try:
            ip_address(host.strip('[]'))
        except ValueError:
            continue
        return False
    return True


def choose_target(state, slot, candidates=None):
    used = {item['target']['domain'] for item in state['slots'].values()}
    rejected = {item['domain'] for item in state['rejections']}
    choices = [site for site in (candidates if candidates is not None else config()['candidates'])
               if site['site_fold'] == slot['site_fold']
               and site['domain'] not in used | rejected
               and is_w2_website(site)]
    if not choices:
        slot['state'] = 'candidate_pool_exhausted'
        return False
    slot['target'] = copy.deepcopy(choices[0])
    slot['generation'] += 1
    slot['qualification'] = {}
    slot['claims'] = {}
    slot['capture_rejections'] = []
    slot['state'] = 'qualifying'
    return True


def initialize():
    if enabled():
        record_authorization(config())
        return config()
    development = {site['domain']: site for site in read(ROUND/'registry/development_sites.json')['sites']
                   if site['site_partition'] in ['train', 'cal', 'calibration', 'dev_v3']}
    original = read(ROUND/'registry/w2_sites.json')['sites']
    assert len(original) == 60 and Counter(site['site_fold'] for site in original) == Counter({f: 12 for f in range(5)})
    reused, redirects, support, preferred = collect_sources(development)
    candidates = [dict(site, url=preferred.get(site['domain'], 'https://'+site['domain']))
                  for site in development.values()]
    candidates.sort(key=lambda site: (-sum(row['domain'] == site['domain'] for row in reused),
                                      -support.get(site['domain'], 0),
                                      hashlib.sha256(('42:'+site['domain']).encode()).hexdigest()))
    initial = {'slots': {}, 'rejections': [], 'updated_epoch': time.time()}
    by_domain = {}
    for index, site in enumerate(original):
        slot_id = f'w2-slot-{index:02d}'
        target = dict(site, url=preferred.get(site['domain'], 'https://'+site['domain']))
        initial['slots'][slot_id] = {'slot_id': slot_id, 'site_fold': site['site_fold'],
                                     'original_domain': site['domain'], 'target': target,
                                     'generation': 1, 'qualification': {}, 'claims': {},
                                     'capture_rejections': [], 'state': 'qualifying'}
        by_domain[site['domain']] = slot_id
    plan = {'authorized': True, 'authorized_date': '2026-11-17', 'seed': 42,
            'authorization': 'user requested execution of targeted W2 coverage completion',
            'base_carriers': BASE, 'sites_per_fold': 12, 'site_count': 60,
            'original_domain_to_slot': by_domain, 'candidates': candidates,
            'reuse_candidates': reused, 'source_redirects': redirects,
            'model_feature_exclusions': ['shared_w2_slot', 'shared_w2_generation', 'shared_w2_pair_run',
                                         'shared_w2_policy', 'scheduled_domain', 'source_domain', 'source_task_id'],
            'cohort_goal': 720, 'qualification': 'same registered domain and full W2 Pure/ToP success in one regional lane; scheduled captures retain all regional QA'}
    for folder in ['registry', 'metadata']:
        (DIRECTORY/folder).mkdir(parents=True, exist_ok=True)
    known_bad = dict(redirects)
    known_bad.update({domain: 'prior ToP HTTP 403' for domain in ['f5.com', 'trendyol.com', 'life360.com']})
    for slot in initial['slots'].values():
        if slot['target']['domain'] in known_bad:
            initial['rejections'].append({'domain': slot['target']['domain'], 'reason': known_bad[slot['target']['domain']],
                                           'slot_id': slot['slot_id'], 'epoch': time.time()})
            choose_target(initial, slot, candidates)
    save(STATE, initial)
    freeze(CONFIG, plan)
    config.cache_clear()
    record_authorization(plan)
    return plan


def record_authorization(plan):
    amendment_path = V3/'registry/protocol_amendments.json'
    with (ROOT/'runtime/protocol_amendments.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        amendments = read(amendment_path)
        if not any(record['id'] == 'A5' for record in amendments['records']):
            freeze(DIRECTORY/'registry/protocol_amendments_before_A5.json', amendments)
            amendments['records'].append({'id': 'A5', 'source': 'C2/C5 shared W2 cohort',
                                           'permitted_use': 'dev_train', 'execution': str(CONFIG),
                                           'reason': 'qualified shared site coverage for the six base and four added carriers',
                                           'site_identity': 'actual registered destination; frozen development folds',
                                           'model_feature_exclusions': plan['model_feature_exclusions']})
            save(amendment_path, amendments)
            amendment_path.with_suffix('.json.sha256').write_text(hashlib.sha256(amendment_path.read_bytes()).hexdigest()+'\n')
    policy_path = V3/'registry/existing_capture_completion.json'
    policy = read(policy_path)
    if policy.get('C2_scientific_status') != 'complete':
        policy['C2_scientific_status'] = 'W2_shared_qualification_running'
        policy['C2_pending_requirement'].update(capture_execution='qualification_and_queue_enabled',
                                               execution_policy=str(CONFIG))
        save(policy_path, policy)


def ready():
    if not enabled():
        return False
    slots = read(STATE, {}).get('slots', {})
    return len(slots) == 60 and all(any(slot['qualification'].get(region, {}).get('passed')
                                       for region in REGIONS) for slot in slots.values())


def claim_site(region):
    with locked_state() as state:
        ordered=list(state['slots'].values())
        own=[slot for i,slot in enumerate(ordered) if i%len(REGIONS)==REGIONS.index(region)]
        other=[slot for i,slot in enumerate(ordered) if i%len(REGIONS)!=REGIONS.index(region)]
        for slot in own+other:
            if slot['state'] == 'candidate_pool_exhausted':
                continue
            if any(result.get('passed') for result in slot['qualification'].values()):
                continue
            result = slot['qualification'].get(region, {})
            if result.get('passed') or result.get('retry_after_epoch', 0) > time.time():
                continue
            busy=False
            for owner,claim in list(slot['claims'].items()):
                try:
                    os.kill(claim['pid'], 0)
                    busy=True
                except ProcessLookupError:
                    slot['claims'].pop(owner,None)
            if busy:continue
            slot['claims'][region] = {'pid': os.getpid(), 'epoch': time.time()}
            return dict(slot['target'], shared_w2_slot=slot['slot_id'],
                        shared_w2_generation=slot['generation'])
    return None


def application_rejection(result):
    if result.get('registered_domain_ok') is False:
        return True
    if result.get('status') is not None and not result.get('application_ok'):
        return True
    if not result.get('application_ok') and 'CERTIFICATE_VERIFY_FAILED' in str(result.get('error', '')):
        return True
    return any(application_rejection(value) for value in result.get('results', {}).values())


def record_qualification(region, site, result):
    with locked_state() as state:
        slot = state['slots'][site['shared_w2_slot']]
        if slot['generation'] != site['shared_w2_generation']:
            return
        slot['claims'].pop(region, None)
        if result.get('passed'):
            slot['qualification'][region] = {'passed': True, 'end_epoch': result['end_epoch'],
                                             'source_region': region, 'domain': site['domain']}
        elif application_rejection(result):
            state['rejections'].append({'domain': site['domain'], 'region': region,
                                         'reason': 'W2 application or destination identity failed',
                                         'slot_id': slot['slot_id'], 'epoch': time.time()})
            choose_target(state, slot)
        else:
            slot['qualification'][region] = {'passed': False, 'retry_after_epoch': time.time()+60,
                                             'error': result.get('error', 'transient transport failure')}


def qualification_progress():
    state = read(STATE, {})
    slots = list(state.get('slots', {}).values())
    return {'ready': ready(), 'qualified_sites': sum(any(slot['qualification'].get(region, {}).get('passed')
                                                       for region in REGIONS) for slot in slots),
            'successful_regional_checks': sum(bool(slot['qualification'].get(region, {}).get('passed'))
                                             for slot in slots for region in REGIONS),
            'site_check_goal': 60, 'rejected_candidates': len(state.get('rejections', [])),
            'exhausted_slots': [slot['slot_id'] for slot in slots if slot['state'] == 'candidate_pool_exhausted']}


def freeze_ready_sites():
    if not ready():
        return False
    with locked_state() as state:
        if not all(any(slot['qualification'].get(region, {}).get('passed') for region in REGIONS)
                   for slot in state['slots'].values()):
            return False
        sites = [dict(slot['target'], shared_w2_slot=slot['slot_id'],
                      shared_w2_generation=slot['generation'], qualification=slot['qualification'])
                 for slot in state['slots'].values()]
        assert len({site['domain'] for site in sites}) == 60
        assert Counter(site['site_fold'] for site in sites) == Counter({fold: 12 for fold in range(5)})
        previous = read(SITES)
        if previous and previous['sites'] != sites:
            with (DIRECTORY/'metadata/site_changes.jsonl').open('a') as handle:
                handle.write(json.dumps({'epoch': time.time(), 'previous': previous})+'\n')
        save(SITES, {'created_epoch': time.time(), 'sites': sites, 'scope': 'shared W2 development cohort'})
    return True


def reuse_for(task):
    if task.get('campaign_id') != JOB:
        return None
    choices = [pair for pair in config()['reuse_candidates']
               if pair['carrier_id'] == task['carrier_id'] and pair['domain'] == task['domain']
               and pair['region'] == task['region']
               and normalized_url(pair['url']) == normalized_url(task['workload_options']['url'])]
    if not choices:
        return None
    pair = min(choices, key=lambda value: value['gap_seconds'])
    return next(row for row in pair['records'] if row['condition'] == task['condition'])


def build_supplement_schedules():
    state = read(STATE)
    schedules = {region: [] for region in REGIONS}
    rng = random.Random(42)
    for carrier in BASE:
        assignments = Counter()
        selected = {}
        for slot in state['slots'].values():
            choices = [pair for pair in config()['reuse_candidates']
                       if pair['carrier_id'] == carrier and pair['domain'] == slot['target']['domain']
                       and normalized_url(pair['url']) == normalized_url(slot['target']['url'])]
            if choices:
                chosen = min(choices, key=lambda pair: (assignments[pair['region']], pair['gap_seconds']))
                selected[slot['slot_id']] = chosen['region']
                assignments[chosen['region']] += 1
        for slot in state['slots'].values():
            slot_id = slot['slot_id']
            if slot_id not in selected:
                region = min(REGIONS, key=lambda name: (assignments[name], REGIONS.index(name)))
                selected[slot_id] = region
                assignments[region] += 1
            region = selected[slot_id]
            labels = ['pure', 'top']
            rng.shuffle(labels)
            for label in labels:
                pair_id = f'{region}-{JOB}-{carrier}-{slot_id}'
                task = dict(slot['target'], region=region, carrier_id=carrier, wrapper=carrier,
                            protocol=carrier, workload_type='W2', workload_variant='default',
                            campaign_id=JOB, permitted_use='dev_train', condition=label,
                            session_mode='fresh', repeat=1, pair_id=pair_id, task_id=pair_id+'-'+label,
                            shared_w2_slot=slot_id, workload_options={},
                            amendment_id='A5',
                            ordinal=len(schedules[region])+1, rank=len(schedules[region])+1)
                schedules[region].append(task)
        assert all(assignments[region] == 20 for region in REGIONS)
    return schedules


def augmented_schedules():
    if INTERLEAVED.exists():
        return read(INTERLEAVED)
    with locked_state():
        if INTERLEAVED.exists():
            return read(INTERLEAVED)
        native = read(ROUND/'registry/interleaved_schedules.json')
        supplement = build_supplement_schedules()
        merged = {}
        for index, region in enumerate(REGIONS):
            original = native[region]
            blocks = [original[i:i+2] for i in range(0, len(original), 2)]
            extra = supplement[region]
            rng = random.Random(42+index)
            insertions = defaultdict(list)
            for i in range(0, len(extra), 2):
                insertions[rng.randrange(len(blocks)+1)].append(extra[i:i+2])
            merged[region] = []
            for position in range(len(blocks)+1):
                for block in insertions[position]:
                    merged[region].extend(block)
                if position < len(blocks):
                    merged[region].extend(blocks[position])
        freeze(INTERLEAVED, merged)
        return merged


def apply_targets(tasks):
    if not enabled():
        return copy.deepcopy(tasks)
    state = read(STATE)
    frozen_c2 = closeout_decision().get('c2_site_slots', {}) if any(t.get('campaign_id') == JOB for t in tasks) else {}
    result = []
    for original in tasks:
        task = copy.deepcopy(original)
        if task.get('workload_type') == 'W2' and task.get('campaign_id') in {JOB, 'c5-workload-train'}:
            slot_id = task.get('shared_w2_slot') or config()['original_domain_to_slot'][task['domain']]
            slots = frozen_c2 if frozen_c2 and task['campaign_id']==JOB else state['slots']
            slot = slots[slot_id]
            target = slot['target']
            task.update(scheduled_domain=task.get('scheduled_domain', task['domain']),
                        domain=target['domain'], registered_domain=target['registered_domain'],
                        site_partition=target['site_partition'], site_fold=slot['site_fold'],
                        destination_id=target['registered_domain'], shared_w2_slot=slot_id,
                        shared_w2_generation=slot['generation'], shared_w2_policy=str(CONFIG))
            task['model_feature_exclusions'] = config().get('model_feature_exclusions', [])
            task['workload_options'] = dict(task.get('workload_options', {}),
                                            domain=target['domain'], url=target['url'],
                                            shared_w2_slot=slot_id)
        result.append(task)
    return result


def active_records(tasks, records):
    if not enabled():
        return records
    tasks = apply_targets(tasks)
    expected = {task['task_id']: task for task in tasks}
    result = []
    from paper3_interactive_workloads import same_site_resource
    for row in records:
        task = expected.get(row.get('task_id'))
        if task and task.get('shared_w2_slot'):
            if row.get('domain') != task['domain']:
                continue
            if row.get('eligible') and not same_site_resource(task['domain'], (row.get('http') or {}).get('url', '')):
                continue
        result.append(row)
    runs = defaultdict(list)
    accepted = set()
    for row in result:
        task = expected.get(row.get('task_id'))
        if task and task.get('shared_w2_slot') and row.get('eligible') and row.get('shared_w2_pair_run'):
            runs[(row['pair_id'], row['shared_w2_pair_run'])].append(row)
    for values in runs.values():
        if {row['condition'] for row in values} == {'pure', 'top'}:
            accepted.update(row['attempt_id'] for row in values)
    for first, second in zip(result, result[1:]):
        if (first.get('pair_id') == second.get('pair_id')
                and not first.get('shared_w2_pair_run') and not second.get('shared_w2_pair_run')
                and {first.get('condition'), second.get('condition')} == {'pure', 'top'}
                and first.get('eligible') and second.get('eligible')):
            accepted.update([first['attempt_id'], second['attempt_id']])
    return [row for row in result if not row.get('eligible')
            or not expected.get(row.get('task_id'), {}).get('shared_w2_slot')
            or row['attempt_id'] in accepted]


def effective_records(tasks, records):
    result = active_records(tasks, records)
    if enabled() and ready():
        for task in tasks:
            source = reuse_for(task)
            if source:
                result.append(dict(source, task_id=task['task_id'], pair_id=task['pair_id'],
                                   domain=task['domain'], registered_domain=task['registered_domain'],
                                   site_fold=task['site_fold'], source_task_id=source['task_id'],
                                   source_domain=source['domain'],
                                   source_attempt_id=source['attempt_id'], reused_capture=True))
    return result


def record_capture_outcome(task, row):
    http = row.get('http') or {}
    destination_error = row.get('capture_transport_ok') and bool(http.get('error'))
    if not task.get('shared_w2_slot') or row.get('eligible') or not (application_rejection(http) or destination_error):
        return
    with locked_state() as state:
        slot = state['slots'][task['shared_w2_slot']]
        if task['domain'] != slot['target']['domain']:
            return
        slot['capture_rejections'].append({'task_id': task['task_id'], 'attempt_id': row['attempt_id']})
        attempts = {value['attempt_id'] for value in slot['capture_rejections'] if value['task_id'] == task['task_id']}
        if len(attempts) >= 2 or (row.get('http') or {}).get('registered_domain_ok') is False:
            state['rejections'].append({'domain': task['domain'], 'reason': 'repeated W2 capture application rejection',
                                         'slot_id': slot['slot_id'], 'epoch': time.time()})
            choose_target(state, slot)


def capture_status(lib, out, tasks, records, state):
    from paper3_region_worker import status, write_atomic
    tasks = apply_targets(tasks)
    records = active_records(tasks, records)
    result = status(lib, out, tasks, records, state)
    if out.name == JOB:
        from paper3_capture_queue import pending_queue
        reuse_ids = {task['task_id'] for task in tasks if reuse_for(task)}
        fresh = {row['task_id'] for row in records if row.get('eligible')} - reuse_ids
        goal = len(tasks)-len(reuse_ids)
        result.update(planned_success_slots=goal, successful_tasks=len(fresh),
                      retained_valid_pcap_files=len(fresh)*4, pending_tasks=goal-len(fresh),
                      reused_tasks=len(reuse_ids), effective_cohort_tasks=len(fresh | reuse_ids),
                      planned_fresh_success_slots=goal,
                      effective_cohort_goal=len(tasks),
                      state='complete' if len(fresh | reuse_ids) == len(tasks) else state)
        _,queue_state=pending_queue(tasks,effective_records(tasks,records),time.time())
        result.update(queue_state)
        write_atomic(out/'metadata/status.json', result)
    return result


def finalize():
    schedules = apply_targets([task for tasks in augmented_schedules().values() for task in tasks])
    c2 = accepted_c2()
    selected = list(c2 or [])
    for region in REGIONS:
        for job in ([JOB] if c2 is None else []) + ['c5-workload-train']:
            tasks = [task for task in schedules if task['region'] == region and task['campaign_id'] == job]
            records = effective_records(tasks, rows(V3/'regions'/region/job/'metadata/attempts.jsonl'))
            good = {row['task_id']: row for row in records if row.get('eligible') and row.get('pcap_retained', True)}
            for task in tasks:
                if task.get('workload_type') != 'W2':
                    continue
                row = good[task['task_id']]
                assert valid_views(row)
                selected.append({**task, 'attempt_id': row['attempt_id'], 'raw_directory': row['raw_directory'],
                                 'reused_capture': row.get('reused_capture', False),
                                 'source_task_id': row.get('source_task_id')})
    assert len(selected) == (1200 if c2 is None else len(c2)+480)
    save(DIRECTORY/'metadata/eligible_cohort.json', {'created_epoch': time.time(), 'tasks': selected,
                                                   'original_planned_tasks': 1200})
    if c2 is not None:
        return  # Preserve the accepted C2 cohort and its independent completion record.
    path = V3/'registry/existing_capture_completion.json'
    policy = read(path)
    policy['C2_scientific_status'] = 'complete'
    policy['C2_pending_requirement']['capture_execution'] = 'complete'
    policy['C2_shared_W2_manifest'] = str(DIRECTORY/'metadata/eligible_cohort.json')
    save(path, policy)


def development_records():
    """Return only current paired W2 input, with actual frozen site identity."""
    if not enabled():
        return {}
    c2 = accepted_c2()
    result = {row['attempt_id']:row for row in c2 or []}
    if not ready():
        return result
    schedules = augmented_schedules()
    for region in REGIONS:
        actual = apply_targets(schedules[region])
        for job in ([JOB] if c2 is None else []) + ['c5-workload-train']:
            tasks = [task for task in actual if task['campaign_id'] == job and task['workload_type'] == 'W2']
            records = effective_records(tasks, rows(V3/'regions'/region/job/'metadata/attempts.jsonl'))
            good = {row['task_id']: row for row in records if row.get('eligible') and row.get('pcap_retained', True)}
            for task in tasks:
                source = good.get(task['task_id'])
                if source:
                    result[source['attempt_id']] = dict(source, **{
                        **task, 'raw_directory': source['raw_directory'],
                        'source_domain': source.get('source_domain', source.get('domain')),
                        'source_task_id': source.get('source_task_id', source['task_id']),
                    })
    return result


def canonical_task_metadata(original):
    """Normalize public-page identity before model input or fold assignment."""
    if not enabled() or original.get('workload_type') not in {'W1', 'W2'} or not original.get('effective_url'):
        return original
    from paper3_interactive_workloads import registered
    domain = registered(urlparse(original['effective_url']).hostname or '')
    if not domain:
        return original
    task = dict(original)
    task['source_domain'] = original.get('source_domain', original.get('domain'))
    task['domain'] = task['registered_domain'] = domain
    development = {site['domain']: site for site in config()['candidates']}
    if original.get('sealed'):
        if domain in development:
            task.update(permitted_use='source_audit_only', model_input_eligible=False,
                        identity_exclusion='confirmation_alias_overlaps_development')
        return task
    if domain in development:
        task.update(site_fold=development[domain]['site_fold'],
                    site_partition=development[domain]['site_partition'])
    else:
        task.update(sealed=True, permitted_use='source_audit_only', model_input_eligible=False,
                    eligible=None, pcap_retained=None, site_fold=None,
                    identity_exclusion='destination_outside_frozen_development_pool')
    return task


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--initialize', action='store_true')
    args = parser.parse_args()
    if args.initialize:
        value = initialize()
        augmented_schedules()
        print(json.dumps({'authorized': value['authorized'], 'cohort_goal': value['cohort_goal'],
                          'qualification': qualification_progress()}))
    else:
        print(json.dumps(qualification_progress()))
