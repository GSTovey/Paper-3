"""Check New York admission, pair balance and RSS/keep-alive validation."""
from collections import Counter
import json
import multiprocessing
from pathlib import Path
import time
import threading
import unittest
from unittest.mock import patch

import paper3_destination_limit as limit
import paper3_workload_round as schedule
import paper3_interactive_workloads as workloads


def enter_target(root,queue,index):
    limit.ROOT=Path(root)
    with limit.target_slot({'task_id':str(index),'wrapper':'vless-reality','region':'test'}):
        queue.put(('enter',index,time.monotonic()))
        time.sleep(.15)
        queue.put(('exit',index,time.monotonic()))


class AdmissionTests(unittest.TestCase):
    def test_both_handshake_carriers_and_fixed_workloads_take_slot(self):
        for carrier in ['shadowtls3','vless-reality']:
            self.assertTrue(limit.uses_new_york({'wrapper':carrier,'domain':'public.example'}))
        self.assertTrue(limit.uses_new_york({'wrapper':'ss','workload_type':'W6'}))
        self.assertTrue(limit.uses_new_york({'wrapper':'ss','domain':'64.176.214.176'}))
        self.assertFalse(limit.uses_new_york({'wrapper':'tuic','domain':'public.example'}))

    def test_four_processes_never_exceed_two_admitted_tasks(self):
        root=Path('/mnt/data/zcx/Tor_crawl/reports/interactive-regression')
        (root/'runtime').mkdir(parents=True,exist_ok=True)
        (root/'data/recapture-v3/regions/metadata').mkdir(parents=True,exist_ok=True)
        context=multiprocessing.get_context('fork');queue=context.Queue()
        workers=[context.Process(target=enter_target,args=(str(root),queue,i)) for i in range(4)]
        for worker in workers:worker.start()
        records=[queue.get(timeout=5) for _ in range(8)]
        active=peak=0
        for event,index,epoch in sorted(records,key=lambda r:r[2]):
            active += 1 if event=='enter' else -1
            peak=max(peak,active)
        for worker in workers:
            worker.join(5);self.assertEqual(worker.exitcode,0)
        self.assertEqual(peak,2);self.assertEqual(active,0)

    def test_five_top_failures_pause_destination_across_regions(self):
        import os
        root=Path('/mnt/data/zcx/Tor_crawl/reports/interactive-health-regression')
        (root/'runtime').mkdir(parents=True,exist_ok=True)
        (root/'data/recapture-v3/regions/metadata').mkdir(parents=True,exist_ok=True)
        task={'condition':'top','workload_type':'W7','destination_id':f'site-{os.getpid()}.example','wrapper':'ss'}
        with patch.object(limit,'ROOT',root):
            for index in range(5):
                task['region']=['chicago','tokyo','singapore'][index%3]
                limit.record_destination_outcome(task,{'attempt_id':str(index),'eligible':False})
            self.assertTrue(limit.destination_paused(task))
            limit.record_destination_outcome(task,{'attempt_id':'verified_recovery','eligible':True})
            self.assertFalse(limit.destination_paused(task))


