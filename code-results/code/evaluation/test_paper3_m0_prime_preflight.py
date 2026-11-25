import unittest
from pathlib import Path
from unittest.mock import patch
import json

from paper3_m0_prime_preflight import SOURCES, audit_finalization, audit_rows


class M0PrimePreflightTest(unittest.TestCase):
    root = Path("/capture-v3")
    pair_counts = {("c2_w2", "W2"): (2, 1, 1)}

    def row(self, condition, **changes):
        campaign = "c2-w2-site-coverage"
        folder = "c2-workload-stress" if condition == "pure" else campaign
        return {
            "attempt_id": condition,
            "campaign_id": campaign,
            "workload_type": "W2",
            "permitted_use": "dev_train",
            "site_partition": "dev_v3",
            "site_fold": 1,
            "registered_domain": "example.org",
            "condition": condition,
            "eligible": True,
            "pcap_retained": True,
            "pair_id": "one-pair",
            "region": "chicago",
            "carrier_id": "ss",
            "reused_capture": condition == "pure",
            "raw_directory": str(self.root / "regions/chicago" / folder / "raw" / condition),
            **changes,
        }

    def test_accepted_reuse_and_pair(self):
        result = audit_rows({"c2_w2": [self.row("pure"), self.row("top")]}, self.root, self.pair_counts)
        self.assertEqual(result["c2_w2/W2"], {"visits": 2, "complete_pairs": 1, "reused": 1})

    def test_does_not_infer_pair_across_environments(self):
        rows = [self.row("pure"), self.row("top", carrier_id="trojan")]
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            audit_rows({"c2_w2": rows}, self.root, self.pair_counts)

    def test_rejects_sealed_partition(self):
        with self.assertRaisesRegex(ValueError, "Disallowed"):
            audit_rows({"c2_w2": [self.row("top", site_partition="confirm_S0")]}, self.root, self.pair_counts)

    def test_rejects_sealed_file_reference(self):
        raw = self.root / "regions/chicago/c6-heldout-workload/raw/top"
        with self.assertRaisesRegex(ValueError, "Unexpected raw directory"):
            audit_rows({"c2_w2": [self.row("top", raw_directory=str(raw))]}, self.root, self.pair_counts)

    def test_rejects_fold_disagreement(self):
        rows = [self.row("pure"), self.row("top", site_fold=2)]
        with self.assertRaisesRegex(ValueError, "conflicting site fold"):
            audit_rows({"c2_w2": rows}, self.root, self.pair_counts)

    def test_rejects_duplicate_capture(self):
        row = self.row("pure")
        with self.assertRaisesRegex(ValueError, "Duplicated physical capture"):
            audit_rows({"c2_w2": [row, row]}, self.root, self.pair_counts)

    def test_missing_visits_do_not_silently_change_denominator(self):
        with self.assertRaisesRegex(ValueError, "Finalization count mismatch"):
            audit_rows({"c2_w2": [self.row("pure")]}, self.root, self.pair_counts)

    def test_finalization_only_opens_allowed_manifests(self):
        finalization = self.root / "registry/collection_finalization.json"
        sources = {name: str(self.root / relative) for name, relative in SOURCES.items()}
        entries = {self.root / relative: {"tasks": [], "permitted_use": "dev_train"} for relative in SOURCES.values()}
        entries[finalization] = {
            "state": "complete",
            "manifests": {**sources, "c6_sealed": str(self.root / "sealed.json")},
        }

        def read(path):
            return json.dumps(entries[path]).encode()

        with patch.object(Path, "resolve", autospec=True, side_effect=lambda path, **_: path), \
                patch.object(Path, "read_bytes", autospec=True, side_effect=read), \
                patch("paper3_m0_prime_preflight.audit_rows", return_value={}) as check:
            result = audit_finalization(self.root)
        self.assertEqual(set(result["metadata_sha256"]), set(map(str, entries)))
        self.assertFalse(result["sealed_data_read"])
        check.assert_called_once_with({"c2_w2": [], "c5": []}, self.root)


if __name__ == "__main__":
    unittest.main()
