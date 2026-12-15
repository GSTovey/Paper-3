#!/usr/bin/env python3
"""Drain existing visits, preserve their code, and switch the queue owner."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT=Path('/mnt/data/zcx/Tor_crawl')
UNIT='paper3-v3-regional-collection.service'
FILES=['paper3_capture_queue.py','paper3_multiregion_campaign.py','paper3_region_worker.py',
       'paper3_regional_capture.py','test_paper3_capture_queue.py','test_paper3_control_retries.py',
       'paper3_regional_plan.py','paper3_destination_limit.py','paper3_workload_round.py',
       'paper3_interactive_worker.py','paper3_interactive_campaign.py','paper3_interactive_workloads.py',
       'paper3_workload_target.py','paper3_interactive_setup.py']
FILES += ['paper3_capture_inventory.py','test_paper3_interactive.py','paper3_capture_handover.py']
FILES += ['paper3_c3_success_fill.py','test_paper3_c3_success_fill.py']
FILES += ['paper3_anchor_replacement.py','test_paper3_anchor_replacement.py']
FILES += ['paper3_w2_supplement.py','test_paper3_w2_supplement.py']
FILES += ['paper3_capture_closeout.py']
CLOSEOUT_FILES = ['paper3_capture_closeout.py','paper3_interactive_worker.py',
                  'paper3_interactive_campaign.py','paper3_w2_supplement.py','paper3_capture_handover.py']


def workers():
    result=[]
    for directory in Path('/proc').iterdir():
        if not directory.name.isdigit():
            continue
        try:args=(directory/'cmdline').read_bytes().decode().split('\0')
        except (OSError,UnicodeDecodeError):continue
        standard=str(ROOT/'code/paper3_region_worker.py') in args
        interactive=str(ROOT/'code/paper3_interactive_worker.py') in args
        if not (standard or interactive) or '--region' not in args:
            continue
        region=args[args.index('--region')+1]
        if standard:
            jobs=[args[args.index('--job')+1]]
        else:
            mode=args[args.index('--mode')+1]
            if mode.startswith('prescreen-'):jobs=['interactive-'+mode]
            elif mode=='w2-fill':jobs=['w2-development-fill']
            elif mode=='w2-shared-prescreen':jobs=['c2-w2-shared-prescreen']
            else:jobs=['c5-workload-pilot','c6-workload-pilot','c5-pilot-target-replacement'] if mode=='pilot' else ['c5-workload-train','c6-heldout-workload','c2-w2-site-coverage']
        for job in jobs:
            result.append({'pid':int(directory.name),'region':region,'job':job})
    return result


def save(path,state):
    state['updated_epoch']=time.time()
    with path.with_suffix('.writing').open('w') as handle:
        json.dump(state,handle,indent=2)
    path.with_suffix('.writing').replace(path)


def archive_markers(state):
    for name in state['markers']:
        marker=Path(name)
        if not marker.exists():
            continue
        evidence=json.loads(marker.read_text())
        if evidence.get('started_epoch')!=state['started_epoch']:
            raise RuntimeError('maintenance marker changed')
        marker.rename(marker.parent/'metadata'/f'maintenance-stop-{int(state["started_epoch"])}.json')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--stage',required=True)
    parser.add_argument('--refresh',action='store_true')
    parser.add_argument('--setup-interactive',action='store_true')
    parser.add_argument('--initialize-c3-fill',action='store_true')
    parser.add_argument('--close-c2-c6',action='store_true')
    args=parser.parse_args();stage=Path(args.stage)
    deploy_files=CLOSEOUT_FILES if args.close_c2_c6 else FILES
    for name in deploy_files:
        compile((stage/name).read_text(),str(stage/name),'exec')
    parent=int(subprocess.check_output(['systemctl','show',UNIT,'-p','MainPID','--value'],text=True).strip())
    if parent<=0:raise RuntimeError('expected running old campaign owner')
    state_path=ROOT/'data/recapture-v3/regions/metadata/scheduler_handover.json'
    if state_path.exists():
        state=json.loads(state_path.read_text())
        if state.get('state')=='new_queue_started' and args.refresh:
            prior=state
            state={'started_epoch':time.time(),'state':'preparing','old_parent_pid':parent,
                   'markers':[],'previous_handover':prior}
        elif state.get('source_versions') or state.get('state')=='new_queue_started':
            raise RuntimeError('deployment already started; reconcile its evidence before another switch')
        if state.get('error'):
            state.setdefault('previous_errors',[]).append(state.pop('error'))
        state.update(state='preparing',old_parent_pid=parent)
    else:
        state={'started_epoch':time.time(),'state':'preparing','old_parent_pid':parent,'markers':[]}
    save(state_path,state)
    frozen=False
    try:
        # Freeze scheduling only; application/capture children finish normally.
        os.kill(parent,signal.SIGSTOP);frozen=True
        active=workers()
        for worker in active:
            # A C5 pair in progress can finish. The old formal worker checks
            # the other scheduled jobs' STOP markers between pair blocks.
            if args.close_c2_c6 and worker['job']=='c5-workload-train':
                continue
            out=ROOT/'data/recapture-v3/regions'/worker['region']/worker['job']
            if not out.exists():continue
            marker=out/'STOP'
            if marker.exists():
                prior=json.loads(marker.read_text())
                if prior.get('reason')!='scheduler_repair_handover' or prior.get('started_epoch')!=state['started_epoch']:
                    raise RuntimeError('pre-existing STOP marker: '+str(marker))
            else:
                with marker.open('x') as handle:
                    json.dump({'reason':'scheduler_repair_handover','owner_pid':os.getpid(),
                               'started_epoch':state['started_epoch']},handle)
            if str(marker) not in state['markers']:state['markers'].append(str(marker))
            save(state_path,state)
        state.update(state='draining',workers=active);save(state_path,state)
        deadline=time.monotonic()+1200
        previous=None
        while True:
            active=workers()
            if not active:break
            if active!=previous:
                print(json.dumps({'event':'draining_current_visits','workers':active}),flush=True)
                previous=active
            if time.monotonic()>deadline:
                raise RuntimeError('visits did not drain within twenty minutes; owner left recoverable')
            time.sleep(5)
        state.update(state='drained',workers=[]);save(state_path,state)
        legacy_units=['paper3-v3-c1-lane-guardian.service','paper3-v3-chicago-c3-recovery.service',
                      'paper3-v3-singapore-workload-recovery.service']
        for unit in ([] if args.close_c2_c6 else legacy_units):
            loaded=subprocess.check_output(['systemctl','show',unit,'-p','LoadState','--value'],text=True).strip()
            if loaded=='loaded':
                subprocess.run(['systemctl','stop',unit],check=True,timeout=60)
        # Explicit stop prevents the old unit's Restart policy racing deployment.
        stop=subprocess.Popen(['systemctl','stop',UNIT])
        os.kill(parent,signal.SIGCONT);frozen=False
        stop.wait(timeout=240)
        if subprocess.run(['systemctl','is-active','--quiet',UNIT]).returncode==0:
            raise RuntimeError('old owner did not stop')
        baseline=stage.parent/'baseline';baseline.mkdir(exist_ok=True)
        state['source_versions']={}
        for name in deploy_files:
            destination=ROOT/'code'/name
            if destination.exists():
                prior=destination.read_bytes()
                evidence=baseline/name
                digest=hashlib.sha256(prior).hexdigest()
                if evidence.exists() and evidence.read_bytes()!=prior:
                    evidence=baseline/(digest+'-'+name)
                if not evidence.exists():
                    with evidence.open('xb') as handle:handle.write(prior)
                state['source_versions'][name]={'before_sha256':digest,'baseline_path':str(evidence)}
            else:state['source_versions'][name]={}
            content=(stage/name).read_bytes()
            staging=destination.with_suffix('.deploying')
            with staging.open('xb') as handle:handle.write(content)
            staging.replace(destination)
            state['source_versions'][name]['after_sha256']=hashlib.sha256(content).hexdigest()
        if args.close_c2_c6:
            sys.path.insert(0,str(ROOT/'code'))
            from paper3_capture_closeout import close
            state['accepted_capture_closeout']=close(stage/'before-closeout')
        archive_markers(state)
        override=Path('/etc/systemd/system')/(UNIT+'.d')/'capture-recovery.conf'
        override.parent.mkdir(exist_ok=True)
        body='[Unit]\nStartLimitIntervalSec=0\n[Service]\nRestart=on-failure\nRestartSec=30\nTimeoutStopSec=1500\n'
        if override.exists():
            if override.read_text()!=body:raise RuntimeError('recovery override differs; preserve it')
        else:override.write_text(body)
        subprocess.run(['systemctl','daemon-reload'],check=True)
        state['state']='deployed';save(state_path,state)
        if args.setup_interactive:
            subprocess.run([sys.executable,str(ROOT/'code/paper3_interactive_setup.py')],check=True,timeout=300)
        if args.initialize_c3_fill:
            subprocess.run([sys.executable,str(ROOT/'code/paper3_c3_success_fill.py'),'--initialize'],check=True,timeout=300,
                           stdout=subprocess.DEVNULL)
        subprocess.run(['systemctl','start',UNIT],check=True,timeout=60)
        state['state']='new_queue_started';save(state_path,state)
        print(json.dumps(state),flush=True)
    except BaseException as error:
        state.update(state='needs_attention',error=str(error));save(state_path,state)
        if args.close_c2_c6 and frozen:
            archive_markers(state)
        raise
    finally:
        if frozen:
            try:os.kill(parent,signal.SIGCONT)
            except ProcessLookupError:pass


if __name__=='__main__':main()
