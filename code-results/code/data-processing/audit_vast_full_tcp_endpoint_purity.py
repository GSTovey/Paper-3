#!/usr/bin/env python3
"""Full read-only TCP endpoint audit for Vast Tor_proxy_family PCAPs.

The audit deliberately reports capture-level and conversation-level
observations without assigning flow labels. The observed client-side address
space in the pilot is 172.16/12; RFC1918 addresses outside that range remain
eligible as proxy endpoints.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import ipaddress
import json
import subprocess
import time
from collections import defaultdict
from pathlib import Path


GROUPS = ("Tor_over_Proxy", "Pure_Proxy")


def client_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
        return address.version == 4 and address in ipaddress.ip_network("172.16.0.0/12")
    except ValueError:
        return False


def inspect(path: Path, root: Path, timeout: int) -> dict[str, object]:
    relative = path.relative_to(root).as_posix()
    group, wrapper, site, filename = relative.split("/", 3)
    command = [
        "tshark", "-n", "-r", str(path), "-Y", "tcp", "-T", "fields",
        "-e", "ip.src", "-e", "ipv6.src", "-e", "ip.dst", "-e", "ipv6.dst",
        "-e", "tcp.stream", "-e", "tcp.len", "-E", "separator=\t", "-E", "quote=n",
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"group": group, "wrapper": wrapper, "site": site, "filename": filename, "relative_path": relative, "status": "timeout"}
    if completed.returncode != 0:
        return {"group": group, "wrapper": wrapper, "site": site, "filename": filename, "relative_path": relative, "status": "tshark_error", "error": completed.stderr[-500:]}
    streams: dict[str, dict[str, object]] = defaultdict(lambda: {"endpoints": set(), "payload_packets": 0, "payload_bytes": 0, "packets": 0})
    total_packets = 0
    for line in completed.stdout.splitlines():
        values = line.split("\t")
        if len(values) != 6:
            continue
        src, src6, dst, dst6, stream, tcp_len = values
        src, dst = src or src6, dst or dst6
        if not src or not dst or not stream:
            continue
        total_packets += 1
        state = streams[stream]
        state["endpoints"].update((src, dst))
        state["packets"] += 1
        length = int(tcp_len or 0)
        state["payload_bytes"] += length
        state["payload_packets"] += int(length > 0)
    ambiguous_streams = 0
    no_payload_streams = 0
    remote_endpoint_set = set()
    for state in streams.values():
        remote = {endpoint for endpoint in state["endpoints"] if not client_ip(endpoint)}
        remote_endpoint_set.update(remote)
        ambiguous_streams += int(len(remote) != 1)
        no_payload_streams += int(state["payload_packets"] == 0)
    return {
        "group": group, "wrapper": wrapper, "site": site, "filename": filename,
        "relative_path": relative, "status": "ok", "tcp_streams": len(streams),
        "tcp_packets": total_packets, "remote_endpoint_count": len(remote_endpoint_set),
        "remote_endpoint_set": ";".join(sorted(remote_endpoint_set)),
        "ambiguous_streams": ambiguous_streams, "no_payload_streams": no_payload_streams,
        "payload_streams": len(streams) - no_payload_streams,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("raw_root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    paths = [path for group in GROUPS for path in sorted((args.raw_root / group).rglob("*.pcap"))]
    rows: list[dict[str, object]] = []
    started = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(inspect, path, args.raw_root, args.timeout) for path in paths]
        for index, future in enumerate(concurrent.futures.as_completed(futures), 1):
            rows.append(future.result())
            if index % 1000 == 0:
                print(json.dumps({"completed": index, "total": len(paths), "elapsed_s": round(time.time() - started, 1)}), flush=True)
    rows.sort(key=lambda row: str(row["relative_path"]))
    fields = sorted({key for row in rows for key in row})
    with (args.output / "pcap_endpoint_audit.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "total_pcaps": len(paths),
        "status_counts": {status: sum(row.get("status") == status for row in rows) for status in sorted({str(row.get("status")) for row in rows})},
        "group_counts": {group: sum(row.get("group") == group and row.get("status") == "ok" for row in rows) for group in GROUPS},
        "pcaps_with_ambiguous_stream": sum(int(row.get("ambiguous_streams", 0)) > 0 for row in rows if row.get("status") == "ok"),
        "pcaps_with_multiple_remote_endpoints": sum(int(row.get("remote_endpoint_count", 0)) > 1 for row in rows if row.get("status") == "ok"),
        "pcaps_with_no_payload_stream": sum(int(row.get("no_payload_streams", 0)) > 0 for row in rows if row.get("status") == "ok"),
        "total_tcp_streams": sum(int(row.get("tcp_streams", 0)) for row in rows if row.get("status") == "ok"),
        "total_ambiguous_streams": sum(int(row.get("ambiguous_streams", 0)) for row in rows if row.get("status") == "ok"),
        "total_no_payload_streams": sum(int(row.get("no_payload_streams", 0)) for row in rows if row.get("status") == "ok"),
        "workers": args.workers,
        "timeout_s": args.timeout,
        "elapsed_s": round(time.time() - started, 1),
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
