#!/usr/bin/env python3
"""Replay complete bidirectional units from the accepted TorClue recordings."""

import argparse
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import re
import sys
from typing import NamedTuple

import numpy as np
import pandas as pd

from paper3_a1_stage_data import (
    NS, VIEWS, cohort, endpoint_packets, guarded, initiator, read_packets,
    target_links, target_state, time_ns, window_payload,
)
from paper3_budgeted_transfer_data import (
    FOLD_SOURCE, W4M_MANIFEST, frozen_sites, read_json, records, utc_now, write_json, write_records,
)
from paper3_carrier_stage1_audit import registered_site_lookup
from paper3_direction_a_data import W2_APPROVAL, read_a1, w2_manifest
from paper3_direction_a_mechanism_data import (
    ARM_ACCEPTANCE, ARM_REGISTRY, LEGACY, V3, role_filtered_outer,
)
from paper3_torclue_local_observations import W1_LEDGER_SHA, bind
from paper3_torclue_r1b_replay import KEYS, cross_views, visit_set
from paper3_torclue_restricted_data import window_records
from paper3_torclue_restricted_features import bounded
from paper3_w4m_structure_events import Event, file_digest


POSITIONS = {"E": 0, "A13": 13, "A24": 24, "M": 30, "A43": 43, "L": 50}
CAPS = (5, 10, 20, 0)
KS = (1, 2, 4)
EVENT_BUDGETS = {1: 8, 2: 16, 4: 32}
VALID_ACTIVITY = {"top_active", "pure_verified", "c1_accepted"}


class Run(NamedTuple):
    direction: int
    members: list
    close: int | None


def stats(events):
    up = [event.payload for event in events if event.direction == 0]
    down = [event.payload for event in events if event.direction == 1]
    return [sum(up), sum(down), len(up), len(down)]


def ratio_bin(counts):
    up, down, n_up, n_down = counts
    return bounded(up * n_down, up * n_down + down * n_up) if n_up and n_down else None


def organize(events):
    flows = defaultdict(list)
    for index, event in enumerate(events):
        flows[event.connection].append(index)
    result = {}
    for conn, positions in flows.items():
        direction_runs = [(d, list(members)) for d, members in groupby(
            positions, key=lambda i: events[i].direction
        )]
        result[conn] = [
            Run(d, members, direction_runs[j + 1][1][0] if j + 1 < len(direction_runs) else None)
            for j, (d, members) in enumerate(direction_runs)
        ]
    return flows, result


def pairs(runs, direction):
    # The first run starts before an observed reversal. The final run has no closing reversal.
    offset = 1 + (len(runs) > 1 and runs[1].direction != direction)
    return [(runs[i], runs[i + 1]) for i in range(offset, len(runs) - 2, 2)]


def describe(events, duration):
    times = [event.time for event in events]
    flows, runs = organize(events)
    fixed = {}
    for cap in CAPS:
        end = min(cap * NS, duration) if cap else duration
        prefix = events[:bisect_left(times, end)]
        fixed[str(cap)] = {
            "span": end, "counts": stats(prefix), "connections": len({e.connection for e in prefix}),
            "closed_runs": sum(
                times[r.close] < end for flow in runs.values() for r in flow[1:-1]
            ),
        }

    event_based = {}
    for k, n in EVENT_BUDGETS.items():
        positions = min((p for p in flows.values() if len(p) >= n),
                        key=lambda p: p[n - 1], default=None)
        if positions:
            selected = [events[i] for i in positions[:n]]
            event_based[str(k)] = {"ready": selected[-1].time, "counts": stats(selected)}

    by_direction = {}
    for direction in (0, 1):
        candidates = {conn: paired for conn, segments in runs.items()
                      if (paired := pairs(segments, direction))}
        if not candidates:
            by_direction[str(direction)] = {"ready": [], "k": {}, "all_ready": []}
            continue
        chosen = min(candidates, key=lambda conn: candidates[conn][0][1].close)
        units = candidates[chosen]
        ready = [times[second.close] for _, second in units]
        unit_counts = [stats([events[i] for i in first.members + second.members]) for first, second in units[:4]]
        records = {}
        for k in KS:
            if len(units) < k:
                continue
            indices = [i for unit in units[:k] for segment in unit for i in segment.members]
            confirm = units[k - 1][1].close
            if not indices or indices != sorted(set(indices)) or indices[-1] >= confirm:
                raise ValueError("Behavior support includes overlapping or unconfirmed events")
            counts = stats([events[i] for i in indices])
            if counts != list(map(sum, zip(*unit_counts[:k], strict=True))):
                raise ValueError("Pooled and ordered features do not share the same payload events")
            conn_prefix = flows[chosen][:bisect_left(flows[chosen], confirm + 1)]
            records[str(k)] = {
                "counts": counts, "units": unit_counts[:k], "bins": list(map(ratio_bin, unit_counts[:k])),
                "event_sha256": sha256(",".join(str(events[i].frame) for i in indices).encode()).hexdigest(),
                "equal_time": stats(events[:confirm + 1]),
                "equal_time_connection": stats([events[i] for i in conn_prefix]),
            }
        by_direction[str(direction)] = {
            "ready": ready, "k": records,
            "all_ready": sorted(times[b.close] for units_in_flow in candidates.values() for _, b in units_in_flow),
        }
    return {"fixed": fixed, "direction": by_direction, "event_budget": event_based}


