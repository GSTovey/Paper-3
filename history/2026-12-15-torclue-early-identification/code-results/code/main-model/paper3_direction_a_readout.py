"""Shared and condition-varying logistic readouts over any grouped representation."""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit


FIT_SEED = 42
SHARED_L2 = 1.
CONDITION_L2 = 4.
PAIR_STRENGTH = 1.


def context_columns(training, testing, mode):
    """Encode the inputs available to the declared observer, using training levels."""
    if mode not in {"outer", "known"}:
        raise ValueError(f"Invalid observation mode: {mode}")
    fields = ["transport", "anchor_s"]
    if mode == "known":
        fields.append("workload")
    levels = []
    for field in fields:
        observed = {row[field] for row in training if row[field] is not None}
        if len(observed) > 1:
            levels.extend((field, level) for level in sorted(observed))

    def encode(rows):
        return np.asarray([[r[field] == level for field, level in levels] for r in rows], dtype=float)

    return encode(training), encode(testing)


def fit_standardization(x, available, weights):
    support = available * weights[:, None]
    n = support.sum(axis=0)
    denominator = np.where(n > 0, n, 1.)
    center = (support * x).sum(axis=0) / denominator
    variance = (support * np.square(x - center)).sum(axis=0) / denominator
    scale = np.where(variance > 1e-24, np.sqrt(variance), 1.)
    return center, scale


@dataclass(frozen=True)
class Readout:
    center: np.ndarray
    scale: np.ndarray
    intercept: float
    context_bias: np.ndarray
    shared: np.ndarray
    deviations: np.ndarray

    def predict(self, x, available, context, groups):
        z = (x - self.center) / self.scale * available
        shared = z * self.shared
        local_weights = context @ self.deviations
        conditional = z * local_weights
        base = self.intercept + context @ self.context_bias
        contribution = shared + conditional
        names = tuple(dict.fromkeys(groups))
        index = np.asarray(groups)
        output = dict(
            score=base + contribution.sum(axis=1),
            intercept=base,
            contributions={name: contribution[:, index == name].sum(axis=1) for name in names},
            shared={name: shared[:, index == name].sum(axis=1) for name in names},
            conditional={name: conditional[:, index == name].sum(axis=1) for name in names},
        )
        if x.shape[1] >= 5 and groups[4] == "G0":
            output["count_coefficient"] = (self.shared[4] + local_weights[:, 4]) / self.scale[4]
        return output


def fit_readout(x, available, labels, weights, context, *, conditional=False,
                pair_indices=None, delta_l2=CONDITION_L2):
    """Fit weighted visit BCE, optionally with same-condition pair logistic loss."""
    center, scale = fit_standardization(x, available, weights)
    z = (x - center) / scale * available
    n, p = z.shape
    k = context.shape[1]
    matrix = [np.ones((n, 1)), z, context]
    if conditional and k:
        matrix.append((context[:, :, None] * z[:, None, :]).reshape(n, k * p))
    expanded = np.concatenate(matrix, axis=1)
    penalty = np.full(expanded.shape[1], SHARED_L2)
    penalty[0] = 0.
    penalty[1 + p + k:] = delta_l2

    contrasts = pair_weights = None
    if pair_indices is not None:
        pos, neg = pair_indices
        if (not np.all(labels[pos] == 1) or not np.all(labels[neg] == 0)
                or not np.array_equal(context[pos], context[neg])
                or not np.array_equal(weights[pos], weights[neg])):
            raise ValueError("Training pairs disagree on labels, available conditions, or weights")
        contrasts = expanded[pos] - expanded[neg]
        pair_weights = PAIR_STRENGTH * weights[pos]

    # Rescale the entire objective for numerical conditioning without changing the solution.
    total_weight = weights.sum()

    def objective(theta):
        score = expanded @ theta
        value = weights @ (np.logaddexp(0., score) - labels * score)
        gradient = expanded.T @ (weights * (expit(score) - labels))
        value += .5 * (penalty * theta) @ theta
        gradient += penalty * theta
        if contrasts is not None:
            difference = contrasts @ theta
            value += pair_weights @ np.logaddexp(0., -difference)
            gradient -= contrasts.T @ (pair_weights * expit(-difference))
        return value / total_weight, gradient / total_weight

    result = minimize(objective, np.zeros(expanded.shape[1]), jac=True, method="L-BFGS-B",
                      options=dict(maxiter=1000, ftol=1e-13, gtol=1e-7))
    if not result.success or not np.isfinite(result.x).all():
        raise RuntimeError(f"Logistic optimization did not converge: {result.message}")
    theta = result.x
    end_shared = 1 + p
    end_context = end_shared + k
    deviations = theta[end_context:].reshape(k, p) if conditional and k else np.zeros((k, p))
    return Readout(center, scale, float(theta[0]), theta[end_shared:end_context], theta[1:end_shared],
                   deviations)
