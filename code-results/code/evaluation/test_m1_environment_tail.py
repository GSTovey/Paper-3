"""Focused M1 preparation tests; no development/evaluation traffic is loaded."""
import json
import sys
import unittest
from pathlib import Path
import torch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from outer_gate_models import OuterGRU
from m1_environment_tail import environment_ids, objective, pure_environment_tail

class EnvironmentTailTests(unittest.TestCase):
    def test_grouping_masking_and_gradients(self):
        scores = torch.tensor([[1., 2., 1000.], [3., 1., 0.], [4., 1., 0.],
                               [999., 999., 999.]], requires_grad=True)
        lengths = torch.tensor([2, 3, 3, 3])
        labels = torch.tensor([0., 0., 0., 1.])
        metadata = [dict(carrier_id="arm-a", workload_type="W2", region="tokyo"),
                    dict(carrier_id="arm-a", workload_type="W2", region="singapore"),
                    dict(carrier_id="arm-b", workload_type="W4", region="tokyo"),
                    dict(carrier_id="arm-b", workload_type="W4", region="tokyo")]
        loss, report = objective(scores, lengths, labels, environment_ids(metadata))
        self.assertEqual(report["environment_counts"], {"arm-a|W2": 2, "arm-b|W4": 1})
        self.assertEqual(report["worst_environment"], ["arm-b", "W4"])
        self.assertEqual(report["tail_quantiles"]["arm-b|W4"], 4.)
        self.assertLess(report["tail_quantiles"]["arm-a|W2"], 3.01)
        loss.backward()
        self.assertTrue(torch.isfinite(scores.grad).all())
        self.assertEqual(float(scores.grad[0, 2]), 0.)

    def test_streaming_and_future_append(self):
        torch.manual_seed(42)
        model = OuterGRU("bce_gru", 32).eval()
        x = torch.randn(2, 21, 5)
        with torch.no_grad():
            expected, _ = model(x)
            extended, _ = model(torch.cat([x, torch.randn(2, 7, 5)], 1))
            state = None
            observed = []
            for t in range(x.shape[1]):
                score, state = model.step(x[:, t], state)
                observed.append(score)
        self.assertTrue(torch.allclose(expected, torch.stack(observed, 1), atol=1e-5))
        self.assertTrue(torch.allclose(expected, extended[:, :21], atol=1e-5))

    def test_no_pure_group_has_zero_penalty(self):
        scores = torch.randn(2, 3, requires_grad=True)
        penalty, report = pure_environment_tail(scores, torch.tensor([3, 3]), torch.ones(2),
                                                [("a", "b"), ("c", "d")])
        self.assertEqual(float(penalty.detach()), 0.)
        self.assertIsNone(report["worst_environment"])

if __name__ == "__main__":
    torch.set_num_threads(2)
    unittest.main()

