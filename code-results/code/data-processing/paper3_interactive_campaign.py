"""Coordinate C5/C6 prerequisites, randomized pairs and sealed closeout."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

from paper3_workload_round import (
    ROOT,V3,ROUND,SEALED,REGIONS,initialize,freeze,rows,sha,
    successful_w2_sites,select_folds,make_schedules,record_file_registry,w7_candidates,load_pilot_schedules,
)
from paper3_region_worker import write_atomic
from paper3_anchor_replacement import phase_progress,phase_jobs
from paper3_capture_closeout import C6, active_formal_tasks, closed_jobs
import paper3_w2_supplement as shared_w2


class InteractiveRound:
    def __init__(self,campaign):
        self.campaign=campaign
        self.state_path=ROUND/'metadata/status.json'
        self.sites=initialize()
        self.create_candidates()

    def save(self,state,**values):
        value={'state':state,'updated_epoch':time.time(),**values}
        write_atomic(self.state_path,value)
        self.campaign.event({'event':'workload_round_state','state':state,**values})

    def create_candidates(self):
        prior=json.loads((V3/'registry/existing_site_partition.json').read_text())['sites']
        sites=[{'domain':domain,'registered_domain':domain,'site_partition':'confirm_S0'}
               for domain,partition in prior.items() if partition=='confirm_S0']
        accepted=json.loads((V3/'reports/site_prescreen_v3.json').read_text())['accepted_sites']
        sites.extend({'domain':s['domain'],'registered_domain':s['registered_domain'],
                      'site_partition':'confirm_S1'} for s in accepted
                     if s['partition']=='confirm_S1' and all(s['prescreen_top_success'].values()))
        freeze(SEALED/'registry/w7_candidates.json',{'seed':42,'source':'S0 plus shared-success S1',
                                                   'sites':sites})

    def worker(self,region,mode,limit):
        if not self.campaign.ensure_region(region):return 1
        log=ROOT/'logs'/f'c5c6-{region}-{mode}.log'
        command=[sys.executable,str(ROOT/'code/paper3_interactive_worker.py'),
                 '--region',region,'--mode',mode,'--limit',str(limit)]
        with log.open('ab') as handle:
            child=subprocess.Popen(command,stdout=handle,stderr=subprocess.STDOUT)
            with self.campaign.mutex:self.campaign.children[region]=child
            code=child.wait()
            with self.campaign.mutex:
                self.campaign.children.pop(region,None)
                if code not in (0,75):self.campaign.ready_regions.discard(region)
        self.campaign.event({'event':'interactive_worker_ended','mode':mode,'region':region,'returncode':code})
        return code

    def prepare_idle_region(self,region):
        pending=[]
        for path,mode in [(ROUND/'registry/w4m_sites.json','prescreen-w4m'),
                          (SEALED/'registry/w7_sites.json','prescreen-w7'),
                          (ROUND/'registry/w2_sites.json','w2-fill')]:
            if not path.exists():pending.append(mode)
        if not pending:return 75
        path=ROUND/'metadata/idle_preparation_state.json'
        with self.campaign.mutex:
            state=json.loads(path.read_text()) if path.exists() else {}
            index=state.get(region,0)
            mode=pending[index%len(pending)]
            state[region]=index+1
            write_atomic(path,state)
        return self.worker(region,mode,2)

    def prepare_while_busy(self,region,capture_busy):
        idle_rounds=0
        while capture_busy.is_set() and not self.campaign.stop_requested.is_set():
            code=self.prepare_idle_region(region)
            idle_rounds=idle_rounds+1 if code else 0
            if code:
                self.campaign.stop_requested.wait(15 if idle_rounds>=3 else 5)
        return 0

    def phase(self,mode,limit=2):
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            futures={pool.submit(self.worker,region,mode,limit):region for region in REGIONS}
            initial_finished=set()
            results={}
            while futures:
                done,_=concurrent.futures.wait(futures,timeout=5,
                                               return_when=concurrent.futures.FIRST_COMPLETED)
                ended=[]
                for future in done:
                    region=futures.pop(future)
                    code=future.result()
                    initial_finished.add(region)
                    results[region]=code
                    ended.append((region,code))
                spare=(mode=='formal' and len(initial_finished)<len(REGIONS)
                       and not self.campaign.stop_requested.is_set()
                       and (not shared_w2.enabled() or shared_w2.ready()))
                if spare:
                    for region,code in ended:
                        if code==0:
                            futures[pool.submit(self.worker,region,mode,2)]=region
                self.campaign.summary('running')
            if all(code!=0 for code in results.values()):
                self.campaign.stop_requested.wait(60)
            return [results[region] for region in REGIONS]

    def prescreens(self):
        passed={};seen={}
        candidates=w7_candidates()
        revisions={site['registered_domain']:site.get('locator_revision',2) for site in candidates}
        for kind in ['w4m','w7']:
            results=[r for region in REGIONS for r in rows(
                V3/'regions'/region/('interactive-prescreen-'+kind)/'metadata/prescreen.jsonl')]
            historical_attempts=len(results)
            if kind=='w7':
                current={}
                for result in results:
                    key=result['registered_domain']
                    if result.get('passed'):
                        if not current.get(key,{}).get('passed'):current[key]=result
                    elif result.get('locator_revision',1)>=2 and not current.get(key,{}).get('passed'):
                        current[key]=result
                results=list(current.values())
            seen[kind]={r['registered_domain'] for r in results
                        if kind!='w7' or r.get('passed')
                        or r.get('locator_revision',1)>=revisions.get(r['registered_domain'],2)}
            if kind=='w4m':
                from paper3_interactive_workloads import same_site_resource
                for result in results:
                    result['current_protocol_passed']=bool(result.get('passed')) and all(
                        same_site_resource(result['domain'],request['url'])
                        for condition in result.get('results',{}).values() for request in condition.get('requests',[]))
                passed[kind]=[r for r in results if r['current_protocol_passed']]
            else:passed[kind]=[r for r in results if r.get('passed')]
            report={'kind':kind,'attempts':len(results),'passed':len(passed[kind]),
                    'historical_attempts':historical_attempts,
                    'conditions':'both Pure and ToP','model_features_extracted':False,
                    'results':results}
            write_atomic(V3/'reports'/('w4m_prescreen.json' if kind=='w4m' else 'w7_prescreen.json'),report)
        w4_path=ROUND/'registry/w4m_sites.json'
        if not w4_path.exists():
            selected=select_folds(passed['w4m'],20)
            if selected:freeze(w4_path,{'seed':42,'sites':selected,'per_fold':20,
                                       'selection':'frozen WS0 development folds; application prescreen only'})
        w7_path=SEALED/'registry/w7_sites.json'
        if not w7_path.exists() and len(seen['w7'])>=len(candidates):
            selected=sorted(passed['w7'],key=lambda r:r['registered_domain'])
            __import__('random').Random(42).shuffle(selected)
            if len(selected)>=30:
                freeze(w7_path,{'seed':42,'sites':selected[:60],'source':'sealed S0/S1',
                               'unit_policy':'cycle sites to obtain 60 units per carrier'})
        return seen,passed,candidates

    def freeze_w2(self):
        path=ROUND/'registry/w2_sites.json'
        if not path.exists():
            selected=select_folds(successful_w2_sites(),12)
            if not selected:return False
            freeze(path,{'seed':42,'sites':selected,'per_fold':12,
                         'source':'existing W2 successes plus authorized development-fill W2'})
        for region in REGIONS:
            status=V3/'regions'/region/'w2-development-fill/metadata/status.json'
            if status.exists():
                value=json.loads(status.read_text())
                if value.get('state')!='site_quota_satisfied':
                    value.update(state='site_quota_satisfied',selection_registry=str(path),
                        selection_goal='60 sites across five existing folds, 12 per fold',
                        unused_slots='remaining candidate visits were not required after site selection')
                    write_atomic(status,value)
        return True

    def pilot_schedules(self):
        path=ROUND/'registry/pilot_schedules.json'
        if path.exists():return load_pilot_schedules()[0]
        formal=make_schedules()
        pools={kind:[] for kind in ['W2','W4','W6','W7']}
        for tasks in formal.values():
            for task in tasks:
                if task['condition']=='pure':pools[task['workload_type']].append(task)
        pilot={region:[] for region in REGIONS}
        index=0
        for kind in ['W4','W2','W6','W7']:
            carriers=['ss','trojan','vless','vmess','anytls','hysteria2','tuic','hysteria1','shadowtls3','vless-reality']
            if kind=='W2':carriers=carriers[-4:]
            if kind in ['W6','W7']:carriers=['ss','hysteria2']
            for carrier in carriers:
                source=next(task for task in pools[kind] if task['carrier_id']==carrier)
                for repeat in range(5 if kind in ['W6','W7'] else 1):
                    region=REGIONS[index%3];index+=1
                    for condition in ['pure','top']:
                        task=dict(source)
                        job='c6-workload-pilot' if kind in ['W6','W7'] else 'c5-workload-pilot'
                        pair=f'{region}-{job}-{kind}-{carrier}-r{repeat}'
                        task.update(region=region,campaign_id=job,pair_id=pair,task_id=pair+'-'+condition,
                                    condition=condition,repeat=repeat+1,permitted_use='pilot_only')
                        # C6 pilots obey the same quality-only feature policy.
                        if kind in ['W6','W7']:task['permitted_use']='sealed_heldout_workload'
                        pilot[region].append(task)
        freeze(path,pilot)
        return load_pilot_schedules()[0]

    def all_done(self,schedule,mode):
        if mode=='formal' and shared_w2.enabled():
            if not shared_w2.ready():return False
            schedule=shared_w2.augmented_schedules()
        if mode=='formal':
            schedule={region:shared_w2.apply_targets(active_formal_tasks(tasks)) for region,tasks in schedule.items()}
        replacements=load_pilot_schedules()[1] if mode=='pilot' else {}
        for region,tasks in schedule.items():
            got={r['task_id'] for job in {t['campaign_id'] for t in tasks}
                 for r in shared_w2.effective_records([task for task in tasks if task['campaign_id']==job],
                    rows(V3/'regions'/region/job/'metadata/attempts.jsonl')) if r.get('eligible')}
            for original,replacement_pair in replacements.items():
                if set(replacement_pair)<=got:
                    got.add(original)
            if not all(task['task_id'] in got for task in tasks):return False
        return True

    def seal_and_report(self):
        from collections import Counter
        failure=[];retained=[];sealed=[];counts=Counter()
        c6_closed=C6 in closed_jobs()
        for region in REGIONS:
            for job in ['c5-workload-train','c6-heldout-workload']:
                out=V3/'regions'/region/job
                tasks=json.loads((out/'metadata/schedule.json').read_text())
                results=shared_w2.active_records(shared_w2.apply_targets(tasks),rows(out/'metadata/attempts.jsonl'))
                valid={row['task_id']:row for row in results if row.get('eligible')}
                group_retained=[]
                for row in results:
                    key=tuple(row.get(k,'unknown') for k in ['workload_type','carrier_id','region','destination_id','condition'])
                    counts[key+('success' if row.get('eligible') else 'failure',)]+=1
                    if row.get('eligible'):
                        if c6_closed and job==C6:continue
                        if valid[row['task_id']]['attempt_id']!=row['attempt_id']:continue
                        item={key:row.get(key) for key in ['attempt_id','task_id','region','condition','carrier_id',
                              'workload_type','workload_variant','destination_id','permitted_use']}
                        directory=Path(row['raw_directory'])
                        original=json.loads((directory/'result.json').read_text())
                        if not original.get('eligible') or not original.get('pcap_retained'):
                            raise RuntimeError('successful journal row differs from raw result')
                        paths=[directory/(name+'.pcap') for name in ['pre','client_outer','vps_ingress','vps_egress']]
                        if not all(p.exists() and p.stat().st_size>24 for p in paths):
                            raise RuntimeError('successful interactive task missing PCAP')
                        item['pcaps']=[{'path':str(p),'sha256':sha(p)} for p in paths]
                        retained.append(item)
                        group_retained.append(item)
                        if job=='c6-heldout-workload':sealed.append(item)
                    else:
                        failure.append({key:row.get(key) for key in ['attempt_id','region','condition','carrier_id',
                              'workload_type','destination_id','status','errors']})
                if not (c6_closed and job==C6):
                    write_atomic(out/'metadata/eligible_manifest.json',{'tasks':group_retained})
        if not c6_closed:
            freeze(SEALED/'registry/sealed_manifest.json',{'permitted_use':'sealed_heldout_workload',
                   'created_epoch':time.time(),'attempts':sealed,'model_features_extracted':False,
                   'file_registry':record_file_registry()})
        write_atomic(ROUND/'metadata/eligible_manifest.json',{'tasks':[r for r in retained if r['permitted_use']=='dev_train']})
        write_atomic(V3/'reports/c5c6_failure_structure.json',{'failures':failure,
                     'group_by':['workload_type','carrier_id','region','destination_id','condition'],
                     'counts':[{'workload_type':k[0],'carrier_id':k[1],'region':k[2],'destination_id':k[3],
                                'condition':k[4],'outcome':k[5],'attempts':n} for k,n in sorted(counts.items())]})

    def advance(self):
        """Advance one durable phase and return whether it still owns this round."""
        if self.is_complete():return False
        seen,passed,w7_candidates=self.prescreens()
        w4_ready=(ROUND/'registry/w4m_sites.json').exists()
        w7_ready=(SEALED/'registry/w7_sites.json').exists()
        if not w4_ready and len(seen['w4m'])<len(self.sites):
            self.save('prescreen_w4m',passed=len(passed['w4m']))
            self.phase('prescreen-w4m',limit=2)
            return True
        if not w7_ready and len(seen['w7'])<len(w7_candidates):
            self.save('prescreen_w7',passed=len(passed['w7']))
            self.phase('prescreen-w7',limit=2)
            return True
        if not self.freeze_w2():
            self.save('filling_W2_development_sites',successful_sites=len(successful_w2_sites()))
            self.phase('w2-fill',limit=4)
            return True
        if not (w4_ready and w7_ready):
            self.save('site_quota_gap',w4_passed=len(passed['w4m']),w7_passed=len(passed['w7']))
            return False
        pilot=self.pilot_schedules()
        if not self.all_done(pilot,'pilot'):
            self.save('pilot_QA_only')
            self.phase('pilot',limit=4)
            return True
        before=phase_progress('before')
        if not before['complete']:
            self.save('formal_before_anchors',anchor_progress=before)
            for job in phase_jobs('before'):
                if any(self.campaign.due(region,job) for region in REGIONS):
                    self.campaign.phase(job,limit=16,defer_failures=True)
                    break
            else:self.campaign.stop_requested.wait(60)
            return True
        if shared_w2.enabled() and not shared_w2.ready():
            self.save('W2_shared_site_qualification',progress=shared_w2.qualification_progress())
            self.phase('w2-shared-prescreen',limit=2)
            shared_w2.freeze_ready_sites()
            return True
        schedule=json.loads((ROUND/'registry/interleaved_schedules.json').read_text())
        if not self.all_done(schedule,'formal'):
            self.save('formal_interleaved',closed_jobs=sorted(closed_jobs()))
            self.phase('formal',limit=12)
            return True
        after=phase_progress('after')
        if not after['complete']:
            self.save('formal_after_anchors',anchor_progress=after)
            for job in phase_jobs('after'):
                if any(self.campaign.due(region,job) for region in REGIONS):
                    self.campaign.phase(job,limit=16,defer_failures=True)
                    break
            else:self.campaign.stop_requested.wait(60)
            return True
        self.seal_and_report()
        if shared_w2.enabled():shared_w2.finalize()
        self.save('complete',formal_tasks=sum(len(active_formal_tasks(t)) for t in schedule.values()),
                  closed_jobs=sorted(closed_jobs()),
                  model_features_extracted=False)
        return False

    def is_complete(self):
        return self.state_path.exists() and json.loads(self.state_path.read_text()).get('state')=='complete'
