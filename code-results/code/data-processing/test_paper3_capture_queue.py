"""Regression checks for resumable queues and bounded PCAP transfers."""
import ast
import fcntl
from contextlib import contextmanager
import io
import json
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from paper3_capture_queue import pending_queue, retry_delay
import paper3_multiregion_campaign as campaign
import paper3_regional_capture as capture


class QueueTests(unittest.TestCase):
    def test_fresh_slots_precede_due_retries_without_changing_schedule(self):
        tasks=[{'task_id':str(i),'ordinal':i} for i in range(5)]
        records=[{'task_id':'0','eligible':False,'status':'capture_or_transport_failed','end_epoch':0},
                 {'task_id':'1','eligible':True},
                 {'task_id':'3','eligible':False,'status':'http_unsuccessful','http':{'status':403},'end_epoch':9900}]
        original=json.dumps(tasks)
        work,state=pending_queue(tasks,records,10000)
        self.assertEqual([x['task_id'] for x in work],['2','4','0'])
        self.assertEqual(state['deferred_tasks'],1)
        self.assertEqual(json.dumps(tasks),original)

    def test_later_failure_does_not_recollect_already_successful_slot(self):
        work,state=pending_queue([{'task_id':'a'}],[{'task_id':'a','eligible':True},
            {'task_id':'a','eligible':False,'end_epoch':0}],100000)
        self.assertEqual(work,[])
        self.assertEqual(state['deferred_tasks'],0)

    def test_original_nine_attempt_limit_applies_to_cooled_down_failures(self):
        tasks=[{'task_id':'blocked'},{'task_id':'fresh'}]
        records=[{'task_id':'blocked','eligible':False,'end_epoch':0,'http':{'status':403}} for _ in range(30)]
        work,state=pending_queue(tasks,records,1000000)
        self.assertEqual([row['task_id'] for row in work],['fresh'])
        self.assertEqual(state['retry_exhausted_tasks'],1)
        self.assertEqual(state['max_attempts_per_slot'],9)

    def test_access_rejection_gets_longer_delay_than_transport_failure(self):
        self.assertEqual(retry_delay({'http':{'status':403}}),21600)
        self.assertEqual(retry_delay({'status':'capture_or_transport_failed'}),300)


