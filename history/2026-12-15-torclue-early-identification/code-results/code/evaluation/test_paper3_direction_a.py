"""Tests for Direction A representation and readout invariants."""

import unittest

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from paper3_direction_a_features import GROUPS, build_features, design
from paper3_direction_a_metrics import pair_positions
from paper3_direction_a_readout import context_columns, fit_readout
from paper3_w4m_structure_events import Event


def observations(lengths, connections=None, *, direction=0):
    if connections is None:
        connections = ["first"] * len(lengths)
    return [Event(i * 25, i + 1, direction, length, connection)
            for i, (length, connection) in enumerate(zip(lengths, connections, strict=True))]


class RepresentationTests(unittest.TestCase):
    def test_marginals_and_residual_reconstruction(self):
        first, second = [
            build_features(observations(sizes), 100, "sample", "M")
            for sizes in ([1, 1, 3, 3], [3, 3, 1, 1])
        ]
        for bins in (2, 4):
            left, right = (r["representations"][str(bins)][0] for r in (first, second))
            np.testing.assert_array_equal(left["marginal"], right["marginal"])
            self.assertFalse(np.array_equal(left["residual"], right["residual"]))
            for result in (left, right):
                marginal = result["marginal"]
                independence = np.outer(marginal[:bins], marginal[bins:])
                self.assertAlmostEqual(sum(result["joint"]), 1.)
                for key in ("residual", "shuffled_residual"):
                    residual = np.asarray(result[key]).reshape(bins, bins)
                    np.testing.assert_allclose(residual.sum(axis=0), 0., atol=1e-14)
                    np.testing.assert_allclose(residual.sum(axis=1), 0., atol=1e-14)
                np.testing.assert_allclose(
                    (independence + np.asarray(result["residual"]).reshape(bins, bins)).ravel(),
                    result["joint"],
                )

    def test_empty_sparse_and_single_connection_support(self):
        sparse, single = [build_features(observations(sizes), 100, "sample", "M")
                          for sizes in ([1, 3], [1, 3, 1, 3])]
        for r in (sparse, single):
            available, empty = r["representations"]["2"]
            self.assertFalse(available["composition_available"])
            self.assertEqual(available["composition"], [0., 0.])
            self.assertEqual(empty["events"], 0)
            self.assertEqual(empty["joint"], [0.] * 4)
            self.assertFalse(empty["association_available"])
            self.assertFalse(empty["composition_available"])
        self.assertFalse(sparse["representations"]["2"][0]["association_available"])
        self.assertTrue(single["representations"]["2"][0]["association_available"])
        x, mask, groups = design([sparse, single], "structured", 2)
        self.assertEqual(tuple(dict.fromkeys(groups)), GROUPS)
        self.assertFalse(mask[0, np.asarray(groups) == "G2"].any())
        self.assertFalse(mask[:, np.asarray(groups) == "G3"].any())
        self.assertTrue(np.isfinite(x).all())
        flat, _, flat_groups = design([sparse], "flat", 2)
        marginal = sparse["representations"]["2"][0]["marginal"]
        np.testing.assert_allclose(flat[0, np.asarray(flat_groups) == "joint"][:4],
                                   np.outer(marginal[:2], marginal[2:]).ravel())

    def test_connection_relabeling_and_composition(self):
        connected = observations([1, 1, 3, 3], ["a", "a", "b", "b"])
        renamed = [event._replace(connection={"a": "W", "b": "K"}[event.connection]) for event in connected]
        original, relabeled = [build_features(events, 100, "sample", "M") for events in (connected, renamed)]
        self.assertEqual(original, relabeled)
        result = original["representations"]["2"][0]
        self.assertTrue(result["composition_available"])
        self.assertAlmostEqual(result["composition"][0], .5)
        self.assertAlmostEqual(result["composition"][1], .5)

    def test_shift_and_drop_change_only_the_intended_columns(self):
        rows = [build_features(observations([1, 1, 3, 3], ["a", "a", "b", "b"]), 100, "p", "M")]
        full, available, groups = design(rows, "structured", 2)
        shuffled, mask, same_groups = design(rows, "structured", 2, shuffle=True)
        self.assertEqual(groups, same_groups)
        np.testing.assert_array_equal(available, mask)
        keep = np.asarray(groups) != "G2"
        np.testing.assert_array_equal(full[:, keep], shuffled[:, keep])
        dropped, dropped_mask, _ = design(rows, "structured", 2, dropped=("G2",))
        np.testing.assert_array_equal(dropped, full[:, keep])
        np.testing.assert_array_equal(dropped_mask, mask[:, keep])


