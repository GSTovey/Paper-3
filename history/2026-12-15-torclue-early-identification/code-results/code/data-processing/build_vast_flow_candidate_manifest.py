#!/usr/bin/env python3
"""Build an auditable, unlabeled TCP-conversation candidate manifest.

This is a data-audit tool. It deliberately keeps the directory label at
campaign scope and writes flow_label=unknown until an independent flow mapping
record is available.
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


GROUPS = ("Tor_over_Proxy", "Pure_Proxy")
WRAPPERS = ("anytls", "hysteria2", "mieru", "ss", "trojan", "vless", "vmess")


def stable_id(*values: object) -> str:
    digest = hashlib.sha256("\x1f".join(map(str, values)).encode()).hexdigest()
    return f"flow_candidate_{digest[:24]}"


def run(*args: str) -> str:
    result = subprocess.run(args, text=True, capture_output=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"{args[0]} failed: {result.stderr[:500]}")
    return result.stdout


def is_client_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
        # In the audited Tor_proxy_family captures, 172.16/12 is the
        # container-side client space.  192.168.65.254 is also RFC1918 but is
        # the observed proxy gateway and must not be treated as a client.
        return address.version == 4 and address in ipaddress.ip_network("172.16.0.0/12")
    except ValueError:
        return False


def sample_pcaps(root: Path) -> list[tuple[str, str, str, Path]]:
    selected: list[tuple[str, str, str, Path]] = []
    for group in GROUPS:
        for wrapper in WRAPPERS:
            sites = sorted(p for p in (root / group / wrapper).iterdir() if p.is_dir())
            if not sites:
                continue
            for site in (sites[0], sites[len(sites) // 2], sites[-1]):
                for path in sorted(site.glob("*.pcap"))[:3]:
                    selected.append((group, wrapper, site.name, path))
    return selected


def parse_pcap(path: Path) -> list[dict[str, str]]:
    fields = [
        "frame.number", "frame.time_epoch", "tcp.stream", "ip.src", "ipv6.src",
        "ip.dst", "ipv6.dst", "tcp.srcport", "tcp.dstport", "tcp.len",
    ]
    command = ["tshark", "-n", "-r", str(path), "-Y", "tcp", "-T", "fields"]
    for field in fields:
        command.extend(["-e", field])
    command.extend(["-E", "separator=\t", "-E", "quote=n"])
    rows: list[dict[str, str]] = []
    for line in run(*command).splitlines():
        values = line.split("\t")
        if len(values) != len(fields):
            continue
        row = dict(zip(fields, values))
        row["src"] = row["ip.src"] or row["ipv6.src"]
        row["dst"] = row["ip.dst"] or row["ipv6.dst"]
        if not row["src"] or not row["dst"] or not row["tcp.stream"]:
            continue
        rows.append(row)
    return rows


def make_candidates(group: str, wrapper: str, site: str, path: Path, rows: list[dict[str, str]]) -> list[dict[str, object]]:
    by_stream: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        by_stream[row["tcp.stream"]].append(row)
    candidates: list[dict[str, object]] = []
    for stream, events in sorted(by_stream.items(), key=lambda item: int(item[0])):
        endpoints = set()
        private_endpoints = set()
        payload_bytes = 0
        payload_packets = 0
        first = min(float(event["frame.time_epoch"]) for event in events)
        last = max(float(event["frame.time_epoch"]) for event in events)
        for event in events:
            src, dst = event["src"], event["dst"]
            endpoints.update((f"{src}:{event['tcp.srcport']}", f"{dst}:{event['tcp.dstport']}"))
            for value in (src, dst):
                if is_client_ip(value):
                    private_endpoints.add(value)
            length = int(event["tcp.len"] or 0)
            payload_bytes += length
            payload_packets += int(length > 0)
        remote = sorted(endpoint for endpoint in endpoints if endpoint.rsplit(":", 1)[0] not in private_endpoints)
        status = "candidate_observable_endpoint_only" if len(remote) == 1 else "ambiguous_remote_endpoint"
        candidates.append({
            "candidate_id": stable_id(path, stream),
            "group": group,
            "wrapper": wrapper,
            "site": site,
            "pcap_path": str(path),
            "pcap_basename": path.name,
            "tcp_stream": stream,
            "flow_key": "|".join(sorted(endpoints)),
            "packet_count": len(events),
            "payload_packet_count": payload_packets,
            "payload_bytes": payload_bytes,
            "payload_status": "payload_present" if payload_packets > 0 else "no_payload_packets",
            "first_capture_time": first,
            "last_capture_time": last,
            "remote_endpoint_set": ";".join(remote),
            "remote_endpoint_count": len(remote),
            "capture_label": "tor_over_proxy" if group == "Tor_over_Proxy" else "pure_proxy",
            "label_scope": "campaign_anchored",
            "flow_label": "unknown",
            "flow_mapping_status": status,
            "event_order": "capture_time_order",
            "arrival_order_available": False,
            "source_mapping_evidence": "directory_semantics_only",
        })
    return candidates


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("raw_root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows: list[dict[str, object]] = []
    failures: list[dict[str, str]] = []
    for group, wrapper, site, path in sample_pcaps(args.raw_root):
        try:
            rows.extend(make_candidates(group, wrapper, site, path, parse_pcap(path)))
        except Exception as exc:
            failures.append({"pcap": str(path), "error": repr(exc)})
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = args.output / "flow_candidates.csv"
    fields = list(rows[0]) if rows else []
    with manifest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "sample_pcaps": len(sample_pcaps(args.raw_root)),
        "candidate_flows": len(rows),
        "failures": failures,
        "capture_label_counts": dict(Counter(row["capture_label"] for row in rows)),
        "mapping_status_counts": dict(Counter(row["flow_mapping_status"] for row in rows)),
        "all_flow_labels_unknown": all(row["flow_label"] == "unknown" for row in rows),
        "strict_flow_label_verification": False,
        "arrival_order_available": False,
        "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
