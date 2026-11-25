"""Count, task-denominator and runtime checks before any real opening."""

from pathlib import Path
import os
import unittest
import uuid

import numpy as np

from paper3_g2_a4_sealed import group_counter, count_alerts, task_view, execute_pipeline_stage, stage_receipt


class OpeningInterfaceTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('A4_TEST_DIRECTORY'), 'persistent remote test directory required')
    def test_new_calibration_stage_crash_keeps_partial_and_input_dependencies(self):
        root=Path(os.environ['A4_TEST_DIRECTORY'])/uuid.uuid4().hex
        root.mkdir(parents=True)
        for name in ['extracted','model_scores']:
            (root/name).mkdir();(root/name/'input.txt').write_text(name,encoding='utf-8')
        partial=[]
        def fail(workspace):
            self.assertEqual((workspace/'extracted/input.txt').read_text(),'extracted')
            self.assertEqual((workspace/'model_scores/input.txt').read_text(),'model_scores')
            (workspace/'calibrators').mkdir()
            path=workspace/'calibrators/partial.json';path.write_text('{"incomplete":',encoding='utf-8')
            partial.append(path)
            raise RuntimeError('intentional calibration crash fixture')
        with self.assertRaises(RuntimeError):execute_pipeline_stage(root,5,['extracted','model_scores'],fail)
        def finish(workspace):
            (workspace/'calibrators').mkdir()
            path=workspace/'calibrators/complete.json';path.write_text('{"status":"complete"}',encoding='utf-8')
            stage_receipt(workspace,5,['calibrators/complete.json'])
        execute_pipeline_stage(root,5,['extracted','model_scores'],finish)
        self.assertEqual(partial[0].read_text(),'{"incomplete":')
        self.assertTrue((root/'stage_5.json').exists())
        self.assertEqual((root/'calibrators/complete.json').read_text(),'{"status":"complete"}')

    def test_sparse_group_counts_equal_independent_direct_counts(self):
        arrays = dict(score=np.asarray([.1, .5, .9, np.nan]), top=np.asarray([False, True, False, True]))
        scopes = {"all": np.arange(4), "one": np.asarray([0, 1])}
        counter = group_counter(arrays, np.arange(4), scopes)
        alerts = np.asarray([False, True, True, False])
        result = {r["scope"]: r for r in count_alerts(counter, alerts, np.asarray([True, True, False, False]))}
        self.assertEqual(result["all"]["fp"], 1); self.assertEqual(result["all"]["tp"], 1)
        self.assertEqual(result["all"]["positive"], 2)
        self.assertEqual(result["all"]["source_fallback_fp"], 1)
        self.assertEqual(result["all"]["calibrated_positive"], 1)
        self.assertEqual(result["one"]["fp"], 0)

    def test_visit_without_modeled_flow_stays_in_session_denominator(self):
        tasks = {uid: dict(attempt_uid=uid, workload_type="W6", site_fold=0, condition=condition,
                          wrapper="ss", carrier_id="ss", region="chicago")
                 for uid, condition in [("pure", "pure"), ("top", "top"), ("unscored", "top")]}
        flows = [dict(attempt_uid="pure"), dict(attempt_uid="top")]
        arrays = dict(score=np.asarray([.1, .9]), top=np.asarray([False, True]))
        ids, matrix, counter = task_view(tasks, flows, np.arange(2), arrays, "C6_W6", 0,
                                        dict(trained_carriers=["ss"]))
        alert = np.asarray(matrix @ np.asarray([False, True], dtype=int)).ravel() > 0
        row = next(r for r in count_alerts(counter, alert, np.ones(3, bool)) if r["scope"] == "target")
        self.assertEqual(row["positive"], 2); self.assertEqual(row["tp"], 1)
        self.assertEqual(row["scored_positive"], 1)
        self.assertEqual(row["recall"], .5)
        self.assertAlmostEqual(row["coverage"], 2/3)


if __name__ == "__main__":
    unittest.main()
