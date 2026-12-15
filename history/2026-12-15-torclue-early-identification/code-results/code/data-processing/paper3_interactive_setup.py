#!/usr/bin/env python3
"""Deploy WebSocket alongside fixed TLS endpoints and freeze C5/C6 inputs."""
import base64
import concurrent.futures
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import time

import requests

from paper3_workload_round import ROOT,V3,ROUND,SEALED,freeze,sha,initialize

SSH=['ssh','-i',str(ROOT/'configs/ssh/paper3_capture'),'-o','BatchMode=yes',
     '-o','ConnectTimeout=10','root@64.176.214.176']


def remote(code,timeout=45):
    result=subprocess.run(SSH+[shlex.join(['python3','-u','-c',code])],capture_output=True,
                          text=True,check=True,timeout=timeout)
    return result.stdout


def main():
    source=ROOT/'code/paper3_workload_target.py'
    content=base64.b64encode(source.read_bytes()).decode()
    install="""import base64,hashlib,json,subprocess
from pathlib import Path
p=Path('/srv/paper3-target/code/paper3_workload_target.py')
content=base64.b64decode(CONTENT)
prior=p.read_bytes()
if prior!=content:
 baseline=p.with_name('paper3_workload_target_before_websocket.py')
 if not baseline.exists():baseline.write_bytes(prior)
 compile(content.decode(),str(p),'exec')
 pending=p.with_suffix('.deploying');pending.write_bytes(content);pending.replace(p)
 subprocess.run(['systemctl','restart','paper3-workload-target.service'],check=True)
print(json.dumps({'script_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
 'service_active':subprocess.check_output(['systemctl','is-active','paper3-workload-target.service'],text=True).strip(),
 'existing_certificate_sha256':hashlib.sha256(Path('/srv/paper3-target/certs/server.crt').read_bytes()).hexdigest(),
 'fixed_content_sha256':hashlib.sha256(Path('/srv/paper3-target/data/fixed-10m.bin').read_bytes()).hexdigest()}))
""".replace('CONTENT',repr(content))
    deployed=json.loads(remote(install))
    if deployed['script_sha256']!=sha(source) or deployed['service_active']!='active':
        raise RuntimeError('New York target deployment verification failed')
    certificate=str(V3/'registry/target-server.crt')
    monitor="""import json,time,os
from pathlib import Path
def sample():
 cpu=list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:]));net={}
 for line in Path('/proc/net/dev').read_text().splitlines()[2:]:
  name,values=line.split(':');a=list(map(int,values.split()));net[name.strip()]=[a[0],a[8]]
 return cpu,net
a,n=sample();start=time.monotonic();time.sleep(10);b,m=sample();elapsed=time.monotonic()-start
d=[y-x for x,y in zip(a,b)];total=sum(d[:8]);idle=d[3]+d[4]
print(json.dumps({'epoch':time.time(),'cpu_busy_percent':100*(total-idle)/total,
 'steal_percent':100*d[7]/total,'load':os.getloadavg(),'cpus':os.cpu_count(),
 'network_mbps':{k:{'rx':(v[0]-n[k][0])*8/elapsed/1e6,'tx':(v[1]-n[k][1])*8/elapsed/1e6} for k,v in m.items() if k!='lo'},
 'memory_available_kib':next(int(x.split()[1]) for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))}))
"""
    def download():
        with requests.Session() as session:
            session.trust_env=False
            response=session.get('https://64.176.214.176/fixed-10m.bin',verify=certificate,timeout=40)
            response.raise_for_status()
            if len(response.content)!=10485760 or hashlib.sha256(response.content).hexdigest()!=deployed['fixed_content_sha256']:
                raise RuntimeError('fixed target download failed after WebSocket deployment')
            return {'status':response.status_code,'bytes':len(response.content)}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        metrics=pool.submit(remote,monitor)
        time.sleep(1)
        downloads=[pool.submit(download) for _ in range(2)]
        results=[f.result() for f in downloads]
        resources=json.loads(metrics.result())
    if resources['cpu_busy_percent']>80 or resources['memory_available_kib']<100000:
        raise RuntimeError('New York target resource preflight failed')
    report={'preflight':'two concurrent fixed 10MiB transfers with existing endpoints',
            'resources':resources,'downloads':results,'deployment':deployed,
            'maximum_New_York_tasks':2,'capture_protocols':['W3','W4-ny_fixed','W5','W6',
                                                          'shadowtls3-handshake','vless-reality-handshake']}
    freeze(V3/'reports/c5c6_new_york_preflight.json',report)
    freeze(SEALED/'registry/destination_registry.json',{
        'ny_fixed':{'ip':'64.176.214.176','port':443,'websocket_path':'/ws',
                    'endpoints':['/ping','/fixed-10m.bin','/ws'],
                    'server_stack':'tornado 6.5.5 TLS HTTP/WebSocket',**deployed},
        'W7':'public sealed S0/S1 feeds in w7_sites.json','maximum_New_York_tasks':2})
    initialize()
    print(json.dumps({'state':'interactive_setup_complete','resources':resources,
                      'amendments_sha256':sha(V3/'registry/protocol_amendments.json')}),flush=True)


if __name__=='__main__':main()
