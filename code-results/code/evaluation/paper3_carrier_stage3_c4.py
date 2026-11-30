#!/usr/bin/env python3
"""Check outer-only grouping on the previously used, evaluation-only C4 sessions."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess

import numpy as np

from paper3_carrier_stage1_audit import CORE, TCP_FIELDS
from paper3_carrier_stage3_prototype import (
    CARRIERS, ARM_NAMES, file_sha, id_sha, metric_row, read_records, read_stage2, score_bytes,
    write_json, write_jsonl_gz,
)

FIELDS_ARGS = ["-Y", "tcp", "-T", "fields", "-E", "occurrence=f"]
for field in TCP_FIELDS:
    FIELDS_ARGS.extend(["-e", field])


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def endpoint_packets(path, capture_filter):
    m = re.fullmatch(r"host (\S+) and tcp port (\d+)", capture_filter or "")
    if not m:
        raise ValueError("Unsupported client_outer endpoint filter")
    endpoint = (m[1], int(m[2]))
    cmd = ["tshark", "-n", "-r", str(path)] + FIELDS_ARGS
    parsed = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=180)
    activity, end = defaultdict(list), {}
    for line in parsed.stdout.splitlines():
        ts, frame, cap, src4, dst4, src6, dst6, stream, sp, dp, seq, n, syn, _ = line.split("\t")
        src, dst = (src4 or src6, int(sp)), (dst4 or dst6, int(dp))
        if (src == endpoint) == (dst == endpoint):
            continue
        if int(cap) < int(frame):
            raise ValueError("Truncated endpoint frame")
        direction = 1 if src == endpoint else 0
        client = dst[0] if direction else src[0]
        timestamp = float(ts)
        end[client] = max(end.get(client, timestamp), timestamp)
        count = int(n or 0)
        if count:
            activity[client].append((timestamp, stream, direction, int(seq) + int(syn == "1"), count))
    for packets in activity.values():
        packets.sort(key=lambda p: p[0])
    return activity, end


def source_visit_gaps(root, row):
    attempt = row["attempt_id"]
    path = root / CORE / "raw" / attempt / "client_outer.pcap"
    try:
        if file_sha(path) != row["views"]["client_outer"]["pcap_sha256"]:
            raise ValueError("Source PCAP differs from the Stage 2 receipt")
        groups, _ = endpoint_packets(path, row["capture_configuration"]["filters"]["client_outer"])
        gaps = []
        for packets in groups.values():
            delta = np.diff([t[0] for t in packets])
            gaps.extend(delta[delta > 0].tolist())
        return {"attempt_id": attempt, "carrier": row["carrier"], "gaps": gaps}
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        return {"attempt_id": attempt, "carrier": row["carrier"], "gaps": [],
                "error": f"{type(error).__name__}: {error}"}


def source_thresholds(root, rows, pool):
    audit = list(pool.map(lambda row: source_visit_gaps(root, row), rows))
    out = {}
    for held in CARRIERS:
        selected = [r for r in audit if r["carrier"] != held]
        used = [r for r in selected if r["gaps"]]
        gaps = [gap for r in used for gap in r["gaps"]]
        out[held] = {
            "tau_seconds": float(np.quantile(gaps, .99, method="higher")) if gaps else None,
            "source_visits": len(selected), "source_visits_with_gaps": len(used),
            "source_carriers": sorted({r["carrier"] for r in selected}),
            "source_attempt_sha256": id_sha(selected), "gap_attempt_sha256": id_sha(used),
            "positive_gaps": len(gaps),
        }
    return out, [{k: r[k] for k in ("attempt_id", "carrier", "error")} for r in audit if "error" in r]


def new_bytes(intervals, a, b):
    """Insert a sequence interval and return the previously unseen length."""
    i = bisect_left(intervals, (a,))
    if i and intervals[i - 1][1] >= a:
        i -= 1
    j, left, right, seen = i, a, b, 0
    while j < len(intervals) and intervals[j][0] <= right:
        lo, hi = intervals[j]
        seen += max(0, min(b, hi) - max(a, lo))
        left, right = min(left, lo), max(right, hi)
        j += 1
    intervals[i:j] = [(left, right)]
    return b - a - seen


def group_activity(activity, end, tau):
    """Group by endpoint and TCP payload timing without request metadata."""
    groups = []
    for client, packets in activity.items():
        ranges = defaultdict(list)
        anchors = {}
        start = previous = None
        volumes = [0, 0]
        for timestamp, stream, direction, seq, count in packets:
            if previous is None or timestamp - previous > tau:
                if previous is not None:
                    groups.append({"start": start, "end": previous, "bytes": volumes, "complete": True})
                start, volumes = timestamp, [0, 0]
            key = (stream, direction)
            anchor = anchors.setdefault(key, seq)
            lo = (seq - anchor + 2**31) % 2**32 - 2**31
            volumes[direction] += new_bytes(ranges[key], lo, lo + count)
            previous = timestamp
        if previous is not None:
            groups.append({"start": start, "end": previous, "bytes": volumes,
                           "complete": end[client] - previous >= tau})
    return sorted(groups, key=lambda g: g["start"])


def allowed_sessions(snapshot, allowlist):
    registry = defaultdict(list)
    candidates = read_json(allowlist)["sessions"]
    by_id = {row["session_id"]: row for row in candidates}
    if len(candidates) != 157 or len(by_id) != len(candidates):
        raise ValueError("C4 allowlist differs from the frozen Stage 3 scope")
    for row in read_records(snapshot / "task_manifest.jsonl"):
        session = row.get("session_id_steady")
        if session in by_id:
            registry[session].append(row)
    allowed, ineligible = [], []
    for session, prior in by_id.items():
        matches = registry[session]
        if len(matches) != 1:
            reason = "missing or ambiguous identity in frozen snapshot"
        else:
            snap = matches[0]
            scope = (snap["workload_type"], snap.get("permitted_use"), snap.get("sealed"))
            if scope != ("C4", "evaluation_only", False):
                reason = "not an opened C4 evaluation-only session"
            elif (prior["carrier"], prior["condition"]) != (snap["carrier_id"], snap["condition"]):
                reason = "G3 and the frozen snapshot disagree on session identity"
            else:
                allowed.append((prior, snap))
                continue
        ineligible.append(dict(prior, status=reason))
    return allowed, ineligible


def evaluate_session(root, prior, snap, threshold, models):
    answer = dict(prior)
    try:
        tau = threshold["tau_seconds"]
        if tau is None:
            raise ValueError("No source-only idle threshold")
        raw = Path(snap["raw_directory"])
        capture_root = root / "Tor_crawl/data/recapture-v3/regions"
        route = raw.resolve().relative_to(capture_root.resolve()).parts
        if len(route) != 4 or route[1:3] != ("c4-steady-session", "raw"):
            raise ValueError("Unexpected C4 raw directory")
        result = read_json(raw / "result.json")
        if (result["attempt_id"], result["session_id_steady"]) != (snap["attempt_id"], prior["session_id"]):
            raise ValueError("C4 recording and frozen identity disagree")
        pcap = raw / "client_outer.pcap"
        digest = result["views"]["client_outer"]["sha256"]
        if file_sha(pcap) != digest:
            raise ValueError("C4 PCAP differs from its capture receipt")
        answer["client_outer_sha256"] = digest
        activity, end = endpoint_packets(pcap, result["capture_filters"]["client_outer"])
        groups = group_activity(activity, end, tau)

        # Request records enter only after the capture-time groups are complete.
        visits = result["http"]["visits"]
        start7 = next((v["start_epoch"] for v in visits
                       if v.get("visit_index_in_session", v.get("visit_index")) == 6), None)
        if start7 is None or start7 != snap["observer_start_epoch"]:
            raise ValueError("C4 seventh request differs from the frozen observer start")
        if prior["condition"] == "top" and start7 < result["phases"]["tor_bootstrapped"]:
            raise ValueError("The C4 evaluation start precedes Tor bootstrap")
        selected = [g for g in groups if g["start"] >= start7 and g["complete"] and sum(g["bytes"]) > 0]
        for group in selected:
            group["matching_request_count"] = sum(
                v.get("start_epoch") is not None and v.get("end_epoch") is not None
                and group["start"] <= v["end_epoch"] and group["end"] >= v["start_epoch"]
                for v in visits
            )
        answer.update(total_groups=len(groups), complete_post_start_groups=len(selected),
                      boundary_crossing_groups=sum(g["start"] < start7 <= g["end"] for g in groups),
                      incomplete_post_start_groups=sum(g["start"] >= start7 and not g["complete"] for g in groups))
        if not selected:
            answer["status"] = "no_complete_group_after_request7"
        else:
            features = np.asarray([g["bytes"] for g in selected])
            answer["logits"] = {arm: float(np.median(score_bytes(model, features)))
                                for arm, model in models.items()}
            answer["group_rows"] = selected
            answer["status"] = "scored"
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        answer["status"] = f"{type(error).__name__}: {error}"
    return answer


def summarize_sessions(rows, core):
    out = {}
    for carrier in CARRIERS:
        scoped = [r for r in rows if r["carrier"] == carrier]
        scored = [r for r in scoped if r["status"] == "scored"]
        y = np.asarray([r["condition"] == "top" for r in scored], dtype=int)
        models = core["trials"][carrier]["tracks"]["full|linear"]["models"]
        metrics = {arm: metric_row(y, np.asarray([r["logits"][arm] for r in scored]), model)
                   for arm, model in models.items()} if len(scored) else {}
        selected = [g for row in scored for g in row["group_rows"]]
        out[carrier] = {
            "sessions": len(scoped), "scored": len(scored),
            "by_class": dict(Counter(r["condition"] for r in scoped)),
            "scored_by_class": dict(Counter(r["condition"] for r in scored)),
            "status_counts": dict(Counter(r["status"] for r in scoped)),
            "selected_groups": len(selected),
            "groups_spanning_multiple_logged_requests": sum(g["matching_request_count"] > 1 for g in selected),
            "groups_matching_no_logged_request": sum(g["matching_request_count"] == 0 for g in selected),
            "groups_crossing_start7": sum(r.get("boundary_crossing_groups", 0) for r in scoped),
            "tabulation": metrics,
        }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--stage2", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    started = datetime.now(timezone.utc).isoformat()
    train, _ = read_stage2(args.stage2)
    core_path = args.output / "prototype-summary.json"
    core = read_json(core_path)
    allowlist = args.output / "c4-allowlist.json"
    approved, skipped = allowed_sessions(args.snapshot, allowlist)
    print(f"C4: {len(approved)} old evaluation-only sessions; deriving four source-only thresholds", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        thresholds, source_errors = source_thresholds(args.root, train, pool)
        print("C4 source thresholds and gap counts",
              {c: (r["tau_seconds"], r["positive_gaps"]) for c, r in thresholds.items()}, flush=True)

        def score(entry):
            prior, registered = entry
            c = prior["carrier"]
            models = core["trials"][c]["tracks"]["full|linear"]["models"]
            return evaluate_session(args.root, prior, registered, thresholds[c], models)

        results = [*skipped, *pool.map(score, approved)]
    summary = {
        "run_id": args.output.name, "status": "completed_development_application_check",
        "started_utc": started, "finished_utc": datetime.now(timezone.utc).isoformat(),
        "sessions": len(results), "code_sha256": file_sha(Path(__file__)),
        "input_sha256": {"prototype_summary": file_sha(core_path), "allowlist": file_sha(allowlist),
                         "snapshot_task_manifest": file_sha(args.snapshot / "task_manifest.jsonl")},
        "source_thresholds": thresholds, "source_errors": source_errors,
        "by_carrier": summarize_sessions(results, core),
        "grouping": {"idle_quantile": 0.99, "request_log_for_selection_only": 7,
                     "session_score": "median_of_complete_group_logits"},
    }
    write_jsonl_gz(args.output / "c4-session-scores.jsonl.gz", results)
    write_json(args.output / "c4-summary.json", summary)
    print("C4 scored sessions", {c: v["scored"] for c, v in summary["by_carrier"].items()}, flush=True)


if __name__ == "__main__":
    main()
