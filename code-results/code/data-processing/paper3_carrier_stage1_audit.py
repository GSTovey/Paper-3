#!/usr/bin/env python3
"""Audit the W1 core metadata and a bounded paired pre/outer TCP sample."""

import argparse
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import ipaddress
import json
from pathlib import Path
import re
import runpy
from statistics import median
import subprocess
import sys
from urllib.parse import urlsplit


CORE = Path("Tor_crawl/data/recapture-v2/d1-formal-20261104")
DIAGNOSTICS = Path("paper3/data/results/diagnostics")
MANIFEST = DIAGNOSTICS / "paper3-final-eligible-manifest-20261106/final_eligible_manifest.jsonl"
PARTITION = DIAGNOSTICS / "paper3-final-model-input-full-20261106/site_partition.json"
MAPPING = DIAGNOSTICS / "paper3-final-mapping-parallel-2-20261106/outer_mapping.jsonl"
PSL = Path("Tor_crawl/data/recapture-v3/registry/site_sources/public_suffix_list.dat")
SITE_CODE = Path("Tor_crawl/code/paper3_supplement_sites.py")
ALLOWED_SPLITS = {"train", "calibration"}
CARRIERS = ("ss", "trojan", "vmess", "vless")
VIEWS = ("pre", "client_outer")
DIRECTIONS = ("up", "down")
MAPPING_ID = re.compile(r'"attempt_id"\s*:\s*"([^"]+)"')
TCP_FIELDS = (
    "frame.time_epoch", "frame.len", "frame.cap_len",
    "ip.src", "ip.dst", "ipv6.src", "ipv6.dst", "tcp.stream",
    "tcp.srcport", "tcp.dstport", "tcp.seq_raw", "tcp.len",
    "tcp.flags.syn", "tcp.flags.ack",
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_records(path, records):
    with path.open("x", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record, separators=(",", ":")) + "\n")


def registered_site_lookup(root):
    extract = runpy.run_path(str(root / SITE_CODE))["registered_domain"]
    lines = (root / PSL).read_text(encoding="utf-8").splitlines()
    rules = {line.strip().encode("idna").decode() for line in lines
             if line.strip() and not line.startswith("//") and not line.startswith("!")}
    exceptions = {line[1:].strip().encode("idna").decode()
                  for line in lines if line.startswith("!")}

    def site(host):
        return extract(host, rules, exceptions) if host else None

    return site


def load_core_scope(root):
    partitions = read_json(root / PARTITION)
    allowed = []
    excluded = Counter()
    with (root / MANIFEST).open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            split = partitions.get(row["domain"], "missing")
            if split in ALLOWED_SPLITS:
                allowed.append(dict(row, site_partition=split))
            else:
                excluded[split] += 1
    ids = {row["attempt_id"] for row in allowed}
    if len(ids) != len(allowed):
        raise ValueError("Duplicate development attempt IDs in the core manifest")
    mapping = defaultdict(list)
    with (root / MAPPING).open(encoding="utf-8") as stream:
        for line in stream:
            match = MAPPING_ID.search(line)
            if match and match[1] in ids:
                item = json.loads(line)
                mapping[item["attempt_id"]].append(item)
    return allowed, partitions, excluded, mapping


def ordered_window(phases):
    keys = ("captures_ready", "request_started", "request_finished", "captures_stopped")
    t = [phases.get(key) for key in keys]
    if all(isinstance(x, (int, float)) for x in t) and t[0] <= t[1] < t[2] <= t[3]:
        return t[1:3]
    return None


