#!/usr/bin/env python3
"""Replay approved TorClue traffic for anchor, application, and trajectory diagnostics."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

from paper3_a1_stage_data import (NS, VIEWS, cohort, endpoint_packets, initiator, joined_outer, logged_routes,
                                 target_links, target_state, time_ns, verified_pre_destinations, window_payload)
from paper3_budgeted_transfer_data import FOLD_SOURCE, W4M_MANIFEST, frozen_sites, read_json, records, utc_now, write_json, write_records
from paper3_carrier_stage1_audit import registered_site_lookup
from paper3_direction_a_data import W2_APPROVAL, read_a1, w2_manifest
from paper3_torclue_behavioral_egress import qualify_egress
from paper3_torclue_behavioral_mechanism import control_times, egress_path, pre_path, view_packets
from paper3_torclue_local_evaluate import W1_CARRIERS
from paper3_torclue_local_observations import W1_LEDGER_SHA, bind
from paper3_torclue_restricted_data import window_records
from paper3_w4m_structure_events import file_digest


PHASES = {"E", "M", "L"}
KEYS = ("attempt", "pair", "site", "fold", "condition", "region", "carrier", "sha256", "capture_receipt_sha256")
PERIOD = 5 * NS
PROXIMITY = 250_000_000


def visit_set(root, workload):
    location = root / {"W1": "W1-observations", "W2": "data-W2", "W4m": "data-W4m"}[workload]
    source = location / "visits.jsonl.gz"
    coverage = read_json(location / "coverage.json")
    if file_digest(source) != coverage["files"][source.name]:
        raise ValueError("Visit status ledger differs from its receipt")
    allowed = [r for r in records(source) if r["transport"] == "tcp" and (
        r.get("frozen_tcp", False) if workload == "W4m" else r["carrier"] in W1_CARRIERS)]
    return location, source, allowed


def tally(events):
    totals, counts = [0, 0], [0, 0]
    for event in events:
        totals[event.direction] += event.payload
        counts[event.direction] += 1
    return *totals, *counts, len({e.connection for e in events})


def slots(parent, left, mid):
    earlier, later = [], []
    for e in parent:
        (earlier if left + e.time < mid else later).append(e)
    a, b = tally(earlier), tally(later)
    if tuple(x + y for x, y in zip(a[:4], b[:4], strict=True)) != tally(parent)[:4]:
        raise ValueError("A disjoint partition failed to reconstruct event and byte totals")
    return a, b


def window_select(paths, identities):
    chosen = defaultdict(dict)
    for row in paths:
        if row["attempt"] not in identities or row["task"] not in {"fixed", "regression", "augment"}:
            continue
        key = row["start_s"], row["budget_s"], row["task"]
        registered = (row["start_s"] in {0, 1, 30, 50} and row["budget_s"] in {1, 2, 5, 10})
        if not registered:
            continue
        if key in chosen[row["attempt"]]:
            raise ValueError("Ambiguous anchor or trajectory parent in the frozen window ledger")
        chosen[row["attempt"]][key] = row
    return chosen


def anchor_row(common, metadata, outer, old):
    first = outer[0][0] if outer else None
    first_syn = next((packet for packet, side, _ in outer if initiator(packet, side)), None)
    accepted = bool(first and first is first_syn and initiator(first, outer[0][1]))
    phases = metadata.get("phases", {})
    cfg = metadata.get("server_start_state") or {}
    row = {k: common[k] for k in KEYS} | dict(workload=common["workload"], anchor_valid=accepted, source_campaign=common["source_campaign"],
        old_preflight=old["preflight"], old_activity=old.get("activity_verification"),
        endpoint_frames=len(outer), flags=first.flags if first else None,
        source_campaign_reused=common["reused"], capture_config_key=cfg.get("config_sha256"))
    for key in ("captures_ready", "tor_started", "tor_bootstrapped", "request_started", "request_finished", "teardown_started", "captures_stopped"):
        row[key] = (time_ns(phases[key]) - first.time) / NS if first and phases.get(key) is not None else None
    if old["preflight"] == "measured" and not accepted:
        raise ValueError("A previously anchored approved visit lost the common first-SYN rule")
    return row


def cross_views(raw, receipt, outer, port, top):
    paths, failures = {"client_outer": outer}, {}
    packets = {}
    for view in ("pre", "vps_ingress", "vps_egress"):
        try:
            packets[view] = view_packets(raw, receipt, view)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            failures[view] = type(error).__name__
    if "pre" in packets:
        paths["pre"] = pre_path(packets["pre"], receipt)
    nat = receipt["server_start_state"]["nat_client"]
    if "vps_ingress" in packets:
        paths["vps_ingress"] = endpoint_packets(packets["vps_ingress"], nat, port)
    linked, _, clock = joined_outer(outer, paths.get("vps_ingress", []))
    if "vps_egress" in packets:
        if top:
            eligible = verified_pre_destinations(raw, receipt)
            destinations = {target for peer, target in logged_routes(raw / "vps-connections.log")
                            if peer[0] == nat and target in eligible}
            linked_egress = egress_path(packets["vps_egress"], destinations) if destinations else []
            status = "unresolved_route"
        elif clock and linked and "pre" in paths:
            linked_egress, _, status = qualify_egress(raw, receipt, paths["pre"], packets["vps_egress"])
        else:
            linked_egress, status = [], "unresolved_clock_or_pre"
        if linked_egress:
            paths["vps_egress"] = linked_egress
        else:
            failures["vps_egress"] = status
    return paths, failures, clock


def timing_breakdown(frame, start, end, receipt, controls):
    phase = receipt["phases"]
    boot = time_ns(phase["tor_bootstrapped"]) if phase.get("tor_bootstrapped") is not None else None
    request, finish = (time_ns(phase[key]) for key in ("request_started", "request_finished"))
    groups = defaultdict(list)
    for e in frame:
        t = start + e.time
        if t < request:
            key = "before_bootstrap" if boot is not None and t < boot else "bootstrapped_before_request" if boot is not None else "before_request"
        else:
            key = "application_interval" if t < finish else "after_application"
        groups[key].append(e)
    kinds = ("before_bootstrap", "bootstrapped_before_request", "before_request", "application_interval", "after_application")
    sections = {kind: tally(groups[kind]) for kind in kinds}
    if tuple(sum(v[i] for v in sections.values()) for i in range(4)) != tally(frame)[:4]:
        raise ValueError("Activity partitions must conserve counts and bytes")
    log_hits = {kind: bisect_left(stamps, end) - bisect_left(stamps, start) for kind, stamps in controls.items()}
    near = [0, 0]
    all_records = sorted(t for stamps in controls.values() for t in stamps)
    for e in frame:
        pos = bisect_left(all_records, start + e.time - PROXIMITY)
        if pos < len(all_records) and all_records[pos] <= start + e.time + PROXIMITY:
            near[e.direction] += 1
    return dict(activity_sections=sections, control_events=log_hits, near_control=near)


def application_windows(raw, receipt, outer, port, common, original):
    frames, failures, clock = cross_views(raw, receipt, outer, port, common["condition"] == "top")
    top = common["condition"] == "top"
    phases = receipt["phases"]
    ready, app_start, app_end, teardown, stopped = (time_ns(phases[key]) for key in (
        "captures_ready", "request_started", "request_finished", "teardown_started", "captures_stopped"))
    can_use = ready <= app_start and app_start + PERIOD <= min(app_end, teardown, stopped) and receipt["http"]["application_ok"]
    if can_use and top:
        file_paths = {view: raw / f"{view}.pcap" for view in VIEWS}
        proof = target_links(raw, receipt, outer, port, "tcp", file_paths)
        app_verified = target_state(proof, app_start, app_start + PERIOD)
        can_use = app_verified == "top_active"
    elif can_use:
        app_verified = "pure_verified" if phases.get("tor_started") is None else "unexpected_tor_state"
        can_use = app_verified == "pure_verified"
    else:
        app_verified = "incomplete_application_span"
    controls = control_times(raw) if top and (raw / "tor-control.jsonl").is_file() else {}
    rows = []
    specs = [(f"outer_E{budget}", outer[0][0].time, outer[0][0].time + budget * NS, budget, "original_verified")
             for budget in (5, 10)]
    specs.append(("application_5", app_start, app_start + PERIOD, 5, app_verified))
    for alignment, a, b, budget, witness in specs:
        for view in VIEWS:
            base = {k: common[k] for k in KEYS} | dict(workload="W4m", alignment=alignment, budget_s=budget,
                          view=view, activity_witness=witness, start_relative_s=(a - outer[0][0].time) / NS)
            if alignment == "application_5" and not can_use:
                rows.append(base | {"status": witness})
                continue
            if view not in frames or (view.startswith("vps_") and not clock):
                rows.append(base | {"status": failures.get(view, "unresolved_view_clock")})
                continue
            lo, hi = (a + clock[1], b + clock[0]) if view.startswith("vps_") else (a, b)
            events = window_payload(frames[view], lo, hi)
            packed = tally(events)
            if view == "client_outer" and alignment != "application_5":
                legacy = original[(0, budget, "fixed" if budget == 5 else "regression")]
                if legacy["counts"] != list(packed):
                    raise ValueError("Outer E counts changed while aligning the same approved visit")
            row = base | dict(status="available", counts=packed, observed_span_s=(hi - lo) / NS,
                              clock_width_ms=(clock[1] - clock[0]) / 1e6 if view.startswith("vps_") else 0.0)
            if not view.startswith("vps_"):
                row.update(timing_breakdown(events, a, b, receipt, controls))
            rows.append(row)
    return rows


def full_registered(row):
    return bool(row and row["scorable"] and row["window_state"] in {"full_budget", "original_frozen"}
                and row["usable_end_s"] >= row["start_s"] + row["budget_s"] - 1e-9)


def trajectory_rows(outer, common, windows, workload):
    tasks = [("early_one_second", 0, 1, "fixed", "augment")]
    if workload == "W4m":
        tasks += [(phase, start, 5, "regression", None) for phase, start in (("E", 0), ("M", 30), ("L", 50))]
    begin = outer[0][0].time
    output = []
    for trajectory, start, step, type_first, type_second in tasks:
        if trajectory == "early_one_second":
            definitions = ((0, 2, "fixed"), (0, 1, type_first), (1, 1, type_second))
        else:
            definitions = ((start, 10, type_first),)
        keys = [windows.get(key) for key in definitions]
        base = {k: common[k] for k in KEYS} | dict(workload=workload, trajectory=trajectory, start_s=start, step_s=step)
        if not all(map(full_registered, keys)):
            output.append(base | {"status": "no_approved_full_parent_or_slots"})
            continue
        low, mid, high = (begin + int(offset * NS) for offset in (start, start + step, start + 2 * step))
        start_counts, finish_counts = slots(window_payload(outer, low, high), low, mid)
        independent_start, independent_finish = (tally(window_payload(outer, a, b)) for a, b in ((low, mid), (mid, high)))
        if tuple(keys[0]["counts"]) != tally(window_payload(outer, low, high)) or start_counts != independent_start:
            raise ValueError("Replayed slots differ at the original parent boundary")
        if trajectory == "early_one_second" and (list(independent_start) != keys[1]["counts"] or list(independent_finish) != keys[2]["counts"]):
            raise ValueError("Independent replay no longer matches registered short windows")
        output.append(base | dict(status="available", parent_first=start_counts, parent_second=finish_counts,
                                  independent_first=independent_start, independent_second=independent_finish,
                                  original_parent=keys[0]["sample_id"]))
    return output


def run(args):
    started = utc_now()
    here, source, stored = visit_set(args.short, args.workload)
    stored_by_visit = {r["attempt"]: r for r in stored}
    if len(stored_by_visit) != len(stored) or not stored:
        raise ValueError("Visit records must form a nonempty approved common roster")
    windows_path, rows = window_records(here)
    windows = window_select(rows, stored_by_visit)
    register = registered_site_lookup(args.root)
    folds, _ = frozen_sites(args.root, register)
    if args.workload == "W4m":
        saved = read_a1(args.a1)
        picked = [(r["attempt_id"], r, saved[r["attempt_id"]]) for r in cohort(args.root) if r["attempt_id"] in stored_by_visit]
        approval = [args.root / W4M_MANIFEST, args.a1]
        if len(picked) != 994:
            raise ValueError("The earlier W4m TCP scope had 994 visits")
    elif args.workload == "W2":
        picked = [(r["attempt_id"], r, None) for r in w2_manifest(args.root) if r["attempt_id"] in stored_by_visit]
        approval = [args.root / W2_APPROVAL]
    else:
        if file_digest(args.w1) != W1_LEDGER_SHA:
            raise ValueError("W1 approval differs from the frozen development receipt")
        picked = [(r["attempt"], r, None) for r in records(args.w1)
                  if "/W1/" in r["cell"] and r["attempt"] in stored_by_visit]
        approval = [args.w1]
    if len(picked) != len(stored) or {item[0] for item in picked} != set(stored_by_visit):
        raise ValueError("Visit replay must match exact authorized recording identities")

    def work(item):
        attempt, declaration, archived = item
        raw, receipt, outer, port, identity = bind(args.root, args.workload, declaration, register, folds, archived)
        old = stored_by_visit[attempt]
        if any(identity[key] != old[key] for key in KEYS):
            raise ValueError("Visit replay differed from the prior verified metadata")
        anchor = anchor_row(identity, receipt, outer, old)
        if not anchor["anchor_valid"] or old["preflight"] != "measured":
            return anchor, [], []
        blocks = windows.get(attempt, {})
        traj = trajectory_rows(outer, identity, blocks, args.workload)
        view = application_windows(raw, receipt, outer, port, identity, blocks) if args.workload == "W4m" else []
        return anchor, traj, view

    anchors, trajectories, observations = [], [], []
    with ThreadPoolExecutor(args.workers) as workers:
        for i, (anchor, local, view) in enumerate(workers.map(work, picked), start=1):
            anchors.append(anchor)
            trajectories.extend(local)
            observations.extend(view)
            if i % 250 == 0:
                print(f"{args.workload}: {i}/{len(picked)} approved recordings", flush=True)
    args.output.mkdir(parents=True, exist_ok=False)
    for name, items in (("anchors", anchors), ("trajectories", trajectories), ("views", observations)):
        if items:
            write_records(args.output / f"{name}.jsonl.gz", items)
    inputs = [source, windows_path, here / "coverage.json", args.root / FOLD_SOURCE, *approval]
    write_json(args.output / "receipt.json", dict(status="complete", workload=args.workload, visits=len(picked),
        trajectory_rows=len(trajectories), view_rows=len(observations), workers=args.workers, started_utc=started,
        finished_utc=utc_now(), python=sys.version, source_sha256=file_digest(Path(__file__)),
        inputs_sha256={str(path): file_digest(path) for path in inputs},
        files_sha256={file.name: file_digest(file) for file in args.output.iterdir()},
        argv={k: str(v) for k, v in vars(args).items()}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", choices=("W1", "W2", "W4m"))
    parser.add_argument("output", type=Path)
    for name in ("root", "short", "w1", "a1"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a fresh replay directory")
    run(args)


if __name__ == "__main__":
    main()
