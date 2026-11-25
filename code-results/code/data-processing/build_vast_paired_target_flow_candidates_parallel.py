#!/usr/bin/env python3
"""Parallel candidate-flow extraction for validated paired endpoints.

The output remains an unlabeled audit artifact. It never promotes campaign
labels to flow labels.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import ipaddress
import json
import subprocess
from collections import Counter
from pathlib import Path


FIELDS = [
    "candidate_id", "pair_key", "condition", "group", "wrapper", "site",
    "pcap_basename", "pcap_path", "tcp_stream", "flow_key", "target_endpoint",
    "packet_count", "payload_packet_count", "payload_bytes", "first_capture_time",
    "last_capture_time", "flow_label", "label_scope", "mapping_status",
    "source_mapping_evidence", "event_order", "arrival_order_available",
]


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
    streams: dict[str, list[dict[str, object]]] = {}
    for line in result.stdout.splitlines():
        values = line.split("\t")
        if len(values) != 9:
            continue
        ts, src, src6, dst, dst6, srcport, dstport, stream, tcp_len = values
        src, dst = src or src6, dst or dst6
        if not ts or not src or not dst or not srcport or not dstport or not stream:
            continue
        streams.setdefault(stream, []).append({"ts": float(ts), "src": src, "dst": dst, "srcport": srcport, "dstport": dstport, "tcp_len": int(tcp_len or 0)})
    return streams


def extract_one(pair: dict[str, str], raw_root: Path, timeout: int) -> tuple[list[dict[str, object]], dict[str, str] | None]:
    key = pair["pair_key"]
    wrapper, site, filename = key.split("/", 2)
    endpoint = pair["common_endpoint_set"]
    rows: list[dict[str, object]] = []
    for condition, group in (("top", "Tor_over_Proxy"), ("pure", "Pure_Proxy")):
        path = raw_root / group / wrapper / site / filename
        try:
            streams = parse(path, timeout)
        except Exception as exc:
            return rows, {"pair_key": key, "condition": condition, "error": repr(exc)}
        for stream, events in streams.items():
            endpoints = {f"{event['src']}:{event['srcport']}" for event in events} | {f"{event['dst']}:{event['dstport']}" for event in events}
            if endpoint not in endpoints:
                continue
            payload_bytes = sum(int(event["tcp_len"]) for event in events)
            payload_packets = sum(int(int(event["tcp_len"]) > 0) for event in events)
            rows.append({
                "candidate_id": stable_id(key, condition, stream), "pair_key": key,
                "condition": condition, "group": group, "wrapper": wrapper,
                "site": site, "pcap_basename": filename, "pcap_path": str(path),
                "tcp_stream": stream, "flow_key": ";".join(sorted(endpoints)),
                "target_endpoint": endpoint, "packet_count": len(events),
                "payload_packet_count": payload_packets, "payload_bytes": payload_bytes,
                "first_capture_time": min(event["ts"] for event in events),
                "last_capture_time": max(event["ts"] for event in events),
                "flow_label": "unknown", "label_scope": "campaign_anchored",
                "mapping_status": "paired_common_endpoint_candidate",
                "source_mapping_evidence": "ToP/Pure endpoint intersection only",
                "event_order": "capture_time_order", "arrival_order_available": False,
            })
    return rows, None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("raw_root", type=Path)
    parser.add_argument("pair_csv", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=32)
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    pairs = [row for row in csv.DictReader(args.pair_csv.open(encoding="utf-8")) if row.get("common_endpoint_count") == "1" and row.get("top_status") == "ok" and row.get("pure_status") == "ok"]
    output_path = args.output / "target_flow_candidates.csv"
    counts = Counter(); failures = []; candidate_count = 0
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS); writer.writeheader()
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = [pool.submit(extract_one, pair, args.raw_root, args.timeout) for pair in pairs]
            for index, future in enumerate(concurrent.futures.as_completed(futures), 1):
                rows, failure = future.result()
                for row in rows:
                    writer.writerow(row); counts[(row["condition"], row["wrapper"])] += 1; candidate_count += 1
                if failure: failures.append(failure)
                if index % 500 == 0: print(json.dumps({"completed_pairs":index,"total_pairs":len(pairs),"candidate_flows":candidate_count}),flush=True)
    summary = {
        "pairs": len(pairs), "candidate_flows": candidate_count,
        "condition_wrapper_counts": {f"{key[0]}/{key[1]}": value for key, value in counts.items()},
        "failures": failures, "flow_labels_unknown": True,
        "arrival_order_available": False,
        "manifest_sha256": hashlib.sha256(output_path.read_bytes()).hexdigest(),
        "workers": args.workers, "timeout_s": args.timeout,
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
