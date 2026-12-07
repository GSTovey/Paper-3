#!/usr/bin/env python3
"""Replay the registered development visits at the refinement study's clocks."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pickle
import re

import pandas as pd

from paper3_a1_stage_data import NS, VIEWS, endpoint_packets, guarded, initiator, read_packets, time_ns
from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_direction_a_mechanism_data import CONFIGURATIONS, LEGACY, V3, matched_blocks, role_filtered_outer
from paper3_torclue_behavior_units import replay, samples, stats
from paper3_torclue_early_evaluate import load
from paper3_torclue_early_native_views import FLOW_PACKETS, frame_views
from paper3_torclue_early_replay import MS, approved
from paper3_torclue_local_observations import bind
from paper3_torclue_r1b_matched_checks import pair_support
from paper3_torclue_r1b_replay import KEYS
from paper3_w4m_structure_events import file_digest


POSITION_S = {"E": 0, "M": 30, "L": 50}
LIMIT_MS = 10000
SHORT_MS = 5000


def replay_args(receipt):
    values = read_json(receipt)["argv"]
    return argparse.Namespace(workload=values["workload"], **{key: Path(values[key])
                              for key in ("prior", "root", "short", "w1", "a1", "c1") if key in values})


def application_support(early, mechanism):
    views = pd.read_csv(mechanism / "results/view-scores.csv.gz", low_memory=False)
    global_pairs = set.intersection(*(pair_support(views[(views.alignment == alignment) & (views.view == view)])
                                      for alignment in ("outer_E5", "application_5") for view in VIEWS))
    path, _ = approved(early / "replay-W4m", "views.jsonl.gz")
    valid = defaultdict(set)
    for row in records(path):
        if row.get("unit") is not None and row["unit"]["ready_ns"] <= SHORT_MS * MS:
            valid[row["pair"]].add((row["condition"], row["view"], row["alignment"]))
    local_pairs = {pair for pair, cells in valid.items() if len(cells) == 2 * len(VIEWS) * 2}
    if (len(global_pairs), len(local_pairs)) != (495, 237):
        raise ValueError(f"Unexpected four-view denominators {(len(global_pairs), len(local_pairs))}")
    return global_pairs, local_pairs


def observed_stop(metadata):
    return min(time_ns(metadata["phases"][key]) for key in ("teardown_started", "captures_stopped"))


def capture_windows(outer, anchors, pcap, *, use_payloads):
    times = [packet.time for packet, _, _ in outer]
    result, observed_frames = {}, set()
    for name, (start, stop, limit_ms) in anchors.items():
        span = max(0, stop - start)
        events = replay(outer, times, start, start + min(span, limit_ms * MS + 1)) if span else []
        observed_frames.update(event.frame for event in events)
        result[name] = (span, events)
    payload_frames = set()
    if use_payloads:
        seen = defaultdict(int)
        for event in result["E"][1]:
            if event.time >= SHORT_MS * MS:
                break
            if seen[event.connection] < FLOW_PACKETS:
                payload_frames.add(event.frame)
                seen[event.connection] += 1
    wire, payloads = frame_views(pcap, observed_frames, payload_frames) if observed_frames else ({}, {})
    flags = {packet.frame: packet.flags for packet, _, _ in outer if packet.frame in observed_frames}
    return result, wire, flags, payloads


def w4m_visit(args, item, roster, global_pairs, local_pairs):
    declared, archived, old, _, register, folds = item
    accepted = roster[old["attempt"]]
    raw, metadata, outer, _, identity = bind(args.root, "W4m", declared, register, folds, archived)
    if any(accepted[key] != identity[key] for key in KEYS) or not initiator(outer[0][0], outer[0][1]):
        raise ValueError("Native replay disagrees with the W4m SYN roster")
    start, stop = outer[0][0].time, observed_stop(metadata)
    if stop - start != accepted["horizon_ns"]:
        raise ValueError("W4m recording boundary changed")
    anchors = {name: (start + delay * NS, stop, LIMIT_MS) for name, delay in POSITION_S.items()}
    pair = identity["pair"]
    if pair in global_pairs or pair in local_pairs:
        phases = metadata["phases"]
        app = time_ns(phases["request_started"])
        anchors["AP"] = app, min(stop, time_ns(phases["request_finished"])), SHORT_MS
    pcap = raw / "client_outer.pcap"
    windows, wire, flags, payloads = capture_windows(outer, anchors, pcap, use_payloads=True)
    for ms, prefix in accepted["fixed"].items():
        current = stats([event for event in windows["E"][1] if event.time < prefix["span_ns"]])
        if current != prefix["counts"]:
            raise ValueError(f"SYN replay failed at {ms} ms")
    received = [row for row in outer if row[0].time <= start + SHORT_MS * MS]
    return dict(identity=identity, windows=windows, wire=wire, flags=flags, payloads=payloads,
                global_pairs=pair in global_pairs, local_pairs=pair in local_pairs, packets=received, pcap=pcap)


def c1_visit(args, row, w4m_folds):
    relative = (LEGACY if row["adopted"] else V3 / "regions" / row["region"] / "c1-intervention") / "raw"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", row["attempt"]):
        raise ValueError("Invalid C1 visit identifier")
    raw = guarded(args.root / relative / row["attempt"])
    receipt_path, pcap = (guarded(raw / name) for name in ("result.json", "client_outer.pcap"))
    if file_digest(receipt_path) != row["capture_receipt_sha256"] or file_digest(pcap) != row["sha256"]:
        raise ValueError("C1 capture differs from the frozen accepted ledger")
    receipt = read_json(receipt_path)
    if receipt.get("sealed") or not receipt["eligible"] or receipt["site_partition"] != "train" or receipt["arm_id"] != row["carrier"]:
        raise ValueError("C1 visit lies outside the accepted development arm")
    endpoint = re.fullmatch(r"host (\S+) (?:and )?tcp port (\d+)", receipt["capture_filters"]["client_outer"])
    if endpoint is None:
        raise ValueError("Expected an AnyTLS TCP capture filter")
    outer = endpoint_packets(read_packets(pcap, "tcp"), receipt["local_endpoint"], int(endpoint[2]), endpoint[1])
    target, warmup = role_filtered_outer(outer, receipt, "tcp")
    start, stop = target[0][0].time, observed_stop(receipt)
    if warmup != row["warmup_streams"] or abs((target[-1][0].time + 1 - start) / NS - row["duration_s"]) > 1e-9:
        raise ValueError("AnyTLS target lifetime differs from the registered role")
    if not initiator(target[0][0], target[0][1]):
        stop = start
    windows, wire, flags, _ = capture_windows(target, {"C1": (start, stop, SHORT_MS)}, pcap, use_payloads=False)
    identity = {key: row[key] for key in (*KEYS, "block", "task_id")}
    identity["fold"] = w4m_folds.get(row["site"], row["fold"])
    return dict(identity=identity, windows=windows, wire=wire, flags=flags)


def collect(items, extract, output, workers):
    with ThreadPoolExecutor(max_workers=workers) as pool, output.open("xb") as stream:
        for n, row in enumerate(pool.map(extract, items), 1):
            pickle.dump(row, stream, protocol=5)
            if n % 100 == 0:
                print(f"{output.stem} {n}/{len(items)}", flush=True)
    return n


def iter_visits(path):
    with path.open("rb") as stream:
        while True:
            try:
                yield pickle.load(stream)
            except EOFError:
                return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=("w4m", "c1"))
    parser.add_argument("early", type=Path)
    parser.add_argument("mechanism", type=Path)
    parser.add_argument("behavior", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    started = utc_now()
    queue = load(args.early, "W4m")
    if args.cohort == "w4m":
        specification = replay_args(args.early / "replay-W4m/receipt.json")
        roster = {row["attempt"]: row for row in queue.rows}
        items, _, _ = samples(specification)
        items = [item for item in items if item[2]["attempt"] in roster]
        global_pairs, local_pairs = application_support(args.early, args.mechanism)

        def extract(item):
            return w4m_visit(specification, item, roster, global_pairs, local_pairs)
    else:
        specification = replay_args(args.behavior / "stage1-C1/receipt.json")
        rows, _, _ = samples(specification)
        matches = {row["task_id"]: row for left, right in CONFIGURATIONS[:2]
                   for block in matched_blocks(rows, left, right) for row in block}
        items = sorted(matches.values(), key=lambda row: row["task_id"])
        folds = queue.frame.drop_duplicates("site").set_index("site").fold.to_dict()

        def extract(item):
            return c1_visit(specification, item, folds)
    count = collect(items[:args.limit], extract, args.output, args.workers)
    write_json(args.output.with_suffix(".json"), dict(status="complete", cohort=args.cohort, visits=count,
               expected=len(items), started_utc=started, finished_utc=utc_now(),
               early=str(args.early), mechanism=str(args.mechanism), behavior=str(args.behavior)))


if __name__ == "__main__":
    main()
