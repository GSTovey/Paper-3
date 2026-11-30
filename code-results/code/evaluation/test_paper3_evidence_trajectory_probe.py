import unittest

import numpy as np

from paper3_evidence_trajectory_probe import aggregate_pairs, closest_match, decision, trajectory_statistics


class TrajectoryProbeTest(unittest.TestCase):
    def test_two_support_statistics_and_exact_order_average(self):
        peaks = np.array([[.90, .85, .10, .25], [.90, .10, .85, .25], [.73] * 4], dtype=np.float32)
        result = trajectory_statistics(np.repeat(peaks, 4, axis=1))
        np.testing.assert_allclose(result["max"], [.9, .9, .73])
        np.testing.assert_allclose(result["repeat"], [.85, .85, .73])
        np.testing.assert_allclose(result["adjacent"], [.85, .25, .73])
        np.testing.assert_allclose(result["order_gain"], [.30, -.30, 0], atol=1e-7)
        self.assertEqual(result["shuffle_centered"].shape, (3, 24))

    def test_matching_calipers_zero_spread_and_tie_break(self):
        shape = np.array([[1, 0], [1, 0], [1, .1], [1.01, .001], [1, .51]])
        self.assertIsNone(closest_match(np.array([0]), np.array([3, 4]), shape, np.array([0., 1.])))
        p, t, distances = closest_match(np.array([0, 1]), np.array([2]), shape, np.array([0., 1.]))
        self.assertEqual((p, t), (0, 2))
        np.testing.assert_allclose(distances, [0, .1])

    def test_repeat_can_pass_even_if_order_does_not(self):
        group = {}
        for f in range(5):
            for s in (42, 43, 44):
                both = np.array([1, .5, .25, .5, 0])
                group[f, s] = {f"domain{f}a": [both], f"domain{f}b": [both]}
        result = {name: aggregate_pairs(group, folds) for name, folds in
                  (("exploration", (0, 1)), ("review", (2, 3, 4)))}
        self.assertEqual(result["review"]["valid_bootstraps"], 1000)
        self.assertEqual(decision(result)["branch"], "repeat")
        self.assertEqual(decision(result)["order"], False)


if __name__ == "__main__":
    unittest.main()
