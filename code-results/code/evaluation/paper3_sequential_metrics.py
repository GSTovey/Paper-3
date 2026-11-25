#!/usr/bin/env python3
"""Flow-level sequential metrics for RQ3.

The first positive crossing is irreversible for ``ever_alert_fpr``.  A later
return to the negative class cannot erase an alert that an operational system
already emitted.
"""

from __future__ import annotations

import math
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Mapping


def wilson_interval(successes: int, trials: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if trials <= 0:
        return float("nan"), float("nan")
    p = successes / trials
    denominator = 1.0 + z * z / trials
    centre = (p + z * z / (2.0 * trials)) / denominator
    margin = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * trials)) / trials) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def _group(rows: Iterable[Mapping[str, object]]) -> dict[str, list[Mapping[str, object]]]:
    grouped: dict[str, list[Mapping[str, object]]] = defaultdict(list)
    for row in rows:
        candidate = str(row.get("candidate_id", ""))
        if candidate:
            grouped[candidate].append(row)
    for values in grouped.values():
        values.sort(key=lambda row: float(row.get("event_index", row.get("prefix_index", 0)) or 0.0))
    return grouped


def evaluate_trajectories(rows: Iterable[Mapping[str, object]], *, threshold: float, positive_label: int = 1) -> dict[str, object]:
    """Compute prefix, terminal, ever-alert and decision-cost metrics.

    Each row must contain ``candidate_id``, ``label``, ``score`` and a prefix
    position (``event_index`` or ``prefix_index``).  Optional ``budget_reached``
    and ``observed_bytes`` fields are used for coverage and cost summaries.
    """
    grouped = _group(rows)
    prefix_rows: list[dict[str, object]] = []
    flow_rows: list[dict[str, object]] = []
    for candidate_id, values in grouped.items():
        label = int(values[0].get("label", 0))
        alerts = [row for row in values if float(row.get("score", float("nan"))) >= threshold]
        first_alert = alerts[0] if alerts else None
        terminal = values[-1]
        terminal_alert = float(terminal.get("score", float("nan"))) >= threshold
        for row in values:
            is_alert = float(row.get("score", float("nan"))) >= threshold
            prefix_rows.append({"candidate_id": candidate_id, "label": label, "alert": int(is_alert), "prefix_index": int(float(row.get("event_index", row.get("prefix_index", 0)) or 0.0))})
        flow_rows.append({
            "candidate_id": candidate_id,
            "label": label,
            "ever_alert": int(first_alert is not None),
            "terminal_alert": int(terminal_alert),
            "first_alert_index": int(float(first_alert.get("event_index", first_alert.get("prefix_index", 0)) or 0.0)) if first_alert else None,
            "first_alert_bytes": int(float(first_alert.get("observed_bytes", 0) or 0)) if first_alert else None,
            "first_alert_time": float(first_alert.get("observed_span_ms", first_alert.get("elapsed_ms", 0.0)) or 0.0) if first_alert else None,
            "budget_reached": int(float(terminal.get("budget_reached", 1) or 0)),
        })

    def rate(field: str, label: int) -> dict[str, object]:
        selected = [row for row in flow_rows if row["label"] == label]
        successes = sum(int(row[field]) for row in selected)
        low, high = wilson_interval(successes, len(selected))
        return {"count": successes, "denominator": len(selected), "rate": successes / len(selected) if selected else float("nan"), "ci95_low": low, "ci95_high": high}

    negatives = [row for row in flow_rows if row["label"] != positive_label]
    positives = [row for row in flow_rows if row["label"] == positive_label]
    unresolved = sum(int(not row["budget_reached"]) for row in flow_rows)
    decision_costs = [row for row in positives if row["first_alert_index"] is not None]
    prefix_fpr = []
    by_prefix: dict[int, list[dict[str, object]]] = defaultdict(list)
    for row in prefix_rows:
        by_prefix[int(row["prefix_index"])].append(row)
    for prefix, values in sorted(by_prefix.items()):
        neg = [row for row in values if row["label"] != positive_label]
        fp = sum(int(row["alert"]) for row in neg)
        low, high = wilson_interval(fp, len(neg))
        prefix_fpr.append({"prefix_index": prefix, "fp_count": fp, "negative_count": len(neg), "fpr": fp / len(neg) if neg else float("nan"), "ci95_low": low, "ci95_high": high})
    return {
        "flow_count": len(flow_rows),
        "positive_count": len(positives),
        "negative_count": len(negatives),
        "prefix_fpr": prefix_fpr,
        "terminal_fpr": rate("terminal_alert", 0),
        "ever_alert_fpr": rate("ever_alert", 0),
        "positive_terminal_recall": rate("terminal_alert", positive_label),
        "positive_ever_alert_recall": rate("ever_alert", positive_label),
        "unresolved_rate": unresolved / len(flow_rows) if flow_rows else float("nan"),
        "unresolved_count": unresolved,
        "decision_cost": {
            "count": len(decision_costs),
            "median_event_index": _quantile([float(row["first_alert_index"]) for row in decision_costs], 0.5),
            "median_bytes": _quantile([float(row["first_alert_bytes"]) for row in decision_costs], 0.5),
            "median_time_ms": _quantile([float(row["first_alert_time"]) for row in decision_costs], 0.5),
        },
        "flow_rows": flow_rows,
    }


def _quantile(values: list[float], q: float) -> float:
    if not values:
        return float("nan")
    values = sorted(values)
    position = (len(values) - 1) * q
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return values[lower]
    weight = position - lower
    return values[lower] * (1.0 - weight) + values[upper] * weight


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trajectories", type=Path, required=True, help="JSONL or CSV prefix-score rows")
    parser.add_argument("--threshold", type=float, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.trajectories.suffix.lower() == ".csv":
        with args.trajectories.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    else:
        rows = [json.loads(line) for line in args.trajectories.read_text(encoding="utf-8").splitlines() if line.strip()]
    report = evaluate_trajectories(rows, threshold=args.threshold)
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite existing output: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
