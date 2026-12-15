#!/usr/bin/env python3
"""One regional lane for application prescreens and C5/C6 quality-only capture."""
import argparse
from collections import Counter
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from paper3_regional_plan import ROOT,V3,BASE,FAMILY
from paper3_region_worker import configuration,use_server,reconcile_aborted,status,write_atomic
from paper3_destination_limit import target_slot,destination_paused,record_destination_outcome
from paper3_workload_round import ROUND,SEALED,REGIONS,freeze,rows,sha,w7_candidates,load_pilot_schedules,apply_feed_endpoint_correction
from paper3_capture_queue import pending_queue
from paper3_capture_closeout import active_formal_tasks, campaign_complete
import paper3_w2_supplement as shared_w2


def configure(region):
    node=json.loads((V3/'registry/regional_nodes.json').read_text())['proxy_nodes'][region]
    os.environ.update(PAPER3_REGION=region,PAPER3_PROXY_IP=node['ip'],
        PAPER3_LOCAL_OFFSET=str(11000+2000*node['lane']),
        PAPER3_TOR_SOCKS=str(32050+100*node['lane']),PAPER3_TOR_CONTROL=str(32051+100*node['lane']))
    port=json.loads((V3/'registry/capture_transport_selection.json').read_text())['regions'][region]['selected_port']
    os.environ['PAPER3_CAPTURE_SSH_PORT']=str(port)
    import paper3_regional_capture as lib
    control=Path('/run/paper3-ssh');control.mkdir(exist_ok=True);control.chmod(0o700)
    lib.SSH=lib.SSH[:-1]+['-o','ControlMaster=auto','-o','ControlPersist=120',
        '-o','ControlPath='+str(control/'%C.sock')]+lib.SSH[-1:]
    lib.HTTP_WORKER=(ROOT/'code/paper3_interactive_workloads.py').read_text()
    lib.RUN_POLICY={'new_york_limit':2,'pair_adjacency':True,'sealed_QA_only':True}
    lib.INTERACTIVE_FAILURE_STREAK=0
    return lib


def prepare(lib,job,tasks):
    out=V3/'regions'/lib.REGION/job
    for folder in ['configs','metadata','raw','logs']:(out/folder).mkdir(parents=True,exist_ok=True)
    schedule=out/'metadata/schedule.json'
    if schedule.exists():
        if json.loads(schedule.read_text())!=tasks:raise RuntimeError('frozen interactive schedule differs')
    else:freeze(schedule,tasks)
    carriers=sorted({task['wrapper'] for task in tasks})
    for carrier in carriers:
        source,_,_,_=configuration(carrier)
        data=json.loads(source.read_text())
        data['inbounds'][0]['listen_port']=lib.PORTS[carrier]+lib.LOCAL_OFFSET
        for outbound in data['outbounds']:
            if outbound.get('server')=='216.128.147.81':outbound['server']=lib.VPS
            if outbound.get('type')=='anytls':
                outbound.update(min_idle_session=0,idle_session_timeout='6s',idle_session_check_interval='6s')
        path=out/'configs'/(carrier+'.json')
        if path.exists():
            if json.loads(path.read_text())!=data:raise RuntimeError('frozen interactive client config differs')
        else:
            with path.open('x') as handle:json.dump(data,handle)
            path.chmod(0o600)
        subprocess.run(['/usr/local/bin/sing-box','check','-c',str(path)],check=True,capture_output=True)
    freeze(out/'metadata/manifest.json',{
        'region':lib.REGION,'job':job,'created_epoch':time.time(),'planned_success_slots':len(tasks),
        'schedule_sha256':sha(schedule),'workload_script_sha256':sha(ROOT/'code/paper3_interactive_workloads.py'),
        'collector_sha256':sha(ROOT/'code/paper3_regional_capture.py'),
        'worker_sha256':sha(__file__),
        'schedule_helper_sha256':sha(ROOT/'code/paper3_workload_round.py'),
        'destination_admission_sha256':sha(ROOT/'code/paper3_destination_limit.py'),
        'client_config_sha256':{p.name:sha(p) for p in (out/'configs').glob('*.json')},
        'model_feature_exclusions':['region','proxy_ip','campaign_id','arm_id','carrier_id','site','domain','ports',
            'absolute_timestamp','workload_type','workload_variant','destination_id','destination_class','server_stack'],
        'amendments':str(V3/'registry/protocol_amendments.json'),
        'new_york_admission_limit':2,'failure_policy':'discard failed PCAP; retain metadata',
        'permitted_use':tasks[0].get('permitted_use') if tasks else None,
    })
    if job==shared_w2.JOB:
        shared_w2.capture_status(lib,out,tasks,rows(out/'metadata/attempts.jsonl'),'pending')
    return out


