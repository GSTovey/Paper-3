#!/usr/bin/env python3
"""Create the separate C1 registry and six-arm proxy service on existing hosts."""
import copy
import hashlib
import json
from pathlib import Path
import random
import shlex
import subprocess
import time

ROOT = Path('/mnt/data/zcx/Tor_crawl')
V3 = ROOT/'data/recapture-v3'
SSH = ['ssh', '-i', str(ROOT/'configs/ssh/paper3_capture'), '-o', 'BatchMode=yes', 'root@216.128.147.81']
DEFAULT_PADDING = ['stop=8', '0=30-30', '1=100-400',
                   '2=400-500,c,500-1000,c,500-1000,c,500-1000,c,500-1000',
                   '3=9-9,500-1000', '4=500-1000', '5=500-1000', '6=500-1000', '7=500-1000']
ARMS = {
    'anytls-pad-default': {'wrapper': 'anytls', 'port': 10110, 'padding_scheme': DEFAULT_PADDING},
    'anytls-pad-off': {'wrapper': 'anytls', 'port': 10111, 'padding_scheme': ['stop=0']},
    'anytls-pad-shift': {'wrapper': 'anytls', 'port': 10112,
                         'padding_scheme': [s.replace('400-500', '1100-1200').replace('500-1000', '1200-1400') for s in DEFAULT_PADDING]},
    'hy2-base': {'wrapper': 'hysteria2', 'port': 10113, 'hy2_obfs': 'none', 'hy2_cc': 'bbr'},
    'hy2-salamander': {'wrapper': 'hysteria2', 'port': 10114, 'hy2_obfs': 'salamander', 'hy2_cc': 'bbr'},
    'hy2-cc-alt': {'wrapper': 'hysteria2', 'port': 10115, 'hy2_obfs': 'none', 'hy2_cc': 'brutal', 'bandwidth_mbps': 10},
}

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def put_json(path, content, private=False):
    if path.exists():
        if json.loads(path.read_text()) != content:
            raise RuntimeError('existing registry/config differs: '+str(path))
        return
    with path.open('x') as handle:
        json.dump(content, handle, indent=2, ensure_ascii=False)
        handle.write('\n')
    if private:
        path.chmod(0o600)

def remote(code):
    return subprocess.check_output(SSH+[shlex.join(['python3', '-c', code])], text=True)

