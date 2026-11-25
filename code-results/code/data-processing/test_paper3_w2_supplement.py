"""Shared W2 qualification, pair accounting and interleaving regressions."""
from collections import Counter
from contextlib import contextmanager
import copy
from pathlib import Path
import unittest
from unittest.mock import patch

import paper3_w2_supplement as w2
import paper3_interactive_workloads as workloads


class SharedW2Tests(unittest.TestCase):
    def test_repeated_destination_connection_errors_replace_target_after_capture_transport_succeeds(self):
        state=self.state()
        task={'task_id':'target-top','domain':'site-0.example','shared_w2_slot':'w2-slot-00'}
        @contextmanager
        def lock():yield state
        with patch.object(w2,'locked_state',lock),patch.object(w2,'choose_target') as replace:
            for attempt in ['a01','a02']:
                w2.record_capture_outcome(task,{'attempt_id':attempt,'eligible':False,'capture_transport_ok':True,
                                               'http':{'error':'peer closed connection'}})
            replace.assert_called_once()

    def test_status_counts_reuse_as_cohort_coverage_and_only_new_captures_as_collection(self):
        tasks=[{'task_id':ident} for ident in ['reuse-pure','reuse-top','fresh-pure','fresh-top']]
        fresh=[{'task_id':task['task_id'],'eligible':True} for task in tasks[2:]]
        reused=[{'task_id':task['task_id'],'eligible':True} for task in tasks[:2]]
        with patch.object(w2,'apply_targets',side_effect=lambda value:value), \
             patch.object(w2,'active_records',side_effect=lambda tasks,records:records), \
             patch.object(w2,'effective_records',return_value=fresh+reused), \
             patch.object(w2,'reuse_for',side_effect=lambda task:task if task['task_id'].startswith('reuse-') else None), \
             patch('paper3_region_worker.status',return_value={}),patch('paper3_region_worker.write_atomic'):
            result=w2.capture_status(None,Path('/capture')/w2.JOB,tasks,fresh,'pending')
        self.assertEqual(result['successful_tasks'],2)
        self.assertEqual(result['planned_success_slots'],2)
        self.assertEqual(result['reused_tasks'],2)
        self.assertEqual(result['effective_cohort_tasks'],4)
        self.assertEqual(result['unattempted_tasks'],0)
        self.assertEqual(result['state'],'complete')

    def test_canonical_identity_keeps_frozen_actual_site_fold(self):
        row={'domain':'alias.example','registered_domain':'alias.example','workload_type':'W1',
             'effective_url':'https://actual.example/','site_fold':0,'sealed':False}
        config={'candidates':[{'domain':'actual.example','site_fold':3,'site_partition':'train'}]}
        with patch.object(w2,'enabled',return_value=True),patch.object(w2,'config',return_value=config), \
             patch.object(workloads,'registered',side_effect=lambda host:host):
            actual=w2.canonical_task_metadata(row)
        self.assertEqual(actual['registered_domain'],'actual.example')
        self.assertEqual(actual['site_fold'],3)
        self.assertEqual(actual['source_domain'],'alias.example')

    def test_alias_to_heldout_or_unregistered_destination_is_not_model_input(self):
        row={'domain':'alias.example','workload_type':'W1','effective_url':'https://heldout.example/',
             'sealed':False,'eligible':True,'pcap_retained':True}
        with patch.object(w2,'enabled',return_value=True),patch.object(w2,'config',return_value={'candidates':[]}), \
             patch.object(workloads,'registered',side_effect=lambda host:host):
            actual=w2.canonical_task_metadata(row)
        self.assertTrue(actual['sealed'])
        self.assertFalse(actual['model_input_eligible'])

    def test_confirmation_alias_to_known_development_stays_sealed_and_audit_only(self):
        row={'domain':'confirmation.example','workload_type':'W1','effective_url':'https://known.example/',
             'sealed':True,'permitted_use':'sealed'}
        config={'candidates':[{'domain':'known.example','site_fold':1,'site_partition':'train'}]}
        with patch.object(w2,'enabled',return_value=True),patch.object(w2,'config',return_value=config), \
             patch.object(workloads,'registered',side_effect=lambda host:host):
            actual=w2.canonical_task_metadata(row)
        self.assertTrue(actual['sealed'])
        self.assertFalse(actual['model_input_eligible'])

    def test_reuse_uses_actual_domain_and_excludes_unregistered_or_heldout_destinations(self):
        first={'task_id':'a','attempt_id':'a','pair_id':'p','carrier_id':'ss','domain':'alias.example',
               'workload_type':'W2','condition':'pure','eligible':True,'pcap_retained':True,
               'start_epoch':10,'end_epoch':11,'http':{'url':'https://actual.example/'}}
        second=dict(first,task_id='b',attempt_id='b',condition='top',start_epoch=12,end_epoch=13)
        history=[first,second]
        path=Path('/capture/history')
        def rows(path):return [] if 'w2-development-fill' in str(path) else history
        with patch.object(w2,'REGIONS',['chicago']),patch.object(Path,'glob',return_value=[path]), \
             patch.object(w2,'rows',side_effect=rows),patch.object(w2,'valid_views',return_value=True), \
             patch.object(workloads,'registered',side_effect=lambda host:host):
            candidates,redirects,_,_=w2.collect_sources({'actual.example':{'site_fold':2}})
            self.assertEqual(candidates[0]['domain'],'actual.example')
            self.assertEqual(redirects,{'alias.example':'actual.example'})
            candidates,_,_,_=w2.collect_sources({'different.example':{'site_fold':0}})
            self.assertEqual(candidates,[])

    def state(self):
        slots={}
        for index in range(60):
            key=f'w2-slot-{index:02d}'
            target={'domain':f'site-{index}.example','registered_domain':f'site-{index}.example',
                    'site_fold':index%5,'site_partition':'dev_v3','url':f'https://site-{index}.example/'}
            slots[key]={'slot_id':key,'site_fold':index%5,'target':target,'original_domain':target['domain'],
                        'generation':1,'qualification':{r:{'passed':True} for r in w2.REGIONS},
                        'claims':{},'capture_rejections':[],'state':'qualifying'}
        return {'slots':slots,'rejections':[]}

    def test_every_site_requires_a_successful_Pure_ToP_application_pair(self):
        state=self.state()
        with patch.object(w2,'enabled',return_value=True),patch.object(w2,'read',return_value=state):
            self.assertTrue(w2.ready())
            state['slots']['w2-slot-00']['qualification']={region:{'passed':False} for region in w2.REGIONS}
            self.assertFalse(w2.ready())
            state['slots']['w2-slot-00']['qualification']['tokyo']['passed']=True
            self.assertTrue(w2.ready())

    def test_two_lanes_do_not_claim_the_same_pending_site(self):
        state=self.state()
        for slot in state['slots'].values():slot['qualification']={}
        @contextmanager
        def lock():yield state
        with patch.object(w2,'locked_state',lock):
            first=w2.claim_site('chicago')
            second=w2.claim_site('tokyo')
        self.assertNotEqual(first['shared_w2_slot'],second['shared_w2_slot'])

    def test_supplement_is_720_paired_visits_with_twenty_sites_per_region_carrier(self):
        state=self.state()
        with patch.object(w2,'read',return_value=state),patch.object(w2,'config',return_value={'reuse_candidates':[]}):
            schedules=w2.build_supplement_schedules()
        self.assertEqual(sum(map(len,schedules.values())),720)
        counts=Counter()
        for region,tasks in schedules.items():
            for index in range(0,len(tasks),2):
                first,second=tasks[index:index+2]
                self.assertEqual(first['pair_id'],second['pair_id'])
                self.assertEqual({first['condition'],second['condition']},{'pure','top'})
                self.assertEqual(first['domain'],second['domain'])
                counts[(region,first['carrier_id'])]+=1
        self.assertTrue(all(value==20 for value in counts.values()))

    def test_overlay_preserves_task_identity_and_frozen_site_fold(self):
        state=self.state();slot=state['slots']['w2-slot-00']
        slot['target']['domain']='replacement.example';slot['target']['registered_domain']='replacement.example'
        slot['target']['url']='https://replacement.example/resources/'
        task={'task_id':'original-top','pair_id':'original-pair','domain':'original.example',
              'workload_type':'W2','campaign_id':'c5-workload-train','workload_options':{}}
        config={'original_domain_to_slot':{'original.example':'w2-slot-00'}}
        with patch.object(w2,'enabled',return_value=True),patch.object(w2,'read',return_value=state), \
             patch.object(w2,'config',return_value=config):
            actual=w2.apply_targets([task])[0]
        self.assertEqual(actual['task_id'],'original-top')
        self.assertEqual(actual['domain'],'replacement.example')
        self.assertEqual(actual['scheduled_domain'],'original.example')
        self.assertEqual(actual['site_fold'],0)
        self.assertEqual(task['domain'],'original.example')

    def pair(self):
        tasks=[{'task_id':label,'shared_w2_slot':'slot','domain':'target.example'} for label in ['pure','top']]
        records=[{'task_id':label,'attempt_id':label+'-a01','condition':label,'pair_id':'pair',
                  'domain':'target.example','eligible':True,'http':{'url':'https://target.example/'},
                  'shared_w2_pair_run':'run-1'} for label in ['pure','top']]
        return tasks,records

    def test_single_success_cannot_complete_a_pair_and_both_are_retried(self):
        tasks,records=self.pair();records[1]['eligible']=False
        with patch.object(w2,'enabled',return_value=True),patch.object(w2,'apply_targets',side_effect=lambda value:value), \
             patch.object(workloads,'same_site_resource',return_value=True):
            current=w2.active_records(tasks,records)
            self.assertFalse(any(row.get('eligible') for row in current))
            records[1]['eligible']=True
            self.assertEqual(len(w2.active_records(tasks,records)),2)
            records[1]['shared_w2_pair_run']='different-run'
            self.assertEqual(w2.active_records(tasks,records),[])

    def test_old_domain_success_is_excluded_after_replacement(self):
        tasks,records=self.pair();records[0]['domain']='retired.example'
        with patch.object(w2,'enabled',return_value=True),patch.object(w2,'apply_targets',side_effect=lambda value:value), \
             patch.object(workloads,'same_site_resource',return_value=True):
            self.assertEqual(w2.active_records(tasks,records),[])

    def test_same_fold_replacement_clears_old_qualification(self):
        state=self.state();slot=state['slots']['w2-slot-00']
        replacement=dict(slot['target'],domain='new.example',registered_domain='new.example')
        with patch.object(w2,'config',return_value={'candidates':[replacement]}):
            self.assertTrue(w2.choose_target(state,slot))
        self.assertEqual(slot['target']['domain'],'new.example')
        self.assertEqual(slot['site_fold'],0)
        self.assertEqual(slot['generation'],2)
        self.assertEqual(slot['qualification'],{})

    def test_transient_transport_failure_is_not_a_site_rejection(self):
        self.assertFalse(w2.application_rejection({'error':'Tor bootstrap timeout'}))
        self.assertTrue(w2.application_rejection({'results':{'top':{'status':403,'application_ok':False}}}))
        self.assertTrue(w2.application_rejection({'registered_domain_ok':False,'application_ok':False}))

    def test_failed_certificate_rotates_to_same_fold_website_excluding_ip_targets(self):
        state=self.state()
        slot=state['slots']['w2-slot-00']
        slot['target']=dict(slot['target'],domain='192.0.2.10',registered_domain='192.0.2.10',url='https://192.0.2.10/')
        slot['qualification']={}
        candidates=[dict(slot['target'],domain='192.0.2.11',registered_domain='192.0.2.11',url='https://192.0.2.11/'),
                    dict(slot['target'],domain='fixture.example',registered_domain='fixture.example',url='https://[2001:db8::11]/'),
                    dict(slot['target'],domain='wrong-fold.example',registered_domain='wrong-fold.example',url='https://wrong-fold.example/',site_fold=1),
                    dict(slot['target'],domain='next.example',registered_domain='next.example',url='https://next.example/')]
        @contextmanager
        def lock():yield state
        with patch.object(w2,'locked_state',lock),patch.object(w2,'config',return_value={'candidates':candidates}):
            w2.record_qualification('chicago',dict(slot['target'],shared_w2_slot=slot['slot_id'],shared_w2_generation=1),
                {'passed':False,'results':{'pure':{'application_ok':False,
                         'error':'SSLError: [SSL: CERTIFICATE_VERIFY_FAILED] self-signed certificate'}}})
        self.assertEqual(slot['target']['domain'],'next.example')
        self.assertEqual(slot['site_fold'],0)
        self.assertEqual(slot['generation'],2)
        self.assertEqual(slot['qualification'],{})
        self.assertEqual(state['rejections'][0]['domain'],'192.0.2.10')

    def test_W2_rejects_redirect_to_another_registered_site(self):
        with patch.object(workloads.original,'execute',return_value={'application_ok':True,'url':'https://sealed.example/'}), \
             patch.object(workloads,'same_site_resource',return_value=False):
            result=workloads.execute(1,'https://source.example/',{'workload':'W2','domain':'source.example'})
        self.assertFalse(result['application_ok'])
        self.assertFalse(result['registered_domain_ok'])

    def test_augmentation_keeps_original_pair_order(self):
        native={region:[{'task_id':f'{region}-{i}-{label}','campaign_id':'native','condition':label}
                        for i in range(3) for label in ['pure','top']] for region in w2.REGIONS}
        extra={region:[{'task_id':f'{region}-extra-{i}-{label}','campaign_id':w2.JOB,'condition':label}
                       for i in range(2) for label in ['pure','top']] for region in w2.REGIONS}
        @contextmanager
        def lock():yield {}
        with patch.object(Path,'exists',return_value=False),patch.object(w2,'locked_state',lock), \
             patch.object(w2,'read',return_value=native),patch.object(w2,'build_supplement_schedules',return_value=extra), \
             patch.object(w2,'freeze'):
            merged=w2.augmented_schedules()
        for region,tasks in merged.items():
            self.assertEqual([task for task in tasks if task['campaign_id']=='native'],native[region])
            self.assertEqual(len(tasks),10)
            for index in range(0,len(tasks),2):
                self.assertEqual({task['condition'] for task in tasks[index:index+2]},{'pure','top'})


if __name__=='__main__':
    unittest.main()