def visit_record(root, row, mapping, registered_site, protected_sites):
    attempt = row["attempt_id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", attempt):
        raise ValueError(f"Invalid core attempt ID: {attempt}")
    raw = CORE / "raw" / attempt
    record_path = root / raw / "result.json"
    res = read_json(record_path) if record_path.is_file() else {}
    pair_id = res.get("pair_id")
    identity_ok = (
        all(res.get(k) == row[k] for k in ("attempt_id", "task_id", "wrapper", "condition", "domain", "repeat"))
        and bool(pair_id) and row["task_id"] == f"{pair_id}-{row['condition']}"
        and res.get("eligible") is True
    )
    http = res.get("http") or {}
    effective_host = urlsplit(http.get("url") or "").hostname
    site = registered_site(effective_host)
    phases = res.get("phases") or {}
    view_index = {}
    for view in VIEWS:
        path = raw / f"{view}.pcap"
        present = (root / path).is_file()
        receipt = (res.get("views") or {}).get(view) or {}
        transport_flows = [f for f in receipt.get("flows", []) if f.get("transport_observed")]
        view_index[view] = {
            "path": str(path),
            "present": present,
            "file_bytes": (root / path).stat().st_size if present else None,
            "capture_ok": bool((res.get("quality_checks") or {}).get(view) and receipt.get("parse_ok")),
            "capture_sha256": receipt.get("sha256"),
            "recorded_transport_flows": len(transport_flows),
            "recorded_total_flows": len(receipt.get("flows", [])),
        }
    return {
        "attempt_id": attempt, "task_id": row["task_id"], "pair_id": pair_id,
        "condition": row["condition"], "carrier": row["wrapper"], "repeat": row["repeat"],
        "site_partition": row["site_partition"], "scheduled_site": row["domain"],
        "effective_host": effective_host, "effective_site": site,
        "effective_site_in_confirmation": site in protected_sites,
        "region": "chicago", "workload": "W1", "result_path": str(raw / "result.json"),
        "result_identity_ok": identity_ok, "request_window": ordered_window(phases),
        "tor_bootstrapped": phases.get("tor_bootstrapped"),
        "captures_ready": phases.get("captures_ready"), "captures_stopped": phases.get("captures_stopped"),
        "capture_filters": {v: (res.get("capture_filters") or {}).get(v) for v in VIEWS},
        "views": view_index,
        "outer_mapping_status": dict(Counter(m["mapping_status"] for m in mapping)),
        "outer_max_distinct_egress_targets": max((m["target_count"] for m in mapping), default=0),
    }


def usable_visit(row):
    return (
        row["result_identity_ok"] and row["request_window"] is not None
        and row["effective_site"] is not None and not row["effective_site_in_confirmation"]
        and all(v["present"] and v["file_bytes"] and v["capture_ok"] for v in row["views"].values())
    )


def match_pairs(visits):
    grouped = defaultdict(list)
    for row in visits:
        row["pair_status"] = "missing_pair_id"
        if row["pair_id"]:
            grouped[row["pair_id"]].append(row)
    valid = []
    for rows in grouped.values():
        labels = sorted(row["condition"] for row in rows)
        if labels != ["pure", "top"]:
            status = "single_class" if len(rows) == 1 else "unexpected_members"
        elif len({(r["carrier"], r["scheduled_site"], r["repeat"], r["site_partition"]) for r in rows}) != 1:
            status = "scheduled_condition_mismatch"
        elif not all(usable_visit(row) for row in rows):
            status = "visit_evidence_incomplete"
        elif len({row["effective_site"] for row in rows}) != 1:
            status = "different_effective_site"
        else:
            status = "verified"
            valid.append(sorted(rows, key=lambda row: row["condition"]))
        for row in rows:
            row["pair_status"] = status
    return valid


def sample_pairs(pairs, limit, seed):
    selected = []
    for carrier in CARRIERS:
        strata = defaultdict(deque)
        pool = [pair for pair in pairs if pair[0]["carrier"] == carrier]

        def rank(pair):
            return sha256(f"{seed}:{pair[0]['pair_id']}".encode()).digest()

        for pair in sorted(pool, key=rank):
            strata[pair[0]["effective_site"]].append(pair)
        queue = deque(strata.values())
        for _ in range(min(limit, len(pool))):
            group = queue.popleft()
            selected.append(group.popleft())
            if group:
                queue.append(group)
    return selected


