#!/usr/bin/env python3
"""New-site availability screening without retaining PCAP or model scores."""
import fcntl
import json
from pathlib import Path
import random
import signal
import subprocess
import time

import paper3_controlled_capture as capture

ROOT = capture.ROOT
V3 = ROOT/'data/recapture-v3'


def main():
    lock = (ROOT/'runtime/formal-capture.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    registry = V3/'registry/site_partition_v3.json'
    frozen = json.loads(registry.read_text())
    out = V3/'c2-pure-expansion/prescreen'
    for folder in ['metadata', 'logs', 'configs', 'runtime']:
        (out/folder).mkdir(parents=True, exist_ok=True)
    history = out/'metadata/attempts.jsonl'
    rows = [json.loads(line) for line in history.read_text().splitlines()] if history.exists() else []
    completed = {(row['domain'],row['condition']) for row in rows}
    rng = random.Random(42)
    schedule = []
    for site in frozen['sites']:
        conditions = ['pure', 'top']
        rng.shuffle(conditions)
        for condition in conditions:
            schedule.append(dict(site, condition=condition))
    schedule_path = out/'metadata/schedule.json'
    if schedule_path.exists():
        if json.loads(schedule_path.read_text()) != schedule:
            raise RuntimeError('prescreen schedule changed')
    else:
        capture.write_new(schedule_path, schedule)
    manifest_path = out/'metadata/manifest.json'
    if not manifest_path.exists():
        capture.write_new(manifest_path, {
            'created_epoch': time.time(), 'registry_sha256': capture.digest(registry),
            'script_sha256': capture.digest(__file__), 'candidate_limit': 2000,
            'stopping_goal': '500 Pure-success new registered domains, both conditions attempted per selected candidate',
            'request': 'same headers, HTTPS redirects, 2 MiB body cap, 45 second overall timeout',
            'collector_source_sha256': capture.digest(capture.__file__),
            'workload_use': 'availability metadata only, no PCAP and no model evaluation',
            'partition_assignment': 'frozen before availability screening'})
    else:
        if json.loads(manifest_path.read_text())['registry_sha256'] != capture.digest(registry):
            raise RuntimeError('frozen new-site partition changed')
    original = ROOT/'data/recapture-v2/d1-formal-20261104/configs/ss.json'
    config = out/'configs/ss.json'
    if not config.exists():
        with config.open('xb') as handle:
            handle.write(original.read_bytes())
        config.chmod(0o600)
    elif config.read_bytes() != original.read_bytes():
        raise RuntimeError('SS configuration changed')
    client = tor = None
    handles = []
    def terminate(signum, frame):
        raise KeyboardInterrupt('termination requested')
    signal.signal(signal.SIGTERM, terminate)
    try:
        if capture.listening(21080) or capture.listening(29050):
            raise RuntimeError('capture ports already occupied')
        logfile = (out/'logs/client.log').open('ab')
        handles.append(logfile)
        client = subprocess.Popen(['/usr/local/bin/sing-box','run','-c',str(config)],stdout=logfile,stderr=subprocess.STDOUT)
        capture.wait_until(lambda: client.poll() is not None or capture.listening(21080), 15, 'SS listener unavailable')
        if client.poll() is not None:
            raise RuntimeError('SS client exited')
        for task in schedule:
            if (out/'STOP').exists():
                break
            identity = (task['domain'], task['condition'])
            if identity in completed:
                continue
            # Stop only between site pairs, after recording Pure and ToP.
            checked = {row['domain'] for row in rows if row['condition']=='pure' and (row.get('http') or {}).get('application_ok')}
            if len(checked)>=500 and task['domain'] not in {row['domain'] for row in rows}:
                break
            attempt_id = f'screen-rank{task["rank"]:06d}-{task["condition"]}'
            result = dict(task, attempt_id=attempt_id, start_epoch=time.time(), errors=[], use='prescreen_only')
            capture.journal(out/'metadata/events.jsonl', dict(result,event='started'))
            try:
                request_port = 21080
                if task['condition']=='top':
                    datadir = out/'runtime/tor-cache'
                    datadir.mkdir(exist_ok=True)
                    datadir.chmod(0o700)
                    torlog = out/'logs'/(attempt_id+'.tor.log')
                    retry = 1
                    while torlog.exists():
                        retry += 1
                        torlog = out/'logs'/(attempt_id+f'-retry{retry}.tor.log')
                    handle = torlog.open('xb')
                    tor = subprocess.Popen(['tor','--ClientOnly','1','--SocksPort','127.0.0.1:29050',
                                            '--Socks5Proxy','127.0.0.1:21080','--DataDirectory',str(datadir),
                                            '--AvoidDiskWrites','1','--Log','notice stdout'],stdout=handle,stderr=subprocess.STDOUT)
                    capture.wait_until(lambda: tor.poll() is not None or 'Bootstrapped 100%' in torlog.read_text(errors='replace'),120,'prescreen Tor bootstrap incomplete')
                    if tor.poll() is not None:
                        raise RuntimeError('prescreen Tor exited')
                    request_port = 29050
                worker = subprocess.run(['python3','-c',capture.HTTP_WORKER,str(request_port),'https://'+task['domain'],'visit'],capture_output=True,text=True,timeout=45)
                result['http'] = json.loads(worker.stdout)
            except subprocess.TimeoutExpired:
                result['http'] = {'application_ok':False,'error':'overall_request_timeout'}
            except Exception as error:
                result['errors'].append(type(error).__name__+': '+str(error))
            finally:
                capture.stop_process(tor)
                if task['condition']=='top' and 'handle' in locals():
                    handle.close()
                tor = None
            result['end_epoch'] = time.time()
            capture.journal(history, result)
            rows.append(result)
            completed.add(identity)
            print(json.dumps({'attempt_id':attempt_id,'application_ok':(result.get('http') or {}).get('application_ok',False),'errors':result['errors']}),flush=True)
        by_site = {}
        for row in rows:
            by_site.setdefault(row['domain'], {})[row['condition']] = (row.get('http') or {}).get('application_ok',False)
        accepted = [site for site in frozen['sites'] if by_site.get(site['domain'],{}).get('pure') and {'pure','top'} <= by_site.get(site['domain'],{}).keys()][:500]
        report = {'created_epoch':time.time(),'attempts':len(rows),'screened_sites':len(by_site),
                  'pure_success_sites':len(accepted),'both_success_sites':sum(by_site[s['domain']].get('top',False) for s in accepted),
                  'goal_reached':len(accepted)>=500,'site_registry_sha256':capture.digest(registry),
                  'selection_effect':'rank-ordered candidates passing Pure availability screening',
                  'accepted_sites':[dict(site,prescreen_top_success=by_site[site['domain']].get('top',False)) for site in accepted]}
        if not report['goal_reached']:
            capture.journal(out/'metadata/events.jsonl',{'event':'prescreen_incomplete','epoch':time.time(),'pure_success_sites':len(accepted)})
            raise RuntimeError('insufficient prescreened Pure-success sites')
        capture.write_new(V3/'reports/site_prescreen_v3.json',report)
        print(json.dumps({'goal_reached':True,'pure_success_sites':len(accepted)}),flush=True)
    finally:
        capture.stop_process(tor)
        capture.stop_process(client)
        for handle in handles:
            handle.close()


if __name__=='__main__':
    main()
