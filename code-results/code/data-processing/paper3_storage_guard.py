#!/usr/bin/env python3
"""Record collection-root storage usage while capture runs to completion."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path('/mnt/data/zcx/Tor_crawl')
METADATA = ROOT/'data/recapture-v3/regions/metadata'


def measure():
    # Allocated bytes include PCAPs, logs, runtime state and software. du does
    # not follow the existing legacy-data symlinks, avoiding double counting.
    result = subprocess.check_output(['du','-s','-B1',str(ROOT)],text=True,timeout=120)
    used = int(result.split()[0])
    return {'checked_epoch':time.time(),'root':str(ROOT),'allocated_bytes':used,
            'allocated_GB':round(used/1e9,3),'limit_bytes':None,
            'remaining_GB':None,'blocked':False,
            'requested_absolute_max_bytes':None,'mode':'observe_only'}


def save(snapshot):
    METADATA.mkdir(parents=True,exist_ok=True)
    path = METADATA/'storage_status.json'
    temporary = path.with_name(path.name+f'.writing-{os.getpid()}')
    with temporary.open('w') as handle:
        json.dump(snapshot,handle,indent=2)
        handle.flush()
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    if args.check:
        snapshot=measure()
        save(snapshot)
        print(json.dumps(snapshot),flush=True)
        return
    lock=(ROOT/'runtime/storage-guard.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    while True:
        snapshot=measure()
        save(snapshot)
        time.sleep(30)


if __name__=='__main__':
    main()
