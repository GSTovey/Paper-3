"""Environment-balanced Pure sampling and sequential tail objectives."""

from collections import defaultdict
from math import ceil

import numpy as np
import torch
from torch.nn import functional as F


def environment_ids(metadata, axis="workload_type"):
    """Use carrier and workload variant, with optional legacy region grouping."""
    if axis not in {"workload_type", "region"}:
        raise ValueError("environment axis must be workload_type or region")
    environments = []
    for row in metadata:
        workload = str(row[axis])
        if axis == "workload_type" and workload == "W4" and row.get("workload_variant"):
            workload = f"W4/{row['workload_variant']}"
        environments.append((str(row["carrier_id"]), workload))
    return environments


class PureEnvironmentSampler:
    """Draw reproducible balanced extra batches from scorable training flows only."""

    def __init__(self, flows, train, lengths, seed, environment_count=8, flows_per_environment=32):
        groups = defaultdict(list)
        for index in train:
            if flows[index]["condition"] == "pure" and lengths[index] > 0:
                key, = environment_ids((flows[index],))
                groups[key].append(index)
        self.keys = tuple(sorted(groups))
        if environment_count < 1 or environment_count > len(self.keys) or flows_per_environment < 1:
            raise ValueError(f"Cannot sample {environment_count} environments from {len(self.keys)} Pure groups")
        self.pools = tuple(np.asarray(groups[key], dtype=np.int64) for key in self.keys)
        self.environment_count = environment_count
        self.flows_per_environment = flows_per_environment
        self.rng = np.random.default_rng(seed)

    def sample(self):
        positions = self.rng.choice(len(self.keys), self.environment_count, replace=False)
        keys = tuple(self.keys[index] for index in positions)
        samples = np.stack([
            self.rng.choice(self.pools[index], self.flows_per_environment,
                            replace=len(self.pools[index]) < self.flows_per_environment)
            for index in positions
        ])
        return keys, samples


def prefix_maxima(scores, lengths):
    mask = torch.arange(scores.shape[-1], device=scores.device) < lengths.unsqueeze(-1)
    return scores.masked_fill(~mask, -torch.inf).amax(-1)


def tail_values(maxima, tail_statistic, quantile, top_fraction):
    if tail_statistic == "quantile":
        return torch.quantile(maxima, quantile, dim=-1)
    if tail_statistic == "cvar":
        count = ceil(top_fraction * maxima.shape[-1])
        return maxima.topk(count, dim=-1, sorted=False).values.mean(-1)
    raise ValueError("tail_statistic must be quantile or cvar")


def stratified_pure_tail(scores, lengths, top_fraction=.1):
    """The last two tensor dimensions are contiguous sampled flows and events."""
    if scores.ndim != 3 or scores.shape[:2] != lengths.shape or not 0 < top_fraction <= 1:
        raise ValueError("Expected aligned environments, flows, and a valid top fraction")
    return tail_values(prefix_maxima(scores, lengths), "cvar", .99, top_fraction)


def pure_environment_tail(scores, lengths, labels, environments, quantile=.99, margin=0.,
                          *, tail_statistic="quantile", top_fraction=.1, relative=False):
    if not 0 < quantile < 1 or not 0 < top_fraction <= 1:
        raise ValueError("Invalid tail quantile or fraction")
    if scores.ndim != 2 or len(environments) != len(scores):
        raise ValueError("One environment is required per score trajectory")
    maxima = prefix_maxima(scores, lengths)
    groups = defaultdict(list)
    for index in ((labels == 0) & (lengths > 0)).nonzero().flatten().tolist():
        groups[tuple(environments[index])].append(index)
    if not groups:
        return scores.sum() * 0, {"environment_counts": {}, "worst_environment": None}
    keys = sorted(groups)
    tails = torch.stack([tail_values(maxima[groups[key]], tail_statistic, quantile, top_fraction)
                         for key in keys])
    worst, position = tails.max(0)
    contrast = worst - tails.mean() if relative else worst
    penalty = F.softplus(contrast - margin)
    return penalty, dict(
        environment_counts={"|".join(key): len(groups[key]) for key in keys},
        tail_quantiles={"|".join(key): value for key, value in zip(keys, tails.detach().tolist())},
        worst_environment=list(keys[int(position)]), quantile=quantile, margin=margin,
        tail_statistic=tail_statistic, top_fraction=top_fraction, relative=relative,
    )


def objective(scores, lengths, labels, environments, weights=None,
              tail_weight=1., quantile=.99, margin=0., *, tail_statistic="quantile", top_fraction=.1,
              relative=False):
    mask = torch.arange(scores.shape[1], device=scores.device)[None, :] < lengths[:, None]
    per_event = F.binary_cross_entropy_with_logits(
        scores, labels[:, None].expand_as(scores), reduction="none")
    per_flow = (per_event * mask).sum(1) / lengths.clamp_min(1)
    valid = lengths > 0
    effective = valid.to(scores.dtype) if weights is None else weights * valid
    bce = (per_flow * effective).sum() / effective.sum().clamp_min(torch.finfo(scores.dtype).eps)
    tail, report = pure_environment_tail(scores, lengths, labels, environments, quantile, margin,
                                         tail_statistic=tail_statistic, top_fraction=top_fraction,
                                         relative=relative)
    loss = bce + tail_weight * tail
    return loss, dict(report, bce=float(bce.detach()), tail_penalty=float(tail.detach()),
                      tail_weight=tail_weight)