def prescreen_pair(lib,out,site,kind):
    """Application prescreen, with one persistent local ss client and Tor process."""
    task={'task_id':f'{lib.REGION}-{kind}-{site["registered_domain"]}',
          'region':lib.REGION,'wrapper':'ss','domain':site['domain']}
    manifest=use_server(lib,'ss')
    local=lib.PORTS['ss']+lib.LOCAL_OFFSET
    directory=out/'runtime'/site['registered_domain'];directory.mkdir(parents=True,exist_ok=True)
    if any(lib.listening(p) for p in [local,lib.TOR_SOCKS,lib.TOR_CONTROL]):
        raise RuntimeError('regional prescreen ports occupied')
    client=tor=None
    result=dict(site,kind=kind,region=lib.REGION,results={},start_epoch=time.time())
    if kind=='w7':result['locator_revision']=site.get('locator_revision',2)
    with (out/'logs/prescreen.log').open('ab') as log:
        try:
            client=subprocess.Popen(['/usr/local/bin/sing-box','run','-c',str(out/'configs/ss.json')],stdout=log,stderr=log)
            lib.wait_until(lambda:lib.listening(local),10,'prescreen proxy listener timeout')
            cache=ROOT/'runtime/regions'/lib.REGION/'interactive-prescreen-tor'
            cache.mkdir(parents=True,exist_ok=True);cache.chmod(0o700)
            torrc=directory/'torrc'
            torrc.write_text(f'ClientOnly 1\nSocksPort 127.0.0.1:{lib.TOR_SOCKS}\nSocks5Proxy 127.0.0.1:{local}\nControlPort 127.0.0.1:{lib.TOR_CONTROL}\nCookieAuthentication 1\nDataDirectory {cache}\nLog notice stdout\n')
            torlog=directory/'tor.log'
            with torlog.open('wb') as tl:
                tor=subprocess.Popen(['tor','-f',str(torrc)],stdout=tl,stderr=tl)
                with lib.network_io():
                    lib.wait_until(lambda:tor.poll() is not None or 'Bootstrapped 100%' in torlog.read_text(errors='replace'),120,'prescreen Tor bootstrap timeout')
                    if tor.poll() is not None:raise RuntimeError('prescreen Tor exited')
                if kind=='w4m':urls=['https://'+site['domain']+'/robots.txt','https://'+site['domain']+'/favicon.ico']
                elif kind=='w7':urls=['discover']
                else:urls=[site.get('url','https://'+site['domain'])]
                for url in urls:
                    pair={}
                    for condition,port in [('pure',local),('top',lib.TOR_SOCKS)]:
                        spec={'seed':42,'workload':'W4' if kind=='w4m' else 'feed_discover' if kind=='w7' else 'W2',
                              'workload_variant':'multi_site' if kind=='w4m' else 'default',
                              'duration_seconds':20,'minimum_requests':4,'domain':site['domain'],'url':url}
                        if kind=='w7':
                            spec.update(feed_urls=site.get('feed_urls',[]),
                                        locator_revision=site.get('locator_revision',2))
                        if condition=='top' and kind=='w4m' and pair.get('pure',{}).get('requests'):
                            first=pair['pure']['requests'][0]
                            spec.update(reference_bytes=first['bytes'],reference_sha256=first['sha256'])
                        if condition=='top' and kind=='w7' and pair.get('pure',{}).get('url'):
                            spec['feed_url']=pair['pure']['url']
                        os.environ['PAPER3_WORKLOAD_SPEC']=json.dumps(spec)
                        with lib.network_io():
                            p=subprocess.run([sys.executable,str(ROOT/'code/paper3_interactive_workloads.py'),str(port),
                                'https://'+site['domain']],capture_output=True,text=True,timeout=145 if kind=='w7' else 100)
                        pair[condition]=json.loads(p.stdout)
                        if not pair[condition].get('application_ok'):break
                    result['results']=pair
                    passed=all(pair.get(label,{}).get('application_ok') for label in ['pure','top'])
                    if kind=='w4m':
                        passed &= all(pair.get(label,{}).get('keepalive_reuse_rate',0)>=.5 for label in ['pure','top'])
                        if passed:
                            from paper3_interactive_workloads import same_site_resource
                            passed &= all(same_site_resource(site['domain'],record['url'])
                                for result in pair.values() for record in result.get('requests',[]))
                    if passed:
                        result['passed']=True
                        if kind=='w4m':
                            first=pair['pure']['requests'][0]
                            result.update(url=first['url'],reference_bytes=first['bytes'],reference_sha256=first['sha256'])
                        elif kind=='w7':
                            discovered=pair['pure']
                            result.update(url=discovered['url'],conditional_support=discovered['conditional_support'])
                        break
        except Exception as error:
            result['error']=type(error).__name__+': '+str(error)[:300]
        finally:
            lib.stop_process(tor);lib.stop_process(client)
    result.setdefault('passed',False)
    result['end_epoch']=time.time()
    lib.journal(out/'metadata/prescreen.jsonl',result)
    return result


