#!/usr/bin/env python3
"""Match the shift arm to the guide's 400-1000-byte-only intervention."""
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import time

ROOT = Path('/mnt/data/zcx/Tor_crawl')
V3 = ROOT/'data/recapture-v3'


def main():
    registry_path = V3/'registry/arm_registry_v3.json'
    arms = json.loads(registry_path.read_text())
    arm = arms['anytls-pad-shift']
    scheme = [line.replace('1=1100-1400', '1=100-400') for line in arm['padding_scheme']]
    if scheme == arm['padding_scheme']:
        print('shift settings interval already corrected')
        return
    prior_hash = hashlib.sha256(registry_path.read_bytes()).hexdigest()
    code = r'''
import pathlib,json,subprocess,hashlib
p=pathlib.Path('/etc/paper3/sing-box-v3.json');c=json.loads(p.read_text())
for arm in c['inbounds']:
 if arm['tag']=='anytls-pad-shift':arm['padding_scheme']=[s.replace('1=1100-1400','1=100-400') for s in arm['padding_scheme']]
candidate=p.with_name('sing-box-v3-padding-corrected.json')
if not candidate.exists():
 with candidate.open('x') as f:json.dump(c,f,indent=2)
 candidate.chmod(0o600)
assert json.loads(candidate.read_text())==c
subprocess.run(['/usr/local/bin/sing-box','check','-c',str(candidate)],check=True,capture_output=True)
p.write_text(candidate.read_text())
subprocess.run(['systemctl','restart','paper3-sing-box-v3'],check=True)
print(json.dumps({'config_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'service':subprocess.check_output(['systemctl','is-active','paper3-sing-box-v3'],text=True).strip()}))
'''
    key = ROOT/'configs/ssh/paper3_capture'
    state = json.loads(subprocess.check_output(['ssh','-i',str(key),'root@216.128.147.81',shlex.join(['python3','-c',code])],text=True))
    arm['padding_scheme'] = scheme
    with registry_path.open('w') as handle:
        json.dump(arms, handle, indent=2)
    server_registry = V3/'registry/server_registry_v3.json'
    server = json.loads(server_registry.read_text())
    server.update(state)
    with server_registry.open('w') as handle:
        json.dump(server, handle, indent=2)
    with (V3/'reports/padding_shift_protocol_correction.json').open('x') as handle:
        json.dump({'epoch':time.time(),'prior_registry_sha256':prior_hash,'change':'Keep write 1 at 100-400. Shift only writes containing original 400-1000 ranges. Earlier shift pilots are diagnostic; five corrected shift pilots required before formal capture.','server':state},handle,indent=2)
    print(json.dumps(state))


if __name__=='__main__':
    main()
