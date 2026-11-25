#!/usr/bin/env python3
"""Inspect remote IP:port endpoints for full-audit multi-endpoint PCAPs."""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import ipaddress
import json
import subprocess
from collections import Counter
from pathlib import Path


def client_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
        return address.version == 4 and address in ipaddress.ip_network("172.16.0.0/12")
    except ValueError:
        return False


def inspect(item: dict[str, str], raw_root: Path, timeout: int) -> dict[str, object]:
    path = raw_root / item["relative_path"]
    command = ["tshark", "-n", "-r", str(path), "-Y", "tcp", "-T", "fields"]
    for field in ("ip.src", "ipv6.src", "ip.dst", "ipv6.dst", "tcp.srcport", "tcp.dstport", "tcp.stream"):
        command.extend(["-e", field])
    command.extend(["-E", "separator=\t", "-E", "quote=n"])
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {**item, "status": "timeout"}
    if completed.returncode != 0:
        return {**item, "status": "tshark_error", "error": completed.stderr[-500:]}
    endpoints = set()
    for line in completed.stdout.splitlines():
        values = line.split("\t")
        if len(values) != 7:
            continue
        src, src6, dst, dst6, srcport, dstport, stream = values
        src, dst = src or src6, dst or dst6
        if not src or not dst or not srcport or not dstport:
            continue
        if not client_ip(src):
            endpoints.add(f"{src}:{srcport}")
        if not client_ip(dst):
            endpoints.add(f"{dst}:{dstport}")
    return {**item, "status": "ok", "endpoint_count": len(endpoints), "endpoint_set": ";".join(sorted(endpoints))}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("raw_root", type=Path)
    parser.add_argument("exceptions", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=24)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    frame = list(csv.DictReader(args.exceptions.open(encoding="utf-8")))
    frame = [row for row in frame if row.get("status") == "ok" and int(float(row.get("remote_endpoint_count") or 0)) > 1]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(lambda item: inspect(item, args.raw_root, 90), frame))
    rows.sort(key=lambda row: row["relative_path"])
    fields = sorted({key for row in rows for key in row})
    with (args.output / "multi_endpoint_ports.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader(); writer.writerows(rows)
    summary = {
        "input_rows": len(frame),
        "status_counts": dict(Counter(row.get("status") for row in rows)),
        "endpoint_count_distribution": dict(Counter(row.get("endpoint_count") for row in rows if row.get("status") == "ok")),
        "group_wrapper_counts": dict(Counter((row.get("group"), row.get("wrapper")) for row in rows if row.get("status") == "ok")),
        "endpoint_set_examples": [row for row in rows if row.get("status") == "ok"][:30],
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