def observed_units(row, direction):
    if direction in (0, 1):
        return row["direction"][str(direction)]
    candidates = [candidate for candidate in row["direction"].values() if candidate["ready"]]
    # The prefix length gives the confirmation frame order when timestamps tie.
    return min(candidates, key=lambda c: sum(c["k"]["1"]["equal_time"][2:]), default=row["direction"]["0"])


def boundary_match(left, right, tolerance=50_000_000):
    n = 0
    for direction in (0, 1):
        a = [t for t, d in left if d == direction]
        b = [t for t, d in right if d == direction]
        i = j = 0
        while i < len(a) and j < len(b):
            if a[i] < b[j] - tolerance:
                i += 1
            elif b[j] < a[i] - tolerance:
                j += 1
            else:
                n += 1
                i += 1
                j += 1
    return n


def validate_definition():
    def stream(directions, scale=1):
        return [Event(i * NS, i + 1, d, scale * (60 + 20 * (i % 3)), "x")
                for i, d in enumerate(directions)]

    events = stream([1, 0, 1, 0, 1, 0, 1, 0, 1, 0])
    base = describe(events, 10 * NS)
    assert base["direction"]["0"]["ready"][:2] == [3 * NS, 5 * NS]
    assert base["direction"]["1"]["ready"][:2] == [4 * NS, 6 * NS]
    assert describe(events[:3], 3 * NS)["direction"]["0"]["ready"] == []
    assert describe(events[:6], 6 * NS)["direction"]["0"]["k"]["2"] == base["direction"]["0"]["k"]["2"]
    scaled = describe(stream([e.direction for e in events], 3), 10 * NS)
    assert scaled["direction"]["0"]["k"]["4"]["bins"] == base["direction"]["0"]["k"]["4"]["bins"]
    assert base["direction"]["0"]["k"]["1"]["counts"][2:] == [1, 1]
    assert base["direction"]["0"]["k"]["1"]["equal_time"][2:] == [2, 2]
    two_connections = events + [e._replace(connection="y", frame=e.frame + 100) for e in events]
    mixed = sorted(two_connections, key=lambda e: (e.time, e.frame))
    assert describe(mixed, 10 * NS)["direction"]["0"]["k"]["4"][
        "event_sha256"] == base["direction"]["0"]["k"]["4"]["event_sha256"]
    assert observed_units(base, -1) == observed_units(base, 0)
    flipped = describe([e._replace(direction=1 - e.direction) for e in events], 10 * NS)
    assert observed_units(flipped, -1) == observed_units(flipped, 1)


