"""Fit the frozen readout with a registered subset of phase interaction terms."""

from dataclasses import asdict

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

from paper3_budgeted_transfer_data import FEATURES
from paper3_direction_a_readout import SHARED_L2, Readout, fit_standardization
from paper3_direction_a_refinement_features import AVAILABILITY_ORDER
from paper3_unified_recognition import context_from_levels


COORDINATES = (
    *FEATURES, *AVAILABILITY_ORDER,
    *(f"{direction}_{metric}_{tail}" for direction in ("up", "down")
      for metric in ("early_time", "relative_short") for tail in ("mass", "complement")),
)


def phase_indices(levels):
    return [i for i,(field,_) in enumerate(levels) if field=="anchor_s"]


def evidence_columns(source_evidence):
    names = {r["feature"] for r in source_evidence if r["recommendation"]=="condition_specific"}
    if not names <= set(COORDINATES):
        raise ValueError("Phase recommendations contain features outside the frozen representation")
    return [i for i,name in enumerate(COORDINATES) if name in names]


def magnitude_columns(full_artifact, count):
    phase = phase_indices(full_artifact["levels"])
    coefficients = np.asarray(full_artifact["deviations"],dtype=float)[phase]
    norm = np.linalg.norm(coefficients-coefficients.mean(axis=0),axis=0)
    selected = sorted(range(len(COORDINATES)),key=lambda i:(-norm[i],i))[:count]
    return sorted(selected),norm


def phase_mask(levels, selected):
    mask = np.ones((len(levels),len(COORDINATES)),dtype=bool)
    for row in phase_indices(levels):
        mask[row] = np.isin(np.arange(len(COORDINATES)),selected)
    return mask


def fit_masked(matrix, labels, weights, train_rows, levels, mask):
    """Use the original weighted L2 objective on just the permitted interactions."""
    x, available, groups = matrix
    context = context_from_levels(train_rows,levels)
    if mask.shape!=(context.shape[1],x.shape[1]):
        raise ValueError("Incorrect condition/feature mask")
    center, scale = fit_standardization(x,available,weights)
    z = (x-center)/scale*available
    interactions = (context[:,:,None]*z[:,None,:]).reshape(len(x),mask.size)
    expanded = np.column_stack((np.ones(len(z)),z,context,interactions[:,mask.ravel()]))
    penalty = np.full(expanded.shape[1],SHARED_L2)
    penalty[0] = 0.
    total_weight = weights.sum()

    def criterion(theta):
        s = expanded@theta
        penalized = penalty*theta
        loss = weights@(np.logaddexp(0.,s)-labels*s) + .5*penalized@theta
        gradient = expanded.T@(weights*(expit(s)-labels)) + penalized
        return loss/total_weight,gradient/total_weight

    result = minimize(criterion,np.zeros(expanded.shape[1]),jac=True,method="L-BFGS-B",
                      options=dict(maxiter=1000,ftol=1e-13,gtol=1e-7))
    if not result.success or not np.isfinite(result.x).all():
        raise RuntimeError(f"Masked frozen readout did not converge: {result.message}")
    theta = result.x
    end_shared = 1+x.shape[1]
    end_context = end_shared+context.shape[1]
    deviations = np.zeros(mask.shape)
    deviations[mask] = theta[end_context:]
    fitted = Readout(center,scale,float(theta[0]),theta[end_shared:end_context],theta[1:end_shared],deviations)
    parameters = {key:value.tolist() if isinstance(value,np.ndarray) else value
                  for key,value in asdict(fitted).items()}
    return parameters | dict(readout="interaction",levels=levels,groups=list(groups)),expanded.shape[1]
