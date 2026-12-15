#!/usr/bin/env python3
"""Bootstrap authorized supplementary hosts without writing capture data."""
import argparse
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--public-key', required=True, nargs='+')
    args = parser.parse_args()
    key = ' '.join(args.public_key).strip()
    if not key.startswith('ssh-ed25519 '):
        raise ValueError('expected capture public key')
    ssh = Path('/root/.ssh')
    ssh.mkdir(mode=0o700, exist_ok=True)
    authorized = ssh/'authorized_keys'
    keys = authorized.read_text().splitlines() if authorized.exists() else []
    if key not in keys:
        with authorized.open('a') as handle:
            handle.write(('\n' if keys and keys[-1] else '')+key+'\n')
    authorized.chmod(0o600)
    subprocess.run(['apt-get','update','-qq'],check=True)
    subprocess.run(['apt-get','install','-y','--no-remove','python3','tcpdump','ethtool',
                    'openssl','ca-certificates','python3-tornado'],check=True)
    print(json.dumps({'status':'bootstrapped','architecture':subprocess.check_output(['uname','-m'],text=True).strip()}))


if __name__=='__main__':
    main()
