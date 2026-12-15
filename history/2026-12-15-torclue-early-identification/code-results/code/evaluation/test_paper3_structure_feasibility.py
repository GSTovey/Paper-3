import math
import unittest

import numpy as np

from paper3_structure_feasibility import (
    BOOTSTRAPS, cross_relation, site_bootstrap, split_connections, summarize_scores, translate, within_relation,
)
from paper3_w4m_structure_events import Event, NS, WINDOWS, decode_payload, idle_groups, window_events


def event(ms, frame, direction, connection):
    return Event(ms * 1_000_000, frame, direction, 10, connection)


class StructureFeasibilityTests(unittest.TestCase):
    def test_first_seen_bytes_and_window_boundaries(self):
        client, proxy, port = "192.0.2.1", "192.0.2.2", "443"

        def packet(frame, timestamp, sequence, size):
            return "\t".join(map(str, (frame, timestamp, 80, 80, client, proxy, "", "", 0, 2000, port,
                                       sequence, size, 0, 1)))

        packets = [
            packet(1, "100", 100, 0), packet(2, "109.900", 100, 30),
            packet(3, "110.100", 120, 20), packet(4, "110.100", 120, 20),
            packet(5, "115", 140, 25), packet(6, "140", 165, 5), packet(7, "145.100", 170, 0),
        ]
        events, span = decode_payload(packets, client, proxy, port)
        observed, coverage = window_events(events, span)
        self.assertEqual([(item.frame, item.payload) for item in observed["main"]], [(3, 10), (5, 25)])
        self.assertEqual([(item.frame, item.payload) for item in observed["offset"]], [(5, 25), (6, 5)])
        for name, items in observed.items():
            self.assertTrue(coverage[name]["covered"])
            self.assertEqual([item for group in idle_groups(items) for item in group], items)

    def test_direction_cut_preserves_original_support(self):
        frames = [event(10_000, 1, 0, "a"), event(10_100, 2, 1, "a"),
                  event(10_900, 3, 0, "a"), event(11_000, 4, 0, "a")]
        membership = {item.frame: i for i, group in enumerate(idle_groups(frames)) for item in group}
        result = within_relation(split_connections(frames), membership)
        self.assertAlmostEqual(result["full"][0], 2 / 3)
        self.assertAlmostEqual(result["cut"][0], 1 / 3)
        self.assertAlmostEqual(result["full"][1], (math.log1p(100) + math.log1p(800)) / 2)
        self.assertAlmostEqual(result["cut"][1], math.log1p(100) / 2)
        self.assertEqual(result["support"]["valid_switch_gaps"], 2)
        self.assertEqual(result["support"]["retained_switch_gaps"], 1)

        two_frames = [frames[0], frames[1]._replace(time=11 * NS)]
        empty = within_relation(split_connections(two_frames), {1: 0, 2: 1})
        self.assertEqual(empty["support"]["retained_switch_gaps"], 0)
        self.assertIsNone(empty["support"]["retained_conditional_mean_log_gap"])

    def test_overlap_cut_preserves_pair_and_union(self):
        frames = [event(10_000, 1, 0, "a"), event(10_100, 2, 0, "b"),
                  event(10_200, 3, 1, "a"), event(10_300, 4, 1, "b"),
                  event(11_100, 5, 0, "a"), event(11_200, 6, 0, "b"),
                  event(11_400, 7, 1, "a"), event(11_500, 8, 1, "b")]
        result = cross_relation(split_connections(frames), idle_groups(frames))
        self.assertEqual(result["support"]["connection_pairs"], 1)
        self.assertAlmostEqual(result["full"][0], 1.3 / 1.5)
        self.assertAlmostEqual(result["cut"][0], .3 / 1.5)

    def test_shift_stays_inside_half_open_window(self):
        frames = [event(10_100, 1, 1, "a"), event(12_100, 2, 1, "a")]
        for seed in range(20):
            moved, delta, possible = translate(frames, WINDOWS["main"], np.random.default_rng(seed))
            self.assertTrue(possible)
            self.assertGreaterEqual(moved[0].time, 10 * NS)
            self.assertLess(moved[-1].time, 40 * NS)
            self.assertEqual(moved[1].time - moved[0].time, 2 * NS)
            self.assertEqual([item._replace(time=item.time - delta) for item in moved], frames)

        fixed = [frames[0]._replace(time=10 * NS), frames[1]._replace(time=40 * NS - 1)]
        self.assertEqual(translate(fixed, WINDOWS["main"], np.random.default_rng(42)), (fixed, 0, False))

    def test_bootstrap_uses_whole_pairs_and_keeps_fold_score_scales_separate(self):
        rows, scores = [], []
        for fold in range(2):
            for index in range(2):
                for condition in ("pure", "top"):
                    site = f"{fold}/{index}"
                    rows.append({"site": site, "site_fold": fold, "pair_id": site,
                                 "condition": condition, "carrier_id": "ss"})
                    score = 100 * fold + (condition == "top")
                    scores.append({"original": score, "transformed": score * 2 + 4})
        schedule = site_bootstrap(rows)
        summary, draws = summarize_scores(rows, scores, schedule)
        self.assertEqual(summary["auroc"], {"original": 1., "transformed": 1.})
        self.assertEqual(summary["valid_bootstraps"], BOOTSTRAPS)
        np.testing.assert_array_equal(draws["original"], draws["transformed"])

        # An arm restriction can leave a planned draw without a site in an included fold.
        selected = [i for i, row in enumerate(rows) if row["site"].endswith("/0")]
        restricted, draws = summarize_scores([rows[i] for i in selected], [scores[i] for i in selected], schedule)
        self.assertLess(restricted["valid_bootstraps"], BOOTSTRAPS)
        self.assertTrue(all(cell["undefined_bootstrap_draws"] > 0 for cell in restricted["folds"]))
        np.testing.assert_array_equal(draws["original"], draws["transformed"])


if __name__ == "__main__":
    unittest.main()
