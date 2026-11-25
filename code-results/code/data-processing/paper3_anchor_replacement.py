"""Apply authorized target changes consistently to before/after anchors."""
import json

from paper3_regional_plan import V3


POLICY = V3/'c5-workload-train/registry/anchor_target_replacements.json'
REGIONS = ('chicago', 'tokyo', 'singapore')


def retired_tasks(region, job):
    if job not in ('c5c6-anchor-before', 'c5c6-anchor-after') or not POLICY.exists():
        return set()
    phase = job.rsplit('-', 1)[-1]
    policy = json.loads(POLICY.read_text())
    return set(policy['regions'][region]['original_task_ids'][phase])


def replacement_tasks(region, job):
    phase = job.rsplit('-', 1)[-1]
    policy = json.loads(POLICY.read_text())
    tasks = policy['regions'][region]['replacement_tasks']
    before = sorted((task['wrapper'], task['condition'], task['domain']) for task in tasks['before'])
    after = sorted((task['wrapper'], task['condition'], task['domain']) for task in tasks['after'])
    if before != after:
        raise ValueError('before and after anchors must use matching replacement targets')
    return tasks[phase]


def phase_jobs(phase):
    original = 'c5c6-anchor-'+phase
    return ['c5c6-anchor-target-'+phase, original] if POLICY.exists() else [original]


def phase_progress(phase):
    from paper3_workload_round import rows

    original_job = 'c5c6-anchor-'+phase
    result = {'phase': phase, 'complete': True, 'regions': {}}
    for region in REGIONS:
        out = V3/'regions'/region/original_job
        schedule_path = out/'metadata/schedule.json'
        if not schedule_path.exists():
            result['regions'][region] = {'complete': False, 'successful_tasks': 0, 'goal': 80}
            result['complete'] = False
            continue
        original = json.loads(schedule_path.read_text())
        retired = retired_tasks(region, original_job)
        required = [task for task in original if task['task_id'] not in retired]
        records = rows(out/'metadata/attempts.jsonl')
        if retired:
            job = 'c5c6-anchor-target-'+phase
            required += replacement_tasks(region, job)
            records += rows(V3/'regions'/region/job/'metadata/attempts.jsonl')
        successful = {row['task_id'] for row in records
                      if row.get('eligible') and row.get('pcap_retained', True)}
        count = sum(task['task_id'] in successful for task in required)
        complete = count == len(required)
        result['regions'][region] = {
            'complete': complete, 'successful_tasks': count, 'goal': len(required),
            'retired_original_tasks': len(retired),
        }
        result['complete'] &= complete
    return result
