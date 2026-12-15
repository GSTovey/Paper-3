"""Shared and factorized readouts for local windows with a visible connection count."""

from dataclasses import asdict

import numpy as np

from paper3_budgeted_transfer_data import FEATURES
from paper3_direction_a_readout import CONDITION_L2, fit_readout
from paper3_direction_a_refinement_features import AVAILABILITY_ORDER, Matrix
from paper3_unified_recognition import predictor


COUNT_INDEX = FEATURES.index("log_connections")
DIRECT_SUPPORT = tuple(len(FEATURES) + AVAILABILITY_ORDER.index(name) for name in ("G3_up", "G3_down"))
CONDITION = "single_connection"
STRUCTURE_SMOOTHING = 0.5


def behavior_columns(matrix, *, omit_support):
    removed = {COUNT_INDEX, *DIRECT_SUPPORT} if omit_support else {COUNT_INDEX}
    keep = [i for i in range(len(matrix.groups)) if i not in removed]
    return Matrix(matrix.x[:, keep], matrix.available[:, keep], tuple(matrix.groups[i] for i in keep))


def joint_artifact(behavior, counts, labels, weights, *, conditional):
    context = (counts == 1).astype(float)[:, None]
    fitted = fit_readout(behavior.x, behavior.available, labels, weights, context,
                         conditional=conditional, delta_l2=CONDITION_L2)
    parameters = {key: value.tolist() if isinstance(value, np.ndarray) else value
                  for key, value in asdict(fitted).items()}
    return dict(**parameters, readout="interaction", levels=[[CONDITION, True]], groups=list(behavior.groups))


def joint_scores(artifact, behavior, counts):
    contexts = [{CONDITION: count == 1} for count in counts]
    return predictor(artifact)(behavior, contexts)["score"]


def structure_evidence(counts, labels, weights):
    """Estimate structure likelihood ratios and the single-connection training prior."""
    layer = (counts >= 2).astype(int)
    mass = np.bincount(2 * labels + layer, weights=weights, minlength=4).reshape(2, 2)
    if np.any(counts < 1) or np.any(mass[:, 0] <= 0):
        raise ValueError("The behavior expert requires both source classes in the single-connection layer")
    smooth = mass + STRUCTURE_SMOOTHING
    prob = smooth / smooth.sum(axis=1, keepdims=True)
    return dict(layer_log_ratio=np.log(prob[1] / prob[0]).tolist(),
                single_prior_logit=float(np.log(mass[1, 0] / mass[0, 0])), class_by_layer_visit_mass=mass.tolist(),
                smoothing=STRUCTURE_SMOOTHING, alpha=1.)


def split_scores(counts, behavior_score, behavior_cut, count_score, count_cut):
    """Return margins for the ordinary, separately calibrated split control."""
    return np.where(counts == 1, behavior_score - behavior_cut, count_score - count_cut)


def residual_scores(counts, behavior_score, evidence):
    layer = (counts >= 2).astype(int)
    structure = np.asarray(evidence["layer_log_ratio"])[layer]
    residual = np.where(layer == 0, behavior_score - evidence["single_prior_logit"], 0.)
    return structure + evidence["alpha"] * residual
