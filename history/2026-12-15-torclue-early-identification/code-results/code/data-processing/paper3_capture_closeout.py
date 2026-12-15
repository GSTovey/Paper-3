"""Accept the qualified C2 and C6 data while leaving C5's frozen queue intact."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import time

from paper3_workload_round import V3, SEALED, freeze, record_file_registry, rows

C2 = 'c2-w2-site-coverage'
C6 = 'c6-heldout-workload'
POLICY = V3/'registry/c2_c6_accepted_completion.json'
C2_COHORT = V3/C2/'metadata/accepted_w2_cohort.json'
C6_SEAL = SEALED/'registry/sealed_manifest.json'
FINALIZATION = V3/'registry/collection_finalization.json'
VIEWS = ('pre', 'client_outer', 'vps_ingress', 'vps_egress')
BASIS = 'user_accepted_existing_data'


def decision():
    return json.loads(POLICY.read_text()) if POLICY.exists() else {}


def campaign_complete():
    return FINALIZATION.exists() and json.loads(FINALIZATION.read_text()).get('state') == 'complete'


def closed_jobs():
    return set(decision().get('closed_jobs', ()))


def active_formal_tasks(tasks):
    closed = closed_jobs()
    return [task for task in tasks if task['campaign_id'] not in closed]


def accepted_c2():
    if C2 in closed_jobs():
        return json.loads(C2_COHORT.read_text())['tasks']
    return None


def checked_views(row):
    """Use recorded capture/application QA and check that the four files remain."""
    if not row.get('eligible') or not row.get('pcap_retained'):
        return None
    try:
        raw = Path(row['raw_directory'])
        result = json.loads((raw/'result.json').read_text())
        views = [raw/(name+'.pcap') for name in VIEWS]
        if (result.get('attempt_id') == row['attempt_id'] and result.get('eligible')
                and result.get('pcap_retained') and all(p.is_file() and p.stat().st_size > 24 for p in views)):
            return views
    except FileNotFoundError:
        pass
    return None


def complete_pairs(tasks, accepted):
    observed = defaultdict(set)
    for task in tasks:
        if task['task_id'] in accepted:
            observed[task['pair_id']].add(task['condition'])
    return {pair for pair, conditions in observed.items() if conditions == {'pure', 'top'}}


def capture_summary(tasks, accepted):
    reused = sum(bool(row.get('reused_capture')) for row in accepted.values())
    return dict(planned_tasks=len(tasks), accepted_tasks=len(accepted), reused_tasks=reused,
                new_tasks=len(accepted)-reused, missing_tasks=len(tasks)-len(accepted),
                complete_pairs=len(complete_pairs(tasks, accepted)),
                planned_pairs=len({task['pair_id'] for task in tasks}))


def eligible_records(job, tasks, journal, reuse):
    newest = {}
    for row in journal:
        if row.get('eligible') and row.get('pcap_retained'):
            newest[row['task_id']] = row
    accepted, views = {}, {}
    for task in tasks:
        ident = task['task_id']
        source = (reuse if ident in reuse else newest).get(ident)
        if not source or source.get('condition') != task['condition']:
            continue
        files = checked_views(source)
        if not files:
            continue
        if job == C6 and (task.get('permitted_use') != 'sealed_heldout_workload'
                         or source.get('permitted_use') != 'sealed_heldout_workload'):
            raise RuntimeError('C6 entry has unexpected permitted use')
        accepted[ident] = dict(task, eligible=True, pcap_retained=True, attempt_id=source['attempt_id'],
                               raw_directory=source['raw_directory'], end_epoch=source['end_epoch'],
                               reused_capture=ident in reuse, source_task_id=source['task_id'],
                               source_domain=source.get('domain'))
        views[ident] = files
    pairs = complete_pairs(tasks, accepted)
    # The accepted W2 cohort has two valid filesets for each actual Pure/ToP pair.
    if job == C2:
        accepted = {ident:row for ident,row in accepted.items() if row['pair_id'] in pairs}
    for row in accepted.values():
        row['pair_complete'] = row['pair_id'] in pairs
    return accepted, views


def file_sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def close(baseline, publish=True):
    """Run after capture workers have drained; publish the scheduling decision last."""
    import paper3_w2_supplement as w2
    from paper3_anchor_replacement import phase_progress
    from paper3_region_worker import write_atomic

    if POLICY.exists():
        raise RuntimeError('accepted closure is already published')
    if C6_SEAL.exists() or C2_COHORT.exists():
        raise RuntimeError('an existing cohort or seal needs reconciliation')
    timestamp = time.time()
    all_tasks = {C2:[], C6:[]}
    all_accepted = {C2:{}, C6:{}}
    gaps = {C2:[], C6:[]}
    failures = {C2:Counter(), C6:Counter()}
    reports = {C2:{}, C6:{}}
    regional = []
    for region, scheduled in w2.augmented_schedules().items():
        for job in (C2, C6):
            tasks = w2.apply_targets([task for task in scheduled if task['campaign_id']==job])
            out = V3/'regions'/region/job/'metadata'
            journal = rows(out/'attempts.jsonl')
            reuse = {task['task_id']:row for task in tasks if job==C2 and (row:=w2.reuse_for(task))}
            current = w2.active_records(tasks, journal) if job==C2 else journal
            accepted, views = eligible_records(job, tasks, current, reuse)
            missing = [{k:task.get(k) for k in ('task_id','pair_id','condition','carrier_id','workload_type','region')}
                       for task in tasks if task['task_id'] not in accepted]
            gaps[job].extend(missing)
            failures[job].update(row.get('status') or 'unrecorded' for row in journal if not row.get('eligible'))
            report = capture_summary(tasks, accepted)
            report['planned_reuse'] = len(reuse)
            if job == C6 and publish:
                for ident, row in accepted.items():
                    row['pcaps'] = [{'path':str(path),'sha256':file_sha(path)} for path in views[ident]]
            reports[job][region] = report
            all_tasks[job].extend(tasks)
            all_accepted[job].update(accepted)
            regional.append((out,job,report,missing,list(accepted.values())))
    overall = {}
    for job, tasks in all_tasks.items():
        accepted = all_accepted[job]
        overall[job] = dict(capture_summary(tasks, accepted), regions=reports[job],
                            by_workload={kind:capture_summary(
                                subset, {t['task_id']:accepted[t['task_id']] for t in subset if t['task_id'] in accepted})
                                for kind in sorted({t['workload_type'] for t in tasks})
                                for subset in [[t for t in tasks if t['workload_type']==kind]]},
                            failure_status_counts=dict(failures[job]), unfilled_slots=gaps[job])
    if (overall[C2]['planned_tasks'],overall[C6]['planned_tasks']) != (720,2400):
        raise RuntimeError('unexpected original C2/C6 schedule sizes')
    summary = {job:{k:v for k,v in report.items() if k != 'unfilled_slots'} for job,report in overall.items()}
    if not publish:
        return summary
    anchors = {phase:phase_progress(phase) for phase in ('before','after')}
    state = w2.read(w2.STATE)
    result = dict(state='complete', completion_basis=BASIS, created_epoch=timestamp,
                  closed_jobs=[C2,C6], active_formal_jobs=['c5-workload-train'],
                  reports=overall, manifests={C2:str(C2_COHORT),C6:str(C6_SEAL)}, anchors_at_closure=anchors,
                  c2_site_slots={ident:{k:slot[k] for k in ('target','site_fold','generation')}
                                 for ident,slot in state['slots'].items()},
                  c6_permitted_use='sealed_heldout_workload', c6_model_features_extracted=False)
    freeze(C2_COHORT, dict(created_epoch=timestamp, state='complete', completion_basis=BASIS,
                          permitted_use='dev_train', tasks=list(all_accepted[C2].values()), **overall[C2]))
    freeze(C6_SEAL, dict(created_epoch=timestamp, state='complete', completion_basis=BASIS,
                        permitted_use='sealed_heldout_workload', model_features_extracted=False,
                        attempts=list(all_accepted[C6].values()), file_registry=record_file_registry(), **overall[C6]))
    for out,job,report,missing,accepted in regional:
        status = out/'status.json'
        prior = w2.read(status, {})
        freeze(baseline/(out.parents[1].name+'-'+job+'-status.json'), prior)
        record = dict(report, job=job, region=out.parents[1].name, updated_epoch=timestamp,
                      state='complete', completion_basis=BASIS, collection_batch_closed=True,
                      reason='user accepted the qualified cohort at the collection cutoff',
                      original_planned_success_slots=report['planned_tasks']-report['planned_reuse'],
                      accepted_success_slots=report['new_tasks'], successful_tasks=report['new_tasks'],
                      retained_valid_pcap_files=4*report['new_tasks'], pending_tasks=0,
                      original_uncollected_slots=report['missing_tasks'], unfilled_slots=missing,
                      effective_cohort_tasks=report['accepted_tasks'], effective_cohort_goal=report['planned_tasks'],
                      planned_fresh_success_slots=report['new_tasks'] if job==C2 else None)
        if job != C2:
            record.pop('planned_fresh_success_slots')
        freeze(out/'collection_completion.json', record)
        freeze(out/'eligible_manifest.json', {'tasks':[row for row in accepted if not row['reused_capture']]})
        write_atomic(status, dict(prior, **record, due_retry_tasks=0, deferred_tasks=0,
                                  unattempted_tasks=0, retry_exhausted_tasks=0, next_retry_epoch=None))
    policy_path = V3/'registry/existing_capture_completion.json'
    legacy = w2.read(policy_path)
    freeze(baseline/policy_path.name, legacy)
    legacy.update(C2_scientific_status='complete', C2_completion_basis=BASIS,
                  C2_shared_W2_manifest=str(C2_COHORT), C6_capture_status='complete',
                  C6_sealed_manifest=str(C6_SEAL), C2_C6_acceptance_decision=str(POLICY))
    legacy['C2_pending_requirement'].update(
        capture_execution='complete', accepted_tasks=overall[C2]['accepted_tasks'],
        original_uncollected_slots=overall[C2]['missing_tasks'])
    write_atomic(policy_path, legacy)
    freeze(POLICY, result)
    return summary
