#!/usr/bin/env python3
"""Small mechanism tests; they do not use formal capture data."""

from __future__ import annotations

import sys
import unittest
import csv
import gzip
import json
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MODEL_PATH = HERE.parent / "models" / "conditional_event_evidence.py"
sys.path.insert(0, str(MODEL_PATH.parent))
sys.path.insert(0, str(HERE))
from conditional_event_evidence import ConditionalEventEvidenceModel, events_to_features
import run_conditional_event_synthetic as runner
from run_conditional_event_records import run as run_record_adapter


class ConditionalEventEvidenceTests(unittest.TestCase):
    def test_future_events_do_not_change_prefix_evidence(self) -> None:
        rng = np.random.default_rng(4)
        train = [rng.normal(size=(12, 2)) for _ in range(12)]
        labels = [0] * 6 + [1] * 6
        model = ConditionalEventEvidenceModel().fit(train, labels)
        prefix = train[0][:5]
        altered_future = np.vstack([prefix, np.full((7, 2), 99.0)])
        np.testing.assert_allclose(model.trace(prefix).cumulative, model.trace(altered_future).cumulative[:5])

    def test_synthetic_mechanism_is_causal_and_fails_when_dependence_is_destroyed(self) -> None:
        result = runner.run(seed=42, count=60)
        self.assertGreater(result["conditional_auc"], 0.80, result)
        self.assertGreater(result["conditional_auc"], result["marginal_auc"] + 0.20, result)
        self.assertLess(abs(result["destroyed_auc"] - 0.50), 0.15, result)
        self.assertLess(result["causal_prefix_max_difference"], 1e-10, result)

    def test_rejects_non_finite_events(self) -> None:
        model = ConditionalEventEvidenceModel()
        with self.assertRaises(ValueError):
            model.fit([np.array([[0.0], [np.nan]])], [0])

    def test_uses_single_direction_event_interface(self) -> None:
        events = [
            {"direction": "up", "capture_timestamp": 1.0, "frame_length": 100, "payload_length": 20},
            {"direction": "down", "capture_timestamp": 1.1, "frame_length": 500, "payload_length": 400},
            {"direction": "up", "capture_timestamp": 1.2, "frame_length": 110, "payload_length": 10},
        ]
        features = events_to_features(events, "up")
        self.assertEqual(features.shape, (2, 5))
        self.assertAlmostEqual(features[1, 2], np.log1p(200.0))

    def test_event_record_adapter_writes_development_metrics(self) -> None:
        fields = ["candidate_id", "condition", "wrapper", "pair_id", "split_group"]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            events_dir = root / "events"
            events_dir.mkdir()
            manifest = root / "manifest.csv"
            rows = []
            events = []
            for wrapper_index, wrapper in enumerate(("w1", "w2", "w3")):
                for pair_index in range(10):
                    pair_id = f"{wrapper}-pair-{pair_index}"
                    for condition in ("pure", "top"):
                        candidate_id = f"{pair_id}-{condition}"
                        rows.append({"candidate_id": candidate_id, "condition": condition, "wrapper": wrapper, "pair_id": pair_id, "split_group": pair_id})
                        for event_index in range(20):
                            events.append({
                                "candidate_id": candidate_id,
                                "event_index": event_index,
                                "capture_timestamp": float(event_index),
                                "direction": "up",
                                "frame_length": 100 + wrapper_index + event_index,
                                "payload_length": 20 + (condition == "top") * 3,
                            })
            with manifest.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
            with gzip.open(events_dir / "events_000.jsonl.gz", "wt", encoding="utf-8") as handle:
                for event in events:
                    handle.write(json.dumps(event) + "\n")
            summary = run_record_adapter(manifest, events_dir, root / "results", directions=("up",))
            self.assertGreater(summary["metric_rows"], 0)
            self.assertTrue((root / "results" / "conditional_event_metrics.csv").exists())
            self.assertEqual(summary["formal_claim_status"], "not_formal")


if __name__ == "__main__":
    unittest.main(verbosity=2)