class FeedEndpointCorrectionTests(unittest.TestCase):
    def correction(self, url='https://public-api.wordpress.com/feed?number=3'):
        return {'sites': {'wordpress.com': {
            'original_url': 'https://public-api.wordpress.com/feed', 'url': url,
            'application_qa': {'passed': True, 'end_epoch': 123,
                               'results': {label: {'application_ok': True, 'url': url}
                                           for label in ['pure', 'top']}},
        }}}

    def test_both_labels_use_qualified_url_with_unchanged_poll_parameters(self):
        for label in ['pure', 'top']:
            task = {'workload_type': 'W7', 'registered_domain': 'wordpress.com', 'condition': label}
            spec = {'url': 'https://public-api.wordpress.com/feed', 'seed': 42,
                    'duration_seconds': 90, 'minimum_requests': 8}
            with patch.object(Path, 'exists', return_value=True), patch.object(
                    Path, 'read_text', return_value=json.dumps(self.correction())):
                result = schedule.apply_feed_endpoint_correction(task, spec)
            self.assertEqual(result, dict(spec, url='https://public-api.wordpress.com/feed?number=3'))
            self.assertEqual(spec['url'], 'https://public-api.wordpress.com/feed')
            self.assertEqual(task['application_endpoint_correction']['original_url'], spec['url'])
            self.assertIn('application_endpoint_correction', task['model_feature_exclusions'])

    def test_other_frozen_feed_is_preserved(self):
        task = {'workload_type': 'W7', 'registered_domain': 'wordpress.com'}
        spec = {'url': 'https://wordpress.com/other-feed'}
        with patch.object(Path, 'exists', return_value=True), patch.object(
                Path, 'read_text', return_value=json.dumps(self.correction())):
            self.assertIs(schedule.apply_feed_endpoint_correction(task, spec), spec)
        self.assertNotIn('application_endpoint_correction', task)

    def test_cross_site_or_incomplete_qualification_is_rejected(self):
        task = {'workload_type': 'W7', 'registered_domain': 'wordpress.com'}
        spec = {'url': 'https://public-api.wordpress.com/feed'}
        incomplete = self.correction()
        incomplete['sites']['wordpress.com']['application_qa']['results'].pop('top')
        for correction in [self.correction('https://example.com/feed'), incomplete]:
            with patch.object(Path, 'exists', return_value=True), patch.object(
                    Path, 'read_text', return_value=json.dumps(correction)):
                with self.assertRaises(ValueError):
                    schedule.apply_feed_endpoint_correction(task, spec)


