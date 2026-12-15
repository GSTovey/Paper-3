"""Regression checks for the Stage 3B estimands and cache-only diagnostic rules."""

import unittest

import numpy as np

from paper3_stage3b_statistics import Mixture, Sample, ScoreAnchor, anchored_effects, aucs, operating_points


def make_sample(scores, blocks=None):
    n = len(scores)
    ids = np.arange(n)
    strata = np.zeros(n, dtype=int) if blocks is None else np.asarray(blocks, dtype=int)
    return Sample(np.asarray(scores, dtype=float), strata.copy(), ids, strata)


class Stage3BStatisticsTest(unittest.TestCase):
    def test_fractional_negative_budget_differs_from_integer_budget(self):
        pure = make_sample([.96, .94, .4])
        top = make_sample([.97, .95, .93, np.nan])
        raw = operating_points(pure, top, np.ones(3), np.ones(4), [.01], True)[0]
        weighted = operating_points(pure, top, np.array([.006, .003, .991]),
                                    np.array([.1, .2, .3, .4]), [.01], False)[0]
        self.assertEqual((raw["fp"], raw["tp"]), (0, 1))
        self.assertEqual((weighted["fp"], weighted["tp"]), (2, 3))
        self.assertAlmostEqual(weighted["fpr"], .009)
        self.assertAlmostEqual(weighted["tpr"], .6)

    def test_pure_and_top_ties_use_a_single_boundary(self):
        pure = make_sample([.94, .94, .7, np.nan])
        top = make_sample([.95, .94, .91, np.nan])
        point = operating_points(pure, top, np.ones(4), np.ones(4), [.25], True)[0]
        self.assertEqual((point["fp"], point["tp"]), (0, 1))
        self.assertEqual(point["pure_boundary"], .94)
        self.assertEqual(point["boundary_pure_rows"], 2)
        self.assertEqual(point["support"], "limited")

    def test_only_composition_changes(self):
        before = (make_sample([.2] * 90 + [.8] * 10, [0] * 90 + [1] * 10),
                  make_sample([.4] * 90 + [.9] * 10, [0] * 90 + [1] * 10))
        after = (make_sample([.2] * 99 + [.8], [0] * 99 + [1]),
                 make_sample([.4] * 80 + [.9] * 20, [0] * 80 + [1] * 20))
        values, _ = Mixture(before, after).evaluate(np.ones((1, 2)), [.01])
        self.assertAlmostEqual(values["delta"].item(), .9)
        self.assertAlmostEqual(values["composition"].item(), values["delta"].item())
        for key in ("pure", "top", "interaction"):
            self.assertAlmostEqual(values[key].item(), 0)

    def test_pure_only_and_zero_support(self):
        before = (make_sample([.2, .3]), make_sample([.5, np.nan]))
        after = (make_sample([.2, .7]), make_sample([.5, np.nan]))
        values, _ = Mixture(before, after).evaluate(np.ones((1, 1)), [.01])
        self.assertEqual(values["pure"].item(), -.5)
        self.assertEqual(values["top"].item(), 0)
        self.assertEqual(values["shapley_pure"].item(), -.5)
        unsupported = (make_sample([.1], [1]), make_sample([.2], [1]))
        with self.assertRaisesRegex(ArithmeticError, "unsupported stratum"):
            Mixture(before, unsupported).evaluate(np.ones((1, 2)), [.01])

    def test_anchors_interpolate_without_clipping_and_do_not_move_nan(self):
        ref = np.array([0., 0., 1., 3.])
        tar = np.array([5., 5., 8., 20.])
        rank = ScoreAnchor((ref, tar), "midrank")
        np.testing.assert_allclose(rank.transfer(np.array([0., .5, 1., 3., 4.]), 0, 1),
                                   [5., 6.5, 8., 20., np.nan], equal_nan=True)
        before = (make_sample([.3, 1.]), make_sample([2., 1., np.nan]))
        after = (make_sample([7., 30.]), make_sample([31., np.nan, 31.]))
        effects, cells = anchored_effects((before, after), np.ones((1, 1)), [.01], rank)
        self.assertAlmostEqual(cells[0].item(), 1 / 3)
        self.assertAlmostEqual(cells[3].item(), 2 / 3)
        self.assertTrue(np.isnan(cells[1]).all())
        self.assertTrue(np.isnan(effects["interaction"]).all())

    def test_auc_partial_auc_and_unscorable_cases(self):
        perfect = aucs(make_sample([.1, .2, np.nan]), make_sample([.3, .4, np.nan]))
        self.assertEqual(perfect, {"auroc": 1., "partial_auroc": 1.})
        absent = aucs(make_sample([np.nan]), make_sample([.5]))
        self.assertEqual(absent, {"auroc": None, "partial_auroc": None})


if __name__ == "__main__":
    unittest.main()
