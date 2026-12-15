"""Invariants for the additive V0–V6 experiment."""

import json
import unittest

import numpy as np

from paper3_direction_a_features import build_features
from paper3_direction_a_refinement_evaluate import comparisons, matching_support, settings, specifications
from paper3_direction_a_refinement_features import AVAILABILITY_ORDER, REPRESENTATIONS, assemble, blocks
from paper3_w4m_structure_events import Event


def example(lengths, connections, case):
    events = [Event(i * 25, i + 1, 0, length, connection)
              for i, (length, connection) in enumerate(zip(lengths, connections, strict=True))]
    return build_features(events, 100, case, "M")


class AdditiveRepresentationTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            example([], [], "empty"),
            example([1, 3, 3], ["a", "a", "b"], "few"),
            example([1, 1, 3, 3], ["a"] * 4, "single"),
            example([1, 1, 3, 3], ["a", "a", "b", "b"], "multi"),
        ]
        self.parts = blocks(self.rows, 2)

    def test_every_representation_preserves_the_original_13_values(self):
        source = np.array([row["stats"] for row in self.rows])
        for name in REPRESENTATIONS:
            matrix = assemble(self.parts, name)
            np.testing.assert_array_equal(matrix.x[:, :13], source)
            self.assertTrue(matrix.available[:, :13].all())

    def test_explicit_masks_are_identical_and_sparse_blocks_are_disabled(self):
        expected = np.array([[0, 0, 0, 0, 0, 0], [1, 0, 0, 0, 0, 0],
                             [1, 0, 1, 0, 0, 0], [1, 0, 1, 0, 1, 0]])
        self.assertEqual(len(AVAILABILITY_ORDER), expected.shape[1])
        for name in ("V1", *(name for name in REPRESENTATIONS if name.endswith("+mask"))):
            matrix = assemble(self.parts, name)
            use = np.asarray(matrix.groups) == "availability"
            np.testing.assert_array_equal(matrix.x[:, use], expected)
            self.assertTrue(matrix.available[:, use].all())
        self.assertFalse(self.parts["G2"].available[:2].any())
        self.assertFalse(self.parts["G3"].available[:3].any())

    def test_effective_joint_matches_marginals_and_supported_residual(self):
        cols = self.parts
        margin = cols["G1"].x.reshape(-1, 2, 4)
        raw = cols["G2"].x * cols["G2"].available
        reconstructed = (margin[:, :, :2, None] * margin[:, :, None, 2:]).reshape(raw.shape) + raw
        np.testing.assert_allclose(cols["joint"].x, reconstructed)
        joint = cols["joint"].x.reshape(-1, 2, 2, 2)
        np.testing.assert_allclose(joint.sum(axis=3), margin[:, :, :2])
        np.testing.assert_allclose(joint.sum(axis=2), margin[:, :, 2:])
        observed = self.rows[3]["representations"]["2"][0]
        np.testing.assert_allclose(joint[3, 0].ravel(), observed["joint"])

    def test_permutation_preserves_base_availability_marginals_and_composition(self):
        permuted = blocks(self.rows, 2, shuffle=True)
        for name in ("base", "availability", "G1", "G3"):
            np.testing.assert_array_equal(self.parts[name].x, permuted[name].x)
        original = assemble(self.parts, "V5+mask")
        shuffled = assemble(permuted, "V5+mask")
        np.testing.assert_array_equal(original.available, shuffled.available)
        keep = np.asarray(original.groups) != "G2"
        np.testing.assert_array_equal(original.x[:, keep], shuffled.x[:, keep])

    def test_same_support_requires_eligible_equal_patterns_in_both_visits(self):
        mask = self.parts["availability"].x.astype(bool)
        groups = dict(matching_support(mask, np.array([1, 2, 3]), np.array([0, 3, 3])))
        np.testing.assert_array_equal(groups["same_G2_support"], [False, True, True])
        np.testing.assert_array_equal(groups["same_G3_support"], [False, False, True])

    def test_all_contrasts_reference_unique_registered_fits(self):
        self.assertEqual(json.loads(json.dumps(settings())), settings())
        for dataset in ("full", "window"):
            names = [spec.name for spec in specifications(dataset)]
            self.assertEqual(len(set(names)), len(names))
            self.assertTrue(all(left.name in names and right.name in names
                                for _, left, right in comparisons(dataset)))


if __name__ == "__main__":
    unittest.main()