class ReadoutTests(unittest.TestCase):
    def test_available_context_only_and_unseen_levels(self):
        rows = [dict(transport="tcp", anchor_s=None, workload=w, site=f"site-{i}",
                     condition=i, private_phase=f"hidden-{i}")
                for i, w in enumerate(("W2", "W4m"))]
        outer, _ = context_columns(rows, rows, "outer")
        known, unknown = context_columns(rows, [rows[0] | {"workload": "W7"}], "known")
        self.assertEqual(outer.shape, (2, 0))
        np.testing.assert_array_equal(known, np.eye(2))
        np.testing.assert_array_equal(unknown, np.zeros((1, 2)))

    def test_condition_slope_reversal_and_paired_supervision(self):
        rows, values = [], []
        for workload in ("W2", "W4m"):
            for i in range(32):
                pair = f"{workload}-{i}"
                label_values = (("pure", 3), ("top", 1)) if workload == "W2" else (("pure", 1), ("top", 3))
                for label, count in label_values:
                    rows.append(dict(workload=workload, phase="full", condition=label, pair=pair,
                                     transport="tcp", anchor_s=None))
                    values.append([0., 0., 0., 0., np.log1p(count)])
        x = np.asarray(values)
        labels = np.asarray([int(row["condition"] == "top") for row in rows])
        ctx, _ = context_columns(rows, rows, "known")
        mask, weights = np.ones(x.shape, dtype=bool), np.ones(len(x))
        for pairs in (None, pair_positions(rows)):
            model = fit_readout(x, mask, labels, weights, ctx, conditional=True, pair_indices=pairs)
            output = model.predict(x, mask, ctx, ["G0"] * 5)
            pos, neg = pair_positions(rows)
            self.assertTrue(np.all(output["score"][pos] > output["score"][neg]))
            slope = output["count_coefficient"]
            self.assertTrue(np.all(slope[:64] < 0))
            self.assertTrue(np.all(slope[64:] > 0))
            np.testing.assert_allclose(output["score"], output["intercept"] + output["contributions"]["G0"])

    def test_shared_readout_matches_legacy_and_masks_unavailable_groups(self):
        rng = np.random.default_rng(42)
        x = rng.normal(size=(128, 3))
        y = (x[:, 0] - x[:, 1] + rng.normal(size=len(x)) > 0).astype(int)
        weights = np.full(len(x), 1 / 3)
        use = np.ones(x.shape, dtype=bool)
        c = np.empty((len(x), 0))
        model = fit_readout(x, use, y, weights, c)
        legacy_x = StandardScaler().fit_transform(x, sample_weight=weights)
        legacy = LogisticRegression(C=1., solver="lbfgs", max_iter=1000, tol=1e-9).fit(legacy_x, y, sample_weight=weights)
        groups = ["G0", "G1", "G2"]
        np.testing.assert_allclose(model.predict(x, use, c, groups)["score"],
                                   legacy.decision_function(legacy_x), atol=1e-4, rtol=0)
        use[:, 2] = False
        masked = model.predict(x, use, c, groups)
        np.testing.assert_array_equal(masked["contributions"]["G2"], 0.)


if __name__ == "__main__":
    unittest.main()
