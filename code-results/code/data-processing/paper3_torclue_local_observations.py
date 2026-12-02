"""Extract local views and verify activity from authorized Paper#3 recordings."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

import numpy as np

from paper3_a1_stage_data import (
    NS, VIEWS, cohort, endpoint_packets, guarded, initiator, read_packets, target_links,
    target_state, time_ns, window_payload,
)
from paper3_budgeted_transfer_data import (
    CORE_JOB, V3, W1_JOB, frozen_sites, read_json, records, utc_now, write_json, write_records,
)
from paper3_carrier_stage1_audit import CORE, registered_site_lookup
from paper3_direction_a_data import POSITIONS, authorized_recording, read_a1, w2_manifest
from paper3_direction_a_features import build_features
from paper3_w4m_structure_events import file_digest


BUDGETS = (1, 2, 5, 10)
SUPPLEMENTARY_BUDGETS = (6, 8)
OTHER_STARTS = {"A13": 13, "A24": 24, "A43": 43}
E_VIEWS = {1: (1, 3, 5, 7, 9), 2: (2, 4, 6, 8), 5: (2.5, 5)}
W1_LEDGER_SHA = "1b0f4d9b4bb2872184df56084759a3a7d04cc67aed43c60bb68fefa9dac494ba"


def w1_bind(root, row):
    region, carrier, _, job = row["cell"].split("/")
    base = root / CORE if job == CORE_JOB else root / V3 / "regions" / region / W1_JOB
    raw = guarded(base / "raw" / row["attempt"])
    if (job not in {CORE_JOB, W1_JOB} or raw / "client_outer.pcap" != Path(row["pcap"])
            or row["session_mode"] != "fresh" or row["pair_status"] != "included"):
        raise ValueError(f"Invalid W1 development identity: {row['attempt']}")
    receipt_path = guarded(raw / "result.json")
    pcap = guarded(raw / "client_outer.pcap")
    if file_digest(receipt_path) != row["receipt_sha256"] or file_digest(pcap) != row["sha256"]:
        raise ValueError(f"The W1 recording differs from its allowlist: {row['attempt']}")
    metadata = read_json(receipt_path)
    if (metadata.get("attempt_id"), metadata.get("wrapper"), metadata.get("condition")) != (
        row["attempt"], carrier, row["label"],
    ):
        raise ValueError("W1 recording identity changed")
    outer = endpoint_packets(read_packets(pcap, "tcp"), row["local_ip"],
                             int(row["outer_port"]), row["outer_ip"])
    common = dict(attempt=row["attempt"], carrier=carrier, region=region, site=row["site"],
                  fold=row["fold"], condition=row["label"], pair=row["pair"], workload="W1",
                  transport="tcp", source_campaign=job, reused=row["reused"], sha256=row["sha256"],
                  capture_receipt_sha256=row["receipt_sha256"])
    return raw, metadata, outer, int(row["outer_port"]), common


def bind(root, workload, row, register, folds, archived):
    if workload == "W1":
        return w1_bind(root, row)
    outer, transport, digest, receipt, source = authorized_recording(
        root, workload, row, register, folds, archived,
    )
    raw = Path(row["raw_directory"])
    metadata = read_json(guarded(raw / "result.json"))
    if file_digest(raw / "result.json") != receipt:
        raise ValueError("Capture receipt changed")
    common = dict(attempt=row["attempt_id"], carrier=row["carrier_id"], region=row["region"],
                  site=row["registered_domain"], fold=row["site_fold"], condition=row["condition"],
                  pair=f'{workload}/{row["pair"]}', workload=workload, transport=transport,
                  source_campaign=source, reused=row["reused_capture"], sha256=digest,
                  capture_receipt_sha256=receipt)
    return raw, metadata, outer, int(metadata["capture_filters"]["client_outer"].rsplit(" ", 1)[1]), common


def verify_activity(raw, receipt, outer, port, transport, condition):
    try:
        if not receipt["http"]["application_ok"] or not all(receipt["quality_checks"].values()):
            return None, "application_or_capture_unverified"
        paths = {view: guarded(raw / (view + ".pcap")) for view in VIEWS}
        for view, path in paths.items():
            info = receipt["views"][view]
            if not info["parse_ok"] or (view != "client_outer" and file_digest(path) != info["sha256"]):
                return None, "view_unverified"
        if condition == "pure":
            return None, ("pure_verified" if receipt["phases"].get("tor_started") is None
                          else "unexpected_tor_receipt")
        proof = target_links(raw, receipt, outer, port, transport, paths)
        if not proof[0] or not proof[2]:
            return None, "relay_or_clock_unresolved"
        return proof, "relay_witnessed"
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
        return None, f"activity_{type(error).__name__}"


def natural_end(outer, teardown, receipt):
    """Require both FIN directions on each outer connection before harness teardown."""
    if outer[0][0].protocol != "tcp":
        return None, "udp_end_unverified"
    http = receipt["http"]
    if not http["application_ok"] or http.get("worker_returncode") != 0 or http.get("body_capped"):
        return None, "application_end_unverified"
    if any(r.get("ok") is False or r.get("error") for r in http.get("resources", [])):
        return None, "resource_end_unverified"
    streams = defaultdict(list)
    affected = set()
    for packet, direction, _ in outer:
        if packet.size or initiator(packet, direction):
            affected.add(packet.stream)
        streams[packet.stream].append((packet, direction))
    ends = []
    for stream in affected:
        packets = streams[stream]
        payload = [p.time for p, _ in packets if p.size]
        fin = {d: min((p.time for p, side in packets
                       if d == side and p.flags & 1 and p.time < teardown), default=None)
               for d in (0, 1)}
        if None in fin.values():
            return None, "unclosed_before_teardown"
        close = max(fin.values())
        if any(p.flags & 4 and p.time <= close for p, _ in packets) or (payload and max(payload) > close):
            return None, "reset_or_later_payload"
        ends.append(close)
    return (max(ends) + 1, "all_outer_fin") if ends else (None, "no_outer_connection")


def gap_features(events, duration_ns):
    """Estimate gaps relative to the current direction's event density."""
    last, gaps = {}, [[], []]
    event_counts = Counter(event.direction for event in events)
    chunks = [[], []]
    for event in events:
        key = event.direction, event.connection
        if key in last:
            delta = event.time - last[key]
            gaps[event.direction].append(np.log1p(delta / 1e6))
            relative = delta * event_counts[event.direction] / duration_ns
            chunks[event.direction].append(np.log1p(relative))
        last[key] = event.time
    relative_stats, log_medians = [], []
    for d in (0, 1):
        values = chunks[d]
        relative_stats.extend((float(np.mean(values)), float(np.std(values))) if values else (0., 0.))
        log_medians.append(float(np.median(gaps[d])) if gaps[d] else 0.)
    return dict(relative_gap=relative_stats, gap_support=list(map(len, chunks)), median_log_gap=log_medians)