class SchedulerTests(unittest.TestCase):
    def test_user_accepted_completion_is_skipped_by_scheduler(self):
        c=self.make_campaign()
        completion={'state':'complete','completion_basis':'user_accepted_existing_data',
                    'successful_tasks':152,'accepted_success_slots':152,'original_uncollected_slots':48}
        with patch.object(Path,'exists',return_value=True), \
             patch.object(Path,'read_text',return_value=json.dumps(completion)), \
             patch.object(campaign.subprocess,'Popen') as spawn:
            self.assertFalse(c.due('singapore','c4-steady-session'))
            self.assertEqual(c.job('singapore','c4-steady-session'),0)
        spawn.assert_not_called()

    def test_direct_worker_respects_user_accepted_completion(self):
        import paper3_region_worker as worker
        completion={'state':'complete','completion_basis':'user_accepted_existing_data',
                    'successful_tasks':1438,'accepted_success_slots':1438}
        with patch('sys.argv',['worker','--region','tokyo','--job','c1-intervention']), \
             patch.object(Path,'exists',return_value=True), \
             patch.object(Path,'read_text',return_value=json.dumps(completion)), \
             patch.object(worker,'prepare') as prepare, \
             patch('builtins.print'):
            worker.main()
        prepare.assert_not_called()

    def test_frozen_old_batch_is_skipped_while_research_supplement_is_pending(self):
        import paper3_region_worker as worker
        completion={'state':'complete','completion_basis':'existing_batch_accepted_after_research_review',
                    'collection_batch_closed':True,'research_status':'W2_targeted_capture_required'}
        with patch('sys.argv',['worker','--region','tokyo','--job','c2-workload-stress']), \
             patch.object(Path,'exists',return_value=True), \
             patch.object(Path,'read_text',return_value=json.dumps(completion)), \
             patch.object(worker,'prepare') as prepare, \
             patch('builtins.print'):
            worker.main()
        prepare.assert_not_called()

    def make_campaign(self):
        c=campaign.Campaign.__new__(campaign.Campaign)
        c.directory=Path('/unused/regions');c.nodes={'tokyo':{},'singapore':{},'chicago':{}}
        c.children={};c.mutex=threading.Lock();c.stop_requested=threading.Event()
        c.recovery={};c.recovery_path=Path('/unused/recovery.json');c.event=MagicMock()
        c.ready_regions=set(c.nodes);c.unavailable_regions={}
        c.interactive_enabled=False
        return c

    def test_batch_command_handles_missing_running_retry_budget(self):
        c=self.make_campaign();c.due=MagicMock(return_value=True)
        child=MagicMock();child.wait.return_value=0
        with patch.object(Path,'exists',return_value=True), \
             patch.object(Path,'read_text',return_value=json.dumps({'state':'needs_attention','retry_budget':None})), \
             patch.object(Path,'open',return_value=MagicMock()), \
             patch.object(campaign.subprocess,'Popen',return_value=child) as spawn, \
             patch.object(campaign,'write_atomic'):
            c.job('tokyo','c3-carrier-family',32,True)
        command=spawn.call_args.args[0]
        self.assertIn('--defer-failures',command)
        self.assertEqual(command[command.index('--limit')+1],'32')
        self.assertEqual(command[command.index('--retry-budget')+1],'6')

    def test_site_failures_are_not_reported_as_completed_stage(self):
        c=self.make_campaign();c.due=MagicMock(return_value=False);c.summary=MagicMock()
        pending=json.dumps({'state':'pending','successful_tasks':0,'planned_success_slots':2})
        with patch.object(Path,'exists',return_value=True), \
             patch.object(Path,'read_text',return_value=pending), \
             patch.object(c.stop_requested,'wait',side_effect=lambda _:c.stop_requested.set()):
            c.run_remaining()
        c.summary.assert_called_once_with('waiting_for_retry')

    def test_offline_region_does_not_disable_healthy_region(self):
        c=self.make_campaign();c.ready_regions={'tokyo'};c.remote_saved=[]
        c.control=MagicMock(side_effect=RuntimeError('SSH timeout'))
        self.assertFalse(c.ensure_region('singapore'))
        self.assertTrue(c.ensure_region('tokyo'))
        self.assertIn('singapore',c.unavailable_regions)

    def test_worker_failure_requires_nic_recheck_before_recovery(self):
        c=self.make_campaign();c.due=MagicMock(return_value=True)
        child=MagicMock();child.wait.return_value=1
        with patch.object(Path,'exists',return_value=False), \
             patch.object(Path,'open',return_value=MagicMock()), \
             patch.object(campaign.subprocess,'Popen',return_value=child), \
             patch.object(campaign,'write_atomic'):
            c.job('tokyo','c3-carrier-family',32,True)
        self.assertNotIn('tokyo',c.ready_regions)
        self.assertIn('singapore',c.ready_regions)
        self.assertGreater(c.recovery['tokyo/c3-carrier-family']['retry_after_epoch'],time.time())

    def test_restart_reconciles_running_snapshot_without_changing_success_count(self):
        c=self.make_campaign();path=MagicMock()
        path.read_text.return_value=json.dumps({'state':'running','successful_tasks':17,'updated_epoch':1})
        with patch.object(Path,'glob',return_value=[path]),patch.object(campaign,'write_atomic') as save:
            c.reconcile_stopped_workers()
        result=save.call_args.args[1]
        self.assertEqual(result['state'],'pending')
        self.assertEqual(result['successful_tasks'],17)
        self.assertEqual(result['last_worker_update_epoch'],1)

    def test_new_c3_slots_take_priority_over_long_workloads(self):
        c=self.make_campaign()
        c.due=MagicMock(side_effect=lambda region,job,fresh_only=False:job=='c3-carrier-family' and fresh_only)
        c.phase=MagicMock(side_effect=lambda *args,**kwargs:c.stop_requested.set())
        c.summary=MagicMock()
        with patch.object(Path,'exists',return_value=False):
            c.run_remaining()
        c.phase.assert_called_once_with('c3-carrier-family',limit=32,defer_failures=True)

    def test_incomplete_new_workload_round_prevents_global_completion(self):
        import paper3_interactive_campaign as interactive
        c=self.make_campaign();c.interactive_enabled=True
        c.due=MagicMock(return_value=False);c.summary=MagicMock()
        work=MagicMock();work.advance.return_value=False;work.is_complete.return_value=False
        with patch.object(interactive,'InteractiveRound',return_value=work), \
             patch.object(Path,'exists',return_value=True), \
             patch.object(Path,'read_text',return_value=json.dumps({'state':'complete'})), \
             patch.object(c.stop_requested,'wait',side_effect=lambda _:c.stop_requested.set()):
            c.run_remaining()
        c.summary.assert_called_once_with('workload_prerequisite_gap')

    def test_c3_fill_retries_keep_their_capture_lane_after_first_pass(self):
        c=self.make_campaign();c.summary=MagicMock()
        c.due=MagicMock(side_effect=lambda region,job,fresh_only=False:not fresh_only)
        c.job=MagicMock(return_value=0)
        preparation=MagicMock()
        c.phase('c3-success-fill',limit=32,defer_failures=True,preparation=preparation)
        self.assertEqual(c.job.call_count,3)
        preparation.prepare_while_busy.assert_not_called()


