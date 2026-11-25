"""Critical-path checks for genuine group activation and failure decomposition."""

import inspect
import unittest

import numpy as np

from paper3_g2_a4_calibration import (fit_groups, canonical_carrier, metrics, oracle_point,
                                      bootstrap_layout, bootstrap_rates, policy)
from paper3_g2_a4_development import mix_pure, add_top_tasks, evaluate_case


class GroupCalibrationTests(unittest.TestCase):
    def test_carrier_pool_activates_when_small_endpoints_cannot(self):
        scores = np.concatenate((np.linspace(0, 1, 120), np.linspace(10, 11, 120)))
        carriers = np.repeat(["ss", "anytls"], 120)
        endpoints = np.asarray([f"endpoint-{i // 20}" for i in range(240)])
        threshold, active, fitted = fit_groups(scores, carriers, ["ss", "anytls"], 50., 100)
        self.assertTrue(active.all())
        self.assertLess(threshold[0], 1)
        self.assertGreater(threshold[1], 10)
        _, endpoint_active, groups = fit_groups(scores, endpoints, ["endpoint-0", "endpoint-6"], 50., 100)
        self.assertFalse(endpoint_active.any())
        self.assertTrue(all(r["scope"] == "source" for r in groups.values()))
        self.assertNotIn("labels", inspect.signature(fit_groups).parameters)
        self.assertNotIn("workload", inspect.signature(fit_groups).parameters)

    def test_support_boundary_nan_and_unmapped_are_explicit(self):
        scores = np.arange(100, dtype=float)
        _, active, _ = fit_groups(scores, ["a"] * 100, ["a"], 999., 100)
        self.assertTrue(active[0])
        scores[-1] = np.nan
        thresholds, active, groups = fit_groups(scores, ["a"] * 100, ["a"], 999., 100)
        self.assertFalse(active[0]); self.assertEqual(thresholds[0], 999.)
        self.assertEqual(groups["a"]["sample_count"], 99)
        _, active, groups = fit_groups(np.arange(250.), ["unmapped"] * 250, ["unmapped"], 999., 100)
        self.assertFalse(active[0]); self.assertEqual(groups["unmapped"]["reason"], "unmapped_group")
        _, active, _ = fit_groups(np.arange(120.), ["a"] * 120, ["a"], 999., 200)
        self.assertFalse(active[0])

    def test_shape_fallback_is_carrier_not_global(self):
        scores = np.arange(160.)
        groups = np.repeat(["a|0|0", "a|1|1"], 80)
        cutoff, active, fitted = fit_groups(scores, groups, ["a|0|0"], 999., 100,
            reference_parents=["a"] * 160, evaluation_parents=["a"])
        self.assertTrue(active[0]); self.assertEqual(fitted["a|0|0"]["scope"], "carrier_parent")
        self.assertLess(cutoff[0], 160)

    def test_canonical_carrier_does_not_split_intervention_arms(self):
        self.assertEqual(canonical_carrier(dict(wrapper="anytls", carrier_id="anytls-pad-shift")), "anytls")
        self.assertEqual(canonical_carrier(dict(wrapper="hy2-cc-alt", carrier_id="hy2-cc-alt")), "hysteria2")
        self.assertEqual(canonical_carrier(dict(wrapper="vless-reality", carrier_id="vless-reality")), "vless-reality")


