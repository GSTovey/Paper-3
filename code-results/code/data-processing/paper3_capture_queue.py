"""Resumable capture ordering and retry delays; never changes frozen task slots."""
from collections import Counter

REMAINING_JOBS = (
    'c3-carrier-family', 'c2-workload-stress', 'c4-steady-session',
    'c1-intervention', 'cross-region-reference', 'c2-pure-w1',
)
BATCH_LIMITS = {
    'c3-carrier-family': 32, 'c2-workload-stress': 12,
    'c3-success-fill': 32,
    'c4-steady-session': 2, 'c1-intervention': 4,
    'cross-region-reference': 4, 'c2-pure-w1': 8,
}


def retry_delay(row):
    """Separate site rejection from transient capture/control failures."""
    if row.get('campaign_id')=='c3-success-fill':
        return 30
    if row.get('shared_w2_slot') and row.get('status')!='capture_or_transport_failed':
        return 30
    if row.get('status') == 'capture_or_transport_failed':
        return 300
    status = (row.get('http') or {}).get('status')
    if status in (403, 405):
        return 6 * 3600
    if status in (404, 410):
        return 24 * 3600
    return 1800


def pending_queue(tasks, records, now, max_attempts=9):
    """New slots first, then due retries; preserve frozen order in each group."""
    latest = {}
    successful = set()
    attempts=Counter(row.get('task_id') for row in records)
    for row in records:
        ident = row.get('task_id')
        if not ident:
            continue
        latest[ident] = row
        if row.get('eligible'):
            successful.add(ident)
    fresh, retry, deferred = [], [], []
    exhausted=0
    for task in tasks:
        ident = task['task_id']
        if ident in successful:
            continue
        if attempts[ident]>=max_attempts:
            exhausted+=1
            continue
        row = latest.get(ident)
        if row is None:
            fresh.append(task)
            continue
        due = row.get('end_epoch', row.get('start_epoch', 0)) + retry_delay(row)
        if due <= now:
            retry.append(task)
        else:
            deferred.append(due)
    return fresh + retry, {
        'unattempted_tasks': len(fresh), 'due_retry_tasks': len(retry),
        'deferred_tasks': len(deferred),
        'retry_exhausted_tasks':exhausted,'max_attempts_per_slot':max_attempts,
        'next_retry_epoch': min(deferred) if deferred else None,
    }
