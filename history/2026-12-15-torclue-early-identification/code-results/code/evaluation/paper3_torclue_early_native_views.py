#!/usr/bin/env python3
"""Export the previous NestTor and ET-BERT views on the accepted early clocks."""

import argparse
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd
from scapy.all import RawPcapReader, conf

from common import Packet, past_features
from paper3_a1_stage_data import NS, initiator, time_ns
from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_compare_w4m_inputs import PAYLOAD_BYTES, byte_views
from paper3_torclue_behavior_units import replay, samples, stats
from paper3_torclue_early_replay import MS, approved
from paper3_torclue_local_observations import bind
from paper3_torclue_r1b_replay import KEYS
from paper3_w4m_structure_events import file_digest


CLOCKS = (1000, 1500, 2000, 3000, 4000, 5000, 10000)
LOADS = ("W1", "W2", "W4m")
FLOW_PACKETS = 5  # ET-BERT's archived bigram_flows consumes exactly five slots.


def frame_views(pcap, frames, byte_frames):
    lengths, payloads = {}, {}
    last = max(frames)
    with closing(RawPcapReader(str(pcap))) as capture:
        for n, (raw, meta) in enumerate(capture, 1):
            if n in frames:
                lengths[n] = meta.wirelen
            if n in byte_frames:
                linktype = getattr(meta, "linktype", getattr(capture, "linktype", None))
                layer = conf.l2types.get(linktype)
                if layer is None:
                    raise ValueError(f"Unsupported capture link type {linktype}")
                _, payloads[n] = byte_views(layer(raw))
                if not payloads[n]:
                    raise ValueError("The capture frame does not contain the registered positive payload")
            if n == last:
                break
    if lengths.keys() != frames or payloads.keys() != byte_frames:
        raise ValueError("A native-input capture frame is missing")
    return lengths, payloads


def native_window(flows, payloads, lengths, flags, columns, cache):
    past = []
    bytes_ = np.zeros((len(flows), FLOW_PACKETS, PAYLOAD_BYTES), dtype=np.uint8)
    byte_lengths = np.zeros((len(flows), FLOW_PACKETS, 2), dtype=np.uint8)
    for i, events in enumerate(flows):
        frames = tuple(event.frame for event in events)
        if frames not in cache:
            packets = []
            for event in events:
                up, down = "192.0.2.1", "192.0.2.2"
                source, dest = (up, down) if event.direction == 0 else (down, up)
                packets.append(Packet(event.time / NS, source, 1, dest, 1, event.payload,
                                      lengths[event.frame], flags[event.frame]))
            features, _ = past_features(packets)
            cache[frames] = [features[column] for column in columns]
        past.append(cache[frames])
        for j, frame in enumerate(frames[:FLOW_PACKETS]):
            payload = payloads[frame]
            bytes_[i, j, :len(payload)] = np.frombuffer(payload, dtype=np.uint8)
            byte_lengths[i, j, 1] = len(payload)
    return np.mean(past, axis=0), bytes_, byte_lengths


def read_visit(args, item, accepted, features):
    declared, archive, old, _, register, folds = item
    attempt = old["attempt"]
    if attempt not in accepted:
        if old["preflight"] == "measured":
            raise ValueError("A measured visit is missing from the prior SYN replay")
        return []
    row = accepted[attempt]
    raw, receipt, outer, _, identity = bind(args.root, args.workload, declared, register, folds, archive)
    if any(identity[key] != row[key] for key in KEYS) or not initiator(outer[0][0], outer[0][1]):
        raise ValueError("Native input does not start at the accepted outer SYN")
    start = outer[0][0].time
    phases = receipt["phases"]
    span = min(time_ns(phases["teardown_started"]), time_ns(phases["captures_stopped"])) - start
    if row["horizon_ns"] != span:
        raise ValueError("Native input has a different recording boundary")
    events = replay(outer, [packet.time for packet, _, _ in outer], start, start + min(span, 10 * NS))
    times = [event.time for event in events]
    views = {}
    for ms in CLOCKS:
        prefix = events[:bisect_left(times, ms * MS)]
        if stats(prefix) != row["fixed"][str(ms)]["counts"]:
            raise ValueError("Native and restricted methods used different legal events")
        if span < ms * MS or not prefix:
            continue
        flows = defaultdict(list)
        for event in prefix:
            flows[event.connection].append(event)
        views[ms] = list(flows.values())
    if not views:
        return []
    last = list(views.values())[-1]
    frames = {event.frame for flow in last for event in flow}
    byte_frames = {event.frame for flow in last for event in flow[:FLOW_PACKETS]}
    lengths, payloads = frame_views(raw / "client_outer.pcap", frames, byte_frames)
    flags = {packet.frame: packet.flags for packet, _, _ in outer if packet.frame in frames}
    cache = {}
    return [(f"{args.workload}/{attempt}/E", ms, *native_window(flows, payloads, lengths, flags, features, cache))
            for ms, flows in views.items()]


def extract(prior, metadata, output, workers):
    started = utc_now()
    features = read_json(metadata)["features"]
    if len(features) != 99:
        raise ValueError("Expected the archived 99-dimensional PAST configuration")
    output.mkdir()
    rows = []
    sources = []
    for workload in LOADS:
        directory = prior / f"replay-{workload}"
        ledger, replay_receipt = approved(directory, "early.jsonl.gz")
        specification = read_json(replay_receipt)["argv"]
        args = argparse.Namespace(workload=workload, **{key: Path(specification[key])
                                                     for key in ("prior", "root", "short", "w1", "a1", "c1")})
        items, _, _ = samples(args)
        accepted = {r["attempt"]: r for r in records(ledger) if r["anchor_valid"]}
        sources.append(ledger)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for n, result in enumerate(pool.map(lambda item: read_visit(args, item, accepted, features), items), 1):
                rows.extend(result)
                if n % 200 == 0:
                    print(f"{workload}: {n}/{len(items)} native views", flush=True)
    samples_, clocks, past, payloads, lengths = zip(*rows, strict=True)
    roster = pd.DataFrame({"sample_id": samples_, "budget_ms": clocks})
    past = np.stack(past)
    if roster.duplicated().any() or not np.isfinite(past).all():
        raise ValueError("The native window index or PAST matrix is invalid")
    roster.to_csv(output / "roster.csv", index=False)
    np.save(output / "past.npy", past)
    payloads = np.concatenate(payloads)
    owner = np.repeat(np.arange(len(roster), dtype=np.int32), [len(part) for part in lengths])
    np.savez(output / "outer-byte-views.npz", owner=owner, payloads=payloads, lengths=np.concatenate(lengths),
             headers=np.empty((*payloads.shape[:2], 0), dtype=np.uint8))
    write_json(output / "receipt.json", dict(
        status="complete", started_utc=started, finished_utc=utc_now(), clocks_ms=CLOCKS,
        windows=len(roster), flow_views=len(owner), workers=workers, past_config_sha256=file_digest(metadata),
        source_sha256=file_digest(Path(__file__)), accepted_data={str(p): file_digest(p) for p in sources},
        files_sha256={p.name: file_digest(p) for p in output.iterdir()},
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    extract(args.prior, args.metadata, args.output, args.workers)


if __name__ == "__main__":
    main()
