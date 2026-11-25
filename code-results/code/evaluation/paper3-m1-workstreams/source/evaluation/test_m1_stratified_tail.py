"""Verify the stratified Pure batch and differentiable top-10% reduction."""

from collections import Counter
import unittest

import numpy as np
import torch

from m1_environment_tail import PureEnvironmentSampler, environment_ids, pure_environment_tail, stratified_pure_tail


class StratifiedTailTests(unittest.TestCase):
    def test_sample_is_balanced_reproducible_and_training_only(self):
        flows = [dict(carrier_id=f"carrier-{carrier}", workload_type="W4", workload_variant=variant,
                      condition=("top" if row == 0 else "pure"))
                 for carrier in range(6) for variant in ("multi_site", "ny_fixed") for row in range(34)]
        train = [index for index in range(len(flows)) if index % 34 != 33]
        lengths = np.asarray([0 if index % 34 == 1 else 4 for index in range(len(flows))])
        first = PureEnvironmentSampler(flows, train, lengths, seed=42)
        second = PureEnvironmentSampler(flows, train, lengths, seed=42)

        keys, indices = first.sample()
        other_keys, other_indices = second.sample()
        self.assertEqual(indices.shape, (8, 32))
        self.assertEqual(len(set(keys)), 8)
        self.assertEqual(keys, other_keys)
        np.testing.assert_array_equal(indices, other_indices)
        groups = Counter(environment_ids(flows[index] for index in indices.ravel()))
        self.assertEqual(groups, Counter({key: 32 for key in keys}))
        self.assertTrue(set(indices.ravel()).issubset(train))
        self.assertTrue(all(lengths[index] > 0 and flows[index]["condition"] == "pure"
                            for index in indices.ravel()))

    def test_gradient_flows_through_four_maxima_in_the_worst_environment(self):
        maxima = torch.arange(64., dtype=torch.float32).reshape(2, 32)
        scores = torch.stack((maxima - 1, maxima, maxima + 1000), dim=-1).requires_grad_()
        lengths = torch.full((2, 32), 2)
        tails = stratified_pure_tail(scores, lengths, top_fraction=.1)
        torch.testing.assert_close(tails, torch.tensor([29.5, 61.5]))
        environments = [("a", "W2")] * 32 + [("b", "W2")] * 32
        penalty, _ = pure_environment_tail(scores.reshape(64, 3), lengths.flatten(), torch.zeros(64),
                                            environments, tail_statistic="cvar", top_fraction=.1)
        torch.testing.assert_close(penalty, torch.nn.functional.softplus(tails.max()))
        penalty.backward()
        expected = torch.zeros_like(scores)
        expected[1, -4:, 1] = .25
        torch.testing.assert_close(scores.grad, expected)


if __name__ == "__main__":
    unittest.main()
