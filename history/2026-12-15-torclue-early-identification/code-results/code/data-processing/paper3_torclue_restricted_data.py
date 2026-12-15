#!/usr/bin/env python3
"""Replay only the approved TorClue observations into constrained features."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import re
import sys

import numpy as np

from paper3_a1_stage_data import NS, cohort, endpoint_packets, guarded, initiator, read_packets, window_payload
from paper3_budgeted_transfer_data import FOLD_SOURCE, V3, W4M_MANIFEST, frozen_sites, read_json, records, utc_now, write_json, write_records
from paper3_carrier_stage1_audit import registered_site_lookup
from paper3_direction_a_data import W2_APPROVAL, read_a1, w2_manifest
from paper3_direction_a_mechanism_data import ARM_ACCEPTANCE, ARM_REGISTRY, LEGACY, role_filtered_outer
from paper3_structure_feasibility import byte_and_timing_features
from paper3_torclue_local_evaluate import IDS, W1_CARRIERS
from paper3_torclue_local_observations import W1_LEDGER_SHA, bind
from paper3_torclue_restricted_features import (BINS, DIAGNOSTIC, LOCAL, MAIN, PERTURBATIONS, describe_events,
                                               local_coordinates, ratio_audit, verify_invariance)
from paper3_w4m_structure_events import Event, file_digest


BASE_KEYS = (*IDS, "sha256", "capture_receipt_sha256", "counts", "usable_end_s")
PHASES = {"E", "M", "L"}


def window_records(path):
    ledger = path / "windows.jsonl.gz"
    coverage = read_json(path / "coverage.json")
    if coverage["status"] != "extracted" or file_digest(ledger) != coverage["files"][ledger.name]:
        raise ValueError("Window source differs from its registered extraction")
    return ledger, records(ledger)


def select_windows(args):
    path = args.short / {"W1": "W1-observations", "W2": "data-W2", "W4m": "data-W4m"}[args.workload]
    ledger, windows = window_records(path)
    items = defaultdict(list)
    inputs = [ledger, path / "coverage.json"]
    for r in windows:
        if r["workload"] != args.workload:
            raise ValueError("Window workload differs from the registered input")
        if not r["scorable"] or r["transport"] != "tcp" or r["task"] not in {"fixed", "augment", "regression"}:
            continue
        if args.workload == "W4m":
            if not r["frozen_tcp"] or (r["phase"] not in PHASES and r["budget_s"] != 5):
                continue
            if r["task"] == "fixed" and r["budget_s"] == 10 and r["phase"] in PHASES:
                continue
        elif r["carrier"] not in W1_CARRIERS or r["phase"] != "E":
            continue
        items[r["attempt"]].append(r)
    if args.workload == "W4m":
        extra, rows = window_records(args.extra)
        inputs += [extra, args.extra / "coverage.json"]
        for r in rows:
            if r["phase"] not in {"M", "L"} or r["budget_s"] not in {6, 8} or r["attempt"] not in items:
                raise ValueError("Supplementary windows do not match the frozen visit scope")
            if r["scorable"]:
                items[r["attempt"]].append(r)
    if len({r["sample_id"] for values in items.values() for r in values}) != sum(map(len, items.values())):
        raise ValueError("Duplicate observation identity")
    evaluation = Counter((r["phase"], r["budget_s"]) for values in items.values() for r in values
                         if r["task"] in {"fixed", "regression"})
    five = {"W1": {("E", 5): 2466}, "W2": {("E", 5): 465},
            "W4m": {("E", 5): 994, ("M", 5): 994, ("L", 5): 993}}[args.workload]
    if any(evaluation[k] != n for k, n in five.items()):
        raise ValueError("A registered five-second denominator changed")
    return items, inputs


def historical_values(row):
    directions = row["representations"]["2"]
    masks = [int(by_direction[d]) for by_direction in [
        [x["events"] > 0 for x in directions], [x["association_available"] for x in directions],
        [x["composition_available"] for x in directions],
    ] for d in range(2)]
    values = [*row["stats"], *masks, *(value for d in directions for value in d["marginal"])]
    if len(values) != 27:
        raise ValueError("The frozen unrestricted control does not have 27 coordinates")
    return values


def replay(window, events, with_perturbation, with_local):
    values, counts = describe_events(events)
    connection_count = len({e.connection for e in events})
    stats = byte_and_timing_features(events)["timing"]
    if (tuple(window["counts"]) != (*counts, connection_count) or
            not np.allclose(stats, window["stats"], atol=1e-10, rtol=0)):
        raise ValueError("Event replay no longer matches timing and payload statistics")
    sample = {key: window[key] for key in BASE_KEYS}
    sample.update(values=values, u0=historical_values(window), ratio_audit=ratio_audit(values, counts),
                  mean_bytes=[counts[d] / counts[2 + d] if counts[2 + d] else None for d in (0, 1)])
    if with_local:
        early, late = [], []
        for event in events:
            (early if event.time < 5 * NS else late).append(event)
        sample["local"] = local_coordinates(values, describe_events(early)[0], describe_events(late)[0])
    if with_perturbation:
        sample["perturbations"] = {name: describe_events([e._replace(payload=change(e.payload)) for e in events])[0]
                                   for name, change in PERTURBATIONS.items()}
    return sample


def replay_visit(args, declared, archive, register, folds, windows):
    _, _, outer, _, identity = bind(args.root, args.workload, declared, register, folds, archive)
    if not outer or not initiator(outer[0][0], outer[0][1]):
        raise ValueError("Replayed capture lost its verified TCP origin")
    first = outer[0][0].time
    times = [p.time for p, _, _ in outer]
    audit_visit = int.from_bytes(sha256(identity["attempt"].encode()).digest()[:4], "big") % 17 == 0
    results, audited = [], 0
    for index, row in enumerate(windows):
        if any(row[key] != identity[key] for key in ("attempt", "pair", "site", "fold", "condition", "carrier", "sha256",
                                                     "capture_receipt_sha256")):
            raise ValueError("Previously verified window identity differs from the authorized visit")
        low = first + round(row["start_s"] * NS)
        end = first + round(row["usable_end_s"] * NS)
        selected = outer[bisect_left(times, low):bisect_left(times, end)]
        events = window_payload(selected, low, end)
        is_local = row["budget_s"] == 10 and row["phase"] in PHASES and row["task"] != "augment"
        result = replay(row, events, args.workload == "W4m" and row["phase"] in {"M", "L"} and row["budget_s"] == 5,
                        is_local)
        if audit_visit and (index == 0 or (row["phase"] in {"M", "L"} and row["budget_s"] == 5)):
            verify_invariance(events)
            if is_local:
                left = [e for e in events if e.time < 5 * NS]
                right = [e for e in events if e.time >= 5 * NS]
                verify_invariance(left)
                verify_invariance(right)
            audited += 1
        if is_local:
            result["full_parent_budget"] = row["usable_end_s"] >= row["start_s"] + 10 - 1e-9
        results.append(result)
    return results, audited


def c1_window(args, row):
    relative = (LEGACY if row["adopted"] else V3 / "regions" / row["region"] / "c1-intervention") / "raw"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", row["attempt"]):
        raise ValueError("Invalid C1 visit alias")
    raw = guarded(args.root / relative / row["attempt"])
    receipt_path, pcap = (guarded(raw / n) for n in ("result.json", "client_outer.pcap"))
    if file_digest(receipt_path) != row["capture_receipt_sha256"] or file_digest(pcap) != row["sha256"]:
        raise ValueError("C1 recording differs from the approved paired feature roster")
    receipt = read_json(receipt_path)
    if receipt.get("sealed") or not receipt["eligible"] or receipt["site_partition"] != "train" or receipt["arm_id"] != row["carrier"]:
        raise ValueError("C1 provenance is outside the accepted development scope")
    match = re.fullmatch(r"host (\S+) (?:and )?(tcp|udp) port (\d+)", receipt["capture_filters"]["client_outer"])
    if not match or match[2] != row["transport"]:
        raise ValueError("C1 proxy endpoint differs from the registered arm")
    observed = endpoint_packets(read_packets(pcap, match[2]), receipt["local_endpoint"], int(match[3]), match[1])
    target, warmup = role_filtered_outer(observed, receipt, match[2])
    first, end = target[0][0].time, target[-1][0].time + 1
    if warmup != row["warmup_streams"] or not np.isclose((end - first) / NS, row["duration_s"], atol=1e-9, rtol=0):
        raise ValueError("C1 target connection differs from its original archived span")
    events = window_payload(target, first, end)
    prepared = dict(row, sample_id=row["task_id"], workload="C1", task="complete_target_lifetime", start_s=0,
                    budget_s=0, frozen_tcp=False, window_state="complete_target_lifetime", target_state="c1_accepted",
                    usable_end_s=(end - first) / NS)
    output = replay(prepared, events, False, False)
    output.update({key: row[key] for key in ("task_id", "block", "adopted", "configuration_sha256", "region")})
    audited = int.from_bytes(sha256(row["task_id"].encode()).digest()[:4], "big") % 17 == 0
    if audited:
        verify_invariance(events)
    return [output], int(audited)


def synthetic_checks():
    def event(t, d, n, k="a"):
        return Event(time=t, frame=t + 1, direction=d, payload=n, connection=k)

    scenarios = {
        "empty": ([], (None, None, None, None)),
        "single_uplink": ([event(0, 0, 300)], (None, None, None, None)),
        "one_each": ([event(0, 0, 100), event(1, 1, 100)], (4, None, None, None)),
        "two_each_tied": ([event(0, 0, 100), event(0, 1, 100), event(0, 0, 300), event(0, 1, 300)], (4, 4, 4, None)),
        "two_each_direction_gaps": ([event(0, 0, 100), event(7, 0, 300), event(8, 1, 100), event(11, 1, 300)], (4, 4, 4, 1)),
    }
    for scenario, (events, expected) in scenarios.items():
        actual = describe_events(events)[0]
        if tuple(actual[k] for k in ("mean_share", "up_span", "down_span", "gap_contrast")) != expected:
            raise ValueError(f"Incorrect eligibility for {scenario}")
        verify_invariance(events)
    try:
        describe_events([event(0, 0, 0)])
    except ValueError:
        return [*scenarios, "zero_payload_rejected"]
    raise ValueError("A zero-length event entered a normalized feature")


def run(args):
    started = utc_now()
    checks = synthetic_checks()
    if args.workload == "C1":
        path = args.c1 / "features.jsonl.gz"
        coverage = read_json(args.c1 / "coverage.json")
        if coverage["status"] != "extracted_c1_development" or file_digest(path) != coverage["data_sha256"]:
            raise ValueError("The C1 authorized features changed")
        declarations = list(records(path))
        if len(declarations) != coverage["paired_visits"] or any(r["status"] != "scorable" for r in declarations):
            raise ValueError("The C1 roster changed")
        inputs = [path, args.c1 / "coverage.json", args.root / ARM_REGISTRY, args.root / ARM_ACCEPTANCE]

        def work(item):
            return c1_window(args, item)
    else:
        windows, inputs = select_windows(args)
        register = registered_site_lookup(args.root)
        folds, _ = frozen_sites(args.root, register)
        inputs.append(args.root / FOLD_SOURCE)
        if args.workload == "W4m":
            a1 = read_a1(args.a1)
            declarations = [(item, a1[item["attempt_id"]], windows[item["attempt_id"]]) for item in cohort(args.root)
                            if item["attempt_id"] in windows]
            if len(declarations) != len(windows) or len(declarations) != 994:
                raise ValueError("W4m replay lost frozen visits")
            inputs += [args.a1, args.root / W4M_MANIFEST]
        elif args.workload == "W2":
            declarations = [(item, None, windows[item["attempt_id"]]) for item in w2_manifest(args.root)
                            if item["attempt_id"] in windows]
            inputs.append(args.root / W2_APPROVAL)
        else:
            if file_digest(args.w1) != W1_LEDGER_SHA:
                raise ValueError("W1 development approval changed")
            declarations = [(item, None, windows[item["attempt"]]) for item in records(args.w1)
                            if "/W1/" in item["cell"] and item["attempt"] in windows]
            inputs.append(args.w1)
        if len(declarations) != len(windows):
            raise ValueError("The window ledger contains a visit outside its replay permissions")

        def work(item):
            return replay_visit(args, item[0], item[1], register, folds, item[2])

    data, audited = [], 0
    with ThreadPoolExecutor(args.workers) as pool:
        for i, (observations, checks_done) in enumerate(pool.map(work, declarations), start=1):
            data.extend(observations)
            audited += checks_done
            if i % 250 == 0:
                print(f"{args.workload}: verified/replayed {i}/{len(declarations)} visits", flush=True)
    if len({r["sample_id"] for r in data}) != len(data) or len({r["attempt"] for r in data}) != len(declarations):
        raise ValueError("Dataset replay changed the model observation keys")
    args.output.mkdir(parents=True, exist_ok=False)
    path = args.output / "observations.jsonl.gz"
    write_records(path, data)
    write_json(args.output / "receipt.json", dict(status="complete", workload=args.workload, visits=len(declarations),
        observations=len(data), audited_event_windows=audited, simulated_support_cases=checks, quantization_bins=BINS,
        main_layouts=MAIN, diagnostic_layouts=DIAGNOSTIC, local_layouts=LOCAL,
        started_utc=started, finished_utc=utc_now(), python=sys.version, workers=args.workers,
        files_sha256={path.name: file_digest(path)}, input_sha256={str(p): file_digest(p) for p in inputs},
        source_sha256=file_digest(Path(__file__)), argv={k: str(v) for k, v in vars(args).items()}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", choices=("W1", "W2", "W4m", "C1"))
    parser.add_argument("output", type=Path)
    for name in ("root", "short", "extra", "w1", "a1", "c1"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh output directory")
    run(args)


if __name__ == "__main__":
    main()