def samples(args):
    if args.workload == "C1":
        ledger = args.c1 / "features.jsonl.gz"
        receipt = args.c1 / "coverage.json"
        scope = read_json(receipt)
        if scope["status"] != "extracted_c1_development" or file_digest(ledger) != scope["data_sha256"]:
            raise ValueError("The C1 allowlist failed its receipt")
        rows = list(records(ledger))
        if len(rows) != scope["paired_visits"] or any(row["status"] != "scorable" for row in rows):
            raise ValueError("Invalid C1 development roster")
        return rows, [ledger, receipt, args.root / ARM_REGISTRY, args.root / ARM_ACCEPTANCE], c1_attempt

    location, visit_path, visits = visit_set(args.short, args.workload)
    allowed = {r["attempt"]: r for r in visits}
    if not allowed or len(allowed) != len(visits):
        raise ValueError("Nonunique approved attempts")
    ledger, observations = window_records(location)
    legacy = defaultdict(dict)
    for row in observations:
        if row["attempt"] in allowed and row["task"] == "fixed" and row["budget_s"] in (5, 10):
            legacy[row["attempt"]][row["phase"], row["budget_s"]] = row
    register = registered_site_lookup(args.root)
    folds, _ = frozen_sites(args.root, register)
    inputs = [visit_path, ledger, location / "coverage.json", args.root / FOLD_SOURCE]
    if args.workload == "W4m":
        archived = read_a1(args.a1)
        roster = [(r["attempt_id"], r, archived[r["attempt_id"]]) for r in cohort(args.root)
                  if r["attempt_id"] in allowed]
        if len(roster) != 994:
            raise ValueError("The five-carrier W4m cohort differs from the frozen comparison")
        inputs += [args.root / W4M_MANIFEST, args.a1]
    elif args.workload == "W2":
        roster = [(r["attempt_id"], r, None) for r in w2_manifest(args.root) if r["attempt_id"] in allowed]
        inputs.append(args.root / W2_APPROVAL)
    else:
        if file_digest(args.w1) != W1_LEDGER_SHA:
            raise ValueError("W1 approval failed verification")
        roster = [(r["attempt"], r, None) for r in records(args.w1)
                  if "/W1/" in r["cell"] and r["attempt"] in allowed]
        inputs.append(args.w1)
    if {r[0] for r in roster} != allowed.keys() or len(roster) != len(visits):
        raise ValueError("Approved workload roster differs from verified recordings")
    items = [(declaration, archive, allowed[a], legacy[a], register, folds) for a, declaration, archive in roster]
    return items, inputs, outer_attempt


def replay(frames, times, low, high):
    return window_payload(frames[bisect_left(times, low):bisect_left(times, high)], low, high)


def outer_attempt(args, item):
    declared, archive, old, legacy, register, folds = item
    raw, receipt, outer, port, identity = bind(args.root, args.workload, declared, register, folds, archive)
    if any(identity[key] != old[key] for key in KEYS):
        raise ValueError("Frozen workload identity was changed")
    base = {key: identity[key] for key in KEYS}
    base.update(workload=args.workload, transport="tcp", block=None)
    positions = POSITIONS if args.workload == "W4m" else {"E": 0}
    if old["preflight"] != "measured":
        return [base | {"position": p, "status": old["preflight"]} for p in positions], []
    if not outer or not initiator(outer[0][0], outer[0][1]):
        raise ValueError("An approved visit lost its recorded start")
    origin = outer[0][0].time
    phase = receipt["phases"]
    app_start, app_end, teardown, stopped = (time_ns(phase[k]) for k in (
        "request_started", "request_finished", "teardown_started", "captures_stopped"
    ))
    legal = min(teardown, stopped)
    natural = old.get("natural_duration_s")
    if natural is not None:
        legal = min(legal, origin + round(natural * NS))
    if args.workload == "W4m":
        legal = min(legal, app_end)
    top = identity["condition"] == "top"
    proof = None
    if top and (args.workload == "W4m" or old.get("activity_verification") == "relay_witnessed"):
        proof = target_links(raw, receipt, outer, port, "tcp",
                             {view: guarded(raw / (view + ".pcap")) for view in VIEWS})
    pure_ok = old.get("activity_verification") == "pure_verified"
    times = [row[0].time for row in outer]
    traces, view_rows = [], []
    origins = {p: origin + offset * NS for p, offset in positions.items()}
    if args.workload == "W4m":
        origins.update({p: app_start + offset * NS for p, offset in (("AP0", 0), ("AP30", 30), ("AP50", 50))})
    for position, start in origins.items():
        row = base | {"position": position}
        if start >= legal:
            traces.append(row | {"status": "start_outside_legal_span"})
            continue
        d = describe(replay(outer, times, start, legal), legal - start)
        activity, identity_checks = {}, 0
        for k, values in d["fixed"].items():
            high = start + values["span"]
            activity[k] = ("pure_verified" if pure_ok else target_state(proof, start, high)
                           if proof is not None else "unresolved")
            prior = legacy.get((position, int(k)))
            if prior and prior["scorable"] and abs(prior["usable_end_s"] - (high - origin) / NS) < 1e-8:
                if values["counts"] + [values["connections"]] != prior["counts"]:
                    raise ValueError("Legacy R1b inputs do not match approved fixed-time replay")
                identity_checks += 1
        for candidates in d["direction"].values():
            for k, values in candidates["k"].items():
                ready = candidates["ready"][int(k) - 1]
                values["activity_at_confirmation"] = (
                    "pure_verified" if pure_ok else target_state(proof, start, start + ready + 1)
                    if proof is not None else "unresolved"
                )
        traces.append(row | d | dict(status="available_capture", legal_ns=legal - start, activity=activity,
                                     legacy_verified=identity_checks, natural_end=natural is not None))
    if args.workload == "W4m":
        view_rows = four_views(raw, receipt, outer, port, top, proof, pure_ok, base, origins, legal)
    return traces, view_rows


