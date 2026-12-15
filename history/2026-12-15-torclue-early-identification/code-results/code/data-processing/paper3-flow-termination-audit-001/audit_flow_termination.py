#!/usr/bin/env python3
"""Audit FIN/RST visibility for the conditional candidate-flow layer."""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path


def parse_pcap(task: tuple[str, list[dict[str, str]]], timeout: int) -> tuple[list[dict[str, object]], dict[str, str] | None]:
    pcap_path, candidates = task
    streams = {str(row["tcp_stream"]): row for row in candidates}
    command = ["tshark", "-n", "-r", pcap_path, "-Y", "tcp", "-T", "fields"]
    for field in ("frame.time_epoch", "ip.src", "ipv6.src", "ip.dst", "ipv6.dst", "tcp.stream", "tcp.len", "tcp.flags.fin", "tcp.flags.reset"):
        command.extend(("-e", field))
    command.extend(("-E", "separator=\t", "-E", "quote=n", "-E", "occurrence=f"))
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return [], {"pcap_path": pcap_path, "error": "timeout"}
    if result.returncode != 0:
        return [], {"pcap_path": pcap_path, "error": result.stderr[-1000:].strip() or f"returncode={result.returncode}"}
    state: dict[str, dict[str, object]] = {
        stream: {"event_count": 0, "payload_packets": 0, "payload_bytes": 0, "fin_count": 0, "rst_count": 0,
                 "first_timestamp": None, "last_timestamp": None, "last_payload_timestamp": None,
                 "fin_directions": set()}
        for stream in streams
    }
    for line in result.stdout.splitlines():
        values = line.split("\t")
        if len(values) != 9:
            continue
        timestamp, src4, src6, dst4, dst6, stream, tcp_len, fin, rst = values
        if stream not in state or not timestamp:
            continue
        try:
            ts = float(timestamp); payload = int(tcp_len or 0)
        except ValueError:
            continue
        current = state[stream]
        current["event_count"] = int(current["event_count"]) + 1
        current["first_timestamp"] = ts if current["first_timestamp"] is None else min(float(current["first_timestamp"]), ts)
        current["last_timestamp"] = ts
        if payload > 0:
            current["payload_packets"] = int(current["payload_packets"]) + 1
            current["payload_bytes"] = int(current["payload_bytes"]) + payload
            current["last_payload_timestamp"] = ts
        if fin in {"1", "true", "True"}:
            current["fin_count"] = int(current["fin_count"]) + 1
            current["fin_directions"].add(f"{src4 or src6}->{dst4 or dst6}")
        if rst in {"1", "true", "True"}:
            current["rst_count"] = int(current["rst_count"]) + 1
    rows = []
    for stream, original in streams.items():
        current = state[stream]
        fin_count = int(current["fin_count"]); rst_count = int(current["rst_count"])
        if fin_count and rst_count:
            termination = "fin_and_rst"
        elif fin_count:
            termination = "fin_seen"
        elif rst_count:
            termination = "rst_seen"
        else:
            termination = "termination_unknown"
        rows.append({
            "candidate_id": original["candidate_id"], "pair_key": original["pair_key"],
            "condition": original["condition"], "group": original["group"], "wrapper": original["wrapper"],
            "site": original["site"], "pcap_path": pcap_path, "tcp_stream": stream,
            "event_count": current["event_count"], "payload_packets": current["payload_packets"],
            "payload_bytes": current["payload_bytes"], "fin_count": fin_count, "rst_count": rst_count,
            "fin_direction_count": len(current["fin_directions"]),
            "first_timestamp": current["first_timestamp"] or "", "last_timestamp": current["last_timestamp"] or "",
            "last_payload_timestamp": current["last_payload_timestamp"] or "",
            "termination_class": termination, "arrival_order_available": False,
            "label_scope": "user_confirmed_operational_scope_conditional",
        })
    return rows, None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--max-pcaps", type=int, default=0)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    by_pcap: dict[str, list[dict[str, str]]] = defaultdict(list)
    with args.manifest.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            by_pcap[row["pcap_path"]].append(row)
    tasks = sorted(by_pcap.items())
    if args.max_pcaps > 0:
        tasks = tasks[:args.max_pcaps]
    all_rows: list[dict[str, object]] = []; failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(parse_pcap, task, args.timeout) for task in tasks]
        for index, future in enumerate(concurrent.futures.as_completed(futures), 1):
            rows, failure = future.result()
            all_rows.extend(rows)
            if failure: failures.append(failure)
            if index % 1000 == 0 or index == len(tasks):
                print(json.dumps({"completed_pcaps": index, "total_pcaps": len(tasks), "rows": len(all_rows), "failures": len(failures)}), flush=True)
    fields = list(all_rows[0]) if all_rows else []
    with (args.output / "flow_termination_audit.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(all_rows)
    summary = {
        "manifest": str(args.manifest), "requested_pcaps": len(tasks), "audited_rows": len(all_rows),
        "failures": failures, "termination_counts": dict(Counter(row["termination_class"] for row in all_rows)),
        "wrapper_termination_counts": {wrapper: dict(Counter(row["termination_class"] for row in all_rows if row["wrapper"] == wrapper))
                                       for wrapper in sorted({str(row["wrapper"]) for row in all_rows})},
        "payload_free_rows": sum(int(row["payload_packets"]) == 0 for row in all_rows),
        "arrival_order_available": False, "label_scope": "user_confirmed_operational_scope_conditional",
    }
    (args.output / "flow_termination_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