def capture_tasks(lib,out,tasks,limit,selection=None):
    reconcile_aborted(lib,out)
    history=out/'metadata/attempts.jsonl'
    records=shared_w2.active_records(tasks,rows(history))
    successful={r['task_id'] for r in shared_w2.effective_records(tasks,records) if r.get('eligible')}
    args=argparse.Namespace(probe=False,request_timeout=180)
    ran=0
    for task in tasks if selection is None else selection:
        if task.get('shared_w2_slot'):
            if not shared_w2.ready():continue
            task=shared_w2.apply_targets([task])[0]
        if task['task_id'] in successful:continue
        if destination_paused(task):continue
        if ran>=limit or (out/'STOP').exists():break
        quota=json.loads((V3/'regions/metadata/storage_status.json').read_text())
        if quota['blocked']:raise RuntimeError('storage monitor reports collection blocked')
        # Five consecutive ToP application failures pause the destination.
        destination=task.get('destination_id',task['domain'])
        recent=[r for r in records if r.get('condition')=='top' and r.get('destination_id',r.get('domain'))==destination]
        if ((destination=='ny_fixed' or task['workload_type']=='W7')
                and len(recent)>=5 and all(not r.get('eligible') for r in recent[-5:])):
            freeze(out/'metadata'/('paused-'+hashlib.sha256(destination.encode()).hexdigest()[:16]+'.json'),
                   {'destination_id':destination,'reason':'five consecutive ToP failures','created_epoch':time.time()})
            continue
        retry=1
        while (out/'raw'/(task['task_id']+f'-a{retry:02d}')).exists():retry+=1
        attempt_id=task['task_id']+f'-a{retry:02d}'
        seed=int.from_bytes(hashlib.sha256(attempt_id.encode()).digest()[:8],'big')^42
        spec={'workload':task['workload_type'],'workload_variant':task.get('workload_variant','default'),
              'seed':seed,'target_certificate':str(V3/'registry/target-server.crt'),
              'expected_tor':task['condition']=='top','expected_exit_ip':lib.VPS,
              **task.get('workload_options',{})}
        if task['workload_type']=='W2':spec['domain']=task['domain']
        spec=apply_feed_endpoint_correction(task,spec)
        os.environ['PAPER3_WORKLOAD_SPEC']=json.dumps(spec)
        task.update(workload_seed=seed,workload_params_sha256=hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest(),
                    workload_script_sha256=sha(ROOT/'code/paper3_interactive_workloads.py'))
        manifest=use_server(lib,task['wrapper'])
        with target_slot(task) as admission:
            if admission:task['ny_admission']=admission
            row=lib.attempt(out,task,manifest,args,retry)
            record_destination_outcome(task,row)
        shared_w2.record_capture_outcome(task,row)
        records.append(row);ran+=1
        if row.get('eligible'):successful.add(task['task_id'])
        lib.INTERACTIVE_FAILURE_STREAK=0 if row.get('capture_transport_ok') else lib.INTERACTIVE_FAILURE_STREAK+1
        shared_w2.capture_status(lib,out,tasks,records,'running')
        if lib.INTERACTIVE_FAILURE_STREAK>=3:
            raise RuntimeError('three consecutive interactive transport/capture failures')
    return shared_w2.capture_status(lib,out,tasks,records,'complete' if len(successful)==len(tasks) else 'pending')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--region',required=True);parser.add_argument('--mode',required=True)
    parser.add_argument('--limit',type=int,default=2)
    args=parser.parse_args()
    if campaign_complete():
        print(json.dumps({'state':'complete','reason':'collection accepted and closed'}))
        return
    lib=configure(args.region)
    with (ROOT/'runtime'/f'regional-{args.region}.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        def cancel(signum,frame):
            lib.CANCELLED=True
            raise KeyboardInterrupt('interactive capture stopped')
        signal.signal(signal.SIGTERM,cancel)
        if args.mode=='w2-shared-prescreen':
            out=prepare(lib,shared_w2.PRESCREEN_JOB,
                        [{'task_id':'shared-W2-qualification','wrapper':'ss','permitted_use':'qualification_only'}])
            completed=0
            for _ in range(args.limit):
                if (out/'STOP').exists():break
                site=shared_w2.claim_site(args.region)
                if site is None:break
                result=prescreen_pair(lib,out,site,'w2-shared')
                shared_w2.record_qualification(args.region,site,result)
                completed+=1
            print(json.dumps({'region':args.region,'completed_checks':completed,
                              'progress':shared_w2.qualification_progress()}))
            if not completed:raise SystemExit(75)
            return
        if args.mode=='w2-fill':
            from paper3_workload_round import successful_w2_sites
            candidates=json.loads((ROUND/'registry/development_sites.json').read_text())['sites']
            success=successful_w2_sites()
            counts=Counter(site['site_fold'] for site in success)
            qualified={s['registered_domain'] for s in success}
            tasks=[]
            for index,site in enumerate(candidates):
                if index%3!=REGIONS.index(args.region):continue
                task=dict(site,region=args.region,wrapper='ss',protocol='ss',carrier_id='ss',
                    campaign_id='w2-development-fill',workload_type='W2',condition='pure',
                    task_id=f'{args.region}-w2-fill-{index:04d}-pure',pair_id=f'w2-fill-{index:04d}',
                    session_mode='fresh',permitted_use='dev_train',amendment_id='A1',repeat=1,
                    ordinal=index+1,rank=index+1)
                tasks.append(task)
            out=prepare(lib,'w2-development-fill',tasks)
            prior=rows(out/'metadata/attempts.jsonl')
            available,_=pending_queue(tasks,prior,time.time())
            pending=[t for t in available if counts[t['site_fold']]<12 and t['registered_domain'] not in qualified]
            if not pending:raise SystemExit(75)
            capture_tasks(lib,out,tasks,args.limit,selection=pending)
            return
        if args.mode.startswith('prescreen-'):
            kind=args.mode.removeprefix('prescreen-')
            registry=ROUND/'registry/development_sites.json' if kind=='w4m' else SEALED/'registry/w7_candidates.json'
            candidates=w7_candidates() if kind=='w7' else json.loads(registry.read_text())['sites']
            revisions={site['registered_domain']:site.get('locator_revision',2) for site in candidates}
            job='interactive-'+args.mode
            dummy=[{'task_id':job,'wrapper':'ss'}]
            out=prepare(lib,job,dummy)
            def completed_sites():
                return {r['registered_domain'] for region in REGIONS for r in rows(
                    V3/'regions'/region/job/'metadata/prescreen.jsonl')
                    if kind!='w7' or r.get('passed') or r.get('locator_revision',1)>=revisions.get(r['registered_domain'],2)}
            past=completed_sites()
            own=[s for i,s in enumerate(candidates) if i%3==REGIONS.index(args.region)]
            other=[s for i,s in enumerate(candidates) if i%3!=REGIONS.index(args.region)]
            available=[s for s in own+other if s['registered_domain'] not in past]
            if not available:raise SystemExit(75)
            ran=0
            for site in available:
                if ran>=args.limit:break
                if (out/'STOP').exists():break
                claim=ROOT/'runtime'/('prescreen-'+kind+'-'+hashlib.sha256(site['registered_domain'].encode()).hexdigest()[:16]+'.lock')
                with claim.open('a') as slot:
                    try:fcntl.flock(slot,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:continue
                    if site['registered_domain'] in completed_sites():continue
                    prescreen_pair(lib,out,site,kind)
                    ran+=1
            print(json.dumps({'region':args.region,'prescreen':kind,'completed_this_run':ran}))
            if not ran:raise SystemExit(75)
            return
        path=ROUND/'registry'/('pilot_schedules.json' if args.mode=='pilot' else 'interleaved_schedules.json')
        schedules,replacements=load_pilot_schedules() if args.mode=='pilot' else (
            shared_w2.augmented_schedules() if shared_w2.enabled() else json.loads(path.read_text()),{})
        tasks=schedules[args.region]
        if args.mode=='formal':
            tasks=active_formal_tasks(tasks)
        if not tasks:raise SystemExit(75)
        outputs={}
        for job in {t['campaign_id'] for t in tasks}:
            selected=[t for t in tasks if t['campaign_id']==job]
            outputs[job]=prepare(lib,job,selected)
        tasks=shared_w2.apply_targets(tasks)
        # Preserve mixed workload block order across the two output directories.
        attempts=0
        history=[row for job,out in outputs.items() for row in shared_w2.effective_records(
            [task for task in tasks if task['campaign_id']==job],rows(out/'metadata/attempts.jsonl'))]
        successes={r['task_id'] for r in history if r.get('eligible')}
        queue,_=pending_queue(tasks,history,time.time())
        due={task['task_id'] for task in queue}
        tried={r['task_id'] for r in history}
        fresh=[];retry=[]
        for index in range(0,len(tasks),2):
            block=tasks[index:index+2]
            missing=[task for task in block if task['task_id'] not in successes and task['task_id'] not in replacements]
            if not missing or any(task['task_id'] not in due for task in missing):continue
            if all(destination_paused(task) for task in missing):continue
            (fresh if any(task['task_id'] not in tried for task in missing) else retry).append(block)
        for block in fresh+retry:
            if any((out/'STOP').exists() for out in outputs.values()):break
            if attempts>=args.limit:break
            job=block[0]['campaign_id'];out=outputs[job]
            full=[t for t in tasks if t['campaign_id']==job]
            if block[0].get('shared_w2_slot'):
                pair_run=f'{os.getpid()}-{time.time_ns()}'
                block=[dict(task,shared_w2_pair_run=pair_run) for task in block]
            # Execute a pair contiguously, then move to the next frozen block.
            before=len(rows(out/'metadata/attempts.jsonl'))
            capture_tasks(lib,out,full,2,selection=block)
            updated=rows(out/'metadata/attempts.jsonl')
            attempts+=len(updated)-before
            successes.update(r['task_id'] for r in updated if r.get('eligible'))
        for job,out in outputs.items():
            full=[t for t in tasks if t['campaign_id']==job]
            got={r['task_id'] for r in rows(out/'metadata/attempts.jsonl') if r.get('eligible')}
            shared_w2.capture_status(lib,out,full,rows(out/'metadata/attempts.jsonl'),'complete' if all(t['task_id'] in got for t in full) else 'pending')
        if attempts==0 and len(successes)<len(tasks):
            raise SystemExit(75)


if __name__=='__main__':main()
