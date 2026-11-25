#!/usr/bin/env python3
"""Deterministic supplementary schedules, shared across proxy regions."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import random

ROOT = Path('/mnt/data/zcx/Tor_crawl')
V3 = ROOT/'data/recapture-v3'
BASE = ['ss','trojan','vless','vmess','anytls','hysteria2']
FAMILY = ['tuic','hysteria1','shadowtls3','vless-reality']
C1 = ['anytls-pad-default','anytls-pad-off','anytls-pad-shift','hy2-base','hy2-salamander','hy2-cc-alt']


def source_partition():
    return json.loads((V3/'registry/existing_site_partition.json').read_text())['sites']


def c1_sites():
    return json.loads((V3/'registry/c1_sites.json').read_text())['sites']


def metadata(region, job, site, carrier, condition, repeat, index, workload='W1', **extra):
    ident = f'{region}-{job}-i{index:05d}-{carrier}-{condition}'
    protocol = 'anytls' if carrier.startswith('anytls-pad-') else 'hysteria2' if carrier.startswith('hy2-') else carrier
    split = source_partition().get(site, 'dev_v3')
    return dict(domain=site,rank=index,wrapper=carrier,protocol=protocol,condition=condition,repeat=repeat,
                ordinal=index,task_id=ident,pair_id=ident.rsplit('-',1)[0],campaign_id=job,carrier_id=carrier,
                arm_id=carrier if job=='c1-intervention' else None,site_partition=split,region=region,
                workload_type=workload,session_mode='steady' if workload=='steady' else 'fresh',**extra)


def paired(tasks, region, job, site, carrier, repeat, rng, workload='W1', **extra):
    conditions = ['pure','top']
    rng.shuffle(conditions)
    pair = f'{region}-{job}-p{len(tasks)//2:06d}'
    for condition in conditions:
        task = metadata(region,job,site,carrier,condition,repeat,len(tasks)+1,workload,**extra)
        task['pair_id'] = pair
        tasks.append(task)


def accepted_sites():
    report = V3/'reports/site_prescreen_v3.json'
    if not report.exists():
        raise FileNotFoundError('global new-site prescreen not ready')
    return json.loads(report.read_text())['accepted_sites']


def schedules(region, job):
    if job in ['c5c6-anchor-target-before','c5c6-anchor-target-after']:
        from paper3_anchor_replacement import replacement_tasks
        return replacement_tasks(region,job)
    if job=='c3-success-fill':
        policy=json.loads((V3/'registry/c3_success_fill_amendment.json').read_text())
        return policy['regions'][region]['tasks']
    if job in ['c5c6-anchor-before','c5c6-anchor-after']:
        tasks=schedules(region,'anchor-before' if job.endswith('before') else 'anchor-after')
        for task in tasks:
            for field in ['task_id','pair_id']:
                task[field]=task[field].replace('anchor-before',job).replace('anchor-after',job)
            task['campaign_id']=job
        return tasks
    rng = random.Random(42)
    tasks = []
    sites = c1_sites()
    if job=='connectivity':
        for carrier in BASE+C1+FAMILY:
            repeats = 5 if carrier in FAMILY else 1
            for repeat in range(repeats):
                paired(tasks,region,job,sites[repeat],carrier,repeat+1,rng,'probe')
        return tasks
    if job in ['workload-pilot','workload-transport-validation']:
        for workload in ['W3','W4','W5']:
            tasks.append(metadata(region,job,'64.176.214.176','ss','pure',1,len(tasks)+1,workload))
        return tasks
    if job=='paced-streaming-validation':
        tasks.append(metadata(region,job,'64.176.214.176','ss','pure',1,1,'W5'))
        return tasks
    if job=='steady-pilot':
        paired(tasks,region,job,sites[0],'ss',1,rng,'steady',visit_sites=sites[:12],
               permitted_use='pilot_only')
        return tasks
    if job=='c1-intervention':
        # Preserve the existing Chicago experimental slots and randomization.
        old = V3/'c1-intervention/formal/metadata/schedule.json'
        for index,original in enumerate(json.loads(old.read_text())):
            task = dict(original)
            task['legacy_task_id'] = original['task_id']
            task['task_id'] = region+'-'+original['task_id']
            task['pair_id'] = region+'-'+original['pair_id']
            task['region'] = region
            task['ordinal'] = index+1
            tasks.append(task)
        return tasks
    if job in ['anchor-before','anchor-after']:
        for site in sites[:20]:
            for carrier in ['ss','trojan']:
                paired(tasks,region,job,site,carrier,1,rng)
        return tasks
    if job=='cross-region-reference':
        for repeat in range(1,3):
            ordered = [(site,carrier) for site in sites[:20] for carrier in BASE]
            rng.shuffle(ordered)
            for site,carrier in ordered:
                paired(tasks,region,job,site,carrier,repeat,rng)
        return tasks
    if job=='c2-pure-w1':
        selected = accepted_sites()
        for repeat in range(1,3):
            pairs = [(site,carrier) for site in selected for carrier in BASE]
            rng.shuffle(pairs)
            for site,carrier in pairs:
                top_anchor = rng.random()<0.1
                conditions = ['pure','top'] if top_anchor else ['pure']
                rng.shuffle(conditions)
                pair = f'{region}-{job}-r{repeat}-s{site["rank"]}-{carrier}'
                for condition in conditions:
                    task = metadata(region,job,site['domain'],carrier,condition,repeat,len(tasks)+1)
                    task.update(pair_id=pair,site_partition=site['partition'],prescreen_status='passed_pure')
                    tasks.append(task)
        return tasks
    if job=='c3-carrier-family':
        partition = source_partition()
        development = sorted(s for s,p in partition.items() if p in ['train','cal'])
        new = accepted_sites()
        new_dev = [site for site in new if site['partition']=='dev_v3'][:300]
        if len(new_dev)<300:
            raise RuntimeError('fewer than 300 prescreened new dev sites')
        confirm = [(s,'confirm_S0') for s,p in partition.items() if p=='confirm_S0']
        confirm += [(site['domain'],'confirm_S1') for site in new if site['partition']=='confirm_S1'
                    and all(site['prescreen_top_success'].values())]
        for carrier in FAMILY:
            for repeat in range(1,3):
                ordered = development[:]
                rng.shuffle(ordered)
                for site in ordered:
                    paired(tasks,region,job,site,carrier,repeat,rng)
            for site in new_dev:
                task = metadata(region,job,site['domain'],carrier,'pure',1,len(tasks)+1)
                task['site_partition'] = 'dev_v3'
                tasks.append(task)
            for site,partition_name in confirm:
                paired(tasks,region,job,site,carrier,1,rng)
                for task in tasks[-2:]:
                    task['site_partition'] = partition_name
        return tasks
    if job=='c2-workload-stress':
        new_dev = [site for site in accepted_sites() if site['partition']=='dev_v3' and site.get('html_available')]
        if not new_dev:
            raise RuntimeError('no prescreened HTML sites for W2')
        for repeat in range(60):
            combinations = [(carrier,workload) for carrier in BASE for workload in ['W2','W3','W4','W5']]
            rng.shuffle(combinations)
            for carrier,workload in combinations:
                site = new_dev[repeat%len(new_dev)]['domain'] if workload=='W2' else '64.176.214.176'
                conditions = ['pure','top'] if workload in ['W2','W4'] and repeat<30 else ['pure']
                rng.shuffle(conditions)
                pair = f'{region}-{job}-r{repeat}-{carrier}-{workload}'
                for condition in conditions:
                    task = metadata(region,job,site,carrier,condition,repeat+1,len(tasks)+1,workload)
                    task.update(pair_id=pair,site_partition='dev_v3' if workload=='W2' else 'controlled_target',
                                permitted_use='evaluation_only')
                    tasks.append(task)
        return tasks
    if job=='c4-steady-session':
        for repeat in range(20):
            carriers = ['ss','trojan','vless','vmess','hysteria2']
            rng.shuffle(carriers)
            for carrier in carriers:
                visits = rng.sample(sites,12)
                paired(tasks,region,job,visits[0],carrier,repeat+1,rng,'steady',visit_sites=visits,
                       permitted_use='evaluation_only')
        return tasks
    raise ValueError('unknown job '+job)


def main():
    registry = V3/'registry/multiregion_plan.json'
    report = {'regions':['chicago','tokyo','singapore'],'target_region':'new-york',
              'concurrency':{'global_proxy_lanes':3,'per_proxy':1},
              'jobs':['connectivity','workload-transport-validation','paced-streaming-validation','steady-pilot','anchor-before','c1-intervention','anchor-after',
                      'cross-region-reference','c2-new-site-prescreen','c2-pure-w1',
                      'c3-carrier-family','c2-workload-stress','c4-steady-session'],
              'retention':'successful task must have all four complete quality-checked PCAPs; failed PCAPs deleted with audit metadata',
              'success_target_semantics':'per-job planned task slots are success goals; failed attempts never count',
              'confirmation':'S0/S1 collect and quality-check only; no model scores',
              'base_count_per_region':{job:len(schedules('chicago',job)) for job in ['connectivity','workload-transport-validation','paced-streaming-validation','steady-pilot','anchor-before','c1-intervention','anchor-after','cross-region-reference','c4-steady-session']}}
    if not registry.exists():
        with registry.open('x') as handle:
            json.dump(report,handle,indent=2)
    elif json.loads(registry.read_text())!=report:
        prior = json.loads(registry.read_text())
        validation_jobs = {'workload-pilot','workload-transport-validation','paced-streaming-validation','steady-pilot'}
        for key in ['regions','target_region','concurrency','success_target_semantics']:
            if prior[key]!=report[key]:
                raise RuntimeError('existing regional plan differs: '+key)
        if [job for job in prior['jobs'] if job not in validation_jobs]!=[job for job in report['jobs'] if job not in validation_jobs]:
            raise RuntimeError('scientific phase sequence changed')
        with (V3/'registry/multiregion_plan_updates.jsonl').open('a') as handle:
            handle.write(json.dumps({'reason':'validate steady sessions and bounded-RAM capture transport before formal collection',
                                     'prior_plan':prior,'updated_plan':report})+'\n')
        with registry.open('w') as handle:
            json.dump(report,handle,indent=2)
    print(json.dumps(report))


if __name__=='__main__':
    main()
