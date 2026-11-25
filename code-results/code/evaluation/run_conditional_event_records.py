#!/usr/bin/env python3
"""Development adapter for conditional-event evidence on event records.

This runner consumes the existing manifest and gzipped event-record interface,
performs deterministic group-separated development splits, and writes only
development diagnostics.  It deliberately does not create or inspect content
fingerprints.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Iterable

import numpy as np

from conditional_event_evidence import (
    ConditionalEventEvidenceModel,
    MarginalEventEvidenceModel,
    events_to_features,
)


def _read_manifest(path: Path) -> dict[str, dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        return {row["candidate_id"]: row for row in csv.DictReader(handle)}


def _read_sequences(events_dir: Path, metadata: dict[str, dict[str, str]], direction: str) -> dict[str, np.ndarray]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for path in sorted(events_dir.glob("events_*.jsonl.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                event = json.loads(line)
                candidate_id = str(event.get("candidate_id", ""))
                if candidate_id in metadata:
                    grouped[candidate_id].append(event)
    sequences: dict[str, np.ndarray] = {}
    for candidate_id, events in grouped.items():
        ordered = sorted(events, key=lambda event: int(event.get("event_index", 0)))
        selected = [event for event in ordered if event.get("direction") == direction]
        if selected:
            sequences[candidate_id] = events_to_features(selected, direction)
    return sequences


def _development_split(candidate_ids: Iterable[str], metadata: dict[str, dict[str, str]]) -> tuple[list[str], list[str]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for candidate_id in candidate_ids:
        row = metadata[candidate_id]
        group = str(row.get("split_group") or row.get("pair_id") or candidate_id)
        groups[group].append(candidate_id)
    ordered_groups = sorted(groups)
    calibration_groups = {group for index, group in enumerate(ordered_groups) if index % 5 == 0}
    calibration = [candidate_id for group in ordered_groups for candidate_id in groups[group] if group in calibration_groups]
    train = [candidate_id for group in ordered_groups for candidate_id in groups[group] if group not in calibration_groups]
    return train, calibration


def _threshold(labels: np.ndarray, scores: np.ndarray, target_fpr: float) -> float:
    negatives = np.sort(scores[labels == 0])
    if len(negatives) == 0:
        return float("nan")
    allowed = int(math.floor(target_fpr * len(negatives)))
    return float(negatives[max(0, len(negatives) - allowed - 1)])


def _metrics(labels: np.ndarray, scores: np.ndarray, threshold: float, covered: int) -> dict[str, float | int]:
    accepted = scores >= threshold if np.isfinite(threshold) else np.zeros(len(scores), dtype=bool)
    positives = labels == 1
    negatives = labels == 0
    return {
        "covered_flows": int(covered),
        "coverage": float(covered / max(len(labels), 1)),
        "unresolved_rate": float(1.0 - covered / max(len(labels), 1)),
        "tp": int(np.sum(accepted & positives)),
        "positive": int(np.sum(positives)),
        "fp": int(np.sum(accepted & negatives)),
        "negative": int(np.sum(negatives)),
        "empirical_fpr": float(np.sum(accepted & negatives) / max(np.sum(negatives), 1)),
        "recall": float(np.sum(accepted & positives) / max(np.sum(positives), 1)),
    }


def run(manifest: Path, events_dir: Path, output: Path, directions: tuple[str, ...] = ("up", "down"), target_fpr: float = 0.01) -> dict:
    metadata = _read_manifest(manifest)
    wrappers = sorted({str(row.get("wrapper", "")) for row in metadata.values()})
    rows: list[dict[str, object]] = []
    budgets: tuple[int | str, ...] = (16, 32, 64, 128, 256, "full")
    for direction in directions:
        sequences = _read_sequences(events_dir, metadata, direction)
        for target_wrapper in wrappers:
            source = [candidate_id for candidate_id in sequences if metadata[candidate_id].get("wrapper") != target_wrapper]
            test = [candidate_id for candidate_id in sequences if metadata[candidate_id].get("wrapper") == target_wrapper]
            train, calibration = _development_split(source, metadata)
            if not train or not calibration or not test:
                continue
            train_labels = [int(metadata[candidate_id].get("condition") == "top") for candidate_id in train]
            if len(set(train_labels)) < 2:
                continue
            conditional = ConditionalEventEvidenceModel().fit([sequences[candidate_id] for candidate_id in train], train_labels)
            marginal = MarginalEventEvidenceModel().fit([sequences[candidate_id] for candidate_id in train], train_labels)
            for method, model in (("conditional_event", conditional), ("marginal_event", marginal)):
                for budget in budgets:
                    def prefix(candidate_id: str) -> np.ndarray:
                        sequence = sequences[candidate_id]
                        return sequence if budget == "full" else sequence[: min(int(budget), len(sequence))]

                    calibration_ids = [candidate_id for candidate_id in calibration if len(sequences[candidate_id]) >= (0 if budget == "full" else int(budget))]
                    test_ids = [candidate_id for candidate_id in test if len(sequences[candidate_id]) >= (0 if budget == "full" else int(budget))]
                    if not calibration_ids or not test_ids:
                        continue
                    calibration_labels = np.asarray([int(metadata[candidate_id].get("condition") == "top") for candidate_id in calibration_ids])
                    if len(set(calibration_labels.tolist())) < 2:
                        continue
                    calibration_scores = np.asarray([model.score(prefix(candidate_id)) for candidate_id in calibration_ids])
                    threshold = _threshold(calibration_labels, calibration_scores, target_fpr)
                    labels = np.asarray([int(metadata[candidate_id].get("condition") == "top") for candidate_id in test_ids])
                    scores = np.asarray([model.score(prefix(candidate_id)) for candidate_id in test_ids])
                    metric = _metrics(labels, scores, threshold, len(test_ids))
                    rows.append({
                        **metric,
                        "direction": direction,
                        "target_wrapper": target_wrapper,
                        "method": method,
                        "budget": budget,
                        "train_flows": len(train),
                        "calibration_flows": len(calibration_ids),
                        "test_flows": len(test),
                        "target_fpr": target_fpr,
                        "threshold": threshold,
                    })
    output.mkdir(parents=True, exist_ok=True)
    fields = sorted({key for row in rows for key in row})
    with (output / "conditional_event_metrics.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "result_status": "development_event_record_adapter",
        "formal_claim_status": "not_formal",
        "directions": list(directions),
        "budgets": list(budgets),
        "target_fpr": target_fpr,
        "wrappers": wrappers,
        "metric_rows": len(rows),
    }
    (output / "conditional_event_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--events-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--directions", default="up,down")
    parser.add_argument("--target-fpr", type=float, default=0.01)
    args = parser.parse_args()
    summary = run(args.manifest, args.events_dir, args.output, tuple(value.strip() for value in args.directions.split(",") if value.strip()), args.target_fpr)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