def union_bytes(intervals):
    size = 0
    right = None
    for start, end in sorted(intervals):
        if right is None or start >= right:
            size += end - start
            right = end
        elif end > right:
            size += end - right
            right = end
    return size


def summarize_segments(segments, start_time, end_time):
    # One TCP stream and direction. Unwrap around the first sequence number.
    # The W1 per-stream byte span is far below 2**31.
    anchor = segments[0][1]
    intervals = [((seq - anchor + 2**31) % 2**32 - 2**31, n, ts)
                 for ts, seq, n in segments]
    whole = [(lo, lo + n) for lo, n, _ in intervals]
    before_start = [(lo, lo + n) for lo, n, ts in intervals if ts < start_time]
    before_end = [(lo, lo + n) for lo, n, ts in intervals if ts < end_time]
    return union_bytes(whole), union_bytes(before_end) - union_bytes(before_start)


def audit_view(root, visit, view, mappings):
    capture_filter = visit["capture_filters"][view] or ""
    if view == "pre":
        match = re.fullmatch(r"tcp port (\d+)", capture_filter)
        server_ip, server_port = None, int(match[1]) if match else None
    else:
        match = re.fullmatch(r"host (\S+) and tcp port (\d+)", capture_filter)
        server_ip, server_port = (match[1], int(match[2])) if match else (None, None)
    if server_port is None:
        raise ValueError(f"Unsupported {view} capture filter: {capture_filter}")
    path = root / visit["views"][view]["path"]
    cmd = ["tshark", "-n", "-r", str(path), "-Y", "tcp", "-T", "fields",
           "-E", "occurrence=f"]
    for field in TCP_FIELDS:
        cmd.extend(["-e", field])
    packets = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=90)
    start, end = visit["request_window"]
    segments = defaultdict(list)
    endpoints = {}
    openers = {}
    timestamps = []
    request_packet_counts = Counter()
    packet_count = 0
    truncated = 0
    unassigned = 0
    for line in packets.stdout.splitlines():
        ts, frame_len, cap_len, src4, dst4, src6, dst6, stream, sp, dp, seq, n, syn, ack = line.split("\t")
        src, dst = src4 or src6, dst4 or dst6
        sp, dp = int(sp), int(dp)
        if view == "pre":
            from_server = sp == server_port and ipaddress.ip_address(src).is_loopback
            to_server = dp == server_port and ipaddress.ip_address(dst).is_loopback
            local_pair = ipaddress.ip_address(src).is_loopback and ipaddress.ip_address(dst).is_loopback
        else:
            from_server = (src, sp) == (server_ip, server_port)
            to_server = (dst, dp) == (server_ip, server_port)
            local_pair = True
        if not local_pair or from_server == to_server:
            unassigned += 1
            continue
        direction = "down" if from_server else "up"
        flow = f"tcp:{stream}"
        endpoints[flow] = (dst, dp) if from_server else (src, sp)
        timestamp, payload = float(ts), int(n or 0)
        timestamps.append(timestamp)
        packet_count += 1
        truncated += int(int(cap_len) < int(frame_len))
        if syn == "1" and ack == "0":
            openers.setdefault(flow, direction)
        if payload:
            segments[(flow, direction)].append((timestamp, int(seq) + int(syn == "1"), payload))
            if start <= timestamp < end:
                request_packet_counts[flow] += 1

    full, window, raw = Counter(), Counter(), Counter()
    per_flow_window = Counter()
    for (flow, direction), events in segments.items():
        whole, request = summarize_segments(events, start, end)
        full[direction] += whole
        window[direction] += request
        per_flow_window[flow] += request
        raw[direction] += sum(length for _, _, length in events)
    current_mapping = Counter()
    resolved_bytes = 0
    for item in mappings:
        flow = item["flow_id"]
        if item["client_endpoint"] and endpoints.get(flow) == tuple(item["client_endpoint"]):
            current_mapping[item["mapping_status"]] += 1
            if item["mapping_status"] == "resolved":
                resolved_bytes += per_flow_window[flow]
    return {
        "packet_count": packet_count, "truncated_frames": truncated, "unassigned_tcp_packets": unassigned,
        "first_packet_epoch": min(timestamps, default=None), "last_packet_epoch": max(timestamps, default=None),
        "streams": len(endpoints), "up_syn_streams": sum(value == "up" for value in openers.values()),
        "payload_streams": len({flow for flow, _ in segments}),
        "request_payload_streams": len(request_packet_counts),
        "request_unique_payload_streams": sum(value > 0 for value in per_flow_window.values()),
        "full_unique_bytes": {d: full[d] for d in DIRECTIONS},
        "request_unique_bytes": {d: window[d] for d in DIRECTIONS},
        "full_repeated_bytes": {d: raw[d] - full[d] for d in DIRECTIONS},
        "matched_outer_mapping": dict(current_mapping),
        "resolved_request_byte_share": resolved_bytes / window.total() if mappings and window.total() else None,
    }


