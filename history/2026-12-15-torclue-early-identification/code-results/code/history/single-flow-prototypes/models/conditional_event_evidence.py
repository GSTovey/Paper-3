#!/usr/bin/env python3
"""Minimal conditional-event evidence learner for Paper#3.

This module is a data-independent prototype of the proposed mechanism.  It
fits one conditional event model for each class and reports the per-event
log-likelihood ratio.  The encoder is deliberately replaceable: the
prototype isolates the evidence objective before a neural implementation is
selected.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence, Union

import numpy as np


ArrayLike = Union[Sequence[Sequence[float]], np.ndarray]


def events_to_features(events: Iterable[dict], direction: str) -> np.ndarray:
    """Convert the existing event-record shape into causal model features.

    The caller supplies events in the chosen replay order.  This function
    filters to one direction and computes IAT from that observed order; it does
    not infer arrival order or inspect the opposite direction.
    """

    rows: list[list[float]] = []
    previous_timestamp: float | None = None
    for event in events:
        if event.get("direction") != direction:
            continue
        timestamp = float(event.get("capture_timestamp", 0.0) or 0.0)
        iat = 0.0 if previous_timestamp is None else max(0.0, timestamp - previous_timestamp)
        previous_timestamp = timestamp
        rows.append(
            [
                math.log1p(float(event.get("frame_length", 0) or 0)),
                math.log1p(float(event.get("payload_length", 0) or 0)),
                math.log1p(iat * 1000.0),
                float(bool(event.get("fin_seen", False))),
                float(bool(event.get("rst_seen", False))),
            ]
        )
    if not rows:
        raise ValueError(f"no events available for direction {direction!r}")
    return np.asarray(rows, dtype=np.float64)


def _as_sequence(value: ArrayLike, feature_count: int | None = None) -> np.ndarray:
    array = np.asarray(value, dtype=np.float64)
    if array.ndim != 2 or array.shape[0] == 0:
        raise ValueError("each sequence must be a non-empty two-dimensional array")
    if feature_count is not None and array.shape[1] != feature_count:
        raise ValueError("all sequences must use the same feature count")
    if not np.isfinite(array).all():
        raise ValueError("sequence contains a non-finite event")
    return array


def _normal_log_prob(value: np.ndarray, mean: np.ndarray, variance: np.ndarray) -> float:
    return float(
        np.sum(-0.5 * (np.log(2.0 * np.pi * variance) + ((value - mean) ** 2) / variance))
    )


def _ridge_regression(inputs: np.ndarray, targets: np.ndarray, ridge: float) -> np.ndarray:
    gram = np.einsum("ni,nj->ij", inputs, inputs, optimize=True)
    gram += ridge * np.eye(gram.shape[0], dtype=np.float64)
    cross = np.einsum("ni,nj->ij", inputs, targets, optimize=True)
    return np.linalg.solve(gram, cross)


@dataclass(frozen=True)
class EvidenceTrace:
    """Causal evidence produced for one observed prefix."""

    increments: np.ndarray
    cumulative: np.ndarray
    logp_top: np.ndarray
    logp_pure: np.ndarray


class _ConditionalGaussian:
    def __init__(self, feature_count: int, ridge: float, variance_floor: float) -> None:
        self.feature_count = feature_count
        self.ridge = ridge
        self.variance_floor = variance_floor
        self.first_mean: np.ndarray | None = None
        self.first_variance: np.ndarray | None = None
        self.weights: np.ndarray | None = None
        self.variance: np.ndarray | None = None

    def fit(self, sequences: Sequence[np.ndarray]) -> None:
        if not sequences:
            raise ValueError("at least one sequence is required for each class")
        first_events = np.vstack([sequence[0] for sequence in sequences])
        self.first_mean = first_events.mean(axis=0)
        self.first_variance = np.maximum(first_events.var(axis=0), self.variance_floor)

        if not any(len(sequence) > 1 for sequence in sequences):
            self.weights = np.zeros((1 + self.feature_count, self.feature_count), dtype=np.float64)
            self.weights[0] = self.first_mean
            self.variance = self.first_variance.copy()
            return

        inputs = []
        targets = []
        for sequence in sequences:
            if len(sequence) < 2:
                continue
            inputs.append(np.concatenate([np.ones((len(sequence) - 1, 1)), sequence[:-1]], axis=1))
            targets.append(sequence[1:])
        design = np.vstack(inputs)
        target = np.vstack(targets)
        self.weights = _ridge_regression(design, target, self.ridge)
        residual = target - np.einsum("ni,ij->nj", design, self.weights, optimize=True)
        self.variance = np.maximum(residual.var(axis=0), self.variance_floor)

    def log_prob(self, sequence: np.ndarray) -> np.ndarray:
        if self.first_mean is None or self.first_variance is None or self.weights is None or self.variance is None:
            raise RuntimeError("model has not been fitted")
        values = [
            _normal_log_prob(sequence[0], self.first_mean, self.first_variance)
        ]
        if len(sequence) > 1:
            design = np.concatenate([np.ones((len(sequence) - 1, 1)), sequence[:-1]], axis=1)
            means = np.einsum("ni,ij->nj", design, self.weights, optimize=True)
            values.extend(
                _normal_log_prob(event, mean, self.variance)
                for event, mean in zip(sequence[1:], means)
            )
        return np.asarray(values, dtype=np.float64)


class ConditionalEventEvidenceModel:
    """Class-conditional next-event model with causal likelihood-ratio output.

    ``fit`` uses labels only to select the class-conditional event model.  At
    inference time a single sequence is sufficient; no pair or future event is
    read.  The returned score is the cumulative log-likelihood ratio
    ``log p(event | history, ToP) - log p(event | history, Pure)``.
    """

    def __init__(self, ridge: float = 1e-3, variance_floor: float = 1e-4) -> None:
        if ridge < 0 or variance_floor <= 0:
            raise ValueError("ridge must be non-negative and variance_floor must be positive")
        self.ridge = float(ridge)
        self.variance_floor = float(variance_floor)
        self.feature_count: int | None = None
        self._models: dict[int, _ConditionalGaussian] = {}

    def fit(self, sequences: Iterable[ArrayLike], labels: Iterable[int]) -> "ConditionalEventEvidenceModel":
        values = [_as_sequence(sequence, self.feature_count) for sequence in sequences]
        targets = np.asarray(list(labels), dtype=np.int64)
        if len(values) != len(targets) or len(values) == 0:
            raise ValueError("sequences and labels must be non-empty and have equal length")
        if not set(targets.tolist()).issubset({0, 1}):
            raise ValueError("labels must be 0 (Pure) or 1 (ToP)")
        self.feature_count = int(values[0].shape[1])
        if any(sequence.shape[1] != self.feature_count for sequence in values):
            raise ValueError("all sequences must use the same feature count")
        for label in (0, 1):
            class_sequences = [sequence for sequence, target in zip(values, targets) if target == label]
            if not class_sequences:
                raise ValueError(f"missing class {label}")
            model = _ConditionalGaussian(self.feature_count, self.ridge, self.variance_floor)
            model.fit(class_sequences)
            self._models[label] = model
        return self

    def trace(self, sequence: ArrayLike) -> EvidenceTrace:
        if self.feature_count is None:
            raise RuntimeError("model has not been fitted")
        values = _as_sequence(sequence, self.feature_count)
        logp_pure = self._models[0].log_prob(values)
        logp_top = self._models[1].log_prob(values)
        increments = logp_top - logp_pure
        return EvidenceTrace(
            increments=increments,
            cumulative=np.cumsum(increments),
            logp_top=logp_top,
            logp_pure=logp_pure,
        )

    def score(self, sequence: ArrayLike) -> float:
        return float(self.trace(sequence).cumulative[-1])

    def score_prefixes(self, sequence: ArrayLike, budgets: Sequence[int]) -> dict[int, float | None]:
        values = _as_sequence(sequence, self.feature_count)
        return {
            int(budget): (self.score(values[: int(budget)]) if len(values) >= int(budget) else None)
            for budget in budgets
        }


class MarginalEventEvidenceModel(ConditionalEventEvidenceModel):
    """Absolute-event ablation that ignores the preceding event."""

    def fit(self, sequences: Iterable[ArrayLike], labels: Iterable[int]) -> "MarginalEventEvidenceModel":
        values = [_as_sequence(sequence, self.feature_count) for sequence in sequences]
        targets = np.asarray(list(labels), dtype=np.int64)
        if len(values) != len(targets) or len(values) == 0:
            raise ValueError("sequences and labels must be non-empty and have equal length")
        if not set(targets.tolist()).issubset({0, 1}):
            raise ValueError("labels must be 0 (Pure) or 1 (ToP)")
        self.feature_count = int(values[0].shape[1])
        for label in (0, 1):
            events = np.vstack([sequence for sequence, target in zip(values, targets) if target == label])
            model = _ConditionalGaussian(self.feature_count, self.ridge, self.variance_floor)
            model.first_mean = events.mean(axis=0)
            model.first_variance = np.maximum(events.var(axis=0), self.variance_floor)
            model.weights = np.zeros((1 + self.feature_count, self.feature_count), dtype=np.float64)
            model.weights[0] = model.first_mean
            model.variance = model.first_variance.copy()
            self._models[label] = model
        return self
