"""Regression checks for authorized C3 count supplementation and provenance."""
from collections import Counter
import copy
import unittest
from unittest.mock import patch

import paper3_c3_success_fill as fill
import paper3_interactive_workloads as workloads
from paper3_capture_queue import pending_queue


class C3FillTests(unittest.TestCase):
    def fixture(self):
        tasks=[];records=[];development={}
        for index,(domain,partition,label,success) in enumerate([
            ('dev-a.example','train','pure',True),
            ('dev-b.example','train','pure',True),
            ('dev-c.example','cal','top',True),
            ('dev-d.example','cal','top',True),
            ('sealed.example','confirm_S0','pure',False),
            ('blocked.example','cal','top',False),
        ]):
            task={'task_id':'original-'+str(index),'domain':domain,'site_partition':partition,
                  'condition':label,'wrapper':'tuic','carrier_id':'tuic','protocol':'tuic',
                  'pair_id':'original-pair-'+str(index),'workload_type':'W1','repeat':1}
            tasks.append(task)
            records.append(dict(task,attempt_id=task['task_id']+'-a01',eligible=success,
                                pcap_retained=success,http={'url':'https://'+domain}))
            if partition!='confirm_S0':
                development[domain]={'domain':domain,'registered_domain':domain,
                                     'site_partition':partition,'site_fold':index%5}
        return tasks,records,development

    def plan(self):
        tasks,records,development=self.fixture()
        with patch.object(workloads,'same_site_resource',return_value=True):
            result=fill.make_region('chicago',tasks,records,development)
        return tasks,records,development,result

    def test_count_fill_preserves_carrier_condition_totals_and_original_schedule(self):
        tasks,records,development=self.fixture();original=copy.deepcopy(tasks)
        with patch.object(workloads,'same_site_resource',return_value=True):
            frame=fill.make_region('chicago',tasks,records,development)
        actual=Counter(row['condition'] for row in records if row['eligible'])
        actual.update(row['condition'] for row in frame['tasks'])
        self.assertEqual(actual,Counter(row['condition'] for row in tasks))
        self.assertEqual(frame['base_successes']+len(frame['tasks']),frame['goal'])
        self.assertEqual(tasks,original)

    def test_confirmation_gap_keeps_original_tag_and_actual_donor_is_development(self):
        _,_,_,frame=self.plan()
        target=next(task for task in frame['tasks'] if task['original_site_partition']=='confirm_S0')
        self.assertEqual(target['site_partition'],'train')
        self.assertEqual(target['permitted_use'],'dev_train')
        self.assertEqual(target['original_domain'],'sealed.example')
        self.assertNotEqual(target['domain'],target['original_domain'])
        self.assertEqual(target['pairing_status'],'single_condition_count_fill')

    def test_retry_rotates_donor_without_changing_fill_slot_or_label(self):
        _,_,_,frame=self.plan()
        task=frame['tasks'][0]
        failed=dict(task,eligible=False,attempt_id='failed',end_epoch=0,
                    http={'status':403},campaign_id='c3-success-fill')
        policy={'regions':{'chicago':frame}}
        result=fill.assign_donor(task,[failed],policy)
        self.assertNotEqual(result['domain'],task['domain'])
        self.assertEqual(result['task_id'],task['task_id'])
        self.assertEqual(result['condition'],task['condition'])
        self.assertEqual(result['fills_original_task_id'],task['fills_original_task_id'])
        work,_=pending_queue([task],[failed],31)
        self.assertEqual(len(work),1)

    def test_sealed_donors_are_absent_from_frozen_development_pools(self):
        _,_,development,frame=self.plan()
        for pool in frame['donor_pools'].values():
            for donor in pool:
                self.assertIn(donor['domain'],development)
                self.assertIn(donor['site_partition'],['train','cal','dev_v3'])

    def test_plan_is_deterministic(self):
        _,_,_,first=self.plan()
        _,_,_,second=self.plan()
        self.assertEqual(first,second)


if __name__=='__main__':unittest.main()
