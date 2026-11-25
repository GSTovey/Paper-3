"""Closing two cohorts must preserve eligible evidence and leave C5 runnable."""
import unittest
from unittest.mock import patch

import paper3_capture_closeout as closeout
import paper3_interactive_campaign as campaign
import paper3_w2_supplement as w2


def task(job, condition, pair=''):
    pair = f'{job}-{pair}'
    return dict(campaign_id=job, condition=condition, pair_id=pair, task_id=pair+'-'+condition,
                permitted_use='sealed_heldout_workload' if job==closeout.C6 else 'dev_train')


def success(planned):
    return dict(planned, eligible=True, pcap_retained=True, end_epoch=100,
                attempt_id=planned['task_id']+'-a01', raw_directory='/fixture')


class CaptureCloseoutTests(unittest.TestCase):
    def test_closed_jobs_are_removed_without_changing_c5_pair_order_or_target(self):
        c5 = [task('c5-workload-train', label, pair)
              for pair in ('first','second') for label in ('top','pure')]
        mixed = [task(closeout.C2, 'pure'), task(closeout.C2, 'top'), *c5[:2],
                 task(closeout.C6, 'top'), task(closeout.C6, 'pure'), *c5[2:]]
        scheduled = {'chicago':mixed}
        entries = [success(row) for row in c5]
        round_ = object.__new__(campaign.InteractiveRound)
        with patch.object(closeout,'decision',return_value={'closed_jobs':[closeout.C2,closeout.C6]}), \
             patch.object(w2,'enabled',return_value=True),patch.object(w2,'ready',return_value=True), \
             patch.object(w2,'augmented_schedules',return_value=scheduled), \
             patch.object(w2,'apply_targets',side_effect=lambda tasks:tasks), \
             patch.object(w2,'effective_records',side_effect=lambda tasks,records:records), \
             patch.object(campaign,'rows',return_value=entries):
            self.assertEqual(closeout.active_formal_tasks(mixed),c5)
            self.assertTrue(round_.all_done(scheduled,'formal'))
            entries.pop()
            self.assertFalse(round_.all_done(scheduled,'formal'))

    def test_c2_keeps_complete_pairs_and_distinguishes_reused_visits(self):
        tasks = [task(closeout.C2, label, pair) for pair in ('reused','partial') for label in ('pure','top')]
        reuse = {t['task_id']:dict(success(t),task_id='original-'+t['task_id']) for t in tasks[:2]}
        with patch.object(closeout,'checked_views',return_value=['valid']*4):
            accepted,_ = closeout.eligible_records(closeout.C2,tasks,[success(tasks[2])],reuse)
        self.assertEqual(set(accepted),set(reuse))
        self.assertEqual(closeout.capture_summary(tasks,accepted),dict(
            planned_tasks=4,accepted_tasks=2,reused_tasks=2,new_tasks=0,missing_tasks=2,complete_pairs=1,planned_pairs=2))
        self.assertTrue(all(r['source_task_id'].startswith('original-') for r in accepted.values()))

    def test_c6_preserves_singletons_for_task_counts_without_calling_them_pairs(self):
        tasks = [task(closeout.C6, label, pair) for pair in ('invalid','valid') for label in ('pure','top')]
        def views(row):
            return ['valid']*4 if row['task_id']!=tasks[1]['task_id'] else None
        with patch.object(closeout,'checked_views',side_effect=views):
            accepted,_ = closeout.eligible_records(closeout.C6,tasks,[success(t) for t in tasks],{})
        self.assertEqual(len(accepted),3)
        self.assertFalse(accepted[tasks[0]['task_id']]['pair_complete'])
        self.assertTrue(accepted[tasks[2]['task_id']]['pair_complete'])

    def test_c5_requalification_does_not_change_or_hide_c2_cohort(self):
        def slot(domain,generation):
            return dict(generation=generation,site_fold=0,
                        target=dict(domain=domain,registered_domain=domain,
                                    site_partition='train',url='https://'+domain+'/'))
        frozen=dict(c2_site_slots={'slot':slot('accepted.example',2)})
        live=dict(slots={'slot':slot('replacement.example',3)})
        tasks=[dict(task(job,'pure'),shared_w2_slot='slot',domain='original.example',workload_type='W2')
               for job in (closeout.C2,'c5-workload-train')]
        original=success(tasks[0])
        with patch.object(w2,'closeout_decision',return_value=frozen),patch.object(w2,'read',return_value=live), \
             patch.object(w2,'config',return_value={}),patch.object(w2,'accepted_c2',return_value=[original]), \
             patch.object(w2,'enabled',return_value=True),patch.object(w2,'ready',return_value=False):
            c2,c5=w2.apply_targets(tasks)
            self.assertEqual(c2['domain'],'accepted.example')
            self.assertEqual(c5['domain'],'replacement.example')
            self.assertEqual(w2.development_records(),{original['attempt_id']:original})


if __name__=='__main__':
    unittest.main()
