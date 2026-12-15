#!/usr/bin/env python3
"""One isolated capture lane per proxy region, with resumable success slots."""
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

from paper3_regional_plan import ROOT, V3, BASE, FAMILY, C1, schedules
from paper3_capture_queue import pending_queue
from paper3_destination_limit import target_slot,destination_paused,record_destination_outcome


def write_atomic(path, data):
    staging = path.with_name(path.name+'.writing')
    with staging.open('w') as handle:
        json.dump(data,handle,indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(staging,path)


def configuration(carrier):
    if carrier in C1:
        return V3/f'registry/client_templates/{carrier}.json','/etc/paper3/sing-box-v3.json','/var/log/sing-box-paper3-v3.log','paper3-sing-box-v3'
    if carrier in FAMILY:
        return V3/f'registry/family_templates/{carrier}.json','/etc/paper3/sing-box-family.json','/var/log/sing-box-paper3-family.log','paper3-sing-box-family'
    return ROOT/f'data/recapture-v2/d1-formal-20261104/configs/{carrier}.json','/etc/paper3/sing-box.json','/var/log/sing-box-paper3.log','paper3-sing-box'


def prepare(lib, region, job):
    if job=='anchor-before':
        history=V3/'regions'/region/'c1-intervention/metadata/attempts.jsonl'
        if history.exists() and any(json.loads(line).get('eligible') for line in history.read_text().splitlines()):
            raise RuntimeError('C1 already started; missing prior-anchor slots cannot be reconstructed retrospectively')
    if job not in ['connectivity','workload-pilot','workload-transport-validation','paced-streaming-validation','steady-pilot']:
        from paper3_regional_readiness import verify
        verify()
    out = V3/'regions'/region/job
    for folder in ['metadata','configs','raw','logs']:
        (out/folder).mkdir(parents=True,exist_ok=True)
    tasks = schedules(region,job)
    path = out/'metadata/schedule.json'
    if path.exists():
        if json.loads(path.read_text())!=tasks:
            raise RuntimeError('frozen task schedule differs')
    else:
        lib.write_new(path,tasks)
    for carrier in sorted({task['wrapper'] for task in tasks}):
        source,_,_,_ = configuration(carrier)
        content = json.loads(source.read_text())
        content['inbounds'][0]['listen_port'] = lib.PORTS[carrier]+lib.LOCAL_OFFSET
        for outbound in content['outbounds']:
            if outbound.get('server')=='216.128.147.81':
                outbound['server'] = lib.VPS
        path = out/f'configs/{carrier}.json'
        if path.exists():
            if json.loads(path.read_text())!=content:
                raise RuntimeError('frozen regional client configuration differs')
        else:
            lib.write_new(path,content)
            path.chmod(0o600)
        subprocess.run(['/usr/local/bin/sing-box','check','-c',str(path)],check=True,capture_output=True)
    manifest = {'created_epoch':time.time(),'region':region,'proxy_ip':lib.VPS,'job':job,
                'planned_success_slots':len(tasks),'pcaps_per_success':4,
                'schedule_sha256':lib.digest(out/'metadata/schedule.json'),
                'site_partition_sha256':lib.digest(V3/'registry/site_partition_v3.json'),
                'client_config_sha256':{p.name:lib.digest(p) for p in (out/'configs').glob('*.json')},
                'collector_sha256':lib.digest(lib.__file__),'worker_sha256':lib.digest(__file__),
                'workload_script_sha256':lib.digest(ROOT/'code/paper3_workload_client.py'),
                'tor_socks_port':lib.TOR_SOCKS,'tor_control_port':lib.TOR_CONTROL,
                'local_port_offset':lib.LOCAL_OFFSET,'per_proxy_concurrency':1,
                'global_parallel_lanes':3,'global_network_concurrency':'three region lanes share Linux physical link',
                'failure_policy':'only quality-checked application-success PCAPs retained; metadata/logs retained for failure',
                'confirmation_policy':'S0/S1 collection QA only; model analysis sealed'}
    manifest['model_feature_exclusions'] = ['region','proxy_ip','campaign_id','arm_id','carrier_id',
                                            'ports','site','site_partition','absolute_timestamp','raw_directory']
    manifest['execution_policy'] = getattr(lib,'RUN_POLICY',{})
    if job=='c3-success-fill':
        manifest['sampling_amendment']='A4'
        manifest['sampling_policy_sha256']=lib.digest(V3/'registry/c3_success_fill_amendment.json')
        manifest['model_feature_exclusions'] += ['sampling_amendment','fills_original_task_id',
            'original_domain','original_site_partition','original_pair_id','donor_source_attempt_id']
    path = out/'metadata/manifest.json'
    if not path.exists():
        lib.write_new(path,manifest)
    else:
        old = json.loads(path.read_text())
        for key in ['schedule_sha256','site_partition_sha256','client_config_sha256','proxy_ip']:
            if old[key]!=manifest[key]:
                raise RuntimeError('regional manifest configuration mismatch: '+key)
        lib.journal(out/'metadata/runner_versions.jsonl',manifest)
    return out,tasks


def use_server(lib, carrier):
    _,lib.SERVER_CONFIG,lib.SERVER_LOG,lib.SERVER_SERVICE = configuration(carrier)
    state = lib.server_state()
    if state['service_active']!='active' or state['route']!={'final':'direct'}:
        raise RuntimeError('regional proxy service/route unavailable')
    if carrier in FAMILY:
        registry=json.loads((V3/'reports/family_deployment.json').read_text())
        expected=registry[lib.REGION]['config_sha256']
    else:
        registry=json.loads((V3/'registry/regional_nodes.json').read_text())['deployments']
        entry=registry['tokyo' if lib.REGION=='chicago' else lib.REGION]
        expected=entry['configs'][lib.SERVER_CONFIG]
    if state['config_sha256']!=expected:
        raise RuntimeError('proxy configuration differs from frozen deployment registry')
    return {'vps_config_sha256':state['config_sha256']}


def reconcile_aborted(lib, out):
    events = out/'metadata/events.jsonl'
    if not events.exists():
        return
    started = {}
    history = out/'metadata/attempts.jsonl'
    indexed = {json.loads(line)['attempt_id'] for line in history.read_text().splitlines()} if history.exists() else set()
    for line in events.read_text().splitlines():
        event = json.loads(line)
        if event.get('event')=='started':
            started[event['attempt_id']] = event
    for attempt_id,event in started.items():
        directory = out/'raw'/attempt_id
        if (directory/'result.json').exists():
            if attempt_id not in indexed:
                result = json.loads((directory/'result.json').read_text())
                if result.get('status')!='interrupted':
                    lib.journal(history,result)
                    indexed.add(attempt_id)
                    lib.journal(out/'metadata/recovered_results.jsonl',{
                        'epoch':time.time(),'attempt_id':attempt_id,'event':'complete_result_recovered_after_journal_interruption'})
            continue
        removed = []
        for path in directory.glob('*.pcap'):
            evidence = {'path':str(path),'bytes':path.stat().st_size,'sha256':lib.digest(path)}
            path.unlink()
            removed.append(evidence)
        event.update(event='aborted_capture_cleaned',eligible=False,status='interrupted',removed_pcaps=removed,end_epoch=time.time())
        lib.write_new(directory/'result.json',event)
        lib.journal(out/'metadata/aborted.jsonl',event)


def adopt_chicago_c1(lib, out, tasks):
    marker = out/'metadata/legacy_adoption.json'
    if marker.exists():
        return
    legacy = V3/'c1-intervention/formal/metadata/attempts.jsonl'
    source = {row['task_id']:row for row in (json.loads(line) for line in legacy.read_text().splitlines()) if row.get('eligible')}
    blocks = {}
    for task in tasks:
        key = (task['domain'],task['repeat'],task['protocol'])
        blocks.setdefault(key,[]).append(task['legacy_task_id'])
    complete_blocks = {key for key,ids in blocks.items() if len(ids)==6 and all(ident in source for ident in ids)}
    history = out/'metadata/attempts.jsonl'
    existing = {json.loads(line)['task_id'] for line in history.read_text().splitlines()} if history.exists() else set()
    adopted = 0
    for task in tasks:
        prior = source.get(task['legacy_task_id'])
        key = (task['domain'],task['repeat'],task['protocol'])
        if prior and key in complete_blocks and task['task_id'] not in existing:
            row = dict(prior)
            source_directory = Path(prior['raw_directory'])
            alias = out/'raw'/prior['attempt_id']
            if alias.exists():
                if alias.resolve()!=source_directory.resolve():
                    raise RuntimeError('legacy raw alias points to a different capture')
            else:
                alias.symlink_to(source_directory,target_is_directory=True)
            row.update(task_id=task['task_id'],pair_id=task['pair_id'],region='chicago',
                       legacy_adopted=True,global_proxy_lane_count_at_capture=1,
                       raw_directory=str(alias),
                       legacy_result_path=str(Path(prior['raw_directory'])/'result.json'))
            lib.journal(out/'metadata/attempts.jsonl',row)
            adopted += 1
    lib.write_new(marker,{'epoch':time.time(),'source':str(legacy),'adopted_success_slots':adopted,
                          'complete_six_task_blocks':len(complete_blocks),
                          'partial_block_successes_preserved_as_legacy_only':len(source)-6*len(complete_blocks),
                          'raw_files':'referenced at original paths; copied PCAPs are not created'})


def status(lib, out, tasks, records, state, reason=None):
    successful = {}
    for row in records:
        if row.get('eligible'):
            successful[row['task_id']] = row
    for row in successful.values():
        count = row.get('pcap_count')
        if count is None:
            count = len(list(Path(row['raw_directory']).glob('*.pcap')))
            row['pcap_count'] = count
        if count!=4:
            raise RuntimeError('successful task has incomplete retained files')
    result = {'updated_epoch':time.time(),'region':lib.REGION,'job':out.name,'state':state,'reason':reason,
              'attempts':len(records),'planned_success_slots':len(tasks),'successful_tasks':len(successful),
              'retained_valid_pcap_files':4*len(successful),'pending_tasks':len(tasks)-len(successful),
              'statuses':dict(Counter(row.get('status') for row in records)),
              'successful_task_unit':'twelve-visit session' if out.name in ['steady-pilot','c4-steady-session'] else 'visit',
              'pcap_count_unit':'four observation-point files per successful task'}
    _, queue_state = pending_queue(tasks, records, time.time())
    result.update(queue_state)
    result.update(getattr(lib, 'RUN_POLICY', {}))
    write_atomic(out/'metadata/status.json',result)
    return result


def prescreen(lib, region):
    frozen = json.loads((V3/'registry/site_partition_v3.json').read_text())
    out = V3/'regions'/region/'c2-new-site-prescreen'
    for folder in ['metadata','logs','runtime','configs']:
        (out/folder).mkdir(parents=True,exist_ok=True)
    carrier = 'ss'
    source,_,_,_ = configuration(carrier)
    config = json.loads(source.read_text())
    config['inbounds'][0]['listen_port'] = lib.PORTS[carrier]+lib.LOCAL_OFFSET
    config['outbounds'][0]['server'] = lib.VPS
    path = out/'configs/ss.json'
    if not path.exists():
        lib.write_new(path,config)
        path.chmod(0o600)
    history = out/'metadata/attempts.jsonl'
    rows = [json.loads(line) for line in history.read_text().splitlines()] if history.exists() else []
    done = {(r['domain'],r['condition']) for r in rows}
    handle = (out/'logs/client.log').open('ab')
    client = tor = None
    try:
        client = subprocess.Popen(['/usr/local/bin/sing-box','run','-c',str(path)],stdout=handle,stderr=subprocess.STDOUT)
        local = lib.PORTS[carrier]+lib.LOCAL_OFFSET
        lib.wait_until(lambda:lib.listening(local),15,'prescreen SS listener unavailable')
        import random
        rng = random.Random(42)
        for site in frozen['sites']:
            if (V3/'reports/site_prescreen_v3.json').exists() or (out/'STOP').exists():
                break
            conditions = ['pure','top']
            rng.shuffle(conditions)
            for condition in conditions:
                if (site['domain'],condition) in done:
                    continue
                start = time.time()
                row = dict(site,condition=condition,region=region,start_epoch=start,errors=[])
                tor_handle = None
                try:
                    port = local
                    if condition=='top':
                        datadir = out/'runtime/tor-cache'
                        datadir.mkdir(exist_ok=True)
                        datadir.chmod(0o700)
                        log = out/'logs'/f'{site["rank"]}-{condition}-{time.time_ns()}.tor.log'
                        tor_handle = log.open('xb')
                        tor = subprocess.Popen(['tor','--ClientOnly','1','--SocksPort',f'127.0.0.1:{lib.TOR_SOCKS}',
                                                '--Socks5Proxy',f'127.0.0.1:{local}','--DataDirectory',str(datadir),
                                                '--AvoidDiskWrites','1','--Log','notice stdout'],stdout=tor_handle,stderr=subprocess.STDOUT)
                        lib.wait_until(lambda:tor.poll() is not None or 'Bootstrapped 100%' in log.read_text(errors='replace'),120,'prescreen Tor bootstrap incomplete')
                        if tor.poll() is not None:
                            raise RuntimeError('prescreen Tor exited')
                        port = lib.TOR_SOCKS
                    os.environ['PAPER3_WORKLOAD_SPEC'] = json.dumps({'workload':'W1'})
                    result = subprocess.run([sys.executable,str(ROOT/'code/paper3_workload_client.py'),str(port),
                                             'https://'+site['domain']],capture_output=True,text=True,timeout=45)
                    row['http'] = json.loads(result.stdout)
                except Exception as error:
                    row['errors'].append(type(error).__name__+': '+str(error)[:400])
                finally:
                    lib.stop_process(tor)
                    tor = None
                    if tor_handle:
                        tor_handle.close()
                row['end_epoch'] = time.time()
                lib.journal(history,row)
                rows.append(row)
                done.add((site['domain'],condition))
                write_atomic(out/'metadata/status.json',{'updated_epoch':time.time(),'region':region,'state':'prescreening',
                             'attempts':len(rows),'successful_pure_sites':sum(x['condition']=='pure' and (x.get('http') or {}).get('application_ok',False) for x in rows),
                             'retained_valid_pcap_files':0,'scope':'availability metadata only'})
        if not (V3/'reports/site_prescreen_v3.json').exists():
            raise RuntimeError('candidate limit exhausted before shared prescreen goal')
        write_atomic(out/'metadata/status.json',{'updated_epoch':time.time(),'region':region,'job':'c2-new-site-prescreen',
                     'state':'complete','attempts':len(rows),'retained_valid_pcap_files':0,'scope':'availability metadata only'})
    finally:
        lib.stop_process(tor)
        lib.stop_process(client)
        handle.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--region',required=True)
    parser.add_argument('--job',required=True)
    parser.add_argument('--limit',type=int)
    parser.add_argument('--retry-budget',type=int,default=3)
    parser.add_argument('--defer-failures',action='store_true',
                        help='prioritize new slots and defer failures by their observed reason')
    args = parser.parse_args()
    from paper3_capture_closeout import campaign_complete
    if campaign_complete():
        print(json.dumps({'state':'complete','reason':'collection accepted and closed'}))
        return
    completion_path=V3/'regions'/args.region/args.job/'metadata/status.json'
    if completion_path.exists():
        completion=json.loads(completion_path.read_text())
        if completion.get('state')=='complete' and (completion.get('completion_basis')=='user_accepted_existing_data' or completion.get('collection_batch_closed')):
            print(json.dumps(completion),flush=True)
            return
    if args.job=='c3-carrier-family' and (V3/'registry/c3_success_fill_amendment.json').exists():
        print(json.dumps({'state':'closed_with_success_fill','next_job':'c3-success-fill',
                          'original_records':'retained','sampling_amendment':'A4'}))
        return
    nodes = json.loads((V3/'registry/regional_nodes.json').read_text())['proxy_nodes']
    node = nodes[args.region]
    os.environ.update(PAPER3_REGION=args.region,PAPER3_PROXY_IP=node['ip'],
                      PAPER3_LOCAL_OFFSET=str(11000+2000*node['lane']),
                      PAPER3_TOR_SOCKS=str(32050+100*node['lane']),PAPER3_TOR_CONTROL=str(32051+100*node['lane']))
    transport = V3/'registry/capture_transport_selection.json'
    if transport.exists():
        selected = json.loads(transport.read_text())['regions'][args.region]['selected_port']
        os.environ['PAPER3_CAPTURE_SSH_PORT'] = str(selected)
    import paper3_regional_capture as lib
    lib.RUN_POLICY = {'retry_budget':args.retry_budget,'batch_limit':args.limit,
                      'defer_failures':args.defer_failures,
                      'ordering':'unattempted_then_due_retries' if args.defer_failures else 'frozen_schedule'}
    control = Path('/run/paper3-ssh')
    control.mkdir(parents=True,exist_ok=True)
    control.chmod(0o700)
    lib.SSH = lib.SSH[:-1]+['-o','ControlMaster=auto','-o','ControlPersist=120',
                           '-o','ControlPath='+str(control/'%C.sock')]+lib.SSH[-1:]
    if args.job=='anchor-after':
        prior = V3/'regions'/args.region/'c1-intervention/metadata/status.json'
        if prior.exists():
            upstream = json.loads(prior.read_text())
            if upstream.get('state')=='needs_attention' and upstream.get('reason'):
                command = [sys.executable,__file__,'--region',args.region,'--job','c1-intervention','--retry-budget','9']
                subprocess.run(command,check=True)
    lock = (ROOT/'runtime'/f'regional-{args.region}.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX)
    def terminate(signum, frame):
        lib.CANCELLED = True
        raise KeyboardInterrupt('regional capture termination requested')
    signal.signal(signal.SIGTERM,terminate)
    if args.job=='c2-new-site-prescreen':
        prescreen(lib,args.region)
        return
    lib.HTTP_WORKER = (ROOT/'code/paper3_workload_client.py').read_text()
    try:
        out,tasks = prepare(lib,args.region,args.job)
    except Exception as error:
        directory = V3/'regions'/args.region/args.job/'metadata'
        directory.mkdir(parents=True,exist_ok=True)
        path = directory/'status.json'
        prior = json.loads(path.read_text()) if path.exists() else {'region':args.region,'job':args.job}
        prior.update(state='needs_attention',updated_epoch=time.time(),reason='preparation: '+str(error))
        write_atomic(path,prior)
        raise
    reconcile_aborted(lib,out)
    if args.region=='chicago' and args.job=='c1-intervention':
        adopt_chicago_c1(lib,out,tasks)
    history = out/'metadata/attempts.jsonl'
    records = [json.loads(line) for line in history.read_text().splitlines()] if history.exists() else []
    for row in records:
        if row.get('eligible') and len(list(Path(row['raw_directory']).glob('*.pcap')))!=4:
            raise RuntimeError('retained successful task is missing PCAP files at resume')
    successful = {row['task_id'] for row in records if row.get('eligible')}
    from paper3_anchor_replacement import retired_tasks
    retired=retired_tasks(args.region,args.job)
    if retired:
        lib.RUN_POLICY.update(retired_anchor_task_ids=sorted(retired),
                              active_anchor_success_goal=len(tasks)-len(retired))
    counts = Counter(row['task_id'] for row in records if not row.get('eligible'))
    target = json.loads((V3/'registry/target_manifest.json').read_text())
    args.probe = False
    ran = 0
    consecutive = 0
    try:
        status(lib,out,tasks,records,'running')
        interrupted = False
        for wave in range(1 if args.defer_failures else 3):
            work, _ = pending_queue(tasks,records,time.time()) if args.defer_failures else (tasks,{})
            for task in work:
                if task['task_id'] in retired or task['task_id'] in successful or (not args.defer_failures and counts[task['task_id']]>=args.retry_budget):
                    continue
                if destination_paused(task):
                    continue
                if (out/'STOP').exists() or (args.limit and ran>=args.limit):
                    interrupted = True
                    break
                if lib.shutil.disk_usage(ROOT).free<50*1024**3:
                    raise RuntimeError('remaining storage below 50 GiB')
                quota=V3/'regions/metadata/storage_status.json'
                if quota.exists() and json.loads(quota.read_text()).get('blocked'):
                    raise RuntimeError('storage monitor reports collection blocked')
                args.request_timeout = 1200 if task['workload_type']=='steady' else 300 if task['workload_type']=='W3' else 150 if task['workload_type'] in ['W4','W5'] else 90 if task['workload_type']=='W2' else 45
                pair_key = task['pair_id'].removeprefix(args.region+'-')
                workload_seed = int.from_bytes(hashlib.sha256(pair_key.encode()).digest()[:4],'big') ^ 42
                spec = {'workload':task['workload_type'],'seed':workload_seed,
                        'target_certificate':str(V3/'registry/target-server.crt'),
                        'target_content_sha256':target['content_sha256'],'expected_tor':task['condition']=='top',
                        'expected_exit_ip':lib.VPS,
                        'sites':task.get('visit_sites')}
                os.environ['PAPER3_WORKLOAD_SPEC'] = json.dumps(spec)
                task['workload_script_sha256'] = hashlib.sha256(lib.HTTP_WORKER.encode()).hexdigest()
                task['workload_seed'] = workload_seed
                task['request_deadline_seconds'] = args.request_timeout
                actual_task=task
                if args.job=='c3-success-fill':
                    from paper3_c3_success_fill import assign_donor,POLICY
                    actual_task=assign_donor(task,records,json.loads(POLICY.read_text()))
                    lib.journal(out/'metadata/donor_assignments.jsonl',dict(actual_task,assigned_epoch=time.time()))
                manifest = use_server(lib,task['wrapper'])
                retry = 1
                while (out/'raw'/(task['task_id']+f'-a{retry:02d}')).exists():
                    retry += 1
                with target_slot(actual_task) as admission:
                    if admission:
                        actual_task['ny_admission'] = admission
                    row = lib.attempt(out,actual_task,manifest,args,retry)
                    record_destination_outcome(actual_task,row)
                records.append(row)
                ran += 1
                if row.get('eligible'):
                    successful.add(task['task_id'])
                else:
                    counts[task['task_id']] += 1
                consecutive = 0 if row.get('capture_transport_ok') else consecutive+1
                status(lib,out,tasks,records,'running')
                if consecutive>=3:
                    raise RuntimeError('three consecutive transport/capture failures')
            if interrupted or len(successful|retired)==len(tasks) or (args.limit and ran>=args.limit):
                break
        state = ('closed_with_target_replacement' if retired else 'complete') if len(successful|retired)==len(tasks) else ('pending' if args.defer_failures or interrupted else 'needs_attention')
        if state in ['complete','closed_with_target_replacement']:
            retained = {row['task_id']:row for row in records if row.get('eligible')}
            for row in retained.values():
                if len(list(Path(row['raw_directory']).glob('*.pcap')))!=4:
                    raise RuntimeError('final retained PCAP verification failed')
        summary = status(lib,out,tasks,records,state)
        summary['retry_budget'] = args.retry_budget
        write_atomic(out/'metadata/status.json',summary)
        lib.journal(out/'metadata/events.jsonl',dict(summary,event='regional_job_finished'))
        print(json.dumps(summary),flush=True)
        if state=='needs_attention':
            raise SystemExit(75)
    except BaseException as error:
        reconcile_aborted(lib,out)
        summary = status(lib,out,tasks,records,'needs_attention',type(error).__name__+': '+str(error))
        summary['retry_budget'] = args.retry_budget
        write_atomic(out/'metadata/status.json',summary)
        raise


if __name__=='__main__':
    main()
