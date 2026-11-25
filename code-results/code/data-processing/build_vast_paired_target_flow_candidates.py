#!/usr/bin/env python3
"""Extract TCP streams matching a paired ToP/Pure common endpoint.

The output is intentionally candidate-only: flow_label remains unknown until
independent source provenance and purity checks are complete.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import ipaddress
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path


def client_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
        return address.version == 4 and address in ipaddress.ip_network("172.16.0.0/12")
    except ValueError:
        return False


def stable_id(*values: object) -> str:
    return "flow_candidate_" + hashlib.sha256("\x1f".join(map(str, values)).encode()).hexdigest()[:24]


def parse(path: Path, timeout: int) -> dict[str, list[dict[str, object]]]:
    command = ["tshark", "-n", "-r", str(path), "-Y", "tcp", "-T", "fields"]
    for field in ("frame.time_epoch", "ip.src", "ipv6.src", "ip.dst", "ipv6.dst", "tcp.srcport", "tcp.dstport", "tcp.stream", "tcp.len"):
        command.extend(["-e", field])
    command.extend(["-E", "separator=\t", "-E", "quote=n"])
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-500:])
    streams: dict[str, list[dict[str, object]]] = defaultdict(list)
    for line in result.stdout.splitlines():
        values = line.split("\t")
        if len(values) != 9:
            continue
        ts, src, src6, dst, dst6, srcport, dstport, stream, tcp_len = values
        src, dst = src or src6, dst or dst6
        if not ts or not src or not dst or not srcport or not dstport or not stream:
            continue
        streams[stream].append({"ts": float(ts), "src": src, "dst": dst, "srcport": srcport, "dstport": dstport, "tcp_len": int(tcp_len or 0)})
    return streams


def make_rows(group: str, pair_key: str, endpoint: str, path: Path, streams: dict[str, list[dict[str, object]]], condition: str) -> list[dict[str, object]]:
    wrapper, site, filename = pair_key.split("/", 2)
    result = []
    for stream, events in sorted(streams.items(), key=lambda item: int(item[0])):
        endpoints = set()
        payload_bytes = 0
        payload_packets = 0
        for event in events:
            endpoints.update((f"{event['src']}:{event['srcport']}", f"{event['dst']}:{event['dstport']}"))
            payload_bytes += int(event["tcp_len"])
            payload_packets += int(int(event["tcp_len"]) > 0)
        if endpoint not in endpoints:
            continue
        result.append({
            "candidate_id": stable_id(pair_key, condition, stream),
            "pair_key": pair_key, "condition": condition, "group": group,
            "wrapper": wrapper, "site": site, "pcap_basename": filename,
            "pcap_path": str(path), "tcp_stream": stream,
            "flow_key": ";".join(sorted(endpoints)), "target_endpoint": endpoint,
            "packet_count": len(events), "payload_packet_count": payload_packets,
            "payload_bytes": payload_bytes,
            "first_capture_time": min(event["ts"] for event in events),
            "last_capture_time": max(event["ts"] for event in events),
            "flow_label": "unknown",
            "label_scope": "campaign_anchored",
            "mapping_status": "paired_common_endpoint_candidate",
            "source_mapping_evidence": "ToP/Pure endpoint intersection only",
            "event_order": "capture_time_order", "arrival_order_available": False,
        })
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("raw_root", type=Path)
    parser.add_argument("pair_csv", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    pairs = [row for row in csv.DictReader(args.pair_csv.open(encoding="utf-8")) if row.get("common_endpoint_count") == "1" and row.get("top_status") == "ok" and row.get("pure_status") == "ok"]
    rows: list[dict[str, object]] = []
    failures = []
    for pair in pairs:
        key = pair["pair_key"]; wrapper, site, filename = key.split("/", 2); endpoint = pair["common_endpoint_set"]
        for condition, group in (("top", "Tor_over_Proxy"), ("pure", "Pure_Proxy")):
            path = args.raw_root / group / wrapper / site / filename
            try:
                rows.extend(make_rows(group, key, endpoint, path, parse(path, args.timeout), condition))
            except Exception as exc:
                failures.append({"pair_key": key, "condition": condition, "error": repr(exc)})
    fields = list(rows[0]) if rows else []
    with (args.output / "target_flow_candidates.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    summary = {
        "pairs": len(pairs), "candidate_flows": len(rows),
        "condition_counts": dict(Counter(row["condition"] for row in rows)),
        "wrapper_counts": dict(Counter(row["wrapper"] for row in rows)),
        "failures": failures, "flow_labels_unknown": all(row["flow_label"] == "unknown" for row in rows),
        "arrival_order_available": False,
        "manifest_sha256": hashlib.sha256((args.output / "target_flow_candidates.csv").read_bytes()).hexdigest(),
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
