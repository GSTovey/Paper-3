#!/usr/bin/env python3
"""Build Paper#3 flow/event tables from Darkflow per-PCAP CSV outputs.

Darkflow is used for 5-tuple flow reconstruction and packet direction/length/time
sequences. This script adds dataset metadata, deterministic flow IDs, endpoint
roles, and gzip JSONL event shards. Source PCAPs remain untouched.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--capture-index", type=Path, required=True)
    p.add_argument("--darkflow-root", type=Path, required=True)
    p.add_argument("--output-manifest", type=Path, required=True)
    p.add_argument("--events-dir", type=Path, required=True)
    p.add_argument("--summary", type=Path, required=True)
    p.add_argument("--event-shard-size", type=int, default=1_000_000)
    p.add_argument("--include-non-target", action="store_true")
    return p.parse_args()


def parse_json_map(value: str) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def parse_seq(row: dict[str, str], name: str) -> list[int]:
    value = row.get(name, "") or ""
    try:
        parsed = json.loads(value)
        return [int(x) for x in parsed]
    except (json.JSONDecodeError, TypeError, ValueError):
        return []


def parse_first_timestamp(value: str) -> float:
    value = (value or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f UTC", "%Y-%m-%d %H:%M:%S UTC", "%Y-%m-%d %H:%M:%S.%f"):
        try:
            dt = datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            pass
    return 0.0


def transport(proto: str) -> str:
    return {"6": "tcp", "17": "udp", "1": "icmp", "58": "icmpv6"}.get(str(proto), str(proto))


def endpoint(ip: str, port: str) -> str:
    return f"{ip}:{port}"


def frame_totals(dirs: list[int], lens: list[int]) -> tuple[int, int, int, int, int]:
    up = sum(n for d, n in zip(dirs, lens) if d > 0)
    down = sum(n for d, n in zip(dirs, lens) if d < 0)
    return up + down, up, down, sum(1 for d in dirs if d > 0), sum(1 for d in dirs if d < 0)


def flow_path(darkflow_root: Path, capture_id: str) -> Path:
    rel = Path(capture_id.removeprefix("pcap/")).with_suffix(".csv")
    return darkflow_root / rel


def main() -> int:
    a = args()
    a.output_manifest.parent.mkdir(parents=True, exist_ok=True)
    a.events_dir.mkdir(parents=True, exist_ok=True)
    metadata: dict[str, dict[str, str]] = {}
    with a.capture_index.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            metadata[row["capture_id"]] = row

    manifest_fields = [
        "flow_id", "capture_id", "mode", "protocol", "domain", "index", "file_role",
        "condition", "wrapper", "tor_layer", "transport", "node", "task_id", "pair_id",
        "session_id_derived", "flow_index", "flow_key", "src_ip", "src_port", "dst_ip",
        "dst_port", "ip_protocol", "first_timestamp", "flow_duration_usec", "last_timestamp",
        "packet_count", "up_packet_count", "down_packet_count", "frame_bytes", "up_frame_bytes",
        "down_frame_bytes", "fin_seen", "rst_seen", "syn_seen", "endpoint_class",
        "endpoint_allowed", "remote_endpoint_set", "order_mode", "flow_source",
    ]
    event_fields = [
        "event_id", "pcap_id", "candidate_id", "task_id", "pair_id", "session_id_derived",
        "capture_block_id", "outer_connection_id", "stream_id", "event_index", "capture_timestamp",
        "arrival_timestamp", "timestamp_source", "direction", "frame_length", "payload_length",
        "payload_length_status", "transport", "fin_seen", "rst_seen", "flow_role", "condition",
        "wrapper", "file_role", "order_mode",
    ]
    counts = Counter()
    endpoint_counts = Counter()
    event_count = 0
    flow_count = 0
    capture_count = 0
    missing_output = 0
    bad_rows = 0
    shard_index = 0
    shard_events = 0
    event_handle = None
    shard_paths: list[str] = []

    def open_shard() -> None:
        nonlocal event_handle, shard_index, shard_events
        if event_handle is not None:
            event_handle.close()
        path = a.events_dir / f"events_{shard_index:03d}.jsonl.gz"
        event_handle = gzip.open(path, "wt", encoding="utf-8")
        shard_paths.append(str(path))
        shard_index += 1
        shard_events = 0

    open_shard()
    with a.output_manifest.open("w", encoding="utf-8", newline="") as mf:
        writer = csv.DictWriter(mf, fieldnames=manifest_fields, extrasaction="ignore")
        writer.writeheader()
        for capture_id in sorted(metadata):
            meta = metadata[capture_id]
            out = flow_path(a.darkflow_root, capture_id)
            if not out.is_file():
                missing_output += 1
                continue
            capture_count += 1
            rows: list[dict[str, Any]] = []
            try:
                with out.open(encoding="utf-8", newline="") as f:
                    for row in csv.DictReader(f):
                        dirs = parse_seq(row, "pkt_dir_seq")
                        lens = parse_seq(row, "pkt_len_seq")
                        usec = parse_seq(row, "pkt_usec_seq")
                        fins = parse_seq(row, "fin_seq")
                        rsts = parse_seq(row, "rst_seq")
                        syns = parse_seq(row, "syn_seq")
                        if not dirs or len(dirs) != len(lens) or len(dirs) != len(usec):
                            bad_rows += 1
                            continue
                        total, up_bytes, down_bytes, up_packets, down_packets = frame_totals(dirs, lens)
                        first_epoch = parse_first_timestamp(row.get("first_timestamp", ""))
                        last_rel = max(usec) if usec else 0
                        src_ip = row.get("ip_source", "")
                        src_port = row.get("port_source", "")
                        dst_ip = row.get("ip_destination", "")
                        dst_port = row.get("port_destination", "")
                        proto = row.get("protocol", "")
                        remote = parse_json_map(meta.get("remote_endpoints", ""))
                        remote_set = sorted(remote)
                        row_data = {
                            "capture_id": capture_id,
                            "meta": meta,
                            "row": row,
                            "dirs": dirs,
                            "lens": lens,
                            "usec": usec,
                            "fins": fins,
                            "rsts": rsts,
                            "syns": syns,
                            "first_epoch": first_epoch,
                            "last_rel": last_rel,
                            "src_ip": src_ip,
                            "src_port": src_port,
                            "dst_ip": dst_ip,
                            "dst_port": dst_port,
                            "proto": proto,
                            "total": total,
                            "up_bytes": up_bytes,
                            "down_bytes": down_bytes,
                            "up_packets": up_packets,
                            "down_packets": down_packets,
                            "remote_set": remote_set,
                        }
                        rows.append(row_data)
            except (OSError, UnicodeError, csv.Error):
                bad_rows += 1
                continue

            allowed = []
            for x in rows:
                if x["src_ip"].startswith("127.") and x["dst_ip"].startswith("127."):
                    continue
                ep1 = endpoint(x["src_ip"], x["src_port"])
                ep2 = endpoint(x["dst_ip"], x["dst_port"])
                x["allowed"] = ep1 in x["remote_set"] or ep2 in x["remote_set"]
                if x["allowed"]:
                    allowed.append(x)
            max_allowed = max(allowed, key=lambda x: x["total"], default=None)
            nonlocal_external = [x for x in rows if not (x["src_ip"].startswith("127.") and x["dst_ip"].startswith("127."))]
            max_external = max(nonlocal_external, key=lambda x: x["total"], default=None)
            for idx, x in enumerate(rows):
                meta = x["meta"]
                mode = meta.get("condition", "").split("_", 1)[0]
                loopback = x["src_ip"].startswith("127.") and x["dst_ip"].startswith("127.")
                if loopback:
                    role = "local_control"
                elif x.get("allowed") and x is max_allowed:
                    role = "target_outer"
                elif x.get("allowed"):
                    role = "parallel_wrapper"
                elif mode == "nontor" and x is max_external:
                    role = "target_main"
                elif mode == "nontor":
                    role = "target_auxiliary"
                else:
                    role = "auxiliary_external"
                flow_id = f"{capture_id}#flow{idx:04d}"
                first_str = x["row"].get("first_timestamp", "")
                last_str = first_str
                if x["first_epoch"] and x["last_rel"]:
                    last_str = datetime.fromtimestamp(x["first_epoch"] + x["last_rel"] / 1_000_000, timezone.utc).isoformat()
                manifest_row = {
                    "flow_id": flow_id,
                    "capture_id": capture_id,
                    "mode": mode,
                    "protocol": meta.get("wrapper", ""),
                    "domain": meta.get("domain", ""),
                    "index": meta.get("index", ""),
                    "file_role": meta.get("file_role", "single"),
                    "condition": meta.get("condition", ""),
                    "wrapper": meta.get("wrapper", ""),
                    "tor_layer": meta.get("tor_layer", ""),
                    "transport": meta.get("transport", transport(x["proto"])),
                    "node": meta.get("node", ""),
                    "task_id": meta.get("task_id", ""),
                    "pair_id": meta.get("pair_id", ""),
                    "session_id_derived": meta.get("session_id_derived", ""),
                    "flow_index": idx,
                    "flow_key": x["row"].get("flow_key", ""),
                    "src_ip": x["src_ip"], "src_port": x["src_port"],
                    "dst_ip": x["dst_ip"], "dst_port": x["dst_port"],
                    "ip_protocol": x["proto"],
                    "first_timestamp": first_str,
                    "flow_duration_usec": x["row"].get("flow_duration_usec", ""),
                    "last_timestamp": last_str,
                    "packet_count": len(x["dirs"]),
                    "up_packet_count": x["up_packets"], "down_packet_count": x["down_packets"],
                    "frame_bytes": x["total"], "up_frame_bytes": x["up_bytes"], "down_frame_bytes": x["down_bytes"],
                    "fin_seen": int(any(x["fins"])), "rst_seen": int(any(x["rsts"])), "syn_seen": int(any(x["syns"])),
                    "endpoint_class": role,
                    "endpoint_allowed": int(bool(x.get("allowed"))),
                    "remote_endpoint_set": ";".join(x["remote_set"]),
                    "order_mode": "capture_order_replay",
                    "flow_source": "darkflow_pcap_offline",
                }
                writer.writerow(manifest_row)
                flow_count += 1
                counts[(meta.get("condition", ""), role)] += 1
                endpoint_counts[role] += 1
                for event_index, (direction, frame_len, rel_us) in enumerate(zip(x["dirs"], x["lens"], x["usec"])):
                    if event_handle is None or shard_events >= a.event_shard_size:
                        open_shard()
                    event = {
                        "event_id": f"{flow_id}#event{event_index:06d}",
                        "pcap_id": capture_id,
                        "candidate_id": flow_id,
                        "task_id": meta.get("task_id", ""),
                        "pair_id": meta.get("pair_id", ""),
                        "session_id_derived": meta.get("session_id_derived", ""),
                        "capture_block_id": meta.get("condition", ""),
                        "outer_connection_id": flow_id,
                        "stream_id": flow_id,
                        "event_index": event_index,
                        "capture_timestamp": x["first_epoch"] + rel_us / 1_000_000 if x["first_epoch"] else 0.0,
                        "arrival_timestamp": None,
                        "timestamp_source": "darkflow_pcap_capture_timestamp_us",
                        "direction": "up" if direction > 0 else "down",
                        "frame_length": frame_len,
                        "payload_length": None,
                        "payload_length_status": "unknown_from_darkflow_sequence",
                        "transport": meta.get("transport", transport(x["proto"])),
                        "fin_seen": int(x["fins"][event_index]) if event_index < len(x["fins"]) else 0,
                        "rst_seen": int(x["rsts"][event_index]) if event_index < len(x["rsts"]) else 0,
                        "flow_role": role,
                        "condition": meta.get("condition", ""),
                        "wrapper": meta.get("wrapper", ""),
                        "file_role": meta.get("file_role", "single"),
                        "order_mode": "capture_order_replay",
                    }
                    event_handle.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
                    shard_events += 1
                    event_count += 1
    if event_handle is not None:
        event_handle.close()
    summary = {
        "capture_index": str(a.capture_index),
        "darkflow_root": str(a.darkflow_root),
        "output_manifest": str(a.output_manifest),
        "events_dir": str(a.events_dir),
        "capture_count": capture_count,
        "capture_index_count": len(metadata),
        "missing_darkflow_outputs": missing_output,
        "bad_darkflow_rows": bad_rows,
        "flow_count": flow_count,
        "event_count": event_count,
        "event_shards": shard_paths,
        "endpoint_class_counts": dict(endpoint_counts),
        "condition_role_counts": {f"{k[0]}|{k[1]}": v for k, v in counts.items()},
        "order_mode": "capture_order_replay",
        "payload_length_status": "unknown_from_darkflow_sequence",
        "source_sha256": hashlib.sha256(str(a.capture_index).encode()).hexdigest(),
    }
    a.summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
