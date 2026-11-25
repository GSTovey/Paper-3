#!/usr/bin/env python3
"""Audit whether paired ToP/Pure PCAPs share a unique TCP endpoint IP:port."""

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


def client_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
        return address.version == 4 and address in ipaddress.ip_network("172.16.0.0/12")
    except ValueError:
        return False


def endpoints(path: Path, timeout: int) -> tuple[set[str], int, str]:
    command = ["tshark", "-n", "-r", str(path), "-Y", "tcp", "-T", "fields"]
    for field in ("ip.src", "ipv6.src", "ip.dst", "ipv6.dst", "tcp.srcport", "tcp.dstport"):
        command.extend(["-e", field])
    command.extend(["-E", "separator=\t", "-E", "quote=n"])
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return set(), 0, "timeout"
    if result.returncode != 0:
        return set(), 0, "tshark_error"
    found: set[str] = set(); packets = 0
    for line in result.stdout.splitlines():
        values = line.split("\t")
        if len(values) != 6:
            continue
        src, src6, dst, dst6, srcport, dstport = values
        src, dst = src or src6, dst or dst6
        if not src or not dst or not srcport or not dstport:
            continue
        packets += 1
        if not client_ip(src): found.add(f"{src}:{srcport}")
        if not client_ip(dst): found.add(f"{dst}:{dstport}")
    return found, packets, "ok"


def inspect(item: dict[str, str], raw_root: Path, timeout: int) -> dict[str, object]:
    wrapper, site, filename = item["pair_key"].split("/", 2)
    top = raw_root / "Tor_over_Proxy" / wrapper / site / filename
    pure = raw_root / "Pure_Proxy" / wrapper / site / filename
    top_set, top_packets, top_status = endpoints(top, timeout)
    pure_set, pure_packets, pure_status = endpoints(pure, timeout)
    intersection = sorted(top_set & pure_set)
    return {
        "pair_key": item["pair_key"],
        "top_status": top_status, "pure_status": pure_status,
        "top_packets": top_packets, "pure_packets": pure_packets,
        "top_endpoint_count": len(top_set), "pure_endpoint_count": len(pure_set),
        "common_endpoint_count": len(intersection),
        "common_endpoint_set": ";".join(intersection),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("raw_root", type=Path)
    parser.add_argument("pair_csv", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    items = [row for row in csv.DictReader(args.pair_csv.open(encoding="utf-8")) if int(row.get("intersection_count", 0)) == 1 and row.get("top_status") == "ok" and row.get("pure_status") == "ok"]
    if args.limit:
        items = items[:args.limit]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(lambda item: inspect(item, args.raw_root, args.timeout), items))
    rows.sort(key=lambda row: row["pair_key"])
    fields = sorted({key for row in rows for key in row})
    with (args.output / "paired_port_intersection.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    summary = {
        "input_pairs": len(items),
        "status_counts": dict(Counter((row["top_status"], row["pure_status"]) for row in rows)),
        "common_endpoint_count": dict(Counter(row["common_endpoint_count"] for row in rows)),
        "unique_common_endpoint_pairs": sum(row["common_endpoint_count"] == 1 and row["top_status"] == "ok" and row["pure_status"] == "ok" for row in rows),
        "rows": len(rows),
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
