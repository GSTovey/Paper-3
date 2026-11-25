#!/usr/bin/env python3
"""Small, data-free tests for the Paper#3 pre-capture infrastructure."""

from __future__ import annotations

import csv
import gzip
import json
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from paper3_capture_qa import audit
from paper3_event_replay import replay_candidate
from paper3_precapture_baseline import run
from paper3_sequential_metrics import evaluate_trajectories


class PreCaptureTests(unittest.TestCase):
    def test_direction_budget_and_termination_are_causal(self):
        events = [
            {"candidate_id": "c", "event_id": "1", "event_index": 0, "capture_timestamp": 1.0, "direction": "up", "frame_length": 100, "payload_length": 20, "fin_seen": False, "rst_seen": False},
            {"candidate_id": "c", "event_id": "2", "event_index": 1, "capture_timestamp": 1.1, "direction": "down", "frame_length": 120, "payload_length": 30, "fin_seen": True, "rst_seen": False},
            {"candidate_id": "c", "event_id": "3", "event_index": 2, "capture_timestamp": 1.2, "direction": "up", "frame_length": 110, "payload_length": 10, "fin_seen": False, "rst_seen": False},
        ]
        result = replay_candidate(events, direction="up", budgets=(1, 2), observation_view="strict_behavior")
        self.assertEqual(result["snapshots"]["1"]["event_count"], 1)
        self.assertEqual(result["snapshots"]["2"]["event_count"], 2)
        self.assertEqual(result["snapshots"]["2"]["fin_seen"], 0)
        self.assertEqual(result["snapshots"]["2"]["total_capture_events"], 3)
        self.assertEqual(result["snapshots"]["2"]["observation_view"], "strict_behavior")

    def test_replay_order_mode_uses_explicit_event_index(self):
        events = [
            {"candidate_id": "c", "event_index": 1, "capture_timestamp": 1.0, "direction": "up", "frame_length": 10, "payload_length": 10},
            {"candidate_id": "c", "event_index": 0, "capture_timestamp": 2.0, "direction": "up", "frame_length": 20, "payload_length": 20},
        ]
        result = replay_candidate(events, direction="up", budgets=(1,), order_mode="capture_order_replay")
        self.assertEqual(result["snapshots"]["1"]["frame_bytes"], 20)

    def test_sequential_metrics_count_irreversible_ever_alert(self):
        rows = [
            {"candidate_id": "pure", "label": 0, "event_index": 1, "score": 0.9, "observed_bytes": 100},
            {"candidate_id": "pure", "label": 0, "event_index": 2, "score": 0.1, "observed_bytes": 200},
            {"candidate_id": "top", "label": 1, "event_index": 1, "score": 0.8, "observed_bytes": 100},
        ]
        report = evaluate_trajectories(rows, threshold=0.5)
        self.assertEqual(report["ever_alert_fpr"]["count"], 1)
        self.assertEqual(report["terminal_fpr"]["count"], 0)

    def test_contract_qa_and_baseline_smoke(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); events_dir = root / "events"; events_dir.mkdir()
            manifest = root / "manifest.csv"
            fields = ["candidate_id", "condition", "wrapper", "transport", "site", "pair_id", "session_id", "task_id", "split_group", "flow_label_status", "label_source", "capture_point"]
            rows = []
            events = []
            index = 0
            for wrapper_index, wrapper in enumerate(("w1", "w2", "w3")):
                for pair_index in range(6):
                    pair = f"{wrapper}-pair-{pair_index}"
                    for condition in ("top", "pure"):
                        candidate = f"{pair}-{condition}"
                        rows.append({"candidate_id": candidate, "condition": condition, "wrapper": wrapper, "transport": "tcp", "site": f"site{pair_index % 3}", "pair_id": pair, "session_id": pair, "task_id": pair, "split_group": pair, "flow_label_status": "valid_flow", "label_source": "controlled_generation", "capture_point": "client_outer_egress"})
                        for event_index in range(4):
                            events.append({"candidate_id": candidate, "event_id": f"{candidate}-{event_index}", "event_index": event_index, "capture_timestamp": float(event_index), "direction": "up", "frame_length": 100 + 10 * wrapper_index + event_index, "payload_length": 20 + (condition == "top") * 5})
            with manifest.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(rows)
            with gzip.open(events_dir / "events_000.jsonl.gz", "wt", encoding="utf-8") as handle:
                for event in events:
                    handle.write(json.dumps(event) + "\n")
            report = audit(manifest, events_dir, dataset_id="synthetic")
            self.assertTrue(report["valid"], report)
            output = root / "baseline"
            summary = run(Namespace(
                manifest=manifest, events_dir=events_dir, output=output, dataset_id="synthetic",
                directions="up", budgets="2", methods="absolute,causal_prefix,pairwise,quality_separated",
                protocols="wrapper_loo", order_mode="capture_order_replay", observation_view="packet_direction", target_fpr=0.01, seed=42,
                label_scope="controlled_recapture", result_status="development_diagnostic",
            ))
            self.assertGreater(summary["metric_rows"], 0)
            self.assertTrue((output / "baseline_metrics.csv").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
