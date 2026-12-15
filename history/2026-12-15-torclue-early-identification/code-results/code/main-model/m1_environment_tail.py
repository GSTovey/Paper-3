"""Prepared M1 BCE objective with worst-environment Pure sequential tail risk."""
import torch
from torch.nn import functional as F

def environment_ids(metadata, axis="workload_type"):
    """Use carrier x workload; axis='region' replays the earlier prototype."""
    if axis not in {"workload_type", "region"}:
        raise ValueError("environment axis must be workload_type or region")
    return [(str(row["carrier_id"]), str(row[axis])) for row in metadata]

def pure_environment_tail(scores, lengths, labels, environments, quantile=.99, margin=0.):
    if not 0 < quantile < 1:
        raise ValueError("quantile must lie in (0,1)")
    if scores.ndim != 2 or len(environments) != len(scores):
        raise ValueError("one environment is required per score trajectory")
    mask = torch.arange(scores.shape[1], device=scores.device)[None, :] < lengths[:, None]
    maxima = scores.masked_fill(~mask, -torch.inf).amax(1)
    eligible = (labels == 0) & (lengths > 0)
    groups = {}
    for i, environment in enumerate(environments):
        if bool(eligible[i]):
            groups.setdefault(tuple(environment), []).append(i)
    if not groups:
        return scores.sum() * 0, {"environment_counts": {}, "worst_environment": None}
    keys = sorted(groups)
    tails = torch.stack([torch.quantile(maxima[groups[key]], quantile) for key in keys])
    worst, position = tails.max(0)
    penalty = F.softplus(worst - margin)
    return penalty, dict(
        environment_counts={"|".join(key): len(groups[key]) for key in keys},
        tail_quantiles={"|".join(key): float(value.detach()) for key, value in zip(keys, tails)},
        worst_environment=list(keys[int(position)]), quantile=quantile, margin=margin)

def objective(scores, lengths, labels, environments, weights=None,
              tail_weight=1., quantile=.99, margin=0.):
    mask = torch.arange(scores.shape[1], device=scores.device)[None, :] < lengths[:, None]
    per_event = F.binary_cross_entropy_with_logits(
        scores, labels[:, None].expand_as(scores), reduction="none")
    per_flow = (per_event * mask).sum(1) / lengths.clamp_min(1)
    valid = lengths > 0
    effective = valid.to(scores.dtype) if weights is None else weights * valid
    bce = (per_flow * effective).sum() / effective.sum().clamp_min(torch.finfo(scores.dtype).eps)
    tail, report = pure_environment_tail(scores, lengths, labels, environments, quantile, margin)
    loss = bce + tail_weight * tail
    return loss, dict(report, bce=float(bce.detach()), tail_penalty=float(tail.detach()),
                      tail_weight=tail_weight)

