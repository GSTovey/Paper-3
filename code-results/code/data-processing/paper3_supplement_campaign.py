#!/usr/bin/env python3
"""Serialize C1 acceptance, anchors, intervention and subsequent C2 screening."""
import fcntl
import json
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path('/mnt/data/zcx/Tor_crawl')
V3 = ROOT/'data/recapture-v3'
CODE = ROOT/'code'


def record(event):
    with (V3/'reports/campaign_events.jsonl').open('a') as handle:
        handle.write(json.dumps(dict(event,epoch=time.time()))+'\n')
        handle.flush()


def run_phase(name, command):
    record({'event':'phase_started','phase':name,'command':command})
    print(json.dumps({'phase':name,'state':'running'}),flush=True)
    child = subprocess.Popen(command)
    try:
        return_code = child.wait()
    except BaseException:
        child.send_signal(signal.SIGTERM)
        try:
            child.wait(timeout=150)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        raise
    if return_code:
        raise subprocess.CalledProcessError(return_code, command)
    record({'event':'phase_finished','phase':name})


def wait_front_anchor():
    directory = V3/'anchors/c1-before'
    while True:
        state = subprocess.check_output(['systemctl','show','paper3-v3-c1-anchor-before',
                                         '-p','ActiveState','--value'],text=True).strip()
        if state in ['active','activating','deactivating']:
            time.sleep(15)
            continue
        history = directory/'metadata/attempts.jsonl'
        rows = [json.loads(line) for line in history.read_text().splitlines()] if history.exists() else []
        events = directory/'metadata/events.jsonl'
        finished = any(json.loads(line).get('event')=='anchor_finished' for line in events.read_text().splitlines()) if events.exists() else False
        if len({row['task_id'] for row in rows}) != 80 or not finished:
            raise RuntimeError('front anchor stopped before all 80 scheduled attempts finished')
        record({'event':'front_anchor_verified','attempts':len(rows),'eligible':sum(row['eligible'] for row in rows)})
        return


def main():
    lock = (ROOT/'runtime/supplement-campaign.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    python = sys.executable
    def terminate(signum, frame):
        raise KeyboardInterrupt('campaign termination requested')
    signal.signal(signal.SIGTERM, terminate)
    try:
        wait_front_anchor()
        acceptance = V3/'reports/c1_intervention_acceptance.json'
        if not acceptance.exists():
            run_phase('corrected-shift-pilot',[python,str(CODE/'paper3_supplement_capture.py'),
                       '--stage','pilot','--run-name','pilot-shift-controlled','--arm-filter','anytls-pad-shift'])
            run_phase('intervention-acceptance',[python,str(CODE/'paper3_validate_c1_pilot.py'),
                       '--shift-directory','pilot-shift-controlled','--output','c1_intervention_acceptance.json'])
        gate = json.loads(acceptance.read_text())
        if not gate.get('all_arms_passed'):
            raise RuntimeError('intervention acceptance failed; formal campaign remains gated')
        run_phase('c1-formal',[python,str(CODE/'paper3_supplement_capture.py'),'--stage','formal'])
        run_phase('c1-anchor-after',[python,str(CODE/'paper3_supplement_anchor.py'),'--position','after'])
        if not (V3/'reports/site_prescreen_v3.json').exists():
            run_phase('c2-new-site-prescreen',[python,str(CODE/'paper3_supplement_prescreen.py')])
        record({'event':'prepared_phases_complete','next':'c2 W1 collection and new carrier pilots'})
    except BaseException as error:
        record({'event':'campaign_stopped','reason':type(error).__name__+': '+str(error)})
        raise


if __name__=='__main__':
    main()