def view_specs(workload, natural, start, original, supplementary_targets=False):
    if supplementary_targets:
        for phase in ("M", "L"):
            for budget in SUPPLEMENTARY_BUDGETS:
                yield "fixed", phase, POSITIONS[phase], budget * NS, budget
        return
    anchors = {**POSITIONS, **OTHER_STARTS} if workload == "W4m" else {"E": 0}
    for phase, offset in anchors.items():
        for budget in BUDGETS:
            yield "fixed", phase, offset, budget * NS, budget
    for budget, offsets in E_VIEWS.items():
        for offset in offsets:
            yield "augment", "E", offset, budget * NS, budget
    if natural is not None and 0 < natural - start <= 10 * NS and workload in {"W1", "W2"}:
        yield "natural", "N", 0, natural - start, 0
    for phase in original:
        yield "regression", phase, POSITIONS[phase], 10 * NS, 10


def extract_one(root, workload, row, register, folds, archived, original, supplementary_targets=False):
    raw, receipt, outer, port, common = bind(root, workload, row, register, folds, archived)
    if not outer:
        return dict(common, preflight="no_attributable_outer"), []
    first, first_dir, _ = outer[0]
    if not (initiator(first, first_dir) if first.protocol == "tcp" else
            first_dir == 0 and first.size > 0 and receipt["outer_evidence"]["quic_long_headers"] > 0):
        if original:
            raise ValueError("An original regression visit lost its verified start")
        return dict(common, preflight="outer_start_unverified"), []
    phases = receipt["phases"]
    ready, started, finished, teardown, stopped = [time_ns(phases[k]) for k in (
        "captures_ready", "request_started", "request_finished", "teardown_started", "captures_stopped",
    )]
    if not ready <= started <= finished <= teardown <= stopped or not ready <= first.time < teardown:
        raise ValueError(f"Invalid capture timeline for {common['attempt']}")
    proof, activity = verify_activity(raw, receipt, outer, port, common["transport"], common["condition"])
    natural, termination = natural_end(outer, teardown, receipt) if workload != "W4m" else (None, "long_workload")
    visit = dict(common, preflight="measured", activity_verification=activity, termination=termination,
                 usable_capture_s=(teardown - first.time) / NS,
                 application_complete_s=(finished - first.time) / NS,
                 natural_duration_s=None if natural is None else (natural - first.time) / NS,
                 frozen_tcp=bool(original))
    times = [packet.time for packet, _, _ in outer]
    rows = []
    specs = view_specs(workload, natural, first.time, original, supplementary_targets)
    for task, phase, offset, duration, budget in specs:
        low, high = first.time + round(offset * NS), first.time + round(offset * NS) + duration
        if task == "regression":
            observed_end = high
            window_state = "original_frozen"
        elif task == "natural":
            observed_end = high
            window_state = "natural_complete"
        else:
            observed_end = min(teardown, high)
            if natural is not None and natural <= high:
                observed_end = min(observed_end, natural)
                window_state = "natural_complete"
            else:
                window_state = "full_budget" if high <= teardown else "capture_truncated"
        local_frames = outer[bisect_left(times, low):bisect_left(times, observed_end)]
        events = window_payload(local_frames, low, high)
        if task == "regression":
            new = build_features(events, duration, common["sha256"], phase)
            previous = original[phase]
            if (new["counts"] != previous["counts"] or not np.allclose(new["stats"], previous["stats"],
                                                                       rtol=0., atol=1e-10)):
                raise ValueError(f"Historical regression input changed for {common['attempt']}/{phase}")
            values, state = previous, "original_verified"
        else:
            values = {}
            state = activity if activity == "pure_verified" else "unresolved"
            if proof and events and window_state != "capture_truncated":
                state = target_state(proof, low, observed_end)
        scorable = (bool(events) and window_state != "capture_truncated"
                    and state in {"top_active", "pure_verified", "original_verified"})
        item = dict(common, task=task, phase=phase, start_s=offset, anchor_s=None, budget_s=budget,
                    duration_s=duration / NS, usable_end_s=(observed_end-first.time) / NS,
                    window_state=window_state, target_state=state, events=len(events), scorable=scorable,
                    frozen_tcp=bool(original), sample_id=f"{common['attempt']}/{task}/{phase}/{offset:g}/{budget}")
        if scorable:
            if not values:
                values = build_features(events, duration, common["sha256"], item["sample_id"])
            for key in ("counts", "stats", "representations"):
                item[key] = values[key]
            item.update(gap_features(events, duration))
        rows.append(item)
    return visit, rows