def four_views(raw, receipt, outer, port, top, proof, pure_ok, base, origins, legal):
    paths, failures, clock = cross_views(raw, receipt, outer, port, top)
    times = {name: [packet.time for packet, _, _ in frames] for name, frames in paths.items()}
    rows = []
    for position in ("E", "M", "L", "AP0", "AP30", "AP50"):
        low = origins[position]
        high = low + 5 * NS
        active = pure_ok or (proof is not None and target_state(proof, low, high) == "top_active")
        available = {}
        for view in VIEWS:
            row = base | dict(position=position, view=view)
            if high > legal or not active or view not in paths or (view.startswith("vps_") and not clock):
                status = ("interval_outside_legal_span" if high > legal else "activity_unverified" if not active
                          else failures.get(view, "unresolved_clock_or_path"))
                rows.append(row | dict(status=status))
                continue
            server = view.startswith("vps_")
            start, end = (low + clock[1], high + clock[0]) if server else (low, high)
            events = replay(paths[view], times[view], start, end)
            organization = describe(events, end - start)
            _, runs = organize(events)
            shift = (clock[1] - clock[0]) // 2 if server else 0
            boundaries = sorted((events[r.close].time + shift, 1 - r.direction)
                                for flow in runs.values() for r in flow[:-1])
            first_unit = organization["direction"]["0"]["k"].get("1")
            earliest = observed_units(organization, -1)
            first_any = earliest["k"].get("1")
            item = row | dict(status="available_capture", counts=organization["fixed"]["0"]["counts"],
                              connections=len(runs), switches=len(boundaries),
                              up_units=len(organization["direction"]["0"]["ready"]),
                              down_units=len(organization["direction"]["1"]["ready"]),
                              first_unit=None if first_unit is None else first_unit["counts"],
                              earliest_units=len(earliest["ready"]),
                              first_any_unit=None if first_any is None else first_any["counts"],
                              observed_span_ns=end - start)
            available[view] = (item, boundaries)
            rows.append(item)
        if "client_outer" in available:
            _, reference = available["client_outer"]
            for item, boundaries in available.values():
                item["outer_switch_matches_50ms"] = boundary_match(reference, boundaries)
    return rows


def c1_attempt(args, row):
    relative = (LEGACY if row["adopted"] else V3 / "regions" / row["region"] / "c1-intervention") / "raw"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", row["attempt"]):
        raise ValueError("C1 attempt alias failed validation")
    raw = guarded(args.root / relative / row["attempt"])
    receipt_path, pcap = (guarded(raw / n) for n in ("result.json", "client_outer.pcap"))
    if file_digest(receipt_path) != row["capture_receipt_sha256"] or file_digest(pcap) != row["sha256"]:
        raise ValueError("C1 target captures differ from the authorized configurations")
    receipt = read_json(receipt_path)
    if receipt.get("sealed") or not receipt["eligible"] or receipt["site_partition"] != "train" or receipt["arm_id"] != row["carrier"]:
        raise ValueError("C1 recording lies outside the original accepted development scope")
    match = re.fullmatch(r"host (\S+) (?:and )?(tcp|udp) port (\d+)", receipt["capture_filters"]["client_outer"])
    if not match or match[2] != row["transport"]:
        raise ValueError("C1 proxy endpoint changed")
    outer = endpoint_packets(read_packets(pcap, match[2]), receipt["local_endpoint"], int(match[3]), match[1])
    target, warmup = role_filtered_outer(outer, receipt, match[2])
    origin, end = target[0][0].time, target[-1][0].time + 1
    if warmup != row["warmup_streams"] or abs((end - origin) / NS - row["duration_s"]) > 1e-9:
        raise ValueError("C1 target lifespan changed")
    d = describe(window_payload(target, origin, end), end - origin)
    for candidate in d["direction"].values():
        for values in candidate["k"].values():
            values["activity_at_confirmation"] = "c1_accepted"
    base = {key: row[key] for key in KEYS}
    base.update({key: row[key] for key in ("block", "transport", "task_id", "adopted")})
    return [base | d | dict(workload="C1", position="E", status="available_capture", legal_ns=end - origin,
                           natural_end=False, legacy_verified=0, activity={str(cap): "c1_accepted" for cap in CAPS})], []


