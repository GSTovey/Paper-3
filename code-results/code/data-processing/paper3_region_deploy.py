#!/usr/bin/env python3
"""Clone the pinned Chicago proxy software to the authorized regional nodes."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

ROOT = Path('/mnt/data/zcx/Tor_crawl')
V3 = ROOT/'data/recapture-v3'
KEY = ROOT/'configs/ssh/paper3_capture'
REGIONS = {'chicago':{'ip':'216.128.147.81','lane':0},
           'tokyo':{'ip':'167.179.76.55','lane':1},
           'singapore':{'ip':'139.180.222.118','lane':2}}


def ssh(host):
    return ['ssh','-i',str(KEY),'-o','BatchMode=yes','-o','StrictHostKeyChecking=accept-new','-o','ConnectTimeout=12','root@'+host]


def main():
    read_source = """import pathlib,json; names=['/etc/paper3/sing-box.json','/etc/paper3/sing-box-v3.json','/etc/paper3/certs/server.crt','/etc/paper3/certs/server.key']; print(json.dumps({p:pathlib.Path(p).read_text() for p in names}))"""
    bundle = json.loads(subprocess.check_output(ssh(REGIONS['chicago']['ip'])+[shlex.join(['python3','-c',read_source])],text=True))
    receiver = r'''
from pathlib import Path
import json,sys,subprocess,hashlib
bundle=json.load(sys.stdin)
for name,text in bundle.items():
 p=Path(name);p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists() and p.read_text()!=text:raise RuntimeError('pre-existing proxy configuration differs')
 if not p.exists():
  with p.open('x') as f:f.write(text)
 if p.name.endswith('.key') or p.suffix=='.json':p.chmod(0o600)
for name,config in [('paper3-sing-box','/etc/paper3/sing-box.json'),('paper3-sing-box-v3','/etc/paper3/sing-box-v3.json')]:
 subprocess.run(['/usr/local/bin/sing-box','check','-c',config],check=True,capture_output=True)
 unit=Path('/etc/systemd/system/'+name+'.service')
 body='[Unit]\nDescription=Paper3 regional '+name+'\nAfter=network-online.target\n[Service]\nExecStart=/usr/local/bin/sing-box run -c '+config+'\nRestart=on-failure\n[Install]\nWantedBy=multi-user.target\n'
 if unit.exists() and unit.read_text()!=body:raise RuntimeError('pre-existing service differs')
 if not unit.exists():unit.write_text(body)
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['systemctl','enable','--now','paper3-sing-box','paper3-sing-box-v3'],check=True,capture_output=True)
print(json.dumps({'status':'deployed','binary_sha256':hashlib.sha256(Path('/usr/local/bin/sing-box').read_bytes()).hexdigest(),'configs':{p:hashlib.sha256(text.encode()).hexdigest() for p,text in bundle.items() if p.endswith('.json')},'version':subprocess.check_output(['/usr/local/bin/sing-box','version'],text=True)}))
'''
    def deploy(region):
        host = REGIONS[region]['ip']
        subprocess.run(['scp','-q','-i',str(KEY),'-o','StrictHostKeyChecking=accept-new','/usr/local/bin/sing-box','root@'+host+':/usr/local/bin/sing-box'],check=True)
        output = subprocess.check_output(ssh(host)+[shlex.join(['python3','-c',receiver])],input=json.dumps(bundle),text=True)
        return region,json.loads(output)
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for region,result in pool.map(deploy,['tokyo','singapore']):
            results[region] = result
    expected = hashlib.sha256(Path('/usr/local/bin/sing-box').read_bytes()).hexdigest()
    if any(result['binary_sha256']!=expected for result in results.values()):
        raise RuntimeError('regional binary mismatch')
    registry = V3/'registry/regional_nodes.json'
    content = {'proxy_nodes':REGIONS,'target_node':{'region':'new-york','ip':'64.176.214.176','role':'fixed_workload_target'},
               'max_concurrent_proxy_lanes':3,'per_proxy_concurrency':1,
               'software_sha256':expected,'deployments':results,
               'storage_root':str(V3/'regions'),'pcap_storage':'Linux only; VPS tcpdump streams over SSH'}
    if registry.exists():
        if json.loads(registry.read_text())!=content:
            raise RuntimeError('regional registry differs')
    else:
        with registry.open('x') as handle:
            json.dump(content,handle,indent=2)
    print(json.dumps({'status':'regional_proxies_deployed','regions':list(REGIONS),'binary_sha256':expected}))


if __name__=='__main__':
    main()