class EvidenceTests(unittest.TestCase):
    def test_complete_mixed_evaluation_path_keeps_counts_and_scope_distinct(self):
        from types import SimpleNamespace
        n = 524
        top = np.zeros(n, dtype=bool)
        top[120:124] = True; top[364:384] = True; top[504:524] = True
        rng = np.random.default_rng(42)
        arrays = dict(score=rng.normal(size=n) + top * 3, top=top,
            carrier=np.repeat("ss", n), endpoint=np.repeat("observed-ip:port", n),
            workload=np.asarray(["target"] * 124 + ["source"] * 120 + ["target"] * 140 + ["source"] * 140),
            duration=np.arange(n, dtype=float), length=np.full(n, 256),
            task=np.asarray([f"task-{i // 2}" for i in range(n)]),
            cluster=np.asarray([f"site-{i // 10}" for i in range(n)]))
        data = SimpleNamespace(flows_by_attempt={"ref": list(range(124)), "target": list(range(244, 384)),
                                                "source": list(range(384, 524))})
        case = dict(target_reference=["ref"], target_evaluation=["target"], source_evaluation=["source"],
                    source_reference=list(range(124, 244)), diagnostic_only=False, target="target")
        metadata = dict(axis="load", context="fixture", seed=42, direction="up", target="target")
        results, decomposition = evaluate_case(arrays, case, data, metadata, 2., arrays["score"], 2.,
                                                None, None, repetitions=2)
        self.assertTrue(results and decomposition)
        main = [r for r in results if r["grouping"] == "carrier" and r["n_min"] == 100 and r["rule"] == "naive"]
        self.assertTrue(any(r["scope"] == "pool" for r in main))
        self.assertTrue(any(r["calibration_evaluation_status"] == "active" for r in main))
        target = [r for r in main if r["scope"] == "target"]
        self.assertTrue(all(r["negative"] == 120 and r["positive"] == 20 for r in target))
        self.assertTrue(all(r["source_fallback_negative"] + r["calibrated_negative"] == r["negative"] for r in main))

    def test_shift_preserves_oracle_and_reordering_loses_tail_recall(self):
        labels = np.asarray([False] * 200 + [True] * 20)
        scores = np.concatenate((np.linspace(0, 1, 200), np.linspace(2, 3, 20)))
        first = oracle_point(labels, scores)
        shifted = oracle_point(labels, scores + 10)
        self.assertEqual(first["recall"], shifted["recall"])
        self.assertAlmostEqual(first["partial_auroc"], shifted["partial_auroc"])
        damaged = scores.copy(); damaged[:10] = 4
        worse = oracle_point(labels, damaged)
        self.assertLess(worse["recall"], first["recall"])
        self.assertLess(worse["partial_auroc"], first["partial_auroc"])
        self.assertLessEqual(worse["fp"] / worse["negative"], .01)

    def test_ties_and_unscored_candidates_do_not_escape_the_denominator(self):
        labels = np.asarray([False] * 100 + [True] * 2)
        scores = np.concatenate((np.zeros(99), [1., 1., np.nan]))
        result = oracle_point(labels, scores)
        self.assertEqual(result["positive"], 2)
        self.assertEqual(result["negative"], 100)
        self.assertEqual(result["recall"], .5)
        row = metrics(labels, scores, np.isfinite(scores) & (scores >= 1.), np.zeros(102, bool))
        self.assertEqual(row["fp"], 1)
        self.assertEqual(row["source_fallback_negative"], 100)
        self.assertEqual(row["calibration_coverage"], 0.)
        self.assertAlmostEqual(row["coverage"], 101 / 102)

    def test_shared_cluster_bootstrap_preserves_paired_zero_difference(self):
        labels = np.asarray([False, True] * 12)
        clusters = np.repeat([f"site-{i}" for i in range(12)], 2)
        outcomes = np.arange(24) % 3 == 0
        layout = bootstrap_layout(clusters, labels)
        first = bootstrap_rates(layout, labels, outcomes)
        second = bootstrap_rates(layout, labels, outcomes.copy())
        np.testing.assert_array_equal(first, second)

    def test_mixture_matches_carrier_and_keeps_positive_tasks_whole(self):
        arrays = dict(carrier=np.asarray(["a"] * 12 + ["b"] * 12),
                      endpoint=np.asarray(["different"] * 24))
        chosen = mix_pure(np.random.default_rng(42), arrays, np.asarray([0, 1, 12, 13]),
                          np.asarray([2, 3, 4, 5, 14, 15, 16, 17]), .5)
        self.assertEqual(len(chosen), 8)
        self.assertEqual(len(set(chosen)), 8)
        pure = np.arange(100)
        groups = [np.asarray([100, 101]), np.asarray([102, 103, 104])]
        ref = add_top_tasks(np.random.default_rng(42), {}, pure, groups, .05)
        for group in groups:
            self.assertIn(len(set(group) & set(ref)), [0, len(group)])


if __name__ == "__main__":
    unittest.main()
