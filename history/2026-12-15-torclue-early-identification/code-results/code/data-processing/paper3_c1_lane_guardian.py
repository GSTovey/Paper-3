#!/usr/bin/env python3
"""Recover old C1 workers on failure while leaving healthy lanes running."""
import fcntl
import json
from pathlib import Path
import signal
import subprocess
import sys
import time

from paper3_regional_plan import ROOT, V3


def event(data):
    with (V3/'regions/metadata/c1_lane_recovery.jsonl').open('a') as handle:
        handle.write(json.dumps(dict(data,epoch=time.time()))+'\n')
        handle.flush()


def main():
    guardian = (ROOT/'runtime/c1-lane-guardian.lock').open('a')
    fcntl.flock(guardian,fcntl.LOCK_EX|fcntl.LOCK_NB)
    children = {}
    failures = {region:0 for region in ['chicago','tokyo','singapore']}
    stop = False
    def terminate(signum,frame):
        nonlocal stop
        stop = True
        for child,handle in children.values():
            if child.poll() is None:
                child.send_signal(signal.SIGTERM)
    signal.signal(signal.SIGTERM,terminate)
    signal.signal(signal.SIGINT,terminate)
    try:
        while not stop:
            active = subprocess.check_output(['systemctl','is-active','paper3-v3-regional-collection'],text=True).strip()
            if active!='active':
                break
            complete = 0
            for region in failures:
                if region in children:
                    child,handle = children[region]
                    if child.poll() is None:
                        continue
                    handle.close()
                    failures[region] += int(child.returncode!=0)
                    event({'event':'rescue_worker_ended','region':region,'returncode':child.returncode})
                    children.pop(region)
                path = V3/'regions'/region/'c1-intervention/metadata/status.json'
                if not path.exists():
                    continue
                status = json.loads(path.read_text())
                if status.get('state')=='complete':
                    complete += 1
                    continue
                if status.get('state')!='needs_attention' or failures[region]>=3:
                    continue
                lock = (ROOT/'runtime'/f'regional-{region}.lock').open('a')
                try:
                    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    lock.close()
                    continue
                fcntl.flock(lock,fcntl.LOCK_UN)
                lock.close()
                logfile = ROOT/'logs'/f'v3-{region}-c1-auto-recovery.log'
                handle = logfile.open('ab')
                child = subprocess.Popen([sys.executable,str(ROOT/'code/paper3_region_worker.py'),
                                          '--region',region,'--job','c1-intervention','--retry-budget','9'],
                                         stdout=handle,stderr=subprocess.STDOUT)
                children[region] = (child,handle)
                event({'event':'rescue_worker_started','region':region,'pid':child.pid})
            if complete==3:
                event({'event':'all_c1_lanes_complete'})
                break
            time.sleep(20)
    finally:
        terminate(None,None)
        for child,handle in children.values():
            try:
                child.wait(timeout=120)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            handle.close()


if __name__=='__main__':
    main()