def main():
    for name in ['registry', 'c1-intervention', 'c2-pure-expansion', 'c3-carrier-family', 'c4-steady-session', 'anchors', 'reports']:
        (V3/name).mkdir(parents=True, exist_ok=True)
    registry = V3/'registry'
    partition_source = Path('/mnt/data/zcx/paper3/data/results/diagnostics/paper3-final-model-input-full-20261106/site_partition.json')
    partition = json.loads(partition_source.read_text())
    put_json(registry/'existing_site_partition.json', {
        'source': str(partition_source), 'sha256': sha(partition_source),
        'sites': {s: ('confirm_S0' if role == 'confirmation' else 'cal' if role == 'calibration' else role) for s, role in partition.items()},
        'new_site_partition_status': 'pending dated Tranco list and registered-domain deduplication'})
    # Only train-site success metadata is consulted when selecting C1 sites.
    base = ROOT/'data/recapture-v2/d1-formal-20261104'
    seen = {}
    for line in (base/'metadata/attempts.jsonl').read_text().splitlines():
        row = json.loads(line)
        if partition.get(row['domain']) != 'train' or not row.get('eligible'):
            continue
        seen.setdefault(row['domain'], set()).add((row['wrapper'], row['condition']))
    required = {(w, c) for w in ['anytls', 'hysteria2'] for c in ['pure', 'top']}
    sites = sorted(s for s, conditions in seen.items() if required <= conditions)
    random.Random(42).shuffle(sites)
    if len(sites) < 40:
        raise RuntimeError('fewer than 40 eligible train sites')
    put_json(registry/'c1_sites.json', {'seed': 42, 'selection': 'prior successful train sites in both labels and both C1 wrappers', 'sites': sites[:40], 'anchors': sites[:20]})
    # Server-side secrets stay on the server. Clone existing authenticated listeners.
    server_code = r'''
import copy,json,pathlib,subprocess,hashlib,secrets
arms=json.loads(ARMS_JSON)
old=json.loads(pathlib.Path('/etc/paper3/sing-box.json').read_text())
by_type={x['type']:x for x in old['inbounds']}
new={'log':{'level':'debug','timestamp':True,'output':'/var/log/sing-box-paper3-v3.log'},'inbounds':[],'outbounds':[{'type':'direct','tag':'direct'}],'route':{'final':'direct'}}
for arm,a in arms.items():
 x=copy.deepcopy(by_type[a['wrapper']]);x['tag']=arm;x['listen_port']=a['port']
 if a['wrapper']=='anytls':x['padding_scheme']=a['padding_scheme']
 if arm=='hy2-salamander':
  # Stable per-campaign key is derived from the existing wrapper credential.
  x['obfs']={'type':'salamander','password':hashlib.sha256(x['users'][0]['password'].encode()).hexdigest()}
 if arm=='hy2-cc-alt':x.update(up_mbps=10,down_mbps=10,brutal_debug=True)
 new['inbounds'].append(x)
p=pathlib.Path('/etc/paper3/sing-box-v3.json')
if p.exists():assert json.loads(p.read_text())==new,'existing v3 server configuration mismatch'
else:
 with p.open('x') as f:json.dump(new,f,indent=2)
 p.chmod(0o600)
subprocess.run(['/usr/local/bin/sing-box','check','-c',str(p)],check=True,capture_output=True)
unit=pathlib.Path('/etc/systemd/system/paper3-sing-box-v3.service')
body='[Unit]\nDescription=Paper3 supplementary six-arm proxy\nAfter=network-online.target\n[Service]\nExecStart=/usr/local/bin/sing-box run -c /etc/paper3/sing-box-v3.json\nRestart=on-failure\n[Install]\nWantedBy=multi-user.target\n'
if unit.exists():assert unit.read_text()==body
else:unit.write_text(body)
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['systemctl','start','paper3-sing-box-v3'],check=True)
rules=subprocess.check_output(['nft','list','chain','inet','filter','input'],text=True)
if 'paper3-v3-tcp' not in rules:subprocess.run(['nft','add','rule','inet','filter','input','tcp','dport','{','10110,','10111,','10112','}','accept','comment','paper3-v3-tcp'],check=True)
if 'paper3-v3-udp' not in rules:subprocess.run(['nft','add','rule','inet','filter','input','udp','dport','{','10113,','10114,','10115','}','accept','comment','paper3-v3-udp'],check=True)
print(json.dumps({'config_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'version':subprocess.check_output(['/usr/local/bin/sing-box','version'],text=True),'service':subprocess.check_output(['systemctl','is-active','paper3-sing-box-v3'],text=True).strip()}))
'''.replace('ARMS_JSON', repr(json.dumps(ARMS)))
    server = json.loads(remote(server_code))
    templates = registry/'client_templates'
    templates.mkdir(exist_ok=True)
    for arm, spec in ARMS.items():
        config = json.loads((base/f'configs/{spec["wrapper"]}.json').read_text())
        config['inbounds'][0]['listen_port'] = spec['port']+11000
        ob = config['outbounds'][0]
        ob['server_port'] = spec['port']
        if spec['wrapper'] == 'anytls':
            ob.update(min_idle_session=0, idle_session_timeout='6s', idle_session_check_interval='6s')
        if arm == 'hy2-salamander':
            # The same deterministic obfs key can be formed locally using the
            # common pure credential selected from the existing server users.
            remote_password = remote("import json,pathlib,sys; c=json.loads(pathlib.Path('/etc/paper3/sing-box-v3.json').read_text()); print(next(x for x in c['inbounds'] if x['tag']=='hy2-salamander')['obfs']['password'])").strip()
            ob['obfs'] = {'type': 'salamander', 'password': remote_password}
        if arm == 'hy2-cc-alt':
            ob.update(up_mbps=10, down_mbps=10, brutal_debug=True)
        config['log'] = {'level': 'debug', 'timestamp': True}
        path = templates/(arm+'.json')
        put_json(path, config, private=True)
        subprocess.run(['/usr/local/bin/sing-box', 'check', '-c', str(path)], check=True, capture_output=True)
        spec['client_config_sha256'] = sha(path)
        spec['outer_transport'] = 'udp' if spec['wrapper']=='hysteria2' else 'tcp'
    put_json(registry/'arm_registry_v3.json', ARMS)
    put_json(registry/'server_registry_v3.json', server)
    print(json.dumps({'status': 'configured', 'arms': list(ARMS), 'server': server['service'], 'train_partition_count': sum(x=='train' for x in partition.values()), 'c1_sites': 40, 'versions_preserved': True}))

if __name__ == '__main__':
    main()
