#!/usr/bin/env python3
"""Measure the three disjoint TCP payload phases for the frozen Stage 2 cohort."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from ipaddress import ip_address
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from paper3_carrier_stage1_audit import (
    CARRIERS, CORE, DIRECTIONS, TCP_FIELDS, VIEWS, ordered_window, read_json, union_bytes,
)

PHASES = ("before", "during", "after", "full")
STAGE1_INDEX_SHA = "c121da506e447f028fe99dad2febe527c7dd03ee4b4a58d568380be949c73483"
PHASE_FIELDS = (
    "captures_ready", "tor_started", "tor_bootstrapped", "request_started",
    "request_finished", "teardown_started", "captures_stopped",
)
IDENTITY_FIELDS = (
    "attempt_id", "pair_id", "pair_status", "carrier", "condition", "repeat",
    "site_partition", "scheduled_site", "effective_site", "effective_host", "selected_for_pilot",
)
TCP_COMMAND = ["tshark", "-n", "-r"]
TCP_FIELDS_ARGS = ["-Y", "tcp", "-T", "fields", "-E", "occurrence=f"]
for field in TCP_FIELDS:
    TCP_FIELDS_ARGS.extend(["-e", field])


def digest(path):
    hashed = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(2**20), b""):
            hashed.update(block)
    return hashed.hexdigest()


def read_records(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def compact_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def write_json(path, obj):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(obj, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def scope_from_index(index):
    source = [r for r in read_records(index) if r["carrier"] in CARRIERS]
    if len(source) != 1626 or len({r["attempt_id"] for r in source}) != len(source):
        raise ValueError("Stage 1 candidate scope differs from the frozen Stage 2 cohort")
    pairs = Counter(r["pair_id"] for r in source if r["pair_status"] == "verified")
    if len(pairs) != 672 or set(pairs.values()) != {2}:
        raise ValueError("Stage 1 verified pair counts disagree with the frozen scope")
    eligible = [r for r in source
                if not r["effective_site_in_confirmation"] and r["effective_site"]]
    if len(eligible) != 1584 or any(
        r["site_partition"] not in ("train", "calibration") or
        r["workload"] != "W1" or r["region"] != "chicago" or not r["result_identity_ok"]
        for r in eligible
    ):
        raise ValueError("Development eligibility differs from the frozen visit scope")

    pilot_sites = {r["effective_site"] for r in source if r["selected_for_pilot"]}
    heldout = [r for r in eligible
               if r["site_partition"] == "calibration" and r["effective_site"] not in pilot_sites]
    heldout_sites = {r["effective_site"] for r in heldout}
    heldout_planned = {r["scheduled_site"] for r in heldout}
    heldout_pairs = {r["pair_id"] for r in heldout if r["pair_id"]}
    heldout_ids = {r["attempt_id"] for r in heldout}

    for row in source:
        if row["effective_site_in_confirmation"]:
            row["analysis_split"] = "excluded_confirmation_redirect"
        elif not row["effective_site"]:
            row["analysis_split"] = "excluded_effective_site_unknown"
        elif row["attempt_id"] in heldout_ids:
            row["analysis_split"] = "heldout_site"
        elif (row["site_partition"] == "train" and row["effective_site"] not in heldout_sites
              and row["scheduled_site"] not in heldout_planned and row["pair_id"] not in heldout_pairs):
            row["analysis_split"] = "source_train"
        else:
            row["analysis_split"] = "measurement_only"
    counts = Counter(r["analysis_split"] for r in source)
    expected = {
        "excluded_confirmation_redirect": 30, "excluded_effective_site_unknown": 12,
        "source_train": 1145, "heldout_site": 289, "measurement_only": 150,
    }
    if counts != expected or len(heldout_sites) != 22:
        raise ValueError(f"Frozen split counts disagree: {dict(counts)}")
    return source, eligible


def phase_bytes(segments, start, end):
    anchor = segments[0][1]
    all_intervals, before_end, before_start = [], [], []
    for ts, sequence, length in segments:
        left = (sequence - anchor + 2**31) % 2**32 - 2**31
        interval = (left, left + length)
        all_intervals.append(interval)
        if ts < end:
            before_end.append(interval)
        if ts < start:
            before_start.append(interval)
    b0, b1, b2 = (union_bytes(x) for x in (before_start, before_end, all_intervals))
    return b0, b1 - b0, b2 - b1, b2


def measure_view(root, row, raw, view):
    proof = row["views"][view]
    capture = raw / f"{view}.pcap"
    if (proof["path"] != str(capture.relative_to(root)) or not proof["capture_ok"]
            or capture.stat().st_size != proof["file_bytes"] or digest(capture) != proof["capture_sha256"]):
        raise ValueError("PCAP disagrees with the Stage 1 capture receipt")

    capture_filter = row["capture_filters"][view] or ""
    if view == "pre":
        found = re.fullmatch(r"tcp port (\d+)", capture_filter)
        endpoint = (None, int(found[1])) if found else None
    else:
        found = re.fullmatch(r"host (\S+) and tcp port (\d+)", capture_filter)
        endpoint = (found[1], int(found[2])) if found else None
    if endpoint is None:
        raise ValueError(f"Unsupported Stage 1 {view} endpoint filter")

    cmd = TCP_COMMAND + [str(capture)] + TCP_FIELDS_ARGS
    packets = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=90)
    segments = defaultdict(list)
    endpoints, openers = set(), {}
    packets_used = truncated = unassigned = 0
    first = last = None
    for line in packets.stdout.splitlines():
        ts, fl, cap, src4, dst4, src6, dst6, stream, sp, dp, seq, size, syn, ack = line.split("\t")
        src, dst = src4 or src6, dst4 or dst6
        sp, dp = int(sp), int(dp)
        if view == "pre":
            loopback = ip_address(src).is_loopback and ip_address(dst).is_loopback
            from_server, to_server = sp == endpoint[1] and loopback, dp == endpoint[1] and loopback
        else:
            from_server, to_server = (src, sp) == endpoint, (dst, dp) == endpoint
        if from_server == to_server:
            unassigned += 1
            continue

        timestamp, payload = float(ts), int(size or 0)
        direction = "down" if from_server else "up"
        endpoints.add(stream)
        packets_used += 1
        truncated += int(int(cap) < int(fl))
        first = timestamp if first is None else min(first, timestamp)
        last = timestamp if last is None else max(last, timestamp)
        if syn == "1" and ack == "0":
            openers.setdefault(stream, direction)
        if payload:
            segments[(stream, direction)].append((timestamp, int(seq) + int(syn == "1"), payload))
    volumes = {w: {d: 0 for d in DIRECTIONS} for w in PHASES}
    active = {w: set() for w in PHASES}
    start, end = row["request_window"]
    for (stream, direction), events in segments.items():
        for phase, count in zip(PHASES, phase_bytes(events, start, end)):
            volumes[phase][direction] += count
            if count:
                active[phase].add(stream)
    return {
        "bytes": volumes, "active_streams": {w: len(s) for w, s in active.items()},
        "pcap_sha256": proof["capture_sha256"], "pcap_file_bytes": proof["file_bytes"],
        "matched_streams": len(endpoints), "up_syn_streams": sum(v == "up" for v in openers.values()),
        "matched_tcp_packets": packets_used, "truncated_frames": truncated,
        "unassigned_tcp_packets": unassigned, "first_packet_epoch": first, "last_packet_epoch": last,
    }


def measure_visit(root, collector, row):
    visit = {k: row[k] for k in IDENTITY_FIELDS}
    visit.update(analysis_split=row["analysis_split"], views={}, errors={},
                 outer_mapping_status=row["outer_mapping_status"],
                 outer_max_distinct_egress_targets=row["outer_max_distinct_egress_targets"])
    attempt = row["attempt_id"]
    raw = root / CORE / "raw" / attempt
    result_path = raw / "result.json"
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", attempt) or row["result_path"] != str(result_path.relative_to(root)):
            raise ValueError("Invalid attempt provenance")
        res = read_json(result_path)
        actual = ((res.get("http") or {}).get("url") or "")
        checks = row["attempt_id"] == res.get("attempt_id") and row["pair_id"] == res.get("pair_id")
        if (not checks or res.get("task_id") != row["task_id"] or res.get("condition") != row["condition"]
                or res.get("domain") != row["scheduled_site"] or res.get("wrapper") != row["carrier"]
                or res.get("repeat") != row["repeat"] or not res.get("eligible")
                or urlsplit(actual).hostname != row["effective_host"]):
            raise ValueError("Visit metadata disagrees with the approved Stage 1 record")
        raw_phases = res["phases"]
        if ordered_window(raw_phases) != row["request_window"]:
            raise ValueError("Request boundaries disagree with the Stage 1 record")
        if any(res["capture_filters"][v] != row["capture_filters"][v] for v in VIEWS):
            raise ValueError("View capture filters disagree with the Stage 1 record")

        visit["phases"] = {field: raw_phases.get(field) for field in PHASE_FIELDS}
        visit["collector_reported_sha256"] = res.get("collector_sha256")
        visit["http_status"] = (res.get("http") or {}).get("status")
        visit["capture_configuration"] = {
            "campaign": CORE.name,
            "client_sha256": collector["client_config_sha256"][row["carrier"]],
            "server_sha256": (res.get("server_start_state") or {}).get("config_sha256"),
            "filters": row["capture_filters"],
        }
    except (KeyError, ValueError, OSError) as error:
        visit["errors"]["metadata"] = f"{type(error).__name__}: {error}"
        visit["usable"] = False
        return visit

    for view in VIEWS:
        try:
            proof = measure_view(root, row, raw, view)
            visit["views"][view] = proof
            if proof["truncated_frames"] or not sum(proof["bytes"]["full"].values()):
                visit["errors"][view] = "truncated or empty endpoint payload view"
        except (KeyError, ValueError, OSError, subprocess.SubprocessError) as error:
            visit["errors"][view] = f"{type(error).__name__}: {error}"
    visit["usable"] = not visit["errors"]
    return visit


def check_pilot(measurements, pilot):
    expected = {r["attempt_id"]: r for r in read_records(pilot)}
    observed = {r["attempt_id"]: r for r in measurements if r["selected_for_pilot"]}
    if len(expected) != 64 or observed.keys() != expected.keys():
        raise ValueError("Stage 1 parity cohort is incomplete")
    discrepancies = []
    for attempt, row in observed.items():
        for v in VIEWS:
            series = row["views"].get(v, {}).get("bytes", {})
            old = expected[attempt]["views"][v]
            for new, old_name in (("during", "request_unique_bytes"), ("full", "full_unique_bytes")):
                if series.get(new) != old[old_name]:
                    discrepancies.append({"attempt_id": attempt, "view": v, "quantity": new})
    return discrepancies


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--stage1-run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("workers must be positive")
    started = datetime.now(timezone.utc).isoformat()
    index = args.stage1_run / "sample-index.jsonl"
    prior_pilot = args.stage1_run / "pilot-visits.jsonl"
    if digest(index) != STAGE1_INDEX_SHA:
        raise ValueError("Stage 1 index digest does not match the approved source")
    source, eligible = scope_from_index(index)
    campaign_manifest = args.root / CORE / "metadata/manifest.json"
    collector = read_json(campaign_manifest)
    args.output.mkdir(exist_ok=True)
    with (args.output / "scope.jsonl").open("x", encoding="utf-8") as scope:
        for visit in source:
            scope.write(compact_json({k: visit[k] for k in (*IDENTITY_FIELDS, "analysis_split")}) + "\n")
    print(f"Frozen candidates {len(source)}, approved visits {len(eligible)}, workers {args.workers}", flush=True)
    results = []
    with (args.output / "measurements.jsonl").open("x", encoding="utf-8") as stream:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            def run(row):
                return measure_visit(args.root, collector, row)

            for item in pool.map(run, eligible):
                results.append(item)
                stream.write(compact_json(item) + "\n")
                if len(results) % 100 == 0:
                    stream.flush()
                    print(f"Processed {len(results)}/{len(eligible)} visits", flush=True)
    discrepancies = check_pilot(results, prior_pilot)
    status = {
        "status": "completed" if not discrepancies else "failed_stage1_parity",
        "run_id": args.output.name, "started_utc": started,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "source_run": args.stage1_run.name, "collection_commit": collector["repository_commit"],
        "collection_seed": collector["parameters"]["seed"], "workers": args.workers,
        "tshark_version": subprocess.check_output(["tshark", "-v"], text=True).splitlines()[0],
        "input_sha256": {
            "stage1_index": digest(index), "stage1_pilot": digest(prior_pilot),
            "campaign_manifest": digest(campaign_manifest),
            "measure_code": digest(Path(__file__)),
            "stage1_code": digest(Path(__file__).with_name("paper3_carrier_stage1_audit.py")),
            "scope": digest(args.output / "scope.jsonl"),
            "measurements": digest(args.output / "measurements.jsonl"),
        },
        "candidate_visits": len(source), "approved_visits": len(eligible),
        "scopes": dict(Counter(r["analysis_split"] for r in source)),
        "pcap_verified_and_parsed": sum(len(r["views"]) for r in results),
        "usable_visits": sum(r["usable"] for r in results),
        "visit_failures": [{"attempt_id": r["attempt_id"], "errors": r["errors"]}
                           for r in results if not r["usable"]],
        "stage1_parity": {"visits": 64, "directional_checks": 64 * 2 * 2 * 2,
                          "discrepancies": discrepancies},
    }
    write_json(args.output / "measurement-summary.json", status)
    print(f"Oversight: {status['usable_visits']} usable, {len(discrepancies)} Stage 1 discrepancies", flush=True)
    if discrepancies:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
