#!/usr/bin/env python3
"""Configure four extra carriers without changing existing listeners."""
import copy
import hashlib
import json
from pathlib import Path
import secrets
import shlex
import subprocess
import uuid

ROOT = Path('/mnt/data/zcx/Tor_crawl')
V3 = ROOT/'data/recapture-v3'
KEY = ROOT/'configs/ssh/paper3_capture'


def main():
    registry = V3/'registry/family_carriers_private.json'
    if registry.exists():
        credentials = json.loads(registry.read_text())
    else:
        raw = subprocess.check_output(['/usr/local/bin/sing-box','generate','reality-keypair'],text=True)
        values = dict(line.split(': ',1) for line in raw.splitlines() if ': ' in line)
        credentials = {'uuid':str(uuid.uuid4()),'password':secrets.token_urlsafe(24),
                       'ss_password':secrets.token_urlsafe(24),'private_key':values['PrivateKey'],
                       'public_key':values['PublicKey'],'short_id':secrets.token_hex(4)}
        with registry.open('x') as handle:
            json.dump(credentials,handle)
        registry.chmod(0o600)
    certificate = {'enabled':True,'certificate_path':'/etc/paper3/certs/server.crt',
                   'key_path':'/etc/paper3/certs/server.key'}
    c = credentials
    config = {'log':{'level':'debug','timestamp':True,'output':'/var/log/sing-box-paper3-family.log'},
              'route':{'final':'direct'},'outbounds':[{'type':'direct','tag':'direct'}],
              'inbounds':[
                  {'type':'tuic','tag':'tuic-in','listen':'0.0.0.0','listen_port':10200,
                   'users':[{'uuid':c['uuid'],'password':c['password']}],'congestion_control':'cubic','tls':certificate},
                  {'type':'hysteria','tag':'hysteria1-in','listen':'0.0.0.0','listen_port':10201,
                   'up_mbps':10,'down_mbps':10,'users':[{'auth_str':c['password']}],'tls':certificate},
                  {'type':'shadowtls','tag':'shadowtls3-in','listen':'0.0.0.0','listen_port':10202,
                   'version':3,'users':[{'password':c['password']}],
                   'handshake':{'server':'64.176.214.176','server_port':443},'detour':'shadowtls-inner'},
                  {'type':'shadowsocks','tag':'shadowtls-inner','listen':'127.0.0.1','listen_port':10203,
                   'method':'chacha20-ietf-poly1305','password':c['ss_password']},
                  {'type':'vless','tag':'vless-reality-in','listen':'0.0.0.0','listen_port':10204,
                   'users':[{'uuid':c['uuid']}],
                   'tls':{'enabled':True,'server_name':'paper3-target.test','reality':{
                       'enabled':True,'handshake':{'server':'64.176.214.176','server_port':443},
                       'private_key':c['private_key'],'short_id':[c['short_id']]}}}]}
    receiver = r'''
from pathlib import Path
import json,sys,subprocess,hashlib,shutil
c=json.load(sys.stdin);p=Path('/etc/paper3/sing-box-family.json')
if p.exists() and json.loads(p.read_text())!=c:raise RuntimeError('existing family configuration differs')
if not p.exists():
 with p.open('x') as f:json.dump(c,f,indent=2)
 p.chmod(0o600)
subprocess.run(['/usr/local/bin/sing-box','check','-c',str(p)],check=True,capture_output=True)
u=Path('/etc/systemd/system/paper3-sing-box-family.service')
body='[Unit]\nDescription=Paper3 extra carrier family\nAfter=network-online.target\n[Service]\nExecStart=/usr/local/bin/sing-box run -c /etc/paper3/sing-box-family.json\nRestart=on-failure\n[Install]\nWantedBy=multi-user.target\n'
if not u.exists():u.write_text(body)
elif u.read_text()!=body:raise RuntimeError('existing family service differs')
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['systemctl','enable','--now','paper3-sing-box-family'],check=True,capture_output=True)
if shutil.which('nft'):
 r=subprocess.run(['nft','list','chain','inet','filter','input'],capture_output=True,text=True)
 if r.returncode==0 and 'paper3-family' not in r.stdout:
  subprocess.run(['nft','add','rule','inet','filter','input','tcp','dport','{','10202,','10204','}','accept','comment','paper3-family'],check=True)
  subprocess.run(['nft','add','rule','inet','filter','input','udp','dport','{','10200,','10201','}','accept','comment','paper3-family'],check=True)
print(json.dumps({'config_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'service':subprocess.check_output(['systemctl','is-active','paper3-sing-box-family'],text=True).strip()}))
'''
    nodes = json.loads((V3/'registry/regional_nodes.json').read_text())['proxy_nodes']
    result = {}
    for region,node in nodes.items():
        command = ['ssh','-i',str(KEY),'-o','BatchMode=yes','root@'+node['ip'],shlex.join(['python3','-c',receiver])]
        result[region] = json.loads(subprocess.check_output(command,input=json.dumps(config),text=True))
    templates = V3/'registry/family_templates'
    templates.mkdir(exist_ok=True)
    server_tls = {'enabled':True,'server_name':'paper3-vps','certificate_path':str(ROOT/'data/recapture-v2/d1-formal-20261104/configs/vps-server.crt')}
    target_tls = {'enabled':True,'server_name':'paper3-target.test','certificate_path':str(V3/'registry/target-server.crt')}
    outbounds = {
        'tuic':[{'type':'tuic','tag':'wrapper','server':'216.128.147.81','server_port':10200,
                 'uuid':c['uuid'],'password':c['password'],'congestion_control':'cubic','tls':server_tls}],
        'hysteria1':[{'type':'hysteria','tag':'wrapper','server':'216.128.147.81','server_port':10201,
                      'auth_str':c['password'],'up_mbps':10,'down_mbps':10,'tls':server_tls}],
        'shadowtls3':[{'type':'shadowsocks','tag':'wrapper','server':'216.128.147.81','server_port':10202,
                      'method':'chacha20-ietf-poly1305','password':c['ss_password'],'detour':'shadowtls-transport'},
                     {'type':'shadowtls','tag':'shadowtls-transport','server':'216.128.147.81','server_port':10202,
                      'version':3,'password':c['password'],'tls':target_tls}],
        'vless-reality':[{'type':'vless','tag':'wrapper','server':'216.128.147.81','server_port':10204,
                         'uuid':c['uuid'],'tls':{'enabled':True,'server_name':'paper3-target.test',
                         'utls':{'enabled':True,'fingerprint':'chrome'},
                         'reality':{'enabled':True,'public_key':c['public_key'],'short_id':c['short_id']}}}]}
    for name,values in outbounds.items():
        content = {'log':{'level':'info','timestamp':True},'inbounds':[{'type':'mixed','tag':'local','listen':'127.0.0.1','listen_port':22000}],
                   'outbounds':values,'route':{'final':'wrapper'}}
        path = templates/(name+'.json')
        if not path.exists():
            with path.open('x') as handle:
                json.dump(content,handle,indent=2)
            path.chmod(0o600)
        subprocess.run(['/usr/local/bin/sing-box','check','-c',str(path)],check=True,capture_output=True)
    report = V3/'reports/family_deployment.json'
    if not report.exists():
        with report.open('x') as handle:
            json.dump(result,handle,indent=2)
    print(json.dumps({'status':'configured','regions':list(result),'carriers':list(outbounds)}))


if __name__=='__main__':
    main()
