import unittest

import numpy as np

from paper3_path_representation_feasibility import path_coordinates, prefix_positions, prefix_weights


def frozen_events(physical):
    raw = np.zeros((len(physical), 5), dtype=np.float64)
    raw[:, :3] = np.log1p(physical)
    return raw


class PathRepresentationTest(unittest.TestCase):
    def test_area_has_the_registered_factor_and_detects_order_at_same_endpoint(self):
        raw = frozen_events([[100, 60, 0], [40, 20, 2]])
        endpoints, area = path_coordinates(raw)
        reverse_endpoints, reverse_area = path_coordinates(raw[::-1])
        np.testing.assert_allclose(endpoints[-1], [2, 2, 140, 80], atol=1e-12)
        np.testing.assert_allclose(endpoints[-1], reverse_endpoints[-1], atol=1e-12)
        np.testing.assert_allclose(area[-1, 0], .25, atol=1e-12)
        np.testing.assert_allclose(area[-1], -reverse_area[-1], atol=1e-12)

    def test_batch_matches_stream_and_appending_events_preserves_prefixes(self):
        physical = [[116, 66, 0], [60, 0, 5], [87, 40, 1], [60, 0, 13]]
        raw = frozen_events(physical)
        endpoints, areas = path_coordinates(raw)
        endpoint = np.zeros(4)
        wedge = np.zeros((4, 4))
        for i, (frame, payload, interval) in enumerate(physical):
            d = np.asarray([1, interval, frame, payload])
            wedge += np.outer(endpoint, d) - np.outer(d, endpoint)
            endpoint += d
            expected = [wedge[j, k] / (2 * endpoint[j] * endpoint[k]) if endpoint[j] * endpoint[k] else 0
                        for j in range(4) for k in range(j + 1, 4)]
            np.testing.assert_allclose(endpoints[i], endpoint, atol=1e-12)
            np.testing.assert_allclose(areas[i], expected, atol=1e-12)
        short_endpoint, short_areas = path_coordinates(raw[:2])
        np.testing.assert_array_equal(short_endpoint, endpoints[:2])
        np.testing.assert_array_equal(short_areas, areas[:2])

    def test_zero_duration_and_zero_payload_produce_finite_scores(self):
        raw = frozen_events([[60, 0, 0], [73, 0, 0], [84, 0, 0]])
        _, area = path_coordinates(raw)
        self.assertTrue(np.isfinite(area).all())
        np.testing.assert_array_equal(area[:, [0, 2, 3, 4, 5]], 0)
        self.assertEqual(path_coordinates(raw[:0])[1].shape, (0, 6))

    def test_prefix_duplication_preserves_original_flow_weights(self):
        self.assertEqual(prefix_positions(1).tolist(), [0])
        self.assertEqual(prefix_positions(16).tolist(), [15])
        self.assertEqual(prefix_positions(40).tolist(), [15, 31, 39])
        self.assertEqual(prefix_positions(256).tolist(), [15, 31, 63, 127, 255])
        expanded = prefix_weights([.3, .7], [1, 5])
        np.testing.assert_allclose(expanded, [.3, .14, .14, .14, .14, .14])
        np.testing.assert_allclose(np.add.reduceat(expanded, [0, 1]), [.3, .7])


if __name__ == "__main__":
    unittest.main()
