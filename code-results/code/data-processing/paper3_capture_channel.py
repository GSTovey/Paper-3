#!/usr/bin/env python3
"""Measure a key-only alternate SSH channel before selecting PCAP transport."""
import concurrent.futures
import fcntl
import json
from pathlib import Path
import shlex
import subprocess
import time

from paper3_regional_plan import ROOT, V3


def main():
    nodes = json.loads((V3/'registry/regional_nodes.json').read_text())['proxy_nodes']
    key = ROOT/'configs/ssh/paper3_capture'
    setup = r'''
from pathlib import Path
import subprocess,shutil
u=Path('/etc/systemd/system/paper3-capture-channel.service')
body='[Unit]\nDescription=Paper3 key-only capture transport\nAfter=network-online.target\n[Service]\nExecStart=/usr/sbin/sshd -D -p 2222 -o PidFile=/run/paper3-capture-sshd.pid -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no -o PermitRootLogin=prohibit-password\nRestart=on-failure\n[Install]\nWantedBy=multi-user.target\n'
if u.exists() and u.read_text()!=body:raise RuntimeError('capture transport unit differs')
if not u.exists():u.write_text(body)
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['systemctl','start','paper3-capture-channel'],check=True)
if shutil.which('ufw') and 'Status: active' in subprocess.check_output(['ufw','status'],text=True):subprocess.run(['ufw','allow','2222/tcp'],check=True,capture_output=True)
elif shutil.which('nft'):
 r=subprocess.run(['nft','list','chain','inet','filter','input'],capture_output=True,text=True)
 if r.returncode==0 and 'paper3-capture-channel' not in r.stdout:subprocess.run(['nft','add','rule','inet','filter','input','tcp','dport','2222','accept','comment','paper3-capture-channel'],check=True)
'''
    def deploy(item):
        region,node = item
        subprocess.run(['ssh','-i',str(key),'root@'+node['ip'],shlex.join(['python3','-c',setup])],check=True,capture_output=True,timeout=60)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(deploy,nodes.items()))
    result = {}
    with (ROOT/'runtime/regional-network-io.lock').open('a') as network:
        fcntl.flock(network,fcntl.LOCK_EX)
        for region,node in nodes.items():
            measures = {}
            for port in [22,2222]:
                start = time.monotonic()
                command = ['ssh','-i',str(key),'-p',str(port),'-o','BatchMode=yes','-o','StrictHostKeyChecking=accept-new',
                           '-o','Compression=no','root@'+node['ip'],
                           shlex.join(['python3','-c',"import sys;f=open('/usr/local/bin/sing-box','rb');sys.stdout.buffer.write(f.read(2097152))"])]
                try:
                    response = subprocess.run(command,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=90)
                    measures[str(port)] = {'seconds':time.monotonic()-start,'returncode':response.returncode}
                except subprocess.TimeoutExpired:
                    measures[str(port)] = {'seconds':90,'returncode':124}
            alternate = measures['2222']
            primary = measures['22']
            selected = 2222 if alternate['returncode']==0 and (primary['returncode']!=0 or alternate['seconds']<primary['seconds']*.8) else 22
            result[region] = {'selected_port':selected,'sample_bytes':2097152,'measurements':measures}
    output = {'created_epoch':time.time(),'scope':'PCAP control transport only; proxy application protocols and primary SSH remain available',
              'regions':result}
    path = V3/'registry/capture_transport_selection.json'
    if path.exists():
        raise RuntimeError('capture transport benchmark already frozen')
    with path.open('x') as handle:
        json.dump(output,handle,indent=2)
    for region,node in nodes.items():
        command = ['ssh','-i',str(key),'root@'+node['ip'],'systemctl']
        command += ['enable','paper3-capture-channel'] if result[region]['selected_port']==2222 else ['stop','paper3-capture-channel']
        subprocess.run(command,check=True,capture_output=True)
    print(json.dumps(output))


if __name__=='__main__':
    main()
