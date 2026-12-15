"""Extract shared outer TCP window views for the W4m comparison."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import chain
from pathlib import Path

import numpy as np
from scapy.all import IP, IPv6, TCP, RawPcapReader, conf

from paper3_a1_stage_data import NS, PHASE, cohort, window_payload
from paper3_budgeted_transfer_data import frozen_sites, records, utc_now, write_json, write_records
from paper3_carrier_stage1_audit import registered_site_lookup
from paper3_direction_a_data import POSITIONS, authorized_recording, read_a1
from paper3_direction_a_features import build_features
from paper3_w4m_structure_events import file_digest


FEATURE_SHA = "2e99a239dd930683d2fc2e653ae338a968f01d0100295945b6b381b2aa9c3dff"
PACKETS, HEADER_BYTES, PAYLOAD_BYTES = 50, 80, 240


def byte_views(packet):
    tcp = packet[TCP]
    if IP in packet:
        ip = packet[IP]
        network = bytearray(bytes(ip)[: ip.ihl * 4])
        network[4:6] = b"\0" * 2
        network[10:] = b"\0" * (len(network) - 10)
    else:
        network = bytearray(bytes(packet[IPv6])[:40])
        network[1:4] = b"\0" * 3
        network[8:] = b"\0" * 32
    header = bytearray(bytes(tcp)[: tcp.dataofs * 4])
    header[:12] = b"\0" * 12
    header[16:18] = b"\0" * 2
    header[20:] = b"\0" * (len(header) - 20)
    return bytes((network + header)[:HEADER_BYTES]), bytes(tcp.payload)[:PAYLOAD_BYTES]


def captured_views(pcap, frames):
    captured = {}
    last = max(frames)
    with closing(RawPcapReader(str(pcap))) as capture:
        for number, (raw, meta) in enumerate(capture, start=1):
            if number in frames:
                linktype = getattr(meta, "linktype", getattr(capture, "linktype", None))
                layer = conf.l2types.get(linktype)
                if layer is None:
                    raise ValueError(f"Unsupported capture link type {linktype}")
                header, payload = byte_views(layer(raw))
                if not payload:
                    raise ValueError(f"Positive payload event disagrees with capture frame {number}")
                captured[number] = (header, payload)
            if number == last:
                break
    if set(captured) != frames:
        raise ValueError("The raw capture is missing registered payload frames")
    return captured


def read_visit(root, approved, archived, frozen, register, folds):
    outer, transport, sha, receipt, _ = authorized_recording(
        root, "W4m", approved, register, folds, archived,
    )
    start = outer[0][0].time
    all_flows = []
    frames = set()
    for row in frozen:
        phase = row["phase"]
        begin = start + POSITIONS[phase] * NS
        events = window_payload(outer, begin, begin + 10 * NS)
        rebuilt = build_features(events, 10 * NS, sha, phase)
        if (transport, sha, receipt) != ("tcp", row["sha256"], row["capture_receipt_sha256"]):
            raise ValueError(f"Capture binding changed for {row['attempt']}")
        if rebuilt["counts"] != row["counts"] or not np.allclose(
                rebuilt["stats"], row["stats"], rtol=0, atol=1e-10,
        ):
            raise ValueError(f"Cannot reproduce frozen window {row['attempt']}/{phase}")

        connections = defaultdict(list)
        for event in events:
            flow = connections[event.connection]
            if len(flow) < PACKETS:
                flow.append(event.frame)
                frames.add(event.frame)
        all_flows.append((row, list(connections.values())))

    captured = captured_views(Path(approved["raw_directory"]) / "client_outer.pcap", frames)
    result = []
    for row, flows in all_flows:
        headers = np.zeros((len(flows), PACKETS, HEADER_BYTES), dtype=np.uint8)
        payloads = np.zeros((len(flows), PACKETS, PAYLOAD_BYTES), dtype=np.uint8)
        lengths = np.zeros((len(flows), PACKETS, 2), dtype=np.uint8)
        for i, flow in enumerate(flows):
            for p, frame in enumerate(flow):
                header, payload = captured[frame]
                lengths[i, p] = len(header), len(payload)
                headers[i, p, :len(header)] = np.frombuffer(header, dtype=np.uint8)
                payloads[i, p, :len(payload)] = np.frombuffer(payload, dtype=np.uint8)
        result.append((row, headers, payloads, lengths))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("features", type=Path)
    parser.add_argument("window_audit", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    if file_digest(args.features) != FEATURE_SHA:
        raise ValueError("The Direction A input ledger differs from the approved snapshot")
    register = registered_site_lookup(args.root)
    folds, _ = frozen_sites(args.root, register)
    allowed = {row["attempt_id"]: row for row in cohort(args.root)}
    archived = read_a1(args.window_audit)
    grouped = defaultdict(list)
    for row in records(args.features):
        if row["workload"] == "W4m" and row["phase"] in PHASE and row["transport"] == "tcp":
            grouped[row["attempt"]].append(row)
    if len(grouped) != 994 or any({r["phase"] for r in rows} != set(PHASE) for rows in grouped.values()):
        raise ValueError("Expected the 994 registered TCP visits with three windows each")

    args.output.mkdir(parents=True, exist_ok=False)
    started = utc_now()

    def extract(item):
        attempt, rows = item
        return read_visit(args.root, allowed[attempt], archived[attempt], rows, register, folds)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        chunks = []
        for index, chunk in enumerate(pool.map(extract, sorted(grouped.items())), start=1):
            chunks.append(chunk)
            if index % 50 == 0:
                print(f"Verified and exported {index}/{len(grouped)} visits", flush=True)

    rows, headers, payloads, lengths = zip(*chain.from_iterable(chunks))
    owner = np.repeat(np.arange(len(rows), dtype=np.int32), [len(part) for part in headers])
    if len(rows) != 2982 or not all(len(part) for part in headers):
        raise ValueError("One or more registered windows cannot be scored on the common view")
    views_path = args.output / "outer_views.npz"
    with views_path.open("xb") as handle:
        np.savez(
            handle, owner=owner, headers=np.concatenate(headers), payloads=np.concatenate(payloads),
            lengths=np.concatenate(lengths),
        )
    records_path = args.output / "windows.jsonl.gz"
    write_records(records_path, rows)
    summary = {
        "started_utc": started, "finished_utc": utc_now(),
        "from_ledger_sha256": FEATURE_SHA, "window_audit_sha256": file_digest(args.window_audit),
        "window_sha256": file_digest(records_path), "view_sha256": file_digest(views_path),
        "visits": len(grouped), "windows": len(rows), "pairs": len({r["pair"] for r in rows}),
        "sites": len({r["site"] for r in rows}), "flows": len(owner),
        "maximum_flows_per_window": max(map(len, headers)),
        "header_bytes_per_packet": HEADER_BYTES, "payload_bytes_per_packet": PAYLOAD_BYTES,
        "max_stored_packets_per_flow": PACKETS,
        "counts_by_phase": dict(Counter(row["phase"] for row in rows)),
    }
    write_json(args.output / "coverage.json", summary)
    print(summary, flush=True)


if __name__ == "__main__":
    main()
