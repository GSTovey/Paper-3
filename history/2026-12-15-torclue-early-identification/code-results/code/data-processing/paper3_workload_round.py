"""Frozen C5/C6 registries and pair-balanced regional schedules."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import random
import time

from paper3_regional_plan import ROOT, V3, BASE, FAMILY

ROUND = V3 / 'c5-workload-train'
SEALED = V3 / 'c6-heldout-workload'
REGIONS = ['chicago','tokyo','singapore']
WS0 = Path('/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws0-physical-input')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def freeze(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        return json.loads(path.read_text())
    temporary = path.with_name(path.name+f'.writing-{os.getpid()}-{time.time_ns()}')
    with temporary.open('x',encoding='utf-8') as handle:
        json.dump(value,handle,ensure_ascii=False,indent=2)
    temporary.rename(path)
    with path.with_suffix(path.suffix+'.sha256').open('x') as handle:
        handle.write(sha(path)+'\n')
    return value


def rows(path):
    if not path.exists():return []
    result=[]
    for line in path.open('rb'):
        if not line.strip():continue
        try:result.append(json.loads(line))
        except (json.JSONDecodeError,UnicodeDecodeError):
            if line.endswith(b'\n'):raise
    return result


def w7_candidates():
    """Attach application-discovery hints to the existing heldout site pool."""
    sites=json.loads((SEALED/'registry/w7_candidates.json').read_text())['sites']
    hint_path=SEALED/'registry/w7_feed_hints.json'
    hints=json.loads(hint_path.read_text())['sites'] if hint_path.exists() else {}
    result=[]
    for site in sites:
        urls=hints.get(site['registered_domain'],{}).get('urls',[])
        result.append(dict(site,feed_urls=urls,locator_revision=3 if urls else 2))
    return result


def apply_feed_endpoint_correction(task, spec):
    """Use a qualified same-site feed while preserving the frozen task source."""
    path = SEALED / 'registry/feed_endpoint_corrections.json'
    if task.get('workload_type') != 'W7' or not path.exists():
        return spec
    correction = json.loads(path.read_text())['sites'].get(task['registered_domain'])
    if not correction or correction['original_url'] != spec.get('url'):
        return spec
    from paper3_interactive_workloads import same_site_resource
    url = correction['url']
    qa = correction['application_qa']
    if (not same_site_resource(task['registered_domain'], url)
            or not qa.get('passed')
            or not all(qa.get('results', {}).get(label, {}).get('application_ok')
                       and qa['results'][label].get('url') == url for label in ['pure', 'top'])):
        raise ValueError('feed correction requires same-site Pure/ToP application qualification')
    task['application_endpoint_correction'] = {
        'registry': str(path), 'original_url': spec['url'], 'url': url,
        'qa_epoch': qa['end_epoch'],
    }
    task['model_feature_exclusions'] = list(dict.fromkeys(
        task.get('model_feature_exclusions', []) + ['application_endpoint_correction']))
    return dict(spec, url=url)


def load_pilot_schedules():
    """Load the pilot schedule with authorized replacement target pairs."""
    schedules=json.loads((ROUND/'registry/pilot_schedules.json').read_text())
    path=ROUND/'registry/pilot_target_replacements.json'
    replacements={}
    if not path.exists():
        return schedules,replacements
    original={task['task_id']:task for tasks in schedules.values() for task in tasks}
    for record in json.loads(path.read_text())['replacements']:
        source=original[record['replaces_task_id']]
        tasks=record['tasks']
        if source['campaign_id']!='c5-workload-pilot' or len(tasks)!=2:
            raise ValueError('replacement must cover a C5 pilot with a complete pair')
        if {task['condition'] for task in tasks}!={'pure','top'}:
            raise ValueError('replacement requires Pure and ToP')
        if tasks[0]['domain']!=tasks[1]['domain'] or tasks[0]['pair_id']!=tasks[1]['pair_id']:
            raise ValueError('replacement pair must use the same target')
        for task in tasks:
            if any(task[key]!=source[key] for key in ['region','carrier_id','workload_type']):
                raise ValueError('replacement must preserve the pilot condition')
            if task['permitted_use']!='pilot_only' or task['campaign_id']!='c5-pilot-target-replacement':
                raise ValueError('replacement data must remain pilot-only')
        schedules[source['region']].extend(tasks)
        replacements[source['task_id']]=[task['task_id'] for task in tasks]
    return schedules,replacements


def initialize():
    for base in [ROUND,SEALED]:
        for name in ['registry','metadata']:(base/name).mkdir(parents=True,exist_ok=True)
    amendment = {
        'amendment_date':'2026-11-12','reason':'multi-workload development after WS6/W4 diagnosis',
        'records':[
            {'id':'A1','source':'regions/*/c2-workload-stress','workloads':['W2','W4'],
             'previous_use':'evaluation_only','permitted_use':'dev_train',
             'scope':'all existing and future successful slots; raw records retain original fields',
             'existing_W4_variant':'ny_fixed'},
            {'id':'A2','source':'regions/*/c5-workload-train','permitted_use':'dev_train'},
            {'id':'A3','source':'regions/*/c6-heldout-workload','permitted_use':'sealed_heldout_workload'},
        ],
        'unmodified_evaluation_workloads':['W3','W5','C4'],
        'C5_B_authorized_adjustment':'fill W2 successful sites to 12 per existing fold within frozen development pool',
        'notification_of_adjustment':'user approved in capture chat on 2026-11-12',
    }
    freeze(V3/'registry/protocol_amendments.json',amendment)
    fold_path=ROUND/'registry/development_sites.json'
    if not fold_path.exists():
        source=rows(WS0/'task_manifest.jsonl')
        sites={}
        for row in source:
            if row.get('sealed') or row.get('site_partition') in ['confirm_S0','confirm_S1','confirmation']:
                continue
            domain=row.get('domain');registered=row.get('registered_domain');fold=row.get('site_fold')
            if not domain or not registered or not isinstance(fold,int):continue
            if row.get('site_partition') not in ['train','cal','calibration','dev_v3']:continue
            sites[registered]={'domain':domain,'registered_domain':registered,'site_fold':fold,
                               'site_partition':row['site_partition']}
        rng=random.Random(42)
        values=sorted(sites.values(),key=lambda s:s['registered_domain'])
        rng.shuffle(values)
        freeze(fold_path,{'seed':42,'fold_source':str(WS0/'task_manifest.jsonl'),
                         'source_sha256':sha(WS0/'task_manifest.jsonl'),'sites':values})
    freeze(SEALED/'registry/heldout_seal.json',{
        'created_date':'2026-11-12','permitted_use':'sealed_heldout_workload',
        'workloads':['W6','W7'],'seed_policy':'SHA256(attempt_id) first 8 bytes XOR 42',
        'scripts':{name:sha(ROOT/'code'/name) for name in
                   ['paper3_interactive_workloads.py','paper3_workload_target.py','paper3_regional_capture.py']},
        'parameters':{'W6':{'seconds':90,'client_gap_mean':4,'client_gap_clip':[.5,15],
                         'client_length_clip':[20,300],'client_lognormal':[4.5,.7],
                         'server_gap_mean':6,'server_length_clip':[50,4000],
                         'server_lognormal':[6,1],'ping_interval':20,
                         'success':'duration>=85, acknowledgements>=10, contiguous pushes>=5, content checks pass'},
                      'W7':{'seconds':90,'gap_uniform':[6,10],'max_bytes':131072,
                            'success':'at least 8 successful 200/304 responses and valid RSS/Atom for 200'}},
        'pilot':'ss and hysteria2, Pure and ToP, five successful visits per cell; pilot excluded',
        'quality_outputs':'application success, four-view integrity and failure reasons only',
        'open_condition':'freeze M1 and all comparisons, capacity and threshold rules; open once with S0/S1',
        'forbidden_uses':['hyperparameter_selection','threshold_selection','checkpoint_selection','early_stopping'],
        'evaluation':{'source_threshold_flow_FPR_Recall':True,'carrier_macro_and_worst':True,
                      'flow_AUROC':True,'session_bootstrap_seed':42,'W7_site_strata':True,
                      'W6_limitation':'single known New York target'},
        'new_york_task_limit':2,
    })
    current={name:sha(ROOT/'code'/name) for name in
             ['paper3_interactive_workloads.py','paper3_workload_target.py','paper3_regional_capture.py']}
    original=json.loads((SEALED/'registry/heldout_seal.json').read_text())['scripts']
    if current!=original:
        revision=hashlib.sha256(json.dumps(current,sort_keys=True).encode()).hexdigest()[:16]
        freeze(SEALED/'registry'/('implementation-'+revision+'.json'),{
            'created_epoch':time.time(),'original_seal_sha256':sha(SEALED/'registry/heldout_seal.json'),
            'scripts':current,'reason':'implementation and destination/metadata corrections; original C6 workload parameters retained',
            'formal_C6_model_features_or_scores_accessed':False,
        })
    return json.loads(fold_path.read_text())['sites']


def successful_w2_sites():
    sites={}
    registry=json.loads((ROUND/'registry/development_sites.json').read_text())['sites']
    by_domain={x['domain']:x for x in registry}
    for region in REGIONS:
        for job in ['c2-workload-stress','w2-development-fill']:
            for row in rows(V3/'regions'/region/job/'metadata/attempts.jsonl'):
                if (row.get('eligible') and row.get('condition')=='pure'
                        and row.get('workload_type')=='W2' and (row.get('http') or {}).get('resources')):
                    site=by_domain.get(row['domain'])
                    if site:sites[site['registered_domain']]=dict(site,source_attempt_id=row['attempt_id'])
    return list(sites.values())


def select_folds(sites, per_fold):
    chosen=[];rng=random.Random(42)
    for fold in range(5):
        pool=sorted([s for s in sites if s['site_fold']==fold],key=lambda s:s['registered_domain'])
        rng.shuffle(pool)
        if len(pool)<per_fold:return None
        chosen.extend(pool[:per_fold])
    return chosen


def make_schedules():
    w4=json.loads((ROUND/'registry/w4m_sites.json').read_text())['sites']
    w2=json.loads((ROUND/'registry/w2_sites.json').read_text())['sites']
    w7=json.loads((SEALED/'registry/w7_sites.json').read_text())['sites']
    all_carriers=BASE+FAMILY
    blocks=[]
    rng=random.Random(42)
    for kind,carriers,units in [('W4',all_carriers,w4),('W2',FAMILY,w2),
                               ('W6',all_carriers,[{'domain':'64.176.214.176','registered_domain':'ny_fixed'}]*60),
                               ('W7',all_carriers,[w7[i%len(w7)] for i in range(60)])]:
        for carrier_index,carrier in enumerate(carriers):
            for index,unit in enumerate(units):
                region=REGIONS[(index+carrier_index)%3]
                job='c5-workload-train' if kind in ['W2','W4'] else 'c6-heldout-workload'
                pair=f'{region}-{job}-{kind}-{carrier}-u{index:03d}'
                labels=['pure','top'];rng.shuffle(labels)
                block=[]
                for label in labels:
                    row={'region':region,'domain':unit['domain'],'registered_domain':unit['registered_domain'],
                         'task_id':pair+'-'+label,'pair_id':pair,'wrapper':carrier,'protocol':carrier,
                         'carrier_id':carrier,'condition':label,'repeat':index//len(w7)+1 if kind=='W7' else 1,
                         'campaign_id':job,'workload_type':kind,
                         'workload_variant':'multi_site' if kind=='W4' else 'default',
                         'destination_id':unit['registered_domain'],'destination_class':'ny_fixed' if kind=='W6' else 'public_site',
                         'site_partition':'sealed_workload' if kind=='W6' else unit.get('site_partition','dev_v3'),
                         'site_fold':unit.get('site_fold'),'session_mode':'fresh',
                         'permitted_use':'dev_train' if kind in ['W2','W4'] else 'sealed_heldout_workload',
                         'amendment_id':'A2' if kind in ['W2','W4'] else 'A3',
                         'workload_options':{k:v for k,v in unit.items() if k in
                                             ['url','reference_bytes','reference_sha256','conditional_support']}}
                    block.append(row)
                blocks.append(block)
    rng.shuffle(blocks)
    schedules={region:[] for region in REGIONS}
    for block in blocks:
        region=block[0]['region']
        for task in block:
            task['ordinal']=len(schedules[region])+1
            task['rank']=task['ordinal']
            schedules[region].append(task)
    freeze(ROUND/'registry/interleaved_schedules.json',schedules)
    return schedules


def record_file_registry():
    files=[]
    for base in [ROUND,SEALED]:
        for path in sorted((base/'registry').glob('*.json')):
            files.append({'path':str(path),'sha256':sha(path)})
    return files
