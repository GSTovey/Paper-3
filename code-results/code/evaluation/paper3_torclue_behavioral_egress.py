#!/usr/bin/env python3
"""Bind Pure VPS egress streams by bidirectional byte-prefix evidence."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

import pandas as pd

from paper3_a1_stage_data import NS, cohort, endpoint_packets, initiator, joined_outer, window_payload
from paper3_budgeted_transfer_data import W4M_MANIFEST, frozen_sites, records, utc_now
from paper3_carrier_stage1_audit import registered_site_lookup
from paper3_direction_a_data import read_a1
from paper3_torclue_behavioral_evidence import write_run
from paper3_torclue_behavioral_mechanism import WINDOW_FIELDS, joint_effects, pre_path, view_packets, view_row
from paper3_torclue_local_observations import bind
from paper3_torclue_scientific_controls import verified


PREFIX_LIMIT, MATCH_BYTES = 4096, 128


def prefixes(path, candidates):
    """Recover bounded ordered payload prefixes for each candidate TCP direction."""
    numbered = {p.frame: (p, direction) for p, direction, _ in candidates if p.size}
    if not numbered:
        return {}
    result = subprocess.run(["tshark", "-n", "-r", str(path), "-Y", "tcp.len > 0", "-T", "fields", "-E",
                             "occurrence=f", "-e", "frame.number", "-e", "tcp.payload"],
                            capture_output=True, text=True, check=True, timeout=90)
    base, buffers, contiguous = {}, {}, {}
    for line in result.stdout.splitlines():
        frame, payload = line.split("\t")
        record = numbered.get(int(frame))
        if record is None:
            continue
        p, direction = record
        raw = bytes.fromhex(payload.replace(":", ""))
        if len(raw) != p.size:
            continue
        key = p.stream, direction
        seq = (p.seq + bool(p.flags & 2)) % (2**32)
        anchor = base.setdefault(key, seq)
        offset = (seq - anchor + 2**31) % (2**32) - 2**31
        if offset < 0 or offset >= PREFIX_LIMIT:
            continue
        data, filled = buffers.setdefault(key, (bytearray(PREFIX_LIMIT), bytearray(PREFIX_LIMIT)))
        end = min(offset + len(raw), PREFIX_LIMIT)
        data[offset:end] = raw[:end - offset]
        filled[offset:end] = b"\x01" * (end - offset)
    for (stream, direction), (data, filled) in buffers.items():
        finish = filled.find(b"\x00")
        contiguous[stream, direction] = bytes(data if finish < 0 else data[:finish])
    return contiguous


def qualify_egress(raw, receipt, pre, packets):
    request_sockets = {tuple(r["connection_local"]) for r in receipt["http"]["requests"]
                       if r.get("application_ok") and r.get("connection_local")}
    local = [item for item in pre if item[2] in request_sockets]
    source_streams = {p.stream for p, _, _ in local}
    if not source_streams:
        return [], 0, "no_pre_request_socket"
    start_endpoints = {}
    for p in packets:
        if initiator(p, 0):
            start_endpoints.setdefault(p.stream, (p.source, p.dest))
    candidate = []
    for p in packets:
        pair = start_endpoints.get(p.stream)
        if pair == (p.source, p.dest):
            candidate.append((p, 0, p.source))
        elif pair == (p.dest, p.source):
            candidate.append((p, 1, p.dest))
    left, right = prefixes(raw / "pre.pcap", local), prefixes(raw / "vps_egress.pcap", candidate)
    matched = set()
    for stream in source_streams:
        options = set()
        for out in start_endpoints:
            if all(len(block := right.get((out, d), b"")) >= MATCH_BYTES and
                   block[:MATCH_BYTES] in left.get((stream, d), b"") for d in (0, 1)):
                options.add(out)
        if len(options) != 1 or options & matched:
            return [], len(source_streams), "prefix_missing_or_ambiguous"
        matched.update(options)
    return [item for item in candidate if item[0].stream in matched], len(source_streams), "matched_bidirectional_prefix"


def measure(root, manifest, saved, register, folds, windows):
    raw, receipt, outer, port, common = bind(root, "W4m", manifest, register, folds, saved)
    pre = pre_path(view_packets(raw, receipt, "pre"), receipt)
    outgoing = view_packets(raw, receipt, "vps_egress")
    ingress = endpoint_packets(view_packets(raw, receipt, "vps_ingress"), receipt["server_start_state"]["nat_client"], port)
    linked, _, clock = joined_outer(outer, ingress)
    if clock and linked:
        egress, count, quality = qualify_egress(raw, receipt, pre, outgoing)
    else:
        egress, count, quality = [], 0, "no_ingress_binding_or_clock"
    visit = dict(attempt=common["attempt"], carrier=common["carrier"], region=common["region"],
                 result=quality, linked_pre_request_streams=count, matched_egress_streams=len({p.stream for p, _, _ in egress}))
    result = []
    for window in windows:
        base = {key: window[key] for key in WINDOW_FIELDS}
        base.update(label=0, outer_connections=window["counts"][4])
        if not egress:
            result.append(view_row(base, "vps_egress", [], quality, None))
            continue
        lower, upper = clock
        low = outer[0][0].time + round(window["start_s"] * NS) + upper
        high = outer[0][0].time + round(window["usable_end_s"] * NS) + lower
        result.append(view_row(base, "vps_egress", window_payload(egress, low, high), "available", (high - low) / NS,
                               clock_width_ms=(upper - lower) / 1e6))
    return result, visit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for key in ("root", "a1", "data", "mechanism"):
        parser.add_argument(f"--{key}", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    started = utc_now()
    view_rows, = verified(args.mechanism, ("view-rows.csv.gz",))
    observed = pd.read_csv(view_rows, float_precision="round_trip")
    change = (observed.view == "vps_egress") & (observed.label == 0)
    wanted = set(observed.loc[change, "sample_id"])
    windows = defaultdict(list)
    data = args.data / "windows.jsonl.gz"
    for r in records(data):
        if r["sample_id"] in wanted:
            if not r["frozen_tcp"] or not r["scorable"] or r["condition"] != "pure":
                raise ValueError("The Pure egress repair must use the original scored development windows")
            windows[r["attempt"]].append(r)
    if len(windows) != 497 or sum(map(len, windows.values())) != len(wanted):
        raise ValueError("The egress repair lost registered Pure windows")
    register = registered_site_lookup(args.root)
    folds, _ = frozen_sites(args.root, register)
    saved = read_a1(args.a1)
    roster = [r for r in cohort(args.root) if r["attempt_id"] in windows]

    def one(row):
        attempt = row["attempt_id"]
        return measure(args.root, row, saved[attempt], register, folds, windows[attempt])

    egress_rows, matches = [], []
    with ThreadPoolExecutor(args.workers) as workers:
        for i, (rows, match) in enumerate(workers.map(one, roster), start=1):
            egress_rows.extend(rows)
            matches.append(match)
            if i % 100 == 0:
                print(f"Pure VPS egress: {i}/{len(roster)} visits", flush=True)
    revised = pd.DataFrame(egress_rows).drop(columns="size_hist", errors="ignore")
    if set(revised.sample_id) != wanted or revised.sample_id.duplicated().any():
        raise ValueError("The Pure egress observations changed the analysis identities")
    frame = pd.concat([observed.loc[~change], revised], ignore_index=True)
    coverage = frame.groupby(["phase", "budget_s", "view", "carrier", "condition", "status"]).size().rename("observations").reset_index()
    paths = pd.DataFrame(matches).groupby(["carrier", "region", "result"]).agg(
        visits=("attempt", "size"), pre_request_streams=("linked_pre_request_streams", "sum"),
        matched_egress_streams=("matched_egress_streams", "sum")).reset_index()
    write_run(args.output, started, [view_rows, data, args.a1, args.root / W4M_MANIFEST], {
        "cross-view-effects.csv": joint_effects(frame[frame.view.isin({"pre", "client_outer", "vps_ingress", "vps_egress"})]),
        "view-coverage.csv": coverage, "egress-support.csv": paths,
        "pure-egress-rows.csv.gz": revised,
    }, [], match_bytes=MATCH_BYTES, prefix_limit=PREFIX_LIMIT, workers=args.workers,
              argv={key: str(value) for key, value in vars(args).items()})


if __name__ == "__main__":
    main()
