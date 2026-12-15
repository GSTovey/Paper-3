#!/usr/bin/env python3
"""Reconstruct fixed early clocks and check reuse of the approved behavior prefixes."""

import argparse
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from paper3_a1_stage_data import NS, VIEWS, initiator, time_ns
from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json, write_records
from paper3_torclue_behavior_units import (
    VALID_ACTIVITY, describe, observed_units, ratio_bin, replay, samples, stats, validate_definition,
)
from paper3_torclue_local_observations import bind
from paper3_torclue_r1b_replay import KEYS, cross_views
from paper3_w4m_structure_events import file_digest


BUDGET_MS = (500, 1000, 1500, 2000, 3000, 4000, 5000, 10000)
MS = 1_000_000
LIMIT = max(BUDGET_MS) * MS


def all_fin_candidate(outer, stop):
    """Return the first visible two-sided drain of the streams seen so far."""
    open_streams = set()
    fins = {}
    saw_payload = False
    for packet, direction, _ in outer:
        if packet.time >= stop:
            break
        if packet.flags & 4:
            return None
        if packet.stream not in fins:
            if not (packet.size or initiator(packet, direction)):
                continue
            fins[packet.stream] = 0
            open_streams.add(packet.stream)
        saw_payload |= packet.size > 0
        if packet.flags & 1:
            fins[packet.stream] |= 1 << direction
            if fins[packet.stream] == 3:
                open_streams.discard(packet.stream)
                if not open_streams and saw_payload:
                    return packet.time
    return None


def approved(path, name):
    receipt = path / "receipt.json"
    ledger = path / name
    manifest = read_json(receipt)
    if manifest["status"] != "complete" or file_digest(ledger) != manifest["files_sha256"][name]:
        raise ValueError(f"Approved previous replay differs from its receipt: {path}")
    return ledger, receipt


def unit_profile(events, organization):
    direction = observed_units(organization, -1)
    pair = direction["k"].get("2")
    if pair is None:
        return None
    confirmation = sum(pair["equal_time"][2:]) - 1
    witness = events[confirmation]
    if witness.time != direction["ready"][1]:
        raise ValueError("Two-unit confirmation and prefix length differ")
    return {
        "ready_ns": witness.time, "state": pair["bins"], "pooled": ratio_bin(pair["counts"]),
        "counts": pair["counts"], "event_sha256": pair["event_sha256"],
        "first_direction": 0 if direction is organization["direction"]["0"] else 1,
        "first_connection": witness.connection == events[0].connection,
        "connections_at_decision": len({p.connection for p in events[:confirmation + 1]}),
    }


def compare_reuse(organization, prior, window):
    if prior["status"] != "available_capture":
        raise ValueError("Earlier and current SYN acceptance differ")
    historical = observed_units(prior, -1)
    current = observed_units(organization, -1)
    definitions = (
        (historical["k"].get("2"), current["k"].get("2"), historical["ready"], current["ready"]),
        (prior["event_budget"].get("2"), organization["event_budget"].get("2"), [], []),
    )
    reuse, added = [], []
    for i, (x, y, old_ready, ready) in enumerate(definitions):
        def timely(row, times):
            return row is not None and (times[1] if i == 0 else row["ready"]) <= LIMIT

        if timely(x, old_ready):
            if not timely(y, ready) or old_ready[:2] != ready[:2] or any(y[k] != x[k] for k in y):
                raise ValueError("Approved early behavior inputs did not reproduce")
            reuse.append("unit" if i == 0 else "event")
        elif timely(y, ready):
            added.append("unit" if i == 0 else "event")

    checks = 0
    for sec in (5, 10):
        target = window[str(sec * 1000)]
        old = prior["fixed"][str(sec)]
        if target["span_ns"] == old["span"]:
            if target["counts"] != old["counts"]:
                raise ValueError("Approved fixed-window payload inputs did not reproduce")
            checks += 1
    return reuse, added, checks


def mechanism_views(raw, receipt, outer, port, identity, view_ledger):
    paths, _, clock = cross_views(raw, receipt, outer, port, identity["condition"] == "top")
    origins = {"E": outer[0][0].time, "AP0": time_ns(receipt["phases"]["request_started"])}
    clocks = {view: [packet.time for packet, _, _ in frames] for view, frames in paths.items()}
    output = []
    for (alignment, view), prior in sorted(view_ledger.items()):
        row = {key: identity[key] for key in KEYS} | dict(alignment=alignment, view=view, status=prior["status"])
        if prior["status"] != "available_capture":
            output.append(row)
            continue
        start, end = origins[alignment], origins[alignment] + 5 * NS
        if view.startswith("vps_"):
            if not clock:
                raise ValueError("Previously qualified VPS synchronization changed")
            start, end = start + clock[1], end + clock[0]
        events = replay(paths[view], clocks[view], start, end)
        org = describe(events, end - start)
        direction = observed_units(org, -1)
        one = direction["k"].get("1")
        if (one["counts"] if one else None) != prior["first_any_unit"] or org["fixed"]["0"]["counts"] != prior["counts"]:
            raise ValueError("Existing first-unit and whole-window view anchors did not reproduce")
        output.append(row | dict(unit=unit_profile(events, org), observed_ns=end-start))
    return output


