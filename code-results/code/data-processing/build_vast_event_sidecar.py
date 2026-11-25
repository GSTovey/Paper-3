#!/usr/bin/env python3
"""Build capture-order packet-event sidecar for paired endpoint candidates."""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import gzip
import hashlib
import ipaddress
import json
from pathlib import Path
import subprocess


def client_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
        return address.version == 4 and address in ipaddress.ip_network("172.16.0.0/12")
    except ValueError:
        return False


def stable_id(*values: object) -> str:
    return "flow_candidate_" + hashlib.sha256("\x1f".join(map(str, values)).encode()).hexdigest()[:24]


def parse_task(task: tuple[str, str, str, str, str, str], raw_root: Path, timeout: int) -> tuple[list[dict[str, object]], dict[str, str] | None]:
    pair_key, condition, group, wrapper, site, filename, endpoint = task
    path = raw_root / group / wrapper / site / filename
    command = ["tshark", "-n", "-r", str(path), "-Y", "tcp", "-T", "fields"]
    for field in ("frame.number", "frame.time_epoch", "frame.len", "ip.src", "ipv6.src", "ip.dst", "ipv6.dst", "tcp.srcport", "tcp.dstport", "tcp.stream", "tcp.len"):
        command.extend(["-e", field])
    command.extend(["-E", "separator=\t", "-E", "quote=n"])
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return [], {"pair_key": pair_key, "condition": condition, "error": "timeout"}
    if result.returncode != 0:
        return [], {"pair_key": pair_key, "condition": condition, "error": result.stderr[-500:]}
    rows: list[dict[str, object]] = []
    for line in result.stdout.splitlines():
        values = line.split("\t")
        if len(values) != 11:
            continue
        frame, timestamp, frame_len, src, src6, dst, dst6, srcport, dstport, stream, tcp_len = values
        src, dst = src or src6, dst or dst6
        if not frame or not timestamp or not src or not dst or not srcport or not dstport or not stream:
            continue
        if endpoint not in {f"{src}:{srcport}", f"{dst}:{dstport}"}:
            continue
        direction = "client_to_proxy" if client_ip(src) else "proxy_to_client"
        rows.append({
            "candidate_id": stable_id(pair_key, condition, stream),
            "pair_key": pair_key, "condition": condition, "group": group,
            "wrapper": wrapper, "site": site, "pcap_basename": filename,
            "tcp_stream": stream, "event_index": int(frame),
            "timestamp": float(timestamp), "direction": direction,
            "frame_length": int(frame_len or 0), "tcp_payload_length": int(tcp_len or 0),
            "event_order": "capture_time_order", "arrival_order_available": False,
        })
    return rows, None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("raw_root", type=Path)
    parser.add_argument("pair_csv", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--part-size", type=int, default=500)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    pairs = [row for row in csv.DictReader(args.pair_csv.open(encoding="utf-8")) if row.get("common_endpoint_count") == "1" and row.get("top_status") == "ok" and row.get("pure_status") == "ok"]
    tasks = []
    for row in pairs:
        wrapper, site, filename = row["pair_key"].split("/", 2)
        for condition, group in (("top", "Tor_over_Proxy"), ("pure", "Pure_Proxy")):
            tasks.append((row["pair_key"], condition, group, wrapper, site, filename, row["common_endpoint_set"]))
    failures: list[dict[str, str]] = []; event_count = 0; candidate_ids = set(); part_rows: list[dict[str, object]] = []; part_index = 0
    def write_part(rows: list[dict[str, object]], index: int) -> None:
        if not rows: return
        path = args.output / f"events_{index:05d}.jsonl.gz"
        with gzip.open(path, "wt", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(parse_task, task, args.raw_root, args.timeout) for task in tasks]
        for index, future in enumerate(concurrent.futures.as_completed(futures), 1):
            rows, failure = future.result()
            if failure: failures.append(failure)
            part_rows.extend(rows); event_count += len(rows); candidate_ids.update(row["candidate_id"] for row in rows)
            if len(part_rows) >= args.part_size * 1000:
                write_part(part_rows, part_index); part_index += 1; part_rows = []
            if index % 500 == 0:
                print(json.dumps({"completed_tasks":index,"total_tasks":len(tasks),"events":event_count,"candidate_ids":len(candidate_ids)}),flush=True)
    write_part(part_rows, part_index)
    summary = {
        "pairs": len(pairs), "tasks": len(tasks), "event_count": event_count,
        "candidate_ids_with_events": len(candidate_ids), "failures": failures,
        "event_order": "capture_time_order", "arrival_order_available": False,
        "part_count": part_index + int(bool(part_rows)),
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