class ScheduleTests(unittest.TestCase):
    def test_formal_spare_lane_continues_pairs_while_other_initial_batches_finish(self):
        from paper3_interactive_campaign import InteractiveRound
        from unittest.mock import MagicMock
        work=InteractiveRound.__new__(InteractiveRound)
        work.campaign=MagicMock();work.campaign.stop_requested=threading.Event()
        lock=threading.Lock();release=threading.Event();spare_seen=threading.Event()
        calls=[];active=Counter();peak=Counter()
        def worker(region,mode,limit):
            with lock:
                calls.append((region,limit));active[region]+=1
                peak[region]=max(peak[region],active[region])
            try:
                if limit==2:
                    spare_seen.set();release.set();time.sleep(.01)
                elif region!='chicago':release.wait(2)
                return 0
            finally:
                with lock:active[region]-=1
        work.worker=worker
        with patch('paper3_interactive_campaign.shared_w2.enabled',return_value=False):
            results=work.phase('formal',limit=12)
        self.assertTrue(spare_seen.is_set())
        self.assertEqual(results,[0,0,0])
        self.assertEqual(peak,Counter({region:1 for region in schedule.REGIONS}))
        self.assertEqual(sum(limit==12 for _,limit in calls),3)

    def test_site_requalification_and_pilot_return_after_their_initial_batches(self):
        from paper3_interactive_campaign import InteractiveRound
        from unittest.mock import MagicMock
        for mode,ready in [('formal',False),('pilot',True)]:
            work=InteractiveRound.__new__(InteractiveRound)
            work.campaign=MagicMock();work.campaign.stop_requested=threading.Event()
            calls=[]
            def worker(region,mode,limit):
                calls.append((region,limit))
                if region!='chicago':time.sleep(.03)
                return 0
            work.worker=worker
            with patch('paper3_interactive_campaign.shared_w2.enabled',return_value=True), \
                 patch('paper3_interactive_campaign.shared_w2.ready',return_value=ready):
                self.assertEqual(work.phase(mode,limit=12),[0,0,0])
            self.assertCountEqual(calls,[(region,12) for region in schedule.REGIONS])

    def test_pilot_replacement_requires_both_successful_conditions(self):
        from paper3_interactive_campaign import InteractiveRound
        source={'task_id':'failed-top','campaign_id':'c5-workload-pilot'}
        pair=[{'task_id':'replacement-'+label,'campaign_id':'c5-pilot-target-replacement'}
              for label in ['pure','top']]
        plan={'chicago':[source]+pair}
        replacements={'failed-top':[task['task_id'] for task in pair]}
        work=InteractiveRound.__new__(InteractiveRound)
        def history(path):
            return [{'task_id':task['task_id'],'eligible':True} for task in successful]
        with patch('paper3_interactive_campaign.load_pilot_schedules',return_value=(plan,replacements)), \
             patch('paper3_interactive_campaign.rows',side_effect=history):
            successful=pair[:1]
            self.assertFalse(work.all_done(plan,'pilot'))
            successful=pair
            self.assertTrue(work.all_done(plan,'pilot'))
            self.assertFalse(work.all_done(plan,'formal'))

    def test_replacement_plan_preserves_pilot_region_carrier_and_workload(self):
        source={'task_id':'failed-top','campaign_id':'c5-workload-pilot','region':'chicago',
                'carrier_id':'tuic','workload_type':'W2'}
        pair=[dict(source,task_id='replacement-'+label,condition=label,domain='usable.example',
                   pair_id='replacement-pair',permitted_use='pilot_only',
                   campaign_id='c5-pilot-target-replacement') for label in ['pure','top']]
        original={'chicago':[source]}
        amendment={'replacements':[{'replaces_task_id':'failed-top','tasks':pair}]}
        def read(path,*args,**kwargs):
            return json.dumps(amendment if path.name=='pilot_target_replacements.json' else original)
        with patch.object(Path,'exists',return_value=True),patch.object(Path,'read_text',read):
            plan,replacements=schedule.load_pilot_schedules()
            self.assertEqual(len(plan['chicago']),3)
            self.assertEqual(replacements,{'failed-top':['replacement-pure','replacement-top']})
            pair[0]['carrier_id']='hysteria1'
            with self.assertRaisesRegex(ValueError,'preserve the pilot condition'):
                schedule.load_pilot_schedules()

    def test_idle_preparation_stops_when_capture_phase_finishes(self):
        from paper3_interactive_campaign import InteractiveRound
        from unittest.mock import MagicMock
        work=InteractiveRound.__new__(InteractiveRound)
        work.campaign=MagicMock();work.campaign.stop_requested=threading.Event()
        busy=threading.Event();busy.set()
        calls=[]
        def prepare(region):
            calls.append(region)
            if len(calls)==3:busy.clear()
            return 0
        work.prepare_idle_region=prepare
        work.prepare_while_busy('chicago',busy)
        self.assertEqual(calls,['chicago']*3)

    def test_4880_tasks_are_complete_adjacent_pairs_and_balanced_by_pair(self):
        fixtures={
            'w4m_sites.json':{'sites':[{'domain':f'w4-{i}.example','registered_domain':f'w4-{i}.example',
                                      'site_fold':i%5,'url':f'https://w4-{i}.example/robots.txt'} for i in range(100)]},
            'w2_sites.json':{'sites':[{'domain':f'w2-{i}.example','registered_domain':f'w2-{i}.example','site_fold':i%5} for i in range(60)]},
            'w7_sites.json':{'sites':[{'domain':f'w7-{i}.example','registered_domain':f'w7-{i}.example',
                                     'site_partition':'confirm_S1','url':f'https://w7-{i}.example/feed'} for i in range(30)]},
        }
        def read(path,*args,**kwargs):return json.dumps(fixtures[path.name])
        with patch.object(Path,'read_text',read),patch.object(schedule,'freeze'):
            result=schedule.make_schedules()
        all_tasks=[task for tasks in result.values() for task in tasks]
        self.assertEqual(len(all_tasks),4880)
        self.assertEqual(Counter(t['workload_type'] for t in all_tasks),{'W4':2000,'W2':480,'W6':1200,'W7':1200})
        counts=Counter()
        for region,tasks in result.items():
            for index in range(0,len(tasks),2):
                a,b=tasks[index:index+2]
                self.assertEqual(a['pair_id'],b['pair_id'])
                self.assertEqual({a['condition'],b['condition']},{'pure','top'})
                self.assertEqual(a['region'],region)
                self.assertEqual(b['region'],region)
                counts[(a['workload_type'],a['carrier_id'],region)]+=1
        for kind in ['W4','W2','W6','W7']:
            for carrier in schedule.BASE+schedule.FAMILY:
                c=[counts[(kind,carrier,r)] for r in schedule.REGIONS]
                self.assertLessEqual(max(c)-min(c),1)