def analyze(args, item, prior_by_id, views_by_id):
    declared, archive, old, _, register, folds = item
    raw, receipt, outer, port, identity = bind(args.root, args.workload, declared, register, folds, archive)
    prior = prior_by_id[identity["attempt"]]
    if any(identity[key] != old[key] or identity[key] != prior[key] for key in KEYS):
        raise ValueError("SYN replay identity differs from the accepted data")
    base = {key: identity[key] for key in KEYS} | dict(workload=args.workload)
    if old["preflight"] != "measured":
        return base | dict(anchor_valid=False, preflight=old["preflight"]), []
    if not outer or not initiator(outer[0][0], outer[0][1]):
        raise ValueError("An accepted SYN was not the first observed outer frame")
    origin = outer[0][0].time
    phases = receipt["phases"]
    teardown = time_ns(phases["teardown_started"])
    stop = min(teardown, time_ns(phases["captures_stopped"]))
    horizon = stop - origin
    if horizon <= 0:
        raise ValueError("An accepted capture has no observable span")
    high = min(stop, origin + LIMIT + 1)
    events = replay(outer, [p.time for p, _, _ in outer], origin, high)
    times = [event.time for event in events]
    organization = describe(events, high - origin)
    fixed = {}
    for ms in BUDGET_MS:
        span = min(ms * MS, horizon)
        count = stats(events[:bisect_left(times, span)])
        fixed[str(ms)] = dict(span_ns=span, code=ratio_bin(count), counts=count)
    raw_fin = all_fin_candidate(outer, high)
    old_fin = old.get("natural_duration_s")
    terminal = None
    if raw_fin is not None:
        elapsed = raw_fin - origin
        truth = old_fin is not None and abs(elapsed + 1 - round(old_fin * NS)) <= 1
        terminal = dict(time_ns=elapsed, matches_verified_end=truth, code=ratio_bin(stats(events[:bisect_left(times, elapsed + 1)])))

    reused, extra, reproduced = compare_reuse(organization, prior, fixed)
    unit = unit_profile(events, organization)
    if unit and "unit" in reused:
        approved_unit = observed_units(prior, -1)["k"]["2"]
        unit.update(state=approved_unit["bins"], pooled=ratio_bin(approved_unit["counts"]),
                    counts=approved_unit["counts"], event_sha256=approved_unit["event_sha256"])
    event = prior["event_budget"].get("2") if "event" in reused else organization["event_budget"].get("2")
    output = base | dict(
        anchor_valid=True, horizon_ns=horizon, source_allowed=prior["activity"]["5"] in VALID_ACTIVITY,
        fixed=fixed, event=event, unit=unit, terminal_candidate=terminal, frozen_natural_ns=(
            None if old_fin is None else round(old_fin * NS)),
        reused=reused, extra_prefixes=extra, reproduced_5_10=reproduced,
    )
    views = mechanism_views(raw, receipt, outer, port, identity, views_by_id[identity["attempt"]]) if views_by_id else []
    return output, views


def run(args):
    started = utc_now()
    validate_definition()
    roster, inputs, _ = samples(args)
    prior = args.prior / f"stage1-{args.workload}"
    paths = approved(prior, "observations.jsonl.gz")
    prior_by_id = {r["attempt"]: r for r in records(paths[0]) if r["position"] == "E"}
    if len(roster) != len(prior_by_id):
        raise ValueError("Approved SYN cohorts have different sizes")
    inputs += list(paths)
    views = defaultdict(dict)
    if args.workload == "W4m":
        paths = approved(args.prior / "stage1-W4m-views-earliest", "views.jsonl.gz")
        for r in records(paths[0]):
            if r["position"] in {"E", "AP0"}:
                views[r["attempt"]][r["position"], r["view"]] = r
        if len(views) != len(roster) or any(len(v) != 2 * len(VIEWS) for v in views.values()):
            raise ValueError("Prior four-view origins do not cover the frozen W4m roster")
        inputs += list(paths)
    if args.limit:
        roster = roster[:args.limit]
    args.output.mkdir(parents=True, exist_ok=False)
    rows, view_rows = [], []
    with ThreadPoolExecutor(max_workers=args.workers) as workers:
        for i, (row, view) in enumerate(workers.map(lambda item: analyze(args, item, prior_by_id, views), roster), 1):
            rows.append(row)
            view_rows.extend(view)
            if i % 200 == 0:
                print(f"{args.workload}: {i}/{len(roster)}", flush=True)
    write_records(args.output / "early.jsonl.gz", rows)
    if view_rows:
        write_records(args.output / "views.jsonl.gz", view_rows)
    anchored = [r for r in rows if r["anchor_valid"]]
    summaries = {
        label: dict(
            roster=sum(r["condition"] == label for r in rows), anchors=len(group),
            source_allowed=sum(r["source_allowed"] for r in group),
            terminal_candidates=sum(r["terminal_candidate"] is not None for r in group),
            terminal_mismatches=sum(r["terminal_candidate"] is not None and not r["terminal_candidate"]["matches_verified_end"] for r in group),
            event_reused=sum("event" in r["reused"] for r in group), unit_reused=sum("unit" in r["reused"] for r in group),
            extra_events=sum("event" in r["extra_prefixes"] for r in group), extra_units=sum("unit" in r["extra_prefixes"] for r in group),
        )
        for label in ("pure", "top")
        for group in [[r for r in anchored if r["condition"] == label]]
    }
    write_json(args.output / "receipt.json", dict(
        status="pilot" if args.limit else "complete", workload=args.workload, timeline_by_label=summaries,
        fixed_windows_verified=sum(r["reproduced_5_10"] for r in anchored), views=len(view_rows),
        started_utc=started, finished_utc=utc_now(), source_sha256=file_digest(Path(__file__)),
        argv={key: str(value) for key, value in vars(args).items()},
        inputs_sha256={str(path): file_digest(path) for path in inputs},
        files_sha256={path.name: file_digest(path) for path in args.output.iterdir()},
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", choices=("W1", "W2", "W4m"))
    parser.add_argument("output", type=Path)
    for name in ("prior", "root", "short", "w1", "a1", "c1"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--limit", type=int)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
