#!/usr/bin/env python3
"""Install the fully specified regional queue as a resumable Linux service."""
from pathlib import Path
import subprocess


def main():
    name = 'paper3-v3-regional-collection.service'
    subprocess.run(['systemctl','stop','paper3-v3-multiregion.service'],check=True)
    path = Path('/etc/systemd/system')/name
    body = '''[Unit]
Description=Paper3 three-region supplementary capture campaign
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=3600
StartLimitBurst=3
[Service]
WorkingDirectory=/mnt/data/zcx/Tor_crawl
ExecStart=/usr/bin/python3 /mnt/data/zcx/Tor_crawl/code/paper3_multiregion_campaign.py
StandardOutput=append:/mnt/data/zcx/Tor_crawl/logs/v3-multiregion.log
StandardError=append:/mnt/data/zcx/Tor_crawl/logs/v3-multiregion.log
KillMode=mixed
TimeoutStopSec=600
Restart=on-failure
RestartSec=120
[Install]
WantedBy=multi-user.target
'''
    if path.exists() and path.read_text()!=body:
        raise RuntimeError('existing persistent campaign unit differs')
    if not path.exists():
        with path.open('x') as handle:
            handle.write(body)
    subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','enable','--now',name],check=True,capture_output=True)
    print(subprocess.check_output(['systemctl','show',name,'-p','ActiveState','-p','MainPID','-p','FragmentPath'],text=True))


if __name__=='__main__':
    main()
