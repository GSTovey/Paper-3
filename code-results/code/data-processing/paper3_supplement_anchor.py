#!/usr/bin/env python3
"""Original SS/Trojan anchors, serialized with all other capture work."""
import argparse
import fcntl
import json
from pathlib import Path
import random
import signal
import subprocess
import time

import paper3_controlled_capture as base
from paper3_supplement_capture import inspect_outer

ROOT = base.ROOT
V3 = ROOT/'data/recapture-v3'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--position', choices=['before', 'after'], required=True)
    args = parser.parse_args()
    args.probe = False
    args.request_timeout = 45
    lock = (ROOT/'runtime/formal-capture.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    out = V3/'anchors'/('c1-'+args.position)
    for folder in ['metadata', 'configs', 'raw', 'logs']:
        (out/folder).mkdir(parents=True, exist_ok=True)
    sites = json.loads((V3/'registry/c1_sites.json').read_text())['anchors']
    rng = random.Random(42)
    tasks = []
    for index, site in enumerate(sites):
        for wrapper in ['ss', 'trojan']:
            conditions = ['pure', 'top']
            rng.shuffle(conditions)
            pair = f'anchor-c1-{args.position}-s{index+1:02d}-{wrapper}'
            for condition in conditions:
                tasks.append({'rank': index+1, 'domain': site, 'wrapper': wrapper,
                              'condition': condition, 'repeat': 1, 'pair_id': pair,
                              'task_id': pair+'-'+condition, 'ordinal': len(tasks)+1,
                              'campaign_id': 'anchor', 'arm_id': None, 'carrier_id': wrapper,
                              'site_partition': 'train', 'workload_type': 'W1', 'session_mode': 'fresh'})
    schedule = out/'metadata/schedule.json'
    if not schedule.exists():
        base.write_new(schedule, tasks)
    elif json.loads(schedule.read_text()) != tasks:
        raise RuntimeError('anchor schedule changed')
    original = ROOT/'data/recapture-v2/d1-formal-20261104'
    for wrapper in ['ss', 'trojan']:
        content = (original/f'configs/{wrapper}.json').read_bytes()
        path = out/f'configs/{wrapper}.json'
        if not path.exists():
            with path.open('xb') as handle:
                handle.write(content)
            path.chmod(0o600)
        elif path.read_bytes() != content:
            raise RuntimeError('anchor configuration changed')
    state = base.server_state()
    manifest = {'created_epoch': time.time(), 'vps_config_sha256': state['config_sha256'],
                'anchor_script_sha256': base.digest(__file__), 'base_script_sha256': base.digest(base.__file__),
                'planned_attempts': 80, 'site_partition': 'train', 'condition_order_seed': 42,
                'client_config_sha256': {w: base.digest(out/f'configs/{w}.json') for w in ['ss', 'trojan']}}
    path = out/'metadata/manifest.json'
    if not path.exists():
        base.write_new(path, manifest)
    else:
        old = json.loads(path.read_text())
        if old['vps_config_sha256'] != state['config_sha256']:
            raise RuntimeError('anchor VPS configuration changed')
        manifest = old
    history = out/'metadata/attempts.jsonl'
    rows = [json.loads(line) for line in history.read_text().splitlines()] if history.exists() else []
    done = {row['task_id'] for row in rows}
    def terminate(signum, frame):
        raise KeyboardInterrupt('termination requested')
    signal.signal(signal.SIGTERM, terminate)
    offloads = base.PhysicalOffloads(out)
    consecutive = 0
    try:
        offloads.disable()
        for task in tasks:
            if task['task_id'] in done:
                continue
            if (out/'STOP').exists():
                break
            retry = 1
            while (out/'raw'/(task['task_id']+f'-a{retry:02d}')).exists():
                retry += 1
            row = base.attempt(out, task, manifest, args, retry)
            if row['eligible']:
                evidence = inspect_outer(Path(row['raw_directory'])/'client_outer.pcap', base.PORTS[task['wrapper']], row)
                base.write_new(Path(row['raw_directory'])/'direction_validation.json', evidence)
            consecutive = 0 if row['capture_transport_ok'] else consecutive+1
            if consecutive >= 3:
                raise RuntimeError('three consecutive anchor capture/transport failures')
        base.journal(out/'metadata/events.jsonl', {'event': 'anchor_finished', 'position': args.position, 'epoch': time.time()})
    finally:
        offloads.restore()


if __name__ == '__main__':
    main()
