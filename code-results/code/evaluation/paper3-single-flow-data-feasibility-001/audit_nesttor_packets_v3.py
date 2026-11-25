#!/usr/bin/env python3
"""Remote read-only audit of NestTor flow-to-PCAP packet reconstruction."""

from __future__ import print_function

import csv
import json
import subprocess
from collections import defaultdict


MANIFEST = "/data1/zcx/ja4tor/experiments/paper3_single_flow_data_feasibility_001/manifest.csv"
OUT = "/data1/zcx/ja4tor/experiments/paper3_single_flow_data_feasibility_001/flow_packet_check_run003.csv"


def parse_flow(flow_id):
    left, right, proto = flow_id.rsplit("-", 2)
    src, src_port = left.rsplit(":", 1)
    dst, dst_port = right.rsplit(":", 1)
    return src, src_port, dst, dst_port, proto


def parse_pcap(path):
    command = [
        "tshark", "-n", "-r", path, "-Y", "tcp", "-T", "fields",
        "-E", "separator=,", "-E", "quote=n",
        "-e", "frame.time_epoch", "-e", "ip.src", "-e", "ip.dst",
        "-e", "ipv6.src", "-e", "ipv6.dst", "-e", "tcp.srcport",
        "-e", "tcp.dstport", "-e", "tcp.len", "-e", "tcp.seq", "-e", "tcp.ack",
    ]
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=180)
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-500:])
    rows = []
    for line in result.stdout.splitlines():
        fields = line.split(",")
        if len(fields) != 10:
            continue
        try:
            timestamp = float(fields[0])
            src = fields[1] or fields[3]
            dst = fields[2] or fields[4]
            src_port = fields[5]
            dst_port = fields[6]
            payload_len = int(fields[7] or 0)
        except (TypeError, ValueError):
            continue
        if not src or not dst or not src_port or not dst_port:
            continue
        rows.append((timestamp, src, src_port, dst, dst_port, payload_len))
    return rows


def main():
    with open(MANIFEST, newline="") as handle:
        manifest = list(csv.DictReader(handle))
    by_pcap = defaultdict(list)
    for row in manifest:
        by_pcap[row["pcap_path"]].append(row)

    output = []
    failures = []
    for index, (pcap, rows) in enumerate(sorted(by_pcap.items()), 1):
        try:
            events = parse_pcap(pcap)
            for row in rows:
                src, src_port, dst, dst_port, proto = parse_flow(row["flow_id"])
                exact = [e for e in events if e[1:] in [(src, src_port, dst, dst_port, e[5])]]
                reverse = [e for e in events if e[1] == dst and e[2] == dst_port and e[3] == src and e[4] == src_port]
                # The exact expression above includes payload_len in the tuple by design.
                exact = [e for e in events if e[1] == src and e[2] == src_port and e[3] == dst and e[4] == dst_port]
                output.append({
                    "sample_id": row["sample_id"],
                    "flow_id": row["flow_id"],
                    "binary_label": row["binary_label"],
                    "background_group": row["background_group"],
                    "carrier": row["carrier"],
                    "capture_id": row["capture_id"],
                    "domain_group": row["domain_group"],
                    "pcap_path": pcap,
                    "pcap_event_count": len(events),
                    "exact_event_count": len(exact),
                    "exact_payload_event_count": sum(e[5] > 0 for e in exact),
                    "exact_first_timestamp": min([e[0] for e in exact]) if exact else "",
                    "exact_last_timestamp": max([e[0] for e in exact]) if exact else "",
                    "reverse_event_count": len(reverse),
                    "flow_recovered": bool(exact),
                })
        except Exception as exc:
            failures.append({"pcap_path": pcap, "error": repr(exc)})
        if index % 25 == 0:
            print("processed", index, "of", len(by_pcap), flush=True)

    fields = list(output[0]) if output else []
    with open(OUT, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(output)
    summary = {
        "manifest_rows": len(manifest),
        "unique_pcaps": len(by_pcap),
        "audited_rows": len(output),
        "pcap_failures": failures,
        "flow_recovered_rows": sum(bool(row["flow_recovered"]) for row in output),
        "payload_rows": sum(int(row["exact_payload_event_count"]) > 0 for row in output),
        "reverse_only_rows": sum(int(row["exact_event_count"]) == 0 and int(row["reverse_event_count"]) > 0 for row in output),
        "empty_exact_rows": sum(int(row["exact_event_count"]) == 0 for row in output),
    }
    with open(OUT.replace("flow_packet_check_run003.csv", "flow_packet_summary_run003.json"), "w") as handle:
        json.dump(summary, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
