#!/usr/bin/env python3
"""Pre-capture manifest and event-table QA checks."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

from paper3_precapture_contract import (
    EVENT_FIELDS,
    LABEL_FIELDS,
    METADATA_FIELDS,
    file_sha256,
    read_manifest,
    validate_event,
    validate_split_integrity,
    write_json,
)


def iter_event_lines(events_dir: Path):
    paths = sorted(events_dir.glob("events_*.jsonl.gz")) + sorted(events_dir.glob("events_*.jsonl"))
    for path in paths:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as handle:
            for number, line in enumerate(handle, start=1):
                if line.strip():
                    yield path.name, number, json.loads(line)


def audit(manifest: Path, events_dir: Path, *, dataset_id: str, subset: str = "D1") -> dict[str, object]:
    metadata, manifest_report = read_manifest(manifest, dataset_id=dataset_id)
    errors = list(manifest_report["errors"])
    warnings = list(manifest_report["warnings"])
    errors.extend(validate_split_integrity(metadata))
    seen_events = 0
    unknown_candidates: set[str] = set()
    event_errors: list[str] = []
    event_metadata_leaks: set[str] = set()
    transports: set[str] = set()
    directions: set[str] = set()
    forbidden_event_fields = {"condition", "wrapper", "server_id", "client_id", "pair_id", "capture_point", "config_profile", "label", "flow_label_status"}
    for filename, line_number, event in iter_event_lines(events_dir):
        seen_events += 1
        candidate = str(event.get("candidate_id", ""))
        if candidate not in metadata:
            unknown_candidates.add(candidate)
        errors_here = validate_event(event)
        if errors_here and len(event_errors) < 20:
            event_errors.append(f"{filename}:{line_number}: " + ", ".join(errors_here))
        event_metadata_leaks.update(forbidden_event_fields.intersection(event))
        directions.add(str(event.get("direction", "")))
        transports.add(str(event.get("transport", "")))
    if event_errors:
        errors.extend(event_errors)
    if event_metadata_leaks:
        errors.append("event table contains metadata/label fields: " + ", ".join(sorted(event_metadata_leaks)))
    if unknown_candidates:
        warnings.append(f"events reference {len(unknown_candidates)} candidate IDs absent from manifest")
    if seen_events == 0:
        errors.append("no event rows found")
    valid_flow_count = sum(row["flow_label_status"] == "valid_flow" for row in metadata.values())
    task_only_count = sum(row["flow_label_status"] == "task_only" for row in metadata.values())
    multiplexed = [row["candidate_id"] for row in metadata.values() if str(row.get("connection_multiplexed", "false")).lower() in {"true", "1", "yes"}]
    if subset.upper() == "D1" and multiplexed:
        errors.append(f"D1 contains multiplexed connections: {len(multiplexed)}")
    report = {
        "dataset_id": dataset_id,
        "manifest": str(manifest),
        "manifest_sha256": file_sha256(manifest),
        "events_dir": str(events_dir),
        "event_count": seen_events,
        "candidate_count": len(metadata),
        "subset": subset,
        "multiplexed_candidate_count": len(multiplexed),
        "valid_flow_count": valid_flow_count,
        "task_only_count": task_only_count,
        "event_directions": sorted(directions),
        "event_transports": sorted(transports),
        "errors": errors,
        "warnings": warnings,
        "valid": not errors,
        "formal_confirmation_eligible": bool(metadata) and not errors and valid_flow_count == len(metadata),
        "logical_tables": {
            "event_table_fields": sorted(EVENT_FIELDS),
            "metadata_table_fields": sorted(METADATA_FIELDS),
            "label_table_fields": sorted(LABEL_FIELDS),
            "model_input_excludes": sorted(METADATA_FIELDS | LABEL_FIELDS),
        },
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--events-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset-id", default="Paper3-Dataset-v1")
    parser.add_argument("--subset", default="D1", choices=("D1", "D2", "D3", "D4"))
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite existing output: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = audit(args.manifest, args.events_dir, dataset_id=args.dataset_id, subset=args.subset)
    write_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["valid"] else 2)


if __name__ == "__main__":
    main()
