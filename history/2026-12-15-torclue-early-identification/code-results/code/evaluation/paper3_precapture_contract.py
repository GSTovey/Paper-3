#!/usr/bin/env python3
"""Shared data-contract helpers for the Paper#3 pre-capture infrastructure.

The contract keeps event values, metadata, and labels logically separate.  It
accepts the legacy operational-scope manifest for development diagnostics but
does not treat its labels as independent flow truth.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Iterable, Mapping


EVENT_FIELDS = {
    "event_id", "pcap_id", "candidate_id", "sensor_id", "capture_block_id",
    "outer_connection_id", "stream_id", "event_index", "capture_timestamp",
    "arrival_timestamp", "timestamp_source", "direction", "frame_length",
    "payload_length", "transport", "fin_seen", "rst_seen",
}

METADATA_FIELDS = {
    "candidate_id", "pcap_id", "task_id", "pair_id", "session_id",
    "capture_block_id", "wrapper", "transport", "server_id", "client_id",
    "capture_point", "sensor_id", "outer_connection_id", "site",
    "config_profile", "config_sha256", "split_group", "capture_quality_status",
    "mapping_confidence", "connection_multiplexed", "dataset_id", "window_id",
}

LABEL_FIELDS = {
    "candidate_id", "condition", "flow_label_status", "label_source",
    "label_scope", "pair_id", "split_group",
}

MODEL_INPUT_FIELDS = {
    "direction", "frame_length", "payload_length", "capture_timestamp",
    "arrival_timestamp", "event_index", "transport", "fin_seen", "rst_seen",
}

CONDITIONS = {"top", "pure"}
LABEL_STATUSES = {"valid_flow", "task_only", "ambiguous", "invalid", ""}


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _normalise_condition(value: object) -> str:
    return str(value or "").strip().lower().replace("to_p", "top")


def _first(row: Mapping[str, object], *names: str, default: str = "") -> str:
    for name in names:
        value = row.get(name)
        if value is not None and str(value).strip() != "":
            return str(value).strip()
    return default


def canonical_metadata(row: Mapping[str, object], *, dataset_id: str = "") -> dict[str, object]:
    """Map current and legacy manifest columns to the new metadata contract."""
    condition = _normalise_condition(row.get("condition"))
    candidate_id = _first(row, "candidate_id", "flow_id", "id")
    pair_id = _first(row, "pair_id", "pair_key")
    session_id = _first(row, "session_id", "session", default=pair_id)
    task_id = _first(row, "task_id", "task", default=pair_id)
    split_group = _first(row, "split_group", "split_id", default=session_id)
    label_status = _first(row, "flow_label_status", "label_status", default="task_only")
    return {
        "candidate_id": candidate_id,
        "pcap_id": _first(row, "pcap_id", "pcap", default=candidate_id),
        "task_id": task_id,
        "pair_id": pair_id,
        "session_id": session_id,
        "capture_block_id": _first(row, "capture_block_id", "block_id"),
        "wrapper": _first(row, "wrapper", "protocol"),
        "transport": _first(row, "transport"),
        "server_id": _first(row, "server_id", "server"),
        "client_id": _first(row, "client_id", "client"),
        "capture_point": _first(row, "capture_point", default="client_outer_egress"),
        "sensor_id": _first(row, "sensor_id"),
        "outer_connection_id": _first(row, "outer_connection_id", "connection_id"),
        "site": _first(row, "site", "website", "domain"),
        "config_profile": _first(row, "config_profile", "profile"),
        "config_sha256": _first(row, "config_sha256", "config_hash"),
        "split_group": split_group,
        "capture_quality_status": _first(row, "capture_quality_status", "quality_status", default="unknown"),
        "mapping_confidence": _first(row, "mapping_confidence", default="unknown"),
        "connection_multiplexed": _first(row, "connection_multiplexed", "mux", default="false").lower(),
        "dataset_id": _first(row, "dataset_id", default=dataset_id),
        "window_id": _first(row, "window_id", "capture_window"),
        "condition": condition,
        "flow_label_status": label_status,
        "label_source": _first(row, "label_source", default="unknown"),
        "label_scope": _first(row, "label_scope", default="operational_scope_conditional"),
    }


def read_manifest(path: Path, *, dataset_id: str = "") -> tuple[dict[str, dict[str, object]], dict[str, object]]:
    rows: list[dict[str, object]] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            row = canonical_metadata(raw, dataset_id=dataset_id)
            if row["candidate_id"] and row["condition"] in CONDITIONS:
                rows.append(row)
    metadata = {str(row["candidate_id"]): row for row in rows}
    report = validate_metadata(rows)
    report.update({"manifest": str(path), "manifest_sha256": file_sha256(path), "rows": len(rows)})
    return metadata, report


def validate_metadata(rows: Iterable[Mapping[str, object]]) -> dict[str, object]:
    rows = list(rows)
    errors: list[str] = []
    warnings: list[str] = []
    seen: set[str] = set()
    pair_conditions: dict[str, set[str]] = {}
    for index, row in enumerate(rows, start=2):
        candidate = str(row.get("candidate_id", ""))
        if not candidate:
            errors.append(f"row {index}: missing candidate_id")
        elif candidate in seen:
            errors.append(f"row {index}: duplicate candidate_id={candidate}")
        seen.add(candidate)
        condition = _normalise_condition(row.get("condition"))
        if condition not in CONDITIONS:
            errors.append(f"row {index}: invalid condition={condition!r}")
        pair = str(row.get("pair_id", ""))
        if pair:
            pair_conditions.setdefault(pair, set()).add(condition)
        for field in ("task_id", "session_id", "split_group", "wrapper", "capture_point"):
            if not str(row.get(field, "")):
                warnings.append(f"row {index}: missing {field}")
        if str(row.get("flow_label_status", "")) not in LABEL_STATUSES:
            errors.append(f"row {index}: invalid flow_label_status")
        if str(row.get("connection_multiplexed", "false")).lower() not in {"true", "false", "1", "0", "yes", "no", ""}:
            errors.append(f"row {index}: invalid connection_multiplexed")
    for pair, conditions in pair_conditions.items():
        if conditions != CONDITIONS:
            warnings.append(f"pair {pair}: missing top or pure counterpart")
    return {"errors": errors, "warnings": warnings, "valid": not errors, "pair_count": len(pair_conditions)}


def validate_event(event: Mapping[str, object]) -> list[str]:
    errors: list[str] = []
    for field in ("candidate_id", "direction"):
        if not str(event.get(field, "")):
            errors.append(f"missing {field}")
    try:
        int(event.get("frame_length", 0) or 0)
        int(event.get("payload_length", event.get("tcp_payload_length", 0)) or 0)
    except (TypeError, ValueError):
        errors.append("frame_length/payload_length must be numeric")
    try:
        float(event.get("capture_timestamp", event.get("timestamp", 0.0)) or 0.0)
    except (TypeError, ValueError):
        errors.append("capture_timestamp must be numeric")
    return errors


def validate_split_integrity(metadata: Mapping[str, Mapping[str, object]]) -> list[str]:
    errors: list[str] = []
    grouped: dict[str, set[str]] = {}
    for candidate_id, row in metadata.items():
        pair = str(row.get("pair_id", ""))
        split = str(row.get("split_group", ""))
        if pair:
            grouped.setdefault(pair, set()).add(split)
    for pair, splits in grouped.items():
        if len(splits) > 1:
            errors.append(f"pair {pair}: pair members cross split_group")
    return errors


def is_model_input_field(field: str) -> bool:
    return field in MODEL_INPUT_FIELDS


def write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