def audit_visit(root, row, mapping):
    out = {"attempt_id": row["attempt_id"], "pair_id": row["pair_id"],
           "carrier": row["carrier"], "site": row["effective_site"], "condition": row["condition"],
           "views": {}, "errors": {}}
    for view in VIEWS:
        try:
            source = mapping if view == "client_outer" else []
            out["views"][view] = audit_view(root, row, view, source)
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            out["errors"][view] = f"{type(error).__name__}: {error}"
    out["usable"] = not out["errors"] and all(
        v["truncated_frames"] == 0 and sum(v["request_unique_bytes"].values()) > 0
        for v in out["views"].values()
    )
    return out


def pilot_pair(pure, top):
    out = {"pair_id": pure["pair_id"], "carrier": pure["carrier"], "site": pure["site"],
           "usable": pure["usable"] and top["usable"], "quantity": {}}
    if out["usable"]:
        for scope in ("request", "full"):
            measure = f"{scope}_unique_bytes"
            for direction in (*DIRECTIONS, "total"):
                values = {}
                for visit in (pure, top):
                    by_view = {v: visit["views"][v][measure] for v in VIEWS}
                    x, z = [sum(by_view[v].values()) if direction == "total" else by_view[v][direction]
                            for v in VIEWS]
                    values[visit["condition"]] = {"pre": x, "outer": z, "delta": z - x}
                out["quantity"][f"{scope}_{direction}"] = {
                    **values, "delta_difference": values["top"]["delta"] - values["pure"]["delta"],
                }
    return out