def run(args):
    root, workload = args.root, args.workload
    register = registered_site_lookup(root)
    folds, _ = frozen_sites(root, register)
    old = defaultdict(dict)
    if workload == "W4m":
        coverage = read_json(args.reference / "input/coverage.json")
        path = args.reference / "input/windows.jsonl.gz"
        if file_digest(path) != coverage["window_sha256"]:
            raise ValueError("Historical regression roster differs from the sealed comparison")
        for row in records(path):
            old[row["attempt"]][row["phase"]] = row
        archived = read_a1(args.a1)
        allowed = [(row, archived[row["attempt_id"]], old.get(row["attempt_id"], {})) for row in cohort(root)]
        if args.supplementary_targets:
            allowed = [(row, receipt, original) for row, receipt, original in allowed if original]
            if {row["attempt_id"] for row, _, _ in allowed} != set(old):
                raise ValueError("Supplementary targets must use the complete frozen TCP roster")
    elif workload == "W2":
        allowed = [(row, None, {}) for row in w2_manifest(root)]
    else:
        if file_digest(args.w1) != W1_LEDGER_SHA:
            raise ValueError("W1 development allowlist has changed")
        allowed = [(row, None, {}) for row in records(args.w1) if "/W1/" in row["cell"]]
    if args.limit:
        allowed = allowed[:args.limit]
    args.output.mkdir(parents=True, exist_ok=False)
    started = utc_now()
    visits, windows = [], []
    identities = set()
    def extract(item):
        return extract_one(root, workload, item[0], register, folds, item[1], item[2], args.supplementary_targets)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for number, (visit, rows) in enumerate(pool.map(extract, allowed), 1):
            if visit["sha256"] in identities or folds.get(visit["site"]) != visit["fold"]:
                raise ValueError("Repeated physical capture or inconsistent site fold")
            identities.add(visit["sha256"])
            visits.append(visit)
            windows.extend(rows)
            if number % 100 == 0:
                print(f"{workload}: {number}/{len(allowed)} visits", flush=True)
    write_records(args.output / "visits.jsonl.gz", visits)
    write_records(args.output / "windows.jsonl.gz", windows)
    outcomes = Counter((r["task"], r["phase"], r["budget_s"], r["condition"], r["transport"],
                        r["window_state"], r["target_state"], r["events"] > 0, r["scorable"]) for r in windows)
    write_json(args.output / "coverage.json", dict(
        workload=workload, visits=len(visits), windows=len(windows), scored=sum(r["scorable"] for r in windows),
        preflight=dict(Counter(r["preflight"] for r in visits)), started_utc=started, finished_utc=utc_now(),
        coverage=[list(k) + [n] for k, n in sorted(outcomes.items())],
        axes=["task", "phase", "budget_s", "condition", "transport", "window_state", "target_state",
              "has_payload", "scorable", "windows"],
        files={p.name: file_digest(p) for p in args.output.glob("*.jsonl.gz")},
        inputs=dict(reference=args.reference.name, w1_sha256=W1_LEDGER_SHA,
                    a1_sha256=file_digest(args.a1) if workload == "W4m" else None),
        **({"target_budgets_s": SUPPLEMENTARY_BUDGETS, "target_phases": ("M", "L")}
           if args.supplementary_targets else {}),
        status="smoke" if args.limit else "extracted",
    ))
    print(f"{workload}: {len(visits)} visits, {len(windows)} windows", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", choices=["W1", "W2", "W4m"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--a1", type=Path, required=True)
    parser.add_argument("--w1", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--supplementary-targets", action="store_true",
                        help="Extract only 6/8 s M/L targets on the frozen W4m TCP roster")
    args = parser.parse_args()
    if args.supplementary_targets and args.workload != "W4m":
        parser.error("Supplementary targets require the frozen W4m cohort")
    run(args)


if __name__ == "__main__":
    main()
