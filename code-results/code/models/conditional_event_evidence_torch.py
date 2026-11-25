#!/usr/bin/env python3
"""PyTorch implementation of the conditional-event evidence objective.

The module mirrors the NumPy mechanism prototype while keeping the causal GRU
backbone replaceable.  It is prepared for the existing prefix batch interface;
the local environment used for this development pass does not include
PyTorch, so execution is deferred to the training environment.
"""

from __future__ import annotations

from typing import Dict

import torch
from torch import Tensor, nn
from torch.nn.utils.rnn import pack_padded_sequence, pad_packed_sequence


class ConditionalEventEvidenceGRU(nn.Module):
    """Causal GRU with class-conditional next-event likelihoods."""

    def __init__(self, feature_dim: int = 5, hidden: int = 64, min_scale: float = 1e-3) -> None:
        super().__init__()
        if feature_dim <= 0 or hidden <= 0 or min_scale <= 0:
            raise ValueError("feature_dim, hidden and min_scale must be positive")
        self.feature_dim = feature_dim
        self.hidden = hidden
        self.min_scale = min_scale
        self.gru = nn.GRU(feature_dim, hidden, batch_first=True)
        self.top_head = nn.Linear(hidden, 2 * feature_dim)
        self.pure_head = nn.Linear(hidden, 2 * feature_dim)
        self.first_top = nn.Parameter(torch.zeros(2, feature_dim))
        self.first_pure = nn.Parameter(torch.zeros(2, feature_dim))

    def _distribution(self, history: Tensor, head: nn.Linear, first: Tensor) -> tuple[Tensor, Tensor]:
        params = head(history).view(history.shape[0], history.shape[1], 2, self.feature_dim)
        means = params[:, :, 0, :]
        log_scales = params[:, :, 1, :].clamp(-7.0, 5.0)
        scales = torch.nn.functional.softplus(log_scales) + self.min_scale
        means = means.clone()
        scales = scales.clone()
        means[:, 0, :] = first[0]
        scales[:, 0, :] = torch.nn.functional.softplus(first[1]) + self.min_scale
        return means, scales

    @staticmethod
    def _log_prob(values: Tensor, means: Tensor, scales: Tensor) -> Tensor:
        normalized = (values - means) / scales
        return (-0.5 * (normalized.square() + 2.0 * torch.log(scales) + torch.log(torch.tensor(2.0 * torch.pi, device=values.device)))).sum(dim=-1)

    def forward(self, x: Tensor, lengths: Tensor, labels: Tensor | None = None) -> Dict[str, Tensor]:
        if x.ndim != 3 or x.shape[-1] != self.feature_dim:
            raise ValueError("x must have shape [batch, time, feature_dim]")
        if lengths.ndim != 1 or lengths.shape[0] != x.shape[0]:
            raise ValueError("lengths must have shape [batch]")
        if torch.any(lengths < 1) or torch.any(lengths > x.shape[1]):
            raise ValueError("lengths must be within the padded sequence range")
        packed = pack_padded_sequence(x, lengths.detach().cpu(), batch_first=True, enforce_sorted=False)
        packed_hidden, _ = self.gru(packed)
        hidden, _ = pad_packed_sequence(packed_hidden, batch_first=True, total_length=x.shape[1])
        history = torch.zeros_like(hidden)
        if x.shape[1] > 1:
            history[:, 1:, :] = hidden[:, :-1, :]
        top_means, top_scales = self._distribution(history, self.top_head, self.first_top)
        pure_means, pure_scales = self._distribution(history, self.pure_head, self.first_pure)
        top_logp = self._log_prob(x, top_means, top_scales)
        pure_logp = self._log_prob(x, pure_means, pure_scales)
        mask = torch.arange(x.shape[1], device=x.device)[None, :] < lengths[:, None]
        increments = torch.where(mask, top_logp - pure_logp, torch.zeros_like(top_logp))
        cumulative = torch.cumsum(increments, dim=1)
        output: Dict[str, Tensor] = {
            "increments": increments,
            "cumulative": cumulative,
            "evidence": cumulative[torch.arange(x.shape[0], device=x.device), lengths - 1],
            "top_logp": top_logp,
            "pure_logp": pure_logp,
            "mask": mask,
        }
        if labels is not None:
            if labels.ndim != 1 or labels.shape[0] != x.shape[0]:
                raise ValueError("labels must have shape [batch]")
            selected = torch.where(labels[:, None].bool(), top_logp, pure_logp)
            output["conditional_nll"] = -(selected * mask).sum() / mask.sum().clamp_min(1)
        return output
