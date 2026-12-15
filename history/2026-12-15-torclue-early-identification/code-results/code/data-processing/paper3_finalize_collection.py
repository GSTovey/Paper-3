"""Freeze the as-captured dataset after the regional campaign has drained."""
import argparse
from collections import Counter
from contextlib import ExitStack
import datetime
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time
from zoneinfo import ZoneInfo

from paper3_anchor_replacement import phase_jobs, retired_tasks
from paper3_capture_closeout import C2_COHORT, C6_SEAL, FINALIZATION, VIEWS, checked_views, eligible_records
from paper3_capture_handover import UNIT, workers
from paper3_capture_inventory import collect
from paper3_regional_plan import ROOT, V3
from paper3_workload_round import REGIONS, ROUND, rows
import paper3_w2_supplement as w2

C5 = 'c5-workload-train'
C5_MANIFEST = ROUND/'metadata/accepted_capture_manifest.json'
ANCHOR_MANIFEST = ROUND/'metadata/accepted_anchor_manifest.json'
W2_SHARED = w2.DIRECTORY/'metadata/eligible_cohort.json'
BASIS = 'user_accepted_existing_data'


def timestamp(epoch):
    return datetime.datetime.fromtimestamp(epoch, ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds')


def write_new(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
        handle.flush()
        os.fsync(handle.fileno())


def publish_new(path, data):
    if path.exists():
        raise FileExistsError(path)
    stage = path.with_name(path.name+f'.writing-{os.getpid()}')
    write_new(stage, data)
    if path.exists():
        raise FileExistsError(path)
    stage.rename(path)


def stopped():
    parts = subprocess.check_output(['systemctl','show',UNIT,'-p','ActiveState','-p','MainPID'],text=True)
    state = dict(line.split('=',1) for line in parts.splitlines())
    if state != {'ActiveState':'inactive','MainPID':'0'} or workers():
        raise RuntimeError('regional collection must be stopped before publishing the dataset')
    return state


def summarize(records):
    workloads = {}
    for workload in sorted({r['workload_type'] for r in records}):
        part = [r for r in records if r['workload_type']==workload]
        pairs = {r['pair_id'] for r in part if r.get('pair_complete')}
        reused = sum(bool(r.get('reused_capture')) for r in part)
        workloads[workload] = dict(visits=len(part), new_visits=len(part)-reused, reused=reused,
            complete_pairs=len(pairs), regions=dict(Counter(r['region'] for r in part)),
            conditions=dict(Counter(r['condition'] for r in part)),
            carriers=dict(Counter(r['carrier_id'] for r in part)))
    return workloads


def accepted_for(tasks, journal, job):
    eligible, views = eligible_records(job, tasks, journal, {})
    for ident, row in eligible.items():
        row['pcaps'] = [{'view':view,'path':str(path)} for view,path in zip(VIEWS,views[ident])]
    return list(eligible.values())


def new_round():
    accepted, anchors, groups = [], [], {}
    for region, scheduled in w2.augmented_schedules().items():
        out = V3/'regions'/region/C5/'metadata'
        tasks = w2.apply_targets([t for t in scheduled if t['campaign_id']==C5])
        journal = rows(out/'attempts.jsonl')
        cohort = accepted_for(tasks, w2.active_records(tasks,journal), C5)
        accepted.extend(cohort)
        groups[out] = cohort
        for phase in ('before','after'):
            for job in phase_jobs(phase):
                meta = V3/'regions'/region/job/'metadata'
                if not meta.exists():
                    continue
                retired = retired_tasks(region,job)
                register = w2.read(meta/'schedule.json',[])
                tasks = [task for task in register if task['task_id'] not in retired]
                batch = accepted_for(tasks,rows(meta/'attempts.jsonl'),job)
                anchors.extend(dict(row, anchor_phase=phase) for row in batch)
                groups[meta] = batch
    return accepted, anchors, groups


def seal_check():
    c2 = w2.read(C2_COHORT)['tasks']
    if not all(row.get('pair_complete') and checked_views(row) for row in c2):
        raise RuntimeError('C2 acceptance verification failed')
    seal = w2.read(C6_SEAL)
    if seal['permitted_use']!='sealed_heldout_workload' or seal['model_features_extracted'] is not False:
        raise RuntimeError('C6 must remain sealed')
    c6 = seal['attempts']
    for row in c6:
        if row['permitted_use']!='sealed_heldout_workload' or len(row['pcaps'])!=4:
            raise RuntimeError('invalid C6 seal row')
        if not all(len(p['sha256'])==64 and Path(p['path']).stat().st_size>24 for p in row['pcaps']):
            raise RuntimeError('invalid C6 file reference')
    return c2,c6


def final_records(stage):
    drained = w2.read(stage/'drained.json')
    if not drained or drained['after']['MainPID']!='0':
        raise RuntimeError('missing completed drain receipt')
    if FINALIZATION.exists():
        raise RuntimeError('collection finalization already exists')
    with ExitStack() as stack:
        for name in ['formal-capture.lock']+[f'regional-{region}.lock' for region in REGIONS]:
            lock = stack.enter_context((ROOT/'runtime'/name).open('a'))
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        state = stopped()
        c5,anchors,groups = new_round()
        c2,c6 = seal_check()
        inventory = collect(ROOT.parent)
        totals = {job:{'successful_tasks':v['successful_tasks']}
                  for job,v in inventory['totals'].items() if v['successful_tasks']}
        if (totals[C5]['successful_tasks']!=len(c5)
                or totals['c6-heldout-workload']['successful_tasks']!=len(c6)
                or totals['c2-w2-site-coverage']['successful_tasks']!=sum(not r.get('reused_capture') for r in c2)):
            raise RuntimeError('accepted manifests and the independent inventory disagree')
        if sum(v['successful_tasks'] for job,v in totals.items() if job.startswith('c5c6-anchor-'))!=len(anchors):
            raise RuntimeError('anchor ledger and the independent inventory disagree')
        stopped()
        now = time.time()
        anchor_counts = Counter(row['anchor_phase'] for row in anchors)
        manifest = dict(c2_w2=str(C2_COHORT), c5=str(C5_MANIFEST), c6_sealed=str(C6_SEAL),
                        shared_w2=str(W2_SHARED))
        if anchors:
            manifest['c5c6_anchors'] = str(ANCHOR_MANIFEST)
        evidence = stage/'as_captured.json'
        snapshot = dict(
            state='complete', generated_at=timestamp(now), collection_stopped_at=timestamp(drained['stopped_epoch']),
            source=str(evidence), manifests=manifest, archives=inventory['archives'], aggregate=inventory['aggregate'],
            totals=totals, c2_w2=summarize(c2), c5=summarize(c5), c6=summarize(c6),
            regional_anchors=dict(anchor_counts), service=state,
            auxiliary_qualification_visits=sum(g['valid_four_view_tasks'] for g in inventory['groups']
                                               if g['role']=='development_site_qualification'),
            original_source_anchor_visits=sum(g.get('superseded_anchor_successes',0) for g in inventory['groups']))
        for path in (C5_MANIFEST,ANCHOR_MANIFEST,evidence):
            if path.exists():
                raise FileExistsError(path)
        shared = c2+[r for r in c5 if r['workload_type']=='W2']
        if W2_SHARED.exists():
            prior = w2.read(W2_SHARED)['tasks']
            if {r['attempt_id'] for r in prior}!={r['attempt_id'] for r in shared}:
                raise RuntimeError('existing W2 cohort differs from accepted captures')
        previous = stage/'before-closure'
        previous.mkdir()
        publish_new(C5_MANIFEST, dict(created_epoch=now, state='complete', permitted_use='dev_train', tasks=c5))
        if anchors:
            publish_new(ANCHOR_MANIFEST, dict(created_epoch=now, state='complete', tasks=anchors))
        if not W2_SHARED.exists():
            publish_new(W2_SHARED, dict(created_epoch=now,state='complete',tasks=shared))
        for meta, records in groups.items():
            name = meta.parent.parent.name+'-'+meta.parent.name
            path = meta/'status.json'
            if path.exists():
                (previous/(name+'-status.json')).write_bytes(path.read_bytes())
            basis = dict(region=meta.parent.parent.name,job=meta.parent.name,state='complete',
                updated_epoch=now,completion_basis=BASIS,collection_batch_closed=True,pending_tasks=0,
                successful_tasks=len(records),accepted_success_slots=len(records),
                retained_valid_pcap_files=len(records)*4,
                manifest=str(C5_MANIFEST if meta.parent.name==C5 else ANCHOR_MANIFEST))
            completion = meta/'collection_completion.json'
            if not completion.exists():
                publish_new(completion,basis)
            w2.save(path,basis)
        state_paths = [(ROUND/'metadata/status.json', dict(formal_tasks=len(c5), anchors=dict(anchor_counts),
                                                           model_features_extracted=False)),
                       (V3/'regions/metadata/status.json', dict(successful_tasks=sum(v['successful_tasks'] for v in totals.values()),
                            retained_valid_pcap_files=inventory['aggregate']['v3_formal']['pcaps'],pending_jobs=[]))]
        for index,(path,record) in enumerate(state_paths):
            if path.exists():
                (previous/f'campaign-status-{index}.json').write_bytes(path.read_bytes())
            w2.save(path,dict(record,state='complete', updated_epoch=now, completion_basis=BASIS, finalization=str(FINALIZATION)))
        write_new(evidence,snapshot)
        publish_new(FINALIZATION, dict(state='complete', closed_epoch=now, completion_basis=BASIS, **{
            'as_captured':str(evidence),'manifests':manifest,'activities':totals,
            'coordinator':UNIT,'closure_receipt':str(stage/'drained.json')}))
        return snapshot


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage',type=Path,required=True)
    args = parser.parse_args()
    print(json.dumps(final_records(args.stage),ensure_ascii=False),flush=True)
