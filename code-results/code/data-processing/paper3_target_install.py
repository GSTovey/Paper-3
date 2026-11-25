#!/usr/bin/env python3
"""Provision deterministic target content and a local TLS certificate."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path('/srv/paper3-target')


def main():
    for folder in ['code','data','certs']:
        (ROOT/folder).mkdir(parents=True,exist_ok=True)
    blob = ROOT/'data/fixed-10m.bin'
    if not blob.exists():
        with blob.open('xb') as handle:
            for index in range(10240):
                block = hashlib.shake_256(('paper3-fixed-content-'+str(index)).encode()).digest(1024)
                handle.write(block)
    if blob.stat().st_size != 10*1024**2:
        raise RuntimeError('target content has unexpected size')
    cert = ROOT/'certs/server.crt'
    key = ROOT/'certs/server.key'
    if not cert.exists():
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','365',
                        '-keyout',str(key),'-out',str(cert),'-subj','/CN=paper3-target.test',
                        '-addext','subjectAltName=IP:64.176.214.176,DNS:paper3-target.test'],check=True,capture_output=True)
        key.chmod(0o600)
    unit = Path('/etc/systemd/system/paper3-workload-target.service')
    body = '[Unit]\nDescription=Paper3 New York controlled workloads\nAfter=network-online.target\n[Service]\nExecStart=/usr/bin/python3 /srv/paper3-target/code/paper3_workload_target.py\nRestart=on-failure\n[Install]\nWantedBy=multi-user.target\n'
    if unit.exists() and unit.read_text()!=body:
        raise RuntimeError('unexpected pre-existing target unit')
    if not unit.exists():
        unit.write_text(body)
    subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','enable','--now','paper3-workload-target'],check=True,capture_output=True)
    manifest = {'role':'fixed_workload_target','region':'us-new-york','ip':'64.176.214.176',
                'content_bytes':blob.stat().st_size,'content_sha256':hashlib.sha256(blob.read_bytes()).hexdigest(),
                'certificate_sha256':hashlib.sha256(cert.read_bytes()).hexdigest(),
                'server_script_sha256':hashlib.sha256((ROOT/'code/paper3_workload_target.py').read_bytes()).hexdigest()}
    path = ROOT/'manifest.json'
    if not path.exists():
        with path.open('x') as handle:
            json.dump(manifest,handle,indent=2)
    elif json.loads(path.read_text())!=manifest:
        raise RuntimeError('target manifest drift')
    print(json.dumps(manifest))


if __name__=='__main__':
    main()
