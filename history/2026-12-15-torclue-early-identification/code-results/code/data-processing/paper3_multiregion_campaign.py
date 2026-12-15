#!/usr/bin/env python3
"""Three parallel proxy lanes, one shared offload owner and durable stage state."""
import argparse
import concurrent.futures
import fcntl
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import threading
import time

import paper3_controlled_capture as base
from paper3_region_worker import write_atomic
from paper3_regional_plan import ROOT, V3
from paper3_capture_queue import REMAINING_JOBS, BATCH_LIMITS, pending_queue


class Campaign:
    def __init__(self):
        self.directory = V3/'regions'
        (self.directory/'metadata').mkdir(parents=True,exist_ok=True)
        self.nodes = json.loads((V3/'registry/regional_nodes.json').read_text())['proxy_nodes']
        self.children = {}
        self.mutex = threading.Lock()
        self.remote_saved = []
        self.local_saved = None
        self.ready_regions = set()
        self.unavailable_regions = {}
        self.interactive_enabled = (ROOT/'code/paper3_interactive_campaign.py').exists()
        self.c3_count_fill_enabled=(V3/'registry/c3_success_fill_amendment.json').exists()
        self.offload_lease_path = self.directory/'metadata/offload_owner.json'
        if self.offload_lease_path.exists():
            lease=json.loads(self.offload_lease_path.read_text())
            if lease.get('active'):
                self.local_saved=lease.get('local_saved')
                self.remote_saved=[(region,flags) for region,flags in lease.get('remote_saved',[])]
        self.stop_requested = threading.Event()
        self.recovery_path = self.directory/'metadata/scheduler_recovery.json'
        self.recovery = json.loads(self.recovery_path.read_text()) if self.recovery_path.exists() else {}

    def control(self, region, mode, values=None):
        """Bound management calls and try the already deployed alternate SSH port."""
        if region is None:
            return json.loads(subprocess.check_output(
                [sys.executable,'-c',base.OFFLOAD_SCRIPT,'ens21f0',mode,json.dumps(values or {})],
                text=True,timeout=20))
        selection = json.loads((V3/'registry/capture_transport_selection.json').read_text())
        preferred = selection['regions'][region]['selected_port']
        ports = [preferred,2222 if preferred==22 else 22,preferred]
        host = self.nodes[region]['ip']
        for port in ports:
            command = ['ssh','-i',str(ROOT/'configs/ssh/paper3_capture'),'-p',str(port),
                       '-o','BatchMode=yes','-o','ConnectTimeout=8','-o','ServerAliveInterval=10',
                       '-o','ServerAliveCountMax=2','root@'+host,
                       shlex.join(['python3','-c',base.OFFLOAD_SCRIPT,'enp1s0',mode,json.dumps(values or {})])]
            try:
                return json.loads(subprocess.check_output(command,text=True,stderr=subprocess.PIPE,timeout=35))
            except subprocess.CalledProcessError as error:
                if error.returncode!=255:
                    raise
                failure = error.stderr[-300:]
            except subprocess.TimeoutExpired:
                failure = 'management timeout'
        raise RuntimeError('offload control unavailable for '+region+': '+failure)

    def event(self, data):
        with self.mutex:
            base.journal(self.directory/'metadata/campaign_events.jsonl',dict(data,epoch=time.time()))

    def reconcile_stopped_workers(self):
        # The handover has drained old workers. Their last "running" snapshot
        # must not continue to advertise an active visit after their exit.
        for path in self.directory.glob('*/*/metadata/status.json'):
            status=json.loads(path.read_text())
            if status.get('state')=='running':
                status.update(state='pending',last_worker_update_epoch=status.get('updated_epoch'),
                              updated_epoch=time.time(),reason='previous worker exited; remaining slots queued')
                write_atomic(path,status)

    def disable_network_offloads(self):
        before = self.control(None,'inspect')
        if self.local_saved is None:
            self.local_saved = before['before']['flags']
        self.save_offload_lease(True)
        self.control(None,'disable')
        for region in self.nodes:
            self.ensure_region(region)

    def save_offload_lease(self, active):
        with self.mutex:
            write_atomic(self.offload_lease_path,{'active':active,'updated_epoch':time.time(),
                'local_saved':self.local_saved,'remote_saved':list(self.remote_saved)})

    def ensure_region(self, region):
        if region in self.ready_regions:
            return True
        if self.unavailable_regions.get(region,{}).get('retry_after_epoch',0)>time.time():
            return False
        try:
            before = self.control(region,'inspect')
            if not any(saved_region==region for saved_region,_ in self.remote_saved):
                self.remote_saved.append((region,before['before']['flags']))
            self.save_offload_lease(True)
            after = self.control(region,'disable')
            self.event({'event':'regional_offloads_disabled','region':region,'evidence':after})
            self.ready_regions.add(region)
            self.unavailable_regions.pop(region,None)
            return True
        except Exception as error:
            self.unavailable_regions[region] = {'retry_after_epoch':time.time()+60,'reason':str(error)}
            self.event({'event':'regional_control_deferred','region':region,'error':str(error)})
            return False

    def restore_network_offloads(self):
        failed=False
        for region,flags in reversed(self.remote_saved):
            try:
                values = {key:value['value'] for key,value in flags.items() if not value['fixed']}
                result = self.control(region,'restore',values)
                self.event({'event':'regional_offloads_restored','region':region,'evidence':result})
            except Exception as error:
                failed=True
                self.event({'event':'regional_offload_restore_error','region':region,'error':str(error)})
        if self.local_saved is not None:
            self.control(None,'restore',{k:v['value'] for k,v in self.local_saved.items() if not v['fixed']})
        self.save_offload_lease(failed)

    def stop(self, signum=None, frame=None):
        self.stop_requested.set()
        with self.mutex:
            children = list(self.children.values())
        for child in children:
            if child.poll() is None:
                child.send_signal(signal.SIGTERM)

    def due(self, region, job, fresh_only=False):
        if job=='c3-carrier-family' and getattr(self,'c3_count_fill_enabled',False):
            return False
        if job=='c3-success-fill' and not getattr(self,'c3_count_fill_enabled',False):
            return False
        if self.unavailable_regions.get(region,{}).get('retry_after_epoch',0)>time.time():
            return False
        path = self.directory/region/job/'metadata/status.json'
        status = json.loads(path.read_text()) if path.exists() else {}
        if status.get('state')=='complete':
            return False
        cooldown = self.recovery.get(region+'/'+job,{})
        if cooldown.get('retry_after_epoch',0)>time.time():
            return False
        directory = path.parent
        schedule = directory/'schedule.json'
        history = directory/'attempts.jsonl'
        if not schedule.exists() or not history.exists():
            return True
        records = [json.loads(line) for line in history.read_text().splitlines() if line.strip()]
        from paper3_anchor_replacement import retired_tasks
        retired=retired_tasks(region,job)
        tasks=[task for task in json.loads(schedule.read_text()) if task['task_id'] not in retired]
        queue, queue_state = pending_queue(tasks,records,time.time())
        if fresh_only:
            return queue_state['unattempted_tasks']>0
        return bool(queue)

    def job(self, region, job, limit=None, defer_failures=False):
        path = V3/'regions'/region/job/'metadata/status.json'
        if path.exists() and json.loads(path.read_text()).get('state')=='complete':
            return 0
        if self.stop_requested.is_set():
            return 130
        if defer_failures and not self.due(region,job):
            return 0
        if not self.ensure_region(region):
            return 1
        logfile = ROOT/'logs'/f'v3-{region}-{job}.log'
        command = [sys.executable,str(ROOT/'code/paper3_region_worker.py'),'--region',region,'--job',job]
        if path.exists():
            previous = json.loads(path.read_text())
            budget = previous.get('retry_budget') or 3
            if previous.get('state')=='needs_attention':
                budget = min(budget+3,9)
            command += ['--retry-budget',str(budget)]
        if limit:
            command += ['--limit',str(limit)]
        if defer_failures:
            command += ['--defer-failures']
        self.event({'event':'regional_job_started','region':region,'job':job})
        with logfile.open('ab') as handle:
            child = subprocess.Popen(command,stdout=handle,stderr=subprocess.STDOUT)
            with self.mutex:
                self.children[region] = child
            result = child.wait()
            with self.mutex:
                self.children.pop(region,None)
        self.event({'event':'regional_job_ended','region':region,'job':job,'return_code':result})
        if defer_failures:
            with self.mutex:
                if result:
                    # A VPS may have rebooted and reset its NIC flags; inspect
                    # and disable them again before this lane's next attempt.
                    self.ready_regions.discard(region)
                key = region+'/'+job
                failures = self.recovery.get(key,{}).get('consecutive_errors',0)+1 if result else 0
                self.recovery[key] = {'consecutive_errors':failures,
                    'retry_after_epoch':time.time()+min(900,15*2**min(failures,6)) if failures else 0}
                write_atomic(self.recovery_path,self.recovery)
        return result

    def phase(self, job, required=False, limit=None, defer_failures=False, preparation=None):
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            futures={};capture_futures=[]
            capture_busy=threading.Event();capture_busy.set()
            for region in self.nodes:
                fresh_only=job!='c3-success-fill'
                if preparation is not None and not self.due(region,job,fresh_only=fresh_only):
                    futures[region]=pool.submit(preparation.prepare_while_busy,region,capture_busy)
                else:
                    futures[region]=pool.submit(self.job,region,job,limit,defer_failures)
                    capture_futures.append(futures[region])
            while not all(future.done() for future in futures.values()):
                if preparation is not None and all(future.done() for future in capture_futures):
                    capture_busy.clear()
                self.summary('running')
                self.stop_requested.wait(5)
            capture_busy.clear()
            results = {region:future.result() for region,future in futures.items()}
        self.event({'event':'phase_finished','job':job,'regional_return_codes':results})
        if required and any(results.values()):
            raise RuntimeError('required regional readiness phase failed: '+job)
        return results

    def run_remaining(self):
        # Small homogeneous batches keep long sessions from repeatedly blocking
        # C3 drains. A failed region is retried independently on the next round.
        interactive=None
        if self.interactive_enabled:
            from paper3_interactive_campaign import InteractiveRound
            interactive=InteractiveRound(self)
        while not self.stop_requested.is_set():
            quota = V3/'regions/metadata/storage_status.json'
            if quota.exists() and json.loads(quota.read_text()).get('blocked'):
                self.summary('storage_limit_reached')
                return
            if any(self.due(region,'c3-carrier-family',fresh_only=True) for region in self.nodes):
                if interactive is not None:
                    self.phase('c3-carrier-family',limit=BATCH_LIMITS['c3-carrier-family'],defer_failures=True,
                               preparation=interactive)
                    interactive.prescreens()
                else:
                    self.phase('c3-carrier-family',limit=BATCH_LIMITS['c3-carrier-family'],defer_failures=True)
                self.summary('running')
                continue
            if getattr(self,'c3_count_fill_enabled',False) and any(self.due(region,'c3-success-fill') for region in self.nodes):
                self.phase('c3-success-fill',limit=32,defer_failures=True,preparation=interactive)
                from paper3_c3_success_fill import summarize
                summarize()
                if interactive is not None:interactive.prescreens()
                self.summary('running')
                continue
            if self.interactive_enabled:
                if interactive is None:
                    from paper3_interactive_campaign import InteractiveRound
                    interactive=InteractiveRound(self)
                if interactive.advance():
                    self.summary('running')
                    continue
            ran = False
            for job in REMAINING_JOBS:
                if self.stop_requested.is_set():
                    return
                if not any(self.due(region,job) for region in self.nodes):
                    continue
                ran = True
                self.phase(job,limit=BATCH_LIMITS[job],defer_failures=True)
                self.summary('running')
            states = []
            for region in self.nodes:
                for job in REMAINING_JOBS:
                    path = self.directory/region/job/'metadata/status.json'
                    states.append(json.loads(path.read_text()) if path.exists() else {})
            if all(s.get('state') in ['complete','closed_with_success_fill'] for s in states):
                if getattr(self,'c3_count_fill_enabled',False):
                    from paper3_c3_success_fill import summarize
                    if not summarize()['complete']:
                        self.summary('c3_count_fill_gap')
                        self.stop_requested.wait(60)
                        continue
                if interactive is not None and not interactive.is_complete():
                    self.summary('workload_prerequisite_gap')
                    self.stop_requested.wait(60)
                    continue
                self.summary('complete_with_recorded_anchor_deviation')
                return
            if not ran:
                self.summary('waiting_for_retry')
                self.stop_requested.wait(60)

    def merge_prescreen(self):
        destination = V3/'reports/site_prescreen_v3.json'
        if destination.exists():
            return True
        by_region = {}
        for region in self.nodes:
            history = V3/'regions'/region/'c2-new-site-prescreen/metadata/attempts.jsonl'
            if not history.exists():
                return False
            by_site = {}
            for line in history.read_text().splitlines():
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                by_site.setdefault(row['domain'],{})[row['condition']] = row
            by_region[region] = by_site
        partition = json.loads((V3/'registry/site_partition_v3.json').read_text())
        accepted = []
        for site in partition['sites']:
            observations = {region:values.get(site['domain'],{}) for region,values in by_region.items()}
            if not all({'pure','top'}<=obs.keys() and (obs['pure'].get('http') or {}).get('application_ok') for obs in observations.values()):
                continue
            accepted.append(dict(site,prescreen_top_success={region:(obs['top'].get('http') or {}).get('application_ok',False) for region,obs in observations.items()},
                                 html_available=all('html' in (obs['pure'].get('http') or {}).get('content_type','').lower() for obs in observations.values())))
            if len(accepted)==500:
                break
        if len(accepted)<500:
            return False
        report = {'created_epoch':time.time(),'goal_reached':True,'candidate_limit':2000,'pure_success_sites':len(accepted),
                  'rule':'rank-ordered first 500 frozen new registered domains with successful Pure HTTP in all three proxy regions; both labels screened',
                  'regional_results':{region:{'screened_sites':len(values),'pure_success_sites':sum((obs.get('pure',{}).get('http') or {}).get('application_ok',False) for obs in values.values())} for region,values in by_region.items()},
                  'site_registry_sha256':base.digest(V3/'registry/site_partition_v3.json'),
                  'accepted_sites':accepted,'model_analysis':'none; S0/S1 remain sealed'}
        staging = destination.with_name(destination.name+'.writing')
        with staging.open('x') as handle:
            json.dump(report,handle,indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.rename(staging,destination)
        self.event({'event':'global_prescreen_frozen','accepted_sites':500})
        return True

    def prescreen(self):
        if (V3/'reports/site_prescreen_v3.json').exists():
            return
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(self.job,region,'c2-new-site-prescreen') for region in self.nodes]
            while not all(future.done() for future in futures):
                self.merge_prescreen()
                if self.stop_requested.wait(15):
                    break
            for future in futures:
                future.result()
        if not self.merge_prescreen():
            raise RuntimeError('new-site prescreen has fewer than 500 common Pure-success sites')

    def summary(self, state):
        jobs = []
        for path in self.directory.glob('*/*/metadata/status.json'):
            jobs.append(json.loads(path.read_text()))
        result = {'updated_epoch':time.time(),'state':state,'jobs':jobs,
                  'successful_tasks':sum(job.get('successful_tasks',0) for job in jobs),
                  'retained_valid_pcap_files':sum(job.get('retained_valid_pcap_files',0) for job in jobs),
                  'pending_jobs':[{'region':job.get('region'),'job':job.get('job'),'state':job.get('state'),
                                   'pending_tasks':job.get('pending_tasks'),'reason':job.get('reason')}
                                  for job in jobs if job.get('pending_tasks',0)>0 and job.get('state')!='diagnostic_only'],
                  'count_unit':'retained four-view PCAP files; pilot/anchor/formal jobs remain separate'}
        result['scheduler'] = {'policy':'fresh_c3_first_then_homogeneous_bounded_batches',
                               'job_order':list(REMAINING_JOBS),'attempt_limits':BATCH_LIMITS,
                               'completion':'all frozen success slots of all remaining jobs; failures never count',
                               'historical_anchor_shortfall':'preserved as protocol deviation; never reconstructed'}
        with self.mutex:
            result['unavailable_regions'] = dict(self.unavailable_regions)
        write_atomic(self.directory/'metadata/status.json',result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--validation-only',action='store_true')
    args = parser.parse_args()
    from paper3_capture_closeout import campaign_complete
    if campaign_complete():
        print(json.dumps({'state':'complete','reason':'collection accepted and closed'}))
        return
    # A single parent owns shared NIC changes. Per-region workers use separate
    # ports and Tor directories, and never restore another lane's NIC state.
    global_lock = (ROOT/'runtime/formal-capture.lock').open('a')
    fcntl.flock(global_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    campaign = Campaign()
    signal.signal(signal.SIGTERM,campaign.stop)
    signal.signal(signal.SIGINT,campaign.stop)
    campaign.event({'event':'multiregion_campaign_started','validation_only':args.validation_only,'pid':os.getpid()})
    try:
        campaign.reconcile_stopped_workers()
        campaign.disable_network_offloads()
        ready = V3/'regions/metadata/regional_readiness.json'
        resume = (V3/'reports/site_prescreen_v3.json').exists() and ready.exists() and json.loads(ready.read_text()).get('passed')
        if not resume or args.validation_only:
            for job in ['connectivity','workload-transport-validation','paced-streaming-validation','steady-pilot']:
                campaign.phase(job,required=True)
            if args.validation_only:
                campaign.summary('validation_complete')
                return
            for job in ['anchor-before','c1-intervention','anchor-after','cross-region-reference']:
                if campaign.stop_requested.is_set():
                    return
                campaign.phase(job)
            campaign.prescreen()
        else:
            campaign.event({'event':'frozen_remaining_queue_resumed','policy':'fresh_c3_first_then_homogeneous_bounded_batches',
                            'old_missing_before_anchors':'not backfilled'})
        campaign.run_remaining()
    except BaseException as error:
        campaign.event({'event':'campaign_stopped','error':type(error).__name__+': '+str(error)})
        campaign.summary('needs_attention')
        raise
    finally:
        campaign.stop()
        with campaign.mutex:
            children = list(campaign.children.values())
        for child in children:
            try:
                child.wait(timeout=480)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        campaign.restore_network_offloads()


if __name__=='__main__':
    main()