def support_rows(rows):
    output = []
    for row in rows:
        base = {k: row[k] for k in ("workload", "transport", "carrier", "position", "condition", "pair")}
        for cap in CAPS:
            available = row["status"] == "available_capture"
            fixed = row["fixed"][str(cap)] if available else None
            for d in (0, 1):
                direction = row["direction"][str(d)] if available else None
                times = direction["ready"] if direction else []
                span = fixed["span"] if fixed else 0
                n = bisect_left(times, span)
                for k in KS:
                    output.append(base | dict(
                        cap=cap, start_direction=d, k=k, capture=available,
                        verified=available and row["activity"][str(cap)] in VALID_ACTIVITY,
                        full_clock=bool(fixed and (cap == 0 or span == cap * NS)),
                        closed_runs=fixed["closed_runs"] if fixed else 0, units=n,
                        all_units=bisect_left(direction["all_ready"], span) if direction else 0,
                        legal_s=row.get("legal_ns", 0) / NS, observed_s=span / NS,
                        wait_s=times[k - 1] / NS if n >= k else np.nan,
                        verified_confirmation=(n >= k and direction["k"][str(k)]["activity_at_confirmation"] in VALID_ACTIVITY),
                    ))
    return pd.DataFrame(output)


def support_tables(rows, output):
    frame = support_rows(rows)
    keys = ["workload", "transport", "position", "cap", "start_direction", "k"]
    frame = pd.concat([frame, frame.assign(carrier="all")], ignore_index=True)
    panel = frame.groupby(keys + ["carrier", "condition"], sort=True).agg(
        n=("capture", "size"), capture=("capture", "sum"), verified=("verified", "sum"),
        full_clock=("full_clock", "sum"), supported=("wait_s", "count"),
        confirmed_activity=("verified_confirmation", "sum"),
        mean_closed_runs=("closed_runs", "mean"), mean_units=("units", "mean"), mean_units_all=("all_units", "mean"),
        median_legal_s=("legal_s", "median"), max_legal_s=("legal_s", "max"), median_observed_s=("observed_s", "median"),
        wait_p10=("wait_s", lambda x: x.quantile(.1)), wait_p50=("wait_s", "median"),
        wait_p90=("wait_s", lambda x: x.quantile(.9)),
    ).reset_index()
    panel["coverage"] = panel.supported / panel.n
    panel.to_csv(output / "support.csv", index=False)
    pairs_frame = frame.assign(supported=frame.wait_s.notna()).pivot_table(
        index=keys + ["carrier", "pair"], columns="condition", values="supported", aggfunc="max"
    ).dropna().reset_index()
    pairs_frame["joint"] = pairs_frame["pure"].astype(bool) & pairs_frame["top"].astype(bool)
    pairs_frame.groupby(keys + ["carrier"]).joint.agg(["size", "sum", "mean"]).reset_index().rename(
        columns={"size": "pairs", "sum": "supported_pairs", "mean": "joint_coverage"}
    ).to_csv(output / "joint-support.csv", index=False)


def run(args):
    started = utc_now()
    validate_definition()
    roster, inputs, read = samples(args)
    if args.limit:
        groups = defaultdict(list)
        for item in roster:
            row = item if args.workload == "C1" else item[2]
            groups[row["condition"]].append(item)
        roster = [item for group in groups.values() for item in group[:args.limit]]
    args.output.mkdir(parents=True, exist_ok=False)
    rows, mechanism = [], []
    with ThreadPoolExecutor(args.workers) as pool:
        for index, (observations, views) in enumerate(pool.map(lambda item: read(args, item), roster), 1):
            rows.extend(observations)
            mechanism.extend(views)
            if index % 100 == 0:
                print(f"{args.workload}: {index}/{len(roster)} captures", flush=True)
    write_records(args.output / "observations.jsonl.gz", rows)
    if mechanism:
        write_records(args.output / "views.jsonl.gz", mechanism)
    support_tables(rows, args.output)
    write_json(args.output / "receipt.json", dict(
        status="pilot" if args.limit else "complete", workload=args.workload, visits=len(roster),
        observation_rows=len(rows), four_view_rows=len(mechanism), legacy_verified=sum(r.get("legacy_verified", 0) for r in rows),
        started_utc=started, finished_utc=utc_now(), python=sys.version,
        argv={k: str(v) for k, v in vars(args).items()}, source_sha256=file_digest(Path(__file__)),
        input_sha256={str(path): file_digest(path) for path in inputs},
        files_sha256={p.name: file_digest(p) for p in args.output.iterdir()},
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", choices=("W1", "W2", "W4m", "C1"))
    parser.add_argument("output", type=Path)
    for name in ("root", "short", "w1", "a1", "c1"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--limit", type=int, help="Pilot observations per class")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
