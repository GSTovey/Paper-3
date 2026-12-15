#!/usr/bin/env python3
"""Causal single-direction event replay and prefix-state generation."""

from __future__ import annotations

import gzip
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping

from paper3_precapture_contract import validate_event


DEFAULT_BUDGETS = (16, 32, 64, 128, 256)
OBSERVATION_VIEWS = ("packet_direction", "strict_behavior")


def canonical_direction(value: object) -> str:
    value = str(value or "").strip().lower()
    return {
        "up": "up", "client_to_proxy": "up", "client_to_server": "up",
        "down": "down", "proxy_to_client": "down", "server_to_client": "down",
    }.get(value, "unknown")


def _number(value: object, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass
class DirectionStats:
    events: int = 0
    payload_events: int = 0
    frame_bytes: int = 0
    payload_bytes: int = 0
    payload_sum: float = 0.0
    payload_sum_sq: float = 0.0
    first_timestamp: float | None = None
    last_timestamp: float | None = None
    previous_timestamp: float | None = None
    iat_count: int = 0
    iat_sum: float = 0.0
    iat_sum_sq: float = 0.0
    fin_seen: bool = False
    rst_seen: bool = False
    invalid_timestamp: bool = False

    def update(self, timestamp: float, frame_length: int, payload_length: int, *, fin: bool, rst: bool) -> None:
        if self.previous_timestamp is not None:
            delta = timestamp - self.previous_timestamp
            if delta < 0:
                self.invalid_timestamp = True
                delta = 0.0
            iat = delta * 1000.0
            self.iat_count += 1
            self.iat_sum += iat
            self.iat_sum_sq += iat * iat
        if self.first_timestamp is None:
            self.first_timestamp = timestamp
        self.previous_timestamp = timestamp
        self.last_timestamp = timestamp
        self.events += 1
        self.frame_bytes += max(frame_length, 0)
        if payload_length > 0:
            self.payload_events += 1
            self.payload_bytes += payload_length
            self.payload_sum += payload_length
            self.payload_sum_sq += payload_length * payload_length
        self.fin_seen = self.fin_seen or fin
        self.rst_seen = self.rst_seen or rst

    def snapshot(self) -> dict[str, object]:
        payload_count = max(self.payload_events, 1)
        payload_mean = self.payload_sum / payload_count
        payload_variance = max(self.payload_sum_sq / payload_count - payload_mean * payload_mean, 0.0)
        iat_count = max(self.iat_count, 1)
        iat_mean = self.iat_sum / iat_count
        iat_variance = max(self.iat_sum_sq / iat_count - iat_mean * iat_mean, 0.0)
        first = self.first_timestamp or 0.0
        last = self.last_timestamp or first
        return {
            "event_count": self.events,
            "payload_event_count": self.payload_events,
            "frame_bytes": self.frame_bytes,
            "payload_bytes": self.payload_bytes,
            "payload_mean": payload_mean,
            "payload_std": math.sqrt(payload_variance),
            "iat_mean_ms": iat_mean,
            "iat_std_ms": math.sqrt(iat_variance),
            "observed_span_ms": max(last - first, 0.0) * 1000.0,
            "fin_seen": int(self.fin_seen),
            "rst_seen": int(self.rst_seen),
            "capture_integrity_timestamp_error": int(self.invalid_timestamp),
        }


@dataclass
class ReplayState:
    direction_stats: dict[str, DirectionStats] = field(default_factory=lambda: {"up": DirectionStats(), "down": DirectionStats()})
    all_stats: DirectionStats = field(default_factory=DirectionStats)
    direction_switches: int = 0
    last_direction: str = ""
    event_errors: int = 0
    total_events: int = 0

    def update(self, event: Mapping[str, object], selected_direction: str | None) -> bool:
        errors = validate_event(event)
        if errors:
            self.event_errors += 1
            return False
        direction = canonical_direction(event.get("direction"))
        if direction not in {"up", "down"}:
            self.event_errors += 1
            return False
        self.total_events += 1
        timestamp = _number(event.get("capture_timestamp", event.get("timestamp", 0.0)))
        frame_length = int(_number(event.get("frame_length", 0)))
        payload_length = int(_number(event.get("payload_length", event.get("tcp_payload_length", 0))))
        fin = bool(event.get("fin_seen", event.get("fin", False)))
        rst = bool(event.get("rst_seen", event.get("rst", False)))
        self.all_stats.update(timestamp, frame_length, payload_length, fin=fin, rst=rst)
        if self.last_direction and self.last_direction != direction:
            self.direction_switches += 1
        self.last_direction = direction
        if selected_direction == "bidirectional" or selected_direction is None:
            return True
        if direction != selected_direction:
            return False
        self.direction_stats[direction].update(timestamp, frame_length, payload_length, fin=fin, rst=rst)
        return True

    def feature_state(self, direction: str, *, budget_reached: bool, order_mode: str, observation_view: str) -> dict[str, object]:
        if direction == "bidirectional":
            stats = self.all_stats
            switches = self.direction_switches
        elif direction in self.direction_stats:
            stats = self.direction_stats[direction]
            switches = 0
        else:
            raise ValueError(f"unknown direction={direction}")
        values = stats.snapshot()
        events = max(int(values["event_count"]), 1)
        values.update({
            "direction": direction,
            "direction_switch_count": switches,
            "direction_switch_rate": switches / events,
            "budget_reached": int(budget_reached),
            "event_errors": self.event_errors,
            "total_capture_events": self.total_events,
            "order_mode": order_mode,
            "observation_view": observation_view,
            "reverse_direction_fields_used": False,
            "termination_status": "fin" if values["fin_seen"] else ("rst" if values["rst_seen"] else "unknown"),
        })
        return values


def event_files(events_dir: Path) -> list[Path]:
    paths = sorted(events_dir.glob("events_*.jsonl.gz"))
    paths.extend(sorted(events_dir.glob("events_*.jsonl")))
    if not paths:
        raise FileNotFoundError(f"No events_*.jsonl(.gz) files in {events_dir}")
    return paths


def read_events(events_dir: Path) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    ordinal = 0
    for path in event_files(events_dir):
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                event = json.loads(line)
                event["_source_ordinal"] = ordinal
                ordinal += 1
                events.append(event)
    return events


def order_events(events: Iterable[Mapping[str, object]], order_mode: str) -> list[dict[str, object]]:
    values = [dict(event) for event in events]
    if order_mode == "arrival_order":
        key = lambda e: (_number(e.get("arrival_timestamp", float("inf"))), int(_number(e.get("event_index", 10**18))), int(_number(e.get("_source_ordinal", 0))))
    elif order_mode == "capture_order_replay":
        key = lambda e: (int(_number(e.get("event_index", 10**18))), _number(e.get("capture_timestamp", e.get("timestamp", float("inf")))), int(_number(e.get("_source_ordinal", 0))))
    else:
        raise ValueError(f"unsupported order_mode={order_mode}")
    return sorted(values, key=key)


def replay_candidate(events: Iterable[Mapping[str, object]], *, direction: str, budgets: Iterable[int] = DEFAULT_BUDGETS, order_mode: str = "capture_order_replay", observation_view: str = "packet_direction") -> dict[str, object]:
    if direction not in {"up", "down", "bidirectional"}:
        raise ValueError(direction)
    if observation_view not in OBSERVATION_VIEWS:
        raise ValueError(observation_view)
    ordered = order_events(events, order_mode)
    state = ReplayState()
    budgets = tuple(sorted(set(int(value) for value in budgets)))
    snapshots: dict[str, dict[str, object]] = {}
    next_budget = 0
    for event in ordered:
        selected = state.update(event, direction)
        if not selected:
            continue
        selected_count = state.direction_stats[direction].events if direction in state.direction_stats else state.total_events
        while next_budget < len(budgets) and selected_count >= budgets[next_budget]:
            budget = budgets[next_budget]
            snapshots[str(budget)] = state.feature_state(direction, budget_reached=True, order_mode=order_mode, observation_view=observation_view)
            next_budget += 1
    for budget in budgets[next_budget:]:
        snapshots[str(budget)] = state.feature_state(direction, budget_reached=False, order_mode=order_mode, observation_view=observation_view)
    full_reached = state.total_events > 0 if direction == "bidirectional" else state.direction_stats[direction].events > 0
    snapshots["full"] = state.feature_state(direction, budget_reached=full_reached, order_mode=order_mode, observation_view=observation_view)
    return {
        "snapshots": snapshots,
        "total_capture_events": state.total_events,
        "event_errors": state.event_errors,
        "order_mode": order_mode,
        "direction": direction,
        "observation_view": observation_view,
    }


def replay_events(events_dir: Path, candidate_ids: Iterable[str], *, direction: str, budgets: Iterable[int] = DEFAULT_BUDGETS, order_mode: str = "capture_order_replay", observation_view: str = "packet_direction") -> dict[str, dict[str, object]]:
    wanted = set(candidate_ids)
    grouped: dict[str, list[dict[str, object]]] = {candidate: [] for candidate in wanted}
    for event in read_events(events_dir):
        candidate = str(event.get("candidate_id", ""))
        if candidate in grouped:
            grouped[candidate].append(event)
    return {candidate: replay_candidate(events, direction=direction, budgets=budgets, order_mode=order_mode, observation_view=observation_view) for candidate, events in grouped.items()}
