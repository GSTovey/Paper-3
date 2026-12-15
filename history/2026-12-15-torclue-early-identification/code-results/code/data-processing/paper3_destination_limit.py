"""Cross-process New York task admission, including carrier handshakes."""
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import time

ROOT = Path('/mnt/data/zcx/Tor_crawl')
TARGET = '64.176.214.176'


def health_key(task):
    if task.get('destination_id')=='ny_fixed' or task.get('domain')==TARGET or task.get('workload_type')=='W6':
        return 'ny_fixed'
    if task.get('workload_type')=='W7':
        return 'W7:'+task['destination_id']
    return None


def destination_paused(task):
    key='ny_fixed' if uses_new_york(task) else health_key(task)
    path=ROOT/'data/recapture-v3/regions/metadata/destination_health.json'
    if not key or not path.exists():return False
    return json.loads(path.read_text()).get(key,{}).get('paused',False)


def record_destination_outcome(task,row):
    key=health_key(task)
    if not key or task.get('condition')!='top':return
    path=ROOT/'data/recapture-v3/regions/metadata/destination_health.json'
    with (ROOT/'runtime/destination-health.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        data=json.loads(path.read_text()) if path.exists() else {}
        prior=data.get(key,{'consecutive_top_failures':0})
        count=0 if row.get('eligible') else prior['consecutive_top_failures']+1
        data[key]={'consecutive_top_failures':count,'paused':count>=5,
                   'last_attempt_id':row['attempt_id'],'updated_epoch':time.time()}
        temporary=path.with_suffix('.writing')
        temporary.write_text(json.dumps(data,indent=2));temporary.replace(path)


def uses_new_york(task):
    return (task.get('wrapper') in {'shadowtls3', 'vless-reality'}
            or task.get('destination_id') == 'ny_fixed'
            or task.get('domain') == TARGET
            or task.get('workload_type') == 'W6')


@contextmanager
def target_slot(task):
    if not uses_new_york(task):
        yield None
        return
    start = time.time()
    handle = None
    slot = None
    while handle is None:
        for index in range(2):
            candidate = (ROOT / 'runtime' / f'ny-target-slot-{index}.lock').open('a')
            try:
                fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                handle, slot = candidate, index
                break
            except BlockingIOError:
                candidate.close()
        if handle is None:
            time.sleep(.2)
    event_path = ROOT / 'data/recapture-v3/regions/metadata/ny_admission.jsonl'
    try:
        acquired = time.time()
        with event_path.open('a') as events:
            events.write(json.dumps({'event': 'acquired', 'epoch': acquired, 'slot': slot,
                'task_id': task['task_id'], 'region': task.get('region'),
                'wait_seconds': acquired-start, 'limit': 2}) + '\n')
        yield {'slot': slot, 'acquired_epoch': acquired,
               'wait_seconds': acquired-start, 'limit': 2}
    finally:
        with event_path.open('a') as events:
            events.write(json.dumps({'event': 'released', 'epoch': time.time(),
                'slot': slot, 'task_id': task['task_id'], 'region': task.get('region')}) + '\n')
        fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()
