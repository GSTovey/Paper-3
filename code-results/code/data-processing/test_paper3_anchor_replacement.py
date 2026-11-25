"""Check paired anchor replacement and effective inventory accounting."""
from pathlib import Path
import json
import unittest
from unittest.mock import patch

import paper3_anchor_replacement as anchor
import paper3_capture_inventory as inventory


class AnchorReplacementTests(unittest.TestCase):
    def fixture(self):
        policy={'regions':{}}
        schedules={}
        for region in anchor.REGIONS:
            frame={'original_task_ids':{},'replacement_tasks':{}}
            for phase in ['before','after']:
                tasks=[]
                for site in ['old','keep']:
                    for label in ['pure','top']:
                        tasks.append({'task_id':f'{region}-{phase}-{site}-{label}',
                                      'domain':site+'.example','condition':label,'wrapper':'ss'})
                schedules[(region,phase)]=tasks
                frame['original_task_ids'][phase]=[task['task_id'] for task in tasks[:2]]
                frame['replacement_tasks'][phase]=[
                    {'task_id':f'{region}-{phase}-replacement-{label}',
                     'domain':'usable.example','condition':label,'wrapper':'ss'}
                    for label in ['pure','top']]
            policy['regions'][region]=frame
        return policy,schedules

    def test_old_pure_success_cannot_complete_new_target_pair(self):
        policy,schedules=self.fixture()
        completed_labels=['top']
        def read(path,*args,**kwargs):
            if path==anchor.POLICY:
                return json.dumps(policy)
            region=path.parts[-4]
            phase=path.parts[-3].rsplit('-',1)[-1]
            return json.dumps(schedules[(region,phase)])
        def history(path):
            region=path.parts[-4]
            phase=path.parts[-3].rsplit('-',1)[-1]
            if 'anchor-target-' in str(path):
                ids=[f'{region}-{phase}-replacement-{label}' for label in completed_labels]
            else:
                ids=[f'{region}-{phase}-keep-pure',f'{region}-{phase}-keep-top',
                     f'{region}-{phase}-old-pure']
            return [{'task_id':ident,'eligible':True,'pcap_retained':True} for ident in ids]
        with patch.object(Path,'exists',return_value=True), \
             patch.object(Path,'read_text',read), \
             patch('paper3_workload_round.rows',side_effect=history):
            self.assertFalse(anchor.phase_progress('before')['complete'])
            completed_labels.append('pure')
            progress=anchor.phase_progress('before')
            self.assertTrue(progress['complete'])
            self.assertTrue(all(row['successful_tasks']==4 for row in progress['regions'].values()))

    def test_before_after_replacement_targets_must_match(self):
        policy,_=self.fixture()
        policy['regions']['chicago']['replacement_tasks']['after'][0]['domain']='different.example'
        with patch.object(Path,'read_text',return_value=json.dumps(policy)):
            with self.assertRaisesRegex(ValueError,'matching replacement targets'):
                anchor.replacement_tasks('chicago','c5c6-anchor-target-before')

    def test_retired_success_is_retained_outside_active_formal_anchor_cohort(self):
        root=Path('/capture')
        group=root/'data/recapture-v3/regions/chicago/c5c6-anchor-before'
        schedule=[{'task_id':site+'-'+label,'condition':label,'wrapper':'ss','pair_id':site}
                  for site in ['old','keep'] for label in ['pure','top']]
        records=[{'task_id':ident,'attempt_id':ident+'-a01','eligible':True,'pcap_retained':True,
                  'raw_directory':str(group/'raw'/ident),'condition':'pure','wrapper':'ss'}
                 for ident in ['old-pure','keep-pure']]
        policy={'regions':{'chicago':{'original_task_ids':{'before':['old-pure','old-top']}}}}
        def read(path,default=None):
            if path.name=='anchor_target_replacements.json':return policy
            if path.name=='schedule.json':return schedule
            if path.name=='status.json':return {'planned_success_slots':4}
            return default
        buckets={name:{} for name in ['journal_valid','v3_all_valid','v3_formal','core']}
        with patch.object(inventory,'read_journal',return_value=records), \
             patch.object(inventory,'read_json',side_effect=read), \
             patch.object(inventory,'file_identity',side_effect=lambda path:(str(path),100)):
            result=inventory.journal_group(group,root,buckets,[])
        self.assertEqual(result['valid_four_view_tasks'],1)
        self.assertEqual(result['planned_success_slots'],2)
        self.assertEqual(result['superseded_anchor_successes'],1)
        self.assertEqual(len(buckets['v3_all_valid']),8)
        self.assertEqual(len(buckets['v3_formal']),4)


if __name__=='__main__':
    unittest.main()
