#!/usr/bin/env python3
"""Synthetic mechanism test for conditional-event evidence learning.

The output is development evidence for the mechanism only.  It is not a
traffic result and does not use project capture data.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Iterable

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from conditional_event_evidence import ConditionalEventEvidenceModel, MarginalEventEvidenceModel


def _generate_sequence(label: int, environment: int, length: int, rng: np.random.Generator, destroyed: bool = False) -> np.ndarray:
    coefficient = 0.78 if label == 1 else -0.78
    if destroyed:
        coefficient = 0.0
    scale = (0.65, 1.45, 0.9)[environment]
    offset = (-1.5, 2.0, 0.75)[environment]
    values = np.zeros((length, 3), dtype=np.float64)
    values[0] = rng.normal(0.0, 1.0, size=3)
    for index in range(1, length):
        noise = rng.normal(0.0, 0.35, size=3)
        values[index] = coefficient * values[index - 1] + noise
    values = values * scale + offset
    if destroyed:
        values = values[rng.permutation(length)]
    return values


def _dataset(rng: np.random.Generator, count: int, environment: int, destroyed: bool = False) -> tuple[list[np.ndarray], list[int]]:
    sequences: list[np.ndarray] = []
    labels: list[int] = []
    for label in (0, 1):
        for _ in range(count):
            sequences.append(_generate_sequence(label, environment, 32, rng, destroyed=destroyed))
            labels.append(label)
    return sequences, labels


def _auc(labels: Iterable[int], scores: Iterable[float]) -> float:
    y = np.asarray(list(labels), dtype=np.int64)
    s = np.asarray(list(scores), dtype=np.float64)
    positives = s[y == 1]
    negatives = s[y == 0]
    if len(positives) == 0 or len(negatives) == 0:
        raise ValueError("AUC requires both classes")
    comparisons = positives[:, None] - negatives[None, :]
    return float((np.sum(comparisons > 0) + 0.5 * np.sum(comparisons == 0)) / comparisons.size)


def run(seed: int = 42, count: int = 80) -> dict:
    rng = np.random.default_rng(seed)
    train_sequences: list[np.ndarray] = []
    train_labels: list[int] = []
    for environment in (0, 1):
        sequences, labels = _dataset(rng, count, environment)
        train_sequences.extend(sequences)
        train_labels.extend(labels)
    test_sequences, test_labels = _dataset(rng, count, 2)
    conditional = ConditionalEventEvidenceModel().fit(train_sequences, train_labels)
    marginal = MarginalEventEvidenceModel().fit(train_sequences, train_labels)
    conditional_scores = [conditional.score(sequence) for sequence in test_sequences]
    marginal_scores = [marginal.score(sequence) for sequence in test_sequences]

    destroyed_train, destroyed_labels = _dataset(rng, count, 0, destroyed=True)
    destroyed_test, destroyed_test_labels = _dataset(rng, count, 2, destroyed=True)
    destroyed_model = ConditionalEventEvidenceModel().fit(destroyed_train, destroyed_labels)
    destroyed_scores = [destroyed_model.score(sequence) for sequence in destroyed_test]

    probe = test_sequences[0]
    prefix = conditional.trace(probe[:12]).cumulative
    extended = conditional.trace(np.vstack([probe[:12], probe[12:]])).cumulative[:12]
    causal_prefix_max_difference = float(np.max(np.abs(prefix - extended)))
    return {
        "result_status": "development_synthetic_only",
        "seed": seed,
        "train_environments": [0, 1],
        "test_environment": 2,
        "conditional_auc": _auc(test_labels, conditional_scores),
        "marginal_auc": _auc(test_labels, marginal_scores),
        "destroyed_auc": _auc(destroyed_test_labels, destroyed_scores),
        "causal_prefix_max_difference": causal_prefix_max_difference,
        "interpretation": {
            "conditional_vs_marginal": "conditional event model should use temporal dependence when the class marginals are similar",
            "destroyed_process": "destroyed process should not retain reliable class evidence",
            "causality": "prefix evidence must be unchanged when future events are appended",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--count", type=int, default=80)
    args = parser.parse_args()
    result = run(seed=args.seed, count=args.count)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