class FeedTests(unittest.TestCase):
    def test_peer_closed_keepalive_connection_retries_get_once(self):
        from unittest.mock import MagicMock
        client=MagicMock()
        response=MagicMock()
        response.status_code=200
        response.url='https://heldout.example/feed'
        response.headers={}
        response.iter_content.return_value=[b'<rss/>']
        response.raw._connection.sock.getsockname.return_value=('127.0.0.1',1234)
        response.__enter__.return_value=response
        client.get.side_effect=[workloads.requests.ConnectionError('peer closed idle socket'),response]
        record,body=workloads.get(client,response.url,131072)
        self.assertEqual(body,b'<rss/>')
        self.assertEqual(record['connection_retry_count'],1)
        self.assertEqual(client.get.call_count,2)

    def test_connection_failure_retry_is_bounded(self):
        from unittest.mock import MagicMock
        client=MagicMock()
        client.get.side_effect=workloads.requests.ConnectionError('unavailable')
        with self.assertRaises(workloads.requests.ConnectionError):
            workloads.get(client,'https://heldout.example/feed',131072)
        self.assertEqual(client.get.call_count,2)

    def test_verified_subdomain_hint_is_checked_without_homepage_discovery(self):
        response={'status':200,'url':'https://status.site.example/history.atom','etag':'x',
                  'last_modified':None,'content_type':'application/atom+xml'}
        with patch.object(workloads.original,'session'), \
             patch.object(workloads.original,'fetch') as home, \
             patch.object(workloads,'get',side_effect=[(response,b'<feed/>'),({'status':304},b'')]), \
             patch.object(workloads,'registered',return_value='site.example'):
            result=workloads.feed_discover(1,{'domain':'site.example','locator_revision':3,
                'feed_urls':['https://status.site.example/history.atom']})
        self.assertTrue(result['application_ok'])
        self.assertEqual(result['discovery_revision'],3)
        home.assert_not_called()

    def test_hint_outside_original_registered_domain_is_excluded(self):
        with patch.object(workloads.original,'session'), \
             patch.object(workloads,'get') as get, \
             patch.object(workloads,'registered',side_effect=lambda host:host):
            result=workloads.feed_discover(1,{'domain':'heldout.example','locator_revision':3,
                'feed_urls':['https://training.example/feed']})
        self.assertFalse(result['application_ok'])
        get.assert_not_called()

    def test_hints_reopen_failed_sites_and_preserve_existing_successes(self):
        from paper3_interactive_campaign import InteractiveRound
        records=[
            {'registered_domain':'retry.example','passed':False,'locator_revision':2},
            {'registered_domain':'success.example','passed':True,'locator_revision':2},
        ]
        candidates=[{'registered_domain':domain,'locator_revision':3}
                    for domain in ['retry.example','success.example']]
        def history(path):
            return records if 'interactive-prescreen-w7' in str(path) else []
        work=InteractiveRound.__new__(InteractiveRound)
        with patch('paper3_interactive_campaign.rows',side_effect=history), \
             patch('paper3_interactive_campaign.w7_candidates',return_value=candidates), \
             patch('paper3_interactive_campaign.write_atomic'), \
             patch.object(Path,'exists',return_value=True):
            seen,passed,_=work.prescreens()
        self.assertEqual(seen['w7'],{'success.example'})
        self.assertEqual(len(passed['w7']),1)

    def test_hints_only_annotate_existing_heldout_candidates(self):
        sites={'sites':[{'domain':'heldout.example','registered_domain':'heldout.example',
                         'site_partition':'confirm_S0'}]}
        hints={'sites':{'heldout.example':{'urls':['https://heldout.example/feed']},
                        'training.example':{'urls':['https://training.example/feed']}}}
        def read(path,*args,**kwargs):
            return json.dumps(hints if path.name=='w7_feed_hints.json' else sites)
        with patch.object(Path,'exists',return_value=True),patch.object(Path,'read_text',read):
            result=schedule.w7_candidates()
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['site_partition'],'confirm_S0')
        self.assertEqual(result[0]['locator_revision'],3)
        self.assertEqual(result[0]['feed_urls'],['https://heldout.example/feed'])

    def test_feed_locator_reads_footer_and_blog_advertisements(self):
        parser=workloads.FeedLinks()
        parser.feed('<a href="/rss">RSS</a><a href="/blog/">Blog</a>'
                    '<link rel="alternate" href="/feed.xml" title="RSS">')
        self.assertEqual(parser.links,['/rss','/blog/','/feed.xml'])

    def test_large_homepage_prefix_can_advertise_a_small_valid_feed(self):
        body=b'<link rel="alternate" type="application/rss+xml" href="/published.rss">'
        response={'status':200,'url':'https://site.example/published.rss','etag':'x',
                  'last_modified':None,'content_type':'application/rss+xml'}
        with patch.object(workloads.original,'session'), \
             patch.object(workloads.original,'fetch',return_value=({'url':'https://site.example','body_capped':True},body)), \
             patch.object(workloads,'get',side_effect=[(response,b'<rss><channel/></rss>'),({'status':304},b'')]), \
             patch.object(workloads,'registered',side_effect=lambda host:host):
            result=workloads.feed_discover(1,{'domain':'site.example'})
        self.assertTrue(result['application_ok'])
        self.assertEqual(result['discovery_revision'],2)

    def test_larger_discovery_buffer_does_not_relax_feed_size_limit(self):
        response={'status':200,'url':'https://site.example/feed','etag':None,
                  'last_modified':None,'content_type':'application/rss+xml'}
        body=b'<rss><channel>'+b'x'*131072+b'</channel></rss>'
        with patch.object(workloads.original,'session'), \
             patch.object(workloads.original,'fetch',return_value=({'url':'https://site.example'},b'')), \
             patch.object(workloads,'get',side_effect=lambda *a,**k:(response,body)), \
             patch.object(workloads,'registered',side_effect=lambda host:host):
            result=workloads.feed_discover(1,{'domain':'site.example'})
        self.assertFalse(result['application_ok'])

    def test_training_resource_cannot_redirect_to_a_different_registered_site(self):
        def canonical(host):
            return host.removeprefix('www.')
        with patch.object(workloads,'registered',side_effect=canonical):
            self.assertTrue(workloads.same_site_resource('wp.com','https://www.wp.com/robots.txt'))
            self.assertFalse(workloads.same_site_resource('wp.com','https://wordpress.com/robots.txt'))
    def test_polling_keeps_full_session_and_accepts_conditional_not_modified(self):
        clock=[0.]
        def sleep(seconds):clock[0]+=seconds
        responses=iter([
            ({'status':200,'etag':'x','last_modified':None,'connection_local':['127.0.0.1',1]},b'<rss/>'),
            ({'status':304,'etag':'x','last_modified':None,'connection_local':['127.0.0.1',1]},b''),
        ])
        with patch.object(workloads.original,'session'),patch.object(workloads,'get',side_effect=lambda *a,**k:next(responses)), \
             patch.object(workloads.time,'monotonic',side_effect=lambda:clock[0]),patch.object(workloads.time,'sleep',side_effect=sleep):
            result=workloads.feed_poll(1,{'seed':42,'duration_seconds':9,'minimum_requests':2,'url':'https://feed.example/rss'})
        self.assertTrue(result['application_ok'])
        self.assertTrue(result['conditional_support'])
        self.assertGreaterEqual(result['session_duration_seconds'],9)

    def test_only_well_formed_feed_roots_pass(self):
        self.assertTrue(workloads.valid_feed(b'<rss><channel/></rss>'))
        self.assertTrue(workloads.valid_feed(b'<feed xmlns="http://www.w3.org/2005/Atom"/>'))
        self.assertFalse(workloads.valid_feed(b'<html>challenge</html>'))
        self.assertFalse(workloads.valid_feed(b'<rss>truncated'))

    def test_reuse_evidence_cannot_be_inferred_when_socket_metadata_is_absent(self):
        records=[{'connection_local':None}]*4
        self.assertEqual(workloads.connection_stats(records)['keepalive_reuse_rate'],0)
        records=[{'connection_local':['127.0.0.1',10]}]*4
        self.assertEqual(workloads.connection_stats(records)['keepalive_reuse_rate'],1)


if __name__=='__main__':unittest.main()
