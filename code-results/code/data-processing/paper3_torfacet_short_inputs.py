"""Export the frozen baseline inputs on the same scored short observations."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from common import Packet, past_features
from paper3_a1_stage_data import NS, cohort, initiator, window_payload
from paper3_budgeted_transfer_data import frozen_sites, read_json, records, utc_now, write_json, write_records
from paper3_carrier_stage1_audit import registered_site_lookup
from paper3_compare_nesttor_windows import frame_sizes
from paper3_compare_w4m_inputs import HEADER_BYTES, PACKETS, PAYLOAD_BYTES, captured_views
from paper3_direction_a_data import read_a1, w2_manifest
from paper3_torfacet_local_observations import W1_LEDGER_SHA, bind
from paper3_w4m_structure_events import file_digest


def bind_visits(args, workload):
    if workload == "W1":
        if file_digest(args.w1) != W1_LEDGER_SHA:
            raise ValueError("W1 allowlist identity changed")
        return {x["attempt"]: (x, None) for x in records(args.w1) if "/W1/" in x["cell"]}
    if workload == "W2":
        return {x["attempt_id"]: (x, None) for x in w2_manifest(args.root)}
    a1 = read_a1(args.a1)
    return {x["attempt_id"]: (x, a1[x["attempt_id"]]) for x in cohort(args.root)}


def rows_for_case(args, source):
    path = args.data / "windows.jsonl.gz"
    if file_digest(path) != source["files"][path.name] or source["status"] != "extracted":
        raise ValueError("The comparison must use the registered local observations")
    task = "regression" if args.source_only else "fixed" if args.budget else "natural"
    selected = [r for r in records(path) if r["transport"] == "tcp" and r["scorable"]
                and r["task"] == task and r["budget_s"] == args.budget
                and (not args.source_only or r["phase"] == "E")]
    if not args.budget:
        for row in selected:
            row["observed_phase"], row["phase"] = row["phase"], "E"
    for fold in range(5):
        for role in (lambda r: r["fold"] == (fold + 1) % 5,
                     lambda r: r["fold"] not in {fold, (fold + 1) % 5}):
            if {r["condition"] for r in selected if r["phase"] == "E" and role(r)} != {"top", "pure"}:
                raise ValueError("Required source site roles do not contain both classes")
    selected.sort(key=lambda r: (r["attempt"], r["start_s"], r["phase"]))
    return selected


def per_visit(args, workload, approval, archived, register, folds, rows, features):
    raw, _, outer, _, common = bind(args.root, workload, approval, register, folds, archived)
    first, first_dir, _ = outer[0]
    if not initiator(first, first_dir):
        raise ValueError("The registered TCP observation lost its start")
    pcap = raw / "client_outer.pcap"
    all_frames, capped_frames, windows = set(), set(), []
    for index, row in rows:
        if any(common[field] != row[field] for field in ("attempt", "sha256", "pair", "fold", "site")):
            raise ValueError("The comparison row no longer binds to the same capture")
        start = first.time + round(row["start_s"] * NS)
        end = first.time + round(row["usable_end_s"] * NS)
        events = window_payload(outer, start, end)
        if len(events) != row["events"] or sum(e.payload for e in events) != sum(row["counts"][:2]):
            raise ValueError("The baseline adapter does not reproduce the shared local event view")
        flows = defaultdict(list)
        for event in events:
            all_frames.add(event.frame)
            flows[event.connection].append(event)
        capped_frames.update(e.frame for flow in flows.values() for e in flow[:PACKETS])
        windows.append((index, list(flows.values())))
    bytes_at = captured_views(pcap, capped_frames)
    sizes = frame_sizes(pcap, all_frames)
    flags = {p.frame: p.flags for p, _, _ in outer if p.frame in all_frames}
    result = []
    for index, flows in windows:
        headers = np.zeros((len(flows), PACKETS, HEADER_BYTES), dtype=np.uint8)
        payloads = np.zeros((len(flows), PACKETS, PAYLOAD_BYTES), dtype=np.uint8)
        lengths = np.zeros((len(flows), PACKETS, 2), dtype=np.uint8)
        vectors = []
        for i, flow in enumerate(flows):
            packets = []
            for j, event in enumerate(flow):
                frame = event.frame
                if j < PACKETS:
                    header, payload = bytes_at[frame]
                    lengths[i, j] = len(header), len(payload)
                    headers[i, j, :len(header)] = np.frombuffer(header, dtype=np.uint8)
                    payloads[i, j, :len(payload)] = np.frombuffer(payload, dtype=np.uint8)
                src, dst = ("192.0.2.1", "192.0.2.2") if event.direction == 0 else ("192.0.2.2", "192.0.2.1")
                packets.append(Packet(event.time / NS, src, 1, dst, 1, event.payload, sizes[frame], flags[frame]))
            v, _ = past_features(packets)
            vectors.append([v[column] for column in features])
        result.append((index, headers, payloads, lengths, np.asarray(vectors).mean(axis=0)))
    return result


def run(args):
    started = utc_now()
    source = read_json(args.data / "coverage.json")
    workload = source["workload"]
    rows = rows_for_case(args, source)
    register = registered_site_lookup(args.root)
    folds, _ = frozen_sites(args.root, register)
    roster = bind_visits(args, workload)
    params = read_json(args.nesttor_config)
    baseline = read_json(args.reference / "protocol.json")
    by_visit = defaultdict(list)
    for index, row in enumerate(rows):
        by_visit[row["attempt"]].append((index, row))

    def encode(item):
        attempt, group = item
        approval, archived = roster[attempt]
        return per_visit(args, workload, approval, archived, register, folds, group, params["features"])

    folder = args.output / "input"
    folder.mkdir(parents=True, exist_ok=False)
    encoded = []
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for i, part in enumerate(executor.map(encode, by_visit.items()), 1):
            encoded.extend(part)
            if i % 100 == 0:
                print(f"{i}/{len(by_visit)} visits written into shared input", flush=True)
    encoded.sort(key=lambda item: item[0])
    indices, headers, payloads, lengths, past = zip(*encoded, strict=True)
    if tuple(indices) != tuple(range(len(rows))) or not np.isfinite(past).all():
        raise ValueError("A shared comparison input is missing or invalid")
    owner = np.repeat(np.arange(len(rows), dtype=np.int32), [len(r) for r in headers])
    with (folder / "outer_views.npz").open("xb") as handle:
        np.savez(handle, owner=owner, headers=np.concatenate(headers),
                 payloads=np.concatenate(payloads), lengths=np.concatenate(lengths))
    with (folder / "nesttor.npy").open("xb") as handle:
        np.save(handle, np.stack(past))
    write_records(folder / "windows.jsonl.gz", rows)
    write_json(args.output / "protocol.json", dict(
        TFE_GNN=baseline["TFE_GNN"], reference_protocol_sha256=file_digest(args.reference / "protocol.json"),
        workload=workload, budget_s=args.budget, task="fixed" if args.budget else "natural",
        source_phase="E", training="Source local E only; validation role (k+1)%5; target role k",
        target_phase_map={"N": "E"} if not args.budget else {},
    ))
    write_json(folder / "coverage.json", dict(
        windows=len(rows), visits=len(by_visit), flows=len(owner), data_sha256=source["files"]["windows.jsonl.gz"],
        window_sha256=file_digest(folder / "windows.jsonl.gz"), view_sha256=file_digest(folder / "outer_views.npz"),
        nesttor_sha256=file_digest(folder / "nesttor.npy"), nesttor_config_sha256=file_digest(args.nesttor_config),
        counts=[list(cell) + [n] for cell, n in sorted(Counter((row["phase"], row["condition"])
                                                             for row in rows).items())],
        started_utc=started, finished_utc=utc_now(),
    ))
    print(f"{len(rows)} windows, {len(owner)} flows", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--budget", required=True, type=int, choices=(0, 2, 5, 10))
    parser.add_argument("--source-only", action="store_true", help="Export the original 10 s E source cohort")
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--a1", required=True, type=Path)
    parser.add_argument("--w1", required=True, type=Path)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--nesttor-config", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    if args.source_only and args.budget != 10:
        parser.error("The frozen source cohort uses exactly 10 seconds")
    run(args)


if __name__ == "__main__":
    main()