def coverage_summary(visits):
    grouped = defaultdict(list)
    for row in visits:
        grouped[(row["carrier"], row["condition"])].append(row)
    return {
        f"{carrier}|{condition}": {
            "visits": len(rows),
            "verified_identity": sum(row["result_identity_ok"] for row in rows),
            "valid_request_window": sum(row["request_window"] is not None for row in rows),
            "view_present": {v: sum(row["views"][v]["present"] for row in rows) for v in VIEWS},
            "view_capture_ok": {v: sum(row["views"][v]["capture_ok"] for row in rows) for v in VIEWS},
            "two_capture_views": sum(all(v["present"] and v["capture_ok"] for v in row["views"].values())
                                     for row in rows),
            "multiple_recorded_transport_flows": {
                v: sum(row["views"][v]["recorded_transport_flows"] > 1 for row in rows) for v in VIEWS
            },
            "visits_with_resolved_outer": sum("resolved" in row["outer_mapping_status"] for row in rows),
            "outer_candidate_counts": dict(sum((Counter(row["outer_mapping_status"]) for row in rows), Counter())),
            "pair_status_visit_counts": dict(Counter(row["pair_status"] for row in rows)),
        }
        for (carrier, condition), rows in sorted(grouped.items())
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pairs-per-carrier", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20261130)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.pairs_per_carrier < 1 or args.workers < 1:
        parser.error("pairs-per-carrier and workers must be positive")
    if any((args.output / name).exists() for name in
           ("sample-index.jsonl", "pilot-visits.jsonl", "pilot-pairs.jsonl", "summary.json")):
        parser.error("output already contains Stage 1 artifacts")
    started = datetime.now(timezone.utc).isoformat()
    root = args.root
    core_metadata = CORE / "metadata/manifest.json"
    collector = read_json(root / core_metadata)
    registered_site = registered_site_lookup(root)
    scope, partitions, excluded, mapping = load_core_scope(root)
    protected_sites = {registered_site(domain) for domain, split in partitions.items()
                       if split == "confirmation"}
    visits = [visit_record(root, row, mapping.get(row["attempt_id"], []),
                           registered_site, protected_sites) for row in scope]
    matched = match_pairs(visits)
    selected = sample_pairs(matched, args.pairs_per_carrier, args.seed)
    chosen = {v["attempt_id"] for pair in selected for v in pair}
    for row in visits:
        row["selected_for_pilot"] = row["attempt_id"] in chosen
    args.output.mkdir(parents=True, exist_ok=True)
    write_records(args.output / "sample-index.jsonl", visits)
    print(f"Indexed {len(visits)} visits, verified {len(matched)} pairs, selected {len(selected)} pairs", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        def run(row):
            return audit_visit(root, row, mapping.get(row["attempt_id"], []))
        results = {r["attempt_id"]: r for r in pool.map(run, (v for pair in selected for v in pair))}
    measured = [pilot_pair(*(results[r["attempt_id"]] for r in pair)) for pair in selected]
    write_records(args.output / "pilot-visits.jsonl", results.values())
    write_records(args.output / "pilot-pairs.jsonl", measured)
    summary = {
        "run_id": args.output.name, "status": "completed_exploratory_development",
        "started_utc": started, "finished_utc": datetime.now(timezone.utc).isoformat(),
        "collection_commit": collector.get("repository_commit"),
        "collection_seed": collector.get("parameters", {}).get("seed"),
        "tshark": subprocess.run(["tshark", "-v"], text=True, capture_output=True, check=True).stdout.splitlines()[0],
        "code_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "input_sha256": {str(p): sha256((root / p).read_bytes()).hexdigest()
                         for p in (MANIFEST, PARTITION, MAPPING, PSL, SITE_CODE, core_metadata)},
        "allowed_splits": sorted(ALLOWED_SPLITS), "excluded_visits": dict(excluded),
        "visits": len(visits), "verified_pairs_by_carrier": dict(Counter(pair[0]["carrier"] for pair in matched)),
        "pairs_by_status": {k: len(s) for k, s in groups_from_visits(visits).items()},
        "visits_by_carrier_condition": coverage_summary(visits),
        "pilot": {
            "seed": args.seed, "pair_limit_per_carrier": args.pairs_per_carrier,
            "selected_pairs": len(selected), "selected_visits": len(results),
            "usable_visits": sum(r["usable"] for r in results.values()),
            "usable_pairs": sum(r["usable"] for r in measured),
            "pcap_reads_attempted": len(results) * len(VIEWS),
            "median_delta_difference": {
                carrier: {
                    quantity: median(values)
                    for quantity in ("request_up", "request_down", "request_total", "full_total")
                    if (values := [row["quantity"][quantity]["delta_difference"] for row in measured
                                   if row["carrier"] == carrier and row["usable"]])
                }
                for carrier in CARRIERS
            },
        },
    }
    with (args.output / "summary.json").open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(f"Audited {summary['pilot']['usable_pairs']} usable pilot pairs", flush=True)


def groups_from_visits(visits):
    groups = defaultdict(set)
    for row in visits:
        groups[row["pair_status"]].add(row["pair_id"] or row["attempt_id"])
    return groups


if __name__ == "__main__":
    main()