class GroupedDrainTests(unittest.TestCase):
    def test_remote_stop_command_is_sent_once(self):
        cap=capture.Capture.__new__(capture.Capture)
        cap.closed=False;cap.stop_requested=False;cap.stop_request_error=False
        cap.is_remote=True;cap.p=MagicMock();cap.p.poll.return_value=None
        cap.p.stdin=io.BytesIO()
        with patch.object(capture,'CANCELLED',False):
            cap.request_stop();cap.request_stop()
        self.assertEqual(cap.p.stdin.getvalue(),b'STOP\n')

    def test_both_views_share_one_window_after_collection_stops(self):
        operations=[];inside=threading.Event()
        @contextmanager
        def transfer_window(exclusive=False):
            self.assertTrue(exclusive)
            operations.append('window-enter');inside.set()
            try:yield
            finally:inside.clear();operations.append('window-exit')
        captures=[]
        for name,remote in [('pre',False),('client_outer',False),('vps_ingress',True),('vps_egress',True)]:
            cap=MagicMock();cap.is_remote=remote
            cap.request_stop.side_effect=lambda name=name:operations.append('stop-'+name)
            def drain(drain_lock_held=False,name=name,remote=remote):
                if remote:
                    self.assertTrue(drain_lock_held)
                    self.assertTrue(inside.is_set())
                operations.append('close-'+name)
            cap.stop.side_effect=drain;captures.append(cap)
        with patch.object(capture,'CANCELLED',False),patch.object(capture,'network_io',side_effect=transfer_window) as windows:
            capture.stop_captures(captures)
        self.assertEqual(windows.call_count,1)
        self.assertEqual(operations[:4],['stop-pre','stop-client_outer','stop-vps_ingress','stop-vps_egress'])
        self.assertEqual(operations[4],'window-enter')
        self.assertEqual(operations[-1],'window-exit')
        self.assertCountEqual(operations[5:-1],['close-pre','close-client_outer','close-vps_ingress','close-vps_egress'])

    def test_cancelled_capture_closes_without_waiting_for_transfer(self):
        captures=[MagicMock(is_remote=True),MagicMock(is_remote=True)]
        with patch.object(capture,'CANCELLED',True),patch.object(capture,'network_io') as windows:
            capture.stop_captures(captures)
        windows.assert_not_called()
        for cap in captures:cap.stop.assert_called_once_with()


class NetworkAdmissionTests(unittest.TestCase):
    def test_drain_and_other_regions_applications_can_progress_together(self):
        root=Path('/mnt/data/zcx/Tor_crawl/reports/scheduler-regression')
        (root/'runtime').mkdir(parents=True,exist_ok=True)
        errors=[];release=threading.Event();drain_entered=threading.Event();reader_entered=threading.Event()
        def drain():
            try:
                with capture.network_io(exclusive=True):
                    drain_entered.set();release.wait(3)
            except Exception as error:errors.append(error)
        def reader():
            try:
                with capture.network_io():reader_entered.set()
            except Exception as error:errors.append(error)
        with patch.object(capture,'ROOT',root):
            try:
                with capture.network_io():
                    writer=threading.Thread(target=drain);writer.start()
                    self.assertTrue(drain_entered.wait(2),'application blocked the drain')
                late=threading.Thread(target=reader);late.start()
                self.assertTrue(reader_entered.wait(2),'drain blocked the next application')
            finally:
                release.set();writer.join(3)
                if 'late' in locals():late.join(3)
        self.assertFalse(writer.is_alive() or late.is_alive())
        self.assertEqual(errors,[])

    def test_only_one_paired_drain_can_enter_at_a_time(self):
        root=Path('/mnt/data/zcx/Tor_crawl/reports/scheduler-regression')
        (root/'runtime').mkdir(parents=True,exist_ok=True)
        entered=threading.Event();started=threading.Event()
        def second_drain():
            started.set()
            with capture.network_io(exclusive=True):entered.set()
        with patch.object(capture,'ROOT',root):
            with capture.network_io(exclusive=True):
                second=threading.Thread(target=second_drain);second.start()
                self.assertTrue(started.wait(2))
                self.assertFalse(entered.wait(.05))
            self.assertTrue(entered.wait(2));second.join(2)
        self.assertFalse(second.is_alive())

    def test_remote_pacing_preserves_every_byte_and_obeys_backpressure(self):
        function=next(node for node in ast.parse(capture.REMOTE_CAPTURE).body
                      if isinstance(node,ast.FunctionDef) and node.name=='drain_buffer')
        for stalled_write in [0,.5]:
            clock=[0.0]
            timer=MagicMock()
            timer.monotonic.side_effect=lambda:clock[0]
            def sleep(seconds):clock[0]+=seconds
            timer.sleep.side_effect=sleep
            class Output(io.BytesIO):
                def write(self,data):
                    clock[0]+=stalled_write
                    return super().write(data)
            scope={'time':timer}
            exec(compile(ast.Module(body=[function],type_ignores=[]),'remote-drain-test','exec'),scope)
            chunks=[b'a'*20000,b'b'*50000,b'\x00\x01\xff']
            output=Output()
            scope['drain_buffer'](chunks,output,capture.DRAIN_BYTES_PER_SECOND_PER_VIEW)
            self.assertEqual(output.getvalue(),b''.join(chunks))
            blocks=sum((len(chunk)+16383)//16384 for chunk in chunks)
            expected=sum(map(len,chunks))/capture.DRAIN_BYTES_PER_SECOND_PER_VIEW+blocks*stalled_write
            self.assertAlmostEqual(clock[0],expected)
        self.assertLess(64*1024**2/capture.DRAIN_BYTES_PER_SECOND_PER_VIEW,600)


if __name__=='__main__':
    unittest.main()
