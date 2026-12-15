#!/usr/bin/env python3
"""Audit TCP and UDP/QUIC coverage in Vast ToP/Pure Proxy captures.

This is a read-only transport audit.  It does not assign flow labels, choose a
target stream, or claim that capture order is network arrival order.  The
script is intended to run on the host that contains Vast's raw PCAP tree.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path


WRAPPERS = ("anytls", "hysteria2", "mieru", "ss", "trojan", "vless", "vmess")
GROUPS = ("Tor_over_Proxy", "Pure_Proxy")


def stable_id(group: str, wrapper: str, site: str, filename: str) -> str:
    raw = "\x1f".join((group, wrapper, site, filename)).encode("utf-8")
    return "pcap_" + hashlib.sha256(raw).hexdigest()[:24]


def run_tshark(path: Path, timeout: int) -> tuple[list[dict[str, object]], str | None]:
    # frame.protocols is available across the supported TShark versions and
    # lets the audit identify QUIC without relying on a version-specific field.
    fields = (
        "frame.number", "frame.time_epoch", "frame.len", "frame.protocols",
        "ip.src", "ipv6.src", "ip.dst", "ipv6.dst", "ip.proto",
        "tcp.stream", "tcp.srcport", "tcp.dstport", "tcp.len",
        "udp.stream", "udp.srcport", "udp.dstport", "udp.length",
    )
    command = ["tshark", "-n", "-r", str(path), "-Y", "tcp or udp", "-T", "fields"]
    for field in fields:
        command.extend(("-e", field))
    command.extend(("-E", "separator=\t", "-E", "quote=n", "-E", "occurrence=f"))
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return [], "timeout"
    if result.returncode != 0:
        return [], result.stderr[-500:].strip() or f"returncode={result.returncode}"

    rows: list[dict[str, object]] = []
    for line in result.stdout.splitlines():
        values = line.split("\t")
        if len(values) != len(fields):
            continue
        frame, timestamp, frame_len, protocols, src4, src6, dst4, dst6, ip_proto = values[:9]
        tcp_stream, tcp_src, tcp_dst, tcp_len = values[9:13]
        udp_stream, udp_src, udp_dst, udp_len = values[13:17]
        if not frame or not timestamp:
            continue
        src, dst = src4 or src6, dst4 or dst6
        try:
            timestamp_value = float(timestamp)
            frame_len_value = int(frame_len or 0)
        except ValueError:
            continue
        if tcp_stream:
            transport = "tcp"
            stream = tcp_stream
            src_port, dst_port = tcp_src, tcp_dst
            payload_length = int(tcp_len or 0)
        elif udp_stream or udp_src or udp_dst:
            transport = "udp"
            stream = udp_stream or "untracked"
            src_port, dst_port = udp_src, udp_dst
            payload_length = max(int(udp_len or 0) - 8, 0)
        else:
            continue
        protocol_text = protocols.lower()
        rows.append({
            "frame": int(frame),
            "timestamp": timestamp_value,
            "frame_length": frame_len_value,
            "protocols": protocols,
            "transport": transport,
            "stream": stream,
            "src": src,
            "dst": dst,
            "src_port": src_port,
            "dst_port": dst_port,
            "payload_length": payload_length,
            "is_quic": int(transport == "udp" and "quic" in protocol_text),
            "ip_proto": ip_proto,
        })
    return rows, None


def audit_one(task: tuple[str, str, str, str, str, Path], timeout: int) -> tuple[dict[str, object], str | None]:
    group, wrapper, site, filename, pcap_id, path = task
    events, error = run_tshark(path, timeout)
    if error:
        return {
            "pcap_id": pcap_id, "group": group, "wrapper": wrapper,
            "site": site, "filename": filename, "pcap_path": str(path),
            "status": "error", "error": error,
        }, error

    by_transport: dict[str, list[dict[str, object]]] = defaultdict(list)
    for event in events:
        by_transport[str(event["transport"])].append(event)
    tcp = by_transport["tcp"]
    udp = by_transport["udp"]
    timestamps = [float(event["timestamp"]) for event in events]
    protocols = Counter()
    for event in events:
        for protocol in str(event["protocols"]).split(":"):
            if protocol:
                protocols[protocol] += 1

    def count_payload(rows: list[dict[str, object]]) -> tuple[int, int]:
        payload_events = [row for row in rows if int(row["payload_length"]) > 0]
        return len(payload_events), sum(int(row["payload_length"]) for row in payload_events)

    tcp_payload_packets, tcp_payload_bytes = count_payload(tcp)
    udp_payload_packets, udp_payload_bytes = count_payload(udp)
    return {
        "pcap_id": pcap_id, "group": group, "wrapper": wrapper,
        "site": site, "filename": filename, "pcap_path": str(path),
        "status": "ok", "error": "", "packet_count": len(events),
        "tcp_packet_count": len(tcp), "tcp_stream_count": len({str(x["stream"]) for x in tcp}),
        "tcp_payload_packet_count": tcp_payload_packets, "tcp_payload_bytes": tcp_payload_bytes,
        "udp_packet_count": len(udp), "udp_stream_count": len({str(x["stream"]) for x in udp}),
        "udp_payload_packet_count": udp_payload_packets, "udp_payload_bytes": udp_payload_bytes,
        "quic_packet_count": sum(int(x["is_quic"]) for x in udp),
        "quic_stream_count": len({str(x["stream"]) for x in udp if int(x["is_quic"])}),
        "strict_capture_time_order": int(all(left <= right for left, right in zip(timestamps, timestamps[1:]))),
        "protocols": ";".join(f"{key}:{value}" for key, value in sorted(protocols.items())),
    }, None


def enumerate_tasks(raw_root: Path) -> list[tuple[str, str, str, str, str, Path]]:
    tasks = []
    for group in GROUPS:
        for wrapper in WRAPPERS:
            wrapper_root = raw_root / group / wrapper
            if not wrapper_root.is_dir():
                continue
            for site_root in sorted(path for path in wrapper_root.iterdir() if path.is_dir()):
                for path in sorted(site_root.glob("*.pcap")):
                    tasks.append((group, wrapper, site_root.name, path.name,
                                  stable_id(group, wrapper, site_root.name, path.name), path))
    return tasks


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("raw_root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {args.output}")
    args.output.mkdir(parents=True)

    tasks = enumerate_tasks(args.raw_root)
    rows: list[dict[str, object]] = []
    errors: list[dict[str, object]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(audit_one, task, args.timeout) for task in tasks]
        for index, future in enumerate(concurrent.futures.as_completed(futures), 1):
            row, error = future.result()
            rows.append(row)
            if error:
                errors.append({"pcap_id": row["pcap_id"], "pcap_path": row["pcap_path"], "error": error})
            if index % 1000 == 0 or index == len(tasks):
                print(json.dumps({"completed": index, "total": len(tasks), "errors": len(errors)}), flush=True)
    rows.sort(key=lambda row: str(row["pcap_id"]))
    fields = list(rows[0]) if rows else []
    with (args.output / "pcap_transport_audit.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    ok_rows = [row for row in rows if row.get("status") == "ok"]
    def grouped_count(predicate) -> dict[str, int]:
        return dict(sorted(Counter(str(row["wrapper"]) for row in ok_rows if predicate(row)).items()))

    summary = {
        "raw_root": str(args.raw_root),
        "pcap_count": len(rows),
        "ok_count": len(ok_rows),
        "error_count": len(errors),
        "groups": dict(Counter(str(row["group"]) for row in rows)),
        "wrappers": dict(Counter(str(row["wrapper"]) for row in rows)),
        "udp_present_by_wrapper": grouped_count(lambda row: int(row["udp_packet_count"]) > 0),
        "quic_present_by_wrapper": grouped_count(lambda row: int(row["quic_packet_count"]) > 0),
        "hysteria2_udp_pcaps": sum(int(row["wrapper"] == "hysteria2" and int(row["udp_packet_count"]) > 0) for row in ok_rows),
        "hysteria2_quic_pcaps": sum(int(row["wrapper"] == "hysteria2" and int(row["quic_packet_count"]) > 0) for row in ok_rows),
        "hysteria2_total_pcaps": sum(int(row["wrapper"] == "hysteria2") for row in ok_rows),
        "event_order": "capture_time_order",
        "arrival_order_available": False,
        "labels_assigned": False,
        "csv_sha256": hashlib.sha256((args.output / "pcap_transport_audit.csv").read_bytes()).hexdigest(),
    }
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
