"""Unlabeled calibration of per-flow maximum scores.

The finite-sample tail statement is marginal under exchangeability.
The mixture identity additionally needs a valid contamination upper bound.
"""
from dataclasses import asdict, dataclass, replace
import math
import numpy as np

@dataclass(frozen=True)
class CalibrationResult:
    threshold: float
    mixture_tail_alpha: float
    target_fpr_budget: float
    pi_upper: float
    sample_count: int
    group: str
    used_fallback: bool
    reference_sample_count: int
    order_rank: int
    empirical_mixture_tail: float
    quantile_rule: str = "ceil((n+1)*(1-alpha)); reject score >= nextafter(order_stat,+inf)"

def conservative_threshold(scores, tail_alpha):
    values = np.asarray(scores, dtype=float)
    if values.ndim != 1 or values.size == 0 or not np.isfinite(values).all():
        raise ValueError("scores must be a nonempty finite vector")
    if not 0 < tail_alpha < 1:
        raise ValueError("tail_alpha must lie in (0,1)")
    rank = math.ceil((len(values) + 1) * (1 - tail_alpha))
    if rank > len(values):
        return float("inf")
    return float(np.nextafter(np.sort(values)[rank - 1], np.inf))

def fit_unlabeled_mixture_calibrator(flow_max_scores, target_fpr, pi_upper,
                                    group_ids=None, min_group_size=100):
    values = np.asarray(flow_max_scores, dtype=float)
    if values.ndim != 1 or values.size == 0 or not np.isfinite(values).all():
        raise ValueError("flow_max_scores must be a nonempty finite vector")
    if not 0 < target_fpr < 1 or not 0 <= pi_upper < 1:
        raise ValueError("invalid risk budget or contamination bound")
    if not isinstance(min_group_size, int) or min_group_size < 1:
        raise ValueError("min_group_size must be a positive integer")
    alpha = float(target_fpr * (1 - pi_upper))
    rank = math.ceil((len(values) + 1) * (1 - alpha))
    threshold = conservative_threshold(values, alpha)
    global_result = CalibrationResult(
        threshold, alpha, target_fpr, pi_upper, len(values), "global", False,
        len(values), rank, float(np.mean(values >= threshold)))
    output = {"global": global_result}
    if group_ids is None:
        return output
    groups = np.asarray(list(group_ids), dtype=str)
    if len(groups) != len(values):
        raise ValueError("group_ids length mismatch")
    if "global" in groups:
        raise ValueError("global is a reserved group name")
    for name in sorted(set(groups)):
        selected = values[groups == name]
        if len(selected) < min_group_size:
            output[name] = replace(global_result, group=name, sample_count=len(selected),
                                   used_fallback=True)
            continue
        fitted = fit_unlabeled_mixture_calibrator(selected, target_fpr, pi_upper)["global"]
        output[name] = replace(fitted, group=name)
    return output

def to_record(result):
    record = asdict(result)
    record["threshold_is_infinite"] = math.isinf(result.threshold)
    if record["threshold_is_infinite"]:
        record["threshold"] = None
    return record
