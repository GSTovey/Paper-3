#!/usr/bin/env python3
"""Coverage and cross-view provenance for the fixed A1 W4m pairs."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import ipaddress
import json
from pathlib import Path
import re
import subprocess
from typing import NamedTuple
from urllib.parse import urlsplit

import numpy as np

from paper3_budgeted_transfer_data import (
    FEATURES, FOLD_SOURCE, PARTITIONS, REGIONS, W4M_MANIFEST, frozen_sites,
    read_json, utc_now, write_json, write_records,
)
from paper3_carrier_stage1_audit import PSL, SITE_CODE, registered_site_lookup
from paper3_carrier_stage3_c4 import new_bytes
from paper3_structure_feasibility import byte_and_timing_features
from paper3_w4m_structure_events import Event, epoch_ns, file_digest

NS = 1_000_000_000
MANIFEST_SHA = "45ff9f33a83439a55a6083ca4dbf96da45bda1dff5f91855778e3955e718c5d1"
EXPECTED = {"ss": 100, "trojan": 100, "vmess": 99, "vless": 98,
            "vless-reality": 100, "hysteria2": 99}
FAMILY = {"ss": "TCP-AEAD", "trojan": "TCP-TLS", "vmess": "TCP-TLS",
          "vless": "TCP-TLS", "vless-reality": "TCP-REALITY", "hysteria2": "UDP-QUIC"}
PHASE = ("E", "M", "L")
VIEWS = ("pre", "client_outer", "vps_ingress", "vps_egress")
FIELDS = (
    "frame.number", "frame.time_epoch", "frame.len", "frame.cap_len",
    "ip.src", "ip.dst", "ipv6.src", "ipv6.dst", "tcp.stream", "tcp.srcport",
    "tcp.dstport", "tcp.seq_raw", "tcp.ack_raw", "tcp.flags", "tcp.len",
    "udp.stream", "udp.srcport", "udp.dstport", "udp.length", "udp.payload",
    "quic.header_form",
)
DISPLAY = ["-Y", "tcp || udp", "-T", "fields", "-E", "occurrence=f"]
for field in FIELDS:
    DISPLAY.extend(("-e", field))
ANSI = re.compile(r"\x1b\[[0-9;]*m")
LOG_LINE = re.compile(
    r"\[(\d+) [^\]]+\]\s+(\S+): (?:\[[^\]]+\]\s+)?"
    r"(?:inbound|outbound) connection (from|to) (\S+)"
)
CLOCK_MARGIN = 5_000_000
LINK_DELAY = 750_000_000


class Packet(NamedTuple):
    time: int
    frame: int
    protocol: str
    stream: str
    source: tuple
    dest: tuple
    size: int
    seq: int
    ack: int
    flags: int
    signature: str
    long_quic: bool


def guarded(path):
    if path.resolve(strict=True) != path:
        raise ValueError("Input is not the declared regular path")
    return path


def cohort(root):
    path = guarded(root / W4M_MANIFEST)
    if file_digest(path) != MANIFEST_SHA:
        raise ValueError("The C5 acceptance manifest differs from the audited snapshot")
    doc = read_json(path)
    if doc["permitted_use"] != "dev_train":
        raise ValueError("Unexpected C5 data permissions")
    grouped = defaultdict(list)
    for row in doc["tasks"]:
        if (row.get("workload_type"), row.get("workload_variant")) != ("W4", "multi_site"):
            continue
        if row.get("carrier_id") not in EXPECTED:
            continue
        if (row["campaign_id"] != "c5-workload-train" or row["region"] not in REGIONS
                or row["permitted_use"] != "dev_train" or row.get("sealed")
                or row["site_partition"] not in PARTITIONS or row["session_mode"] != "fresh"
                or not row["eligible"] or not row["pcap_retained"]
                or row.get("reused_capture") or row["condition"] not in {"top", "pure"}
                or not row.get("pair_id")):
            raise ValueError("Unexpected access or provenance in the candidate scope")
        grouped[(row["region"], row["carrier_id"], row["pair_id"])].append(row)
    candidates, counts = [], Counter()
    for (region, carrier, pair), rows in sorted(grouped.items()):
        if len(rows) == 1:
            continue
        if (len(rows) != 2 or {r["condition"] for r in rows} != {"top", "pure"}
                or len({(r["registered_domain"], r["site_fold"]) for r in rows}) != 1
                or not all(r["pair_complete"] for r in rows)):
            raise ValueError("Invalid complete W4m pair")
        candidates.extend(dict(row, pair=f"{region}/{carrier}/{pair}") for row in rows)
        counts[carrier] += 1
    if counts != EXPECTED or len({row["attempt_id"] for row in candidates}) != 1192:
        raise ValueError("The 596 candidate pairs have drifted")
    return candidates


def read_packets(path, protocol=None):
    show = DISPLAY if protocol is None else ["-Y", protocol, *DISPLAY[2:]]
    command = ["tshark", "-n", "-r", str(path), *show]
    data = subprocess.run(command, capture_output=True, text=True, check=True, timeout=90)
    packets = []
    for line in data.stdout.splitlines():
        (frame, time, length, captured, s4, d4, s6, d6, ts, tsp, tdp,
         seq, ack, flags, size, us, usp, udp_port, ulen, udp_payload, quic) = line.split("\t")
        source, dest = s4 or s6, d4 or d6
        if not source or not dest:
            continue
        if int(captured) < int(length):
            raise ValueError("A transport frame has been truncated")
        if ts and tsp and tdp and size:
            packets.append(Packet(epoch_ns(time), int(frame), "tcp", ts, (source, int(tsp)),
                                  (dest, int(tdp)), int(size), int(seq or 0), int(ack or 0),
                                  int(flags or "0", 16), "", False))
        elif us and usp and udp_port and ulen:
            digest = sha256(udp_payload.encode()).hexdigest()[:24] if udp_payload else ""
            packets.append(Packet(epoch_ns(time), int(frame), "udp", us, (source, int(usp)),
                                  (dest, int(udp_port)), max(0, int(ulen) - 8),
                                  0, 0, 0, digest, quic in {"1", "True"}))
    return sorted(packets, key=lambda packet: (packet.time, packet.frame))


def endpoint_packets(packets, peer, port, proxy=None):
    rows = []
    for packet in packets:
        if packet.source[0] == peer and packet.dest[1] == port and (not proxy or packet.dest[0] == proxy):
            rows.append((packet, 0, packet.source))
        elif packet.dest[0] == peer and packet.source[1] == port and (not proxy or packet.source[0] == proxy):
            rows.append((packet, 1, packet.dest))
    return rows


def initiator(packet, direction):
    return direction == 0 and bool(packet.flags & 2) and not bool(packet.flags & 16)


def window_payload(rows, start, end):
    intervals, anchors = defaultdict(list), {}
    generation = defaultdict(int)
    events = []
    for packet, direction, peer in rows:
        if not start <= packet.time < end:
            continue
        # The model gets a flow key based only on addresses, ports, and SYNs in this window.
        key = (packet.protocol, peer)
        if initiator(packet, direction):
            generation[key] = packet.seq
        connection = f"{packet.protocol}:{peer}:{generation[key]}"
        count = packet.size
        if count and packet.protocol == "tcp":
            seq_key = (connection, direction)
            sequence = (packet.seq + bool(packet.flags & 2)) % (2**32)
            anchor = anchors.setdefault(seq_key, sequence)
            offset = (sequence - anchor + 2**31) % (2**32) - 2**31
            count = new_bytes(intervals[seq_key], offset, offset + count)
        if count:
            events.append(Event(packet.time - start, packet.frame, direction, count, connection))
    return events


def packet_signature(packet, direction):
    if packet.protocol == "udp":
        return (direction, packet.signature, packet.size) if packet.signature else None
    if packet.size or packet.flags & 2:
        return direction, packet.seq, packet.ack, packet.flags, packet.size
    return None


def group_unique_packets(rows):
    result = defaultdict(list)
    for packet, direction, peer in rows:
        sig = packet_signature(packet, direction)
        if sig is not None:
            result[sig].append((packet, peer))
    return {sig: recorded[0] for sig, recorded in result.items() if len(recorded) == 1}


def joined_outer(outer, ingress):
    left, right = map(group_unique_packets, (outer, ingress))
    observations, pairs, times = defaultdict(list), Counter(), {0: [], 1: []}
    for sig in left.keys() & right.keys():
        packet, _ = left[sig]
        server, nat = right[sig]
        pairs[(packet.stream, server.stream, nat)] += 1
        times[sig[0]].append(server.time - packet.time)
        if packet.size:
            observations[(packet.stream, sig[0])].append(packet.time)
    for axis in observations.values():
        axis.sort()
    if not times[0] or not times[1]:
        return {}, observations, None
    lower = max(times[1]) - CLOCK_MARGIN
    upper = min(times[0]) + CLOCK_MARGIN
    clock = (lower, upper) if lower <= upper and upper - lower <= NS else None
    link = {}
    for (a, b, nat), count in pairs.items():
        if (count >= 2 and sum(x == a for x, _, _ in pairs) == 1
                and sum(y == b for _, y, _ in pairs) == 1):
            link[nat] = a
    return link, observations, clock


def parse_endpoint(value):
    try:
        ip, _, port = value.rpartition(":")
        return str(ipaddress.ip_address(ip.strip("[]"))), int(port)
    except ValueError:
        return None


def logged_routes(path):
    roles = defaultdict(lambda: {"from": set(), "to": set()})
    for line in ANSI.sub("", guarded(path).read_text(errors="replace")).splitlines():
        found = LOG_LINE.search(line)
        if not found:
            continue
        identity, module, role, endpoint = found.groups()
        if (role == "from" and module.startswith("inbound/")
                or role == "to" and module.startswith("outbound/")):
            sock = parse_endpoint(endpoint)
            if sock is not None:
                roles[identity][role].add(sock)
    return [(next(iter(row["from"])), next(iter(row["to"])))
            for row in roles.values() if len(row["from"]) == len(row["to"]) == 1]


def time_ns(value):
    return round(float(value) * NS)


def verified_pre_destinations(raw, r):
    pre = r["capture_filters"]["pre"]
    if not (match := re.fullmatch(r"tcp port (\d+)", pre)):
        return set()
    port = int(match[1])
    torrc = guarded(raw / "torrc").read_text()
    if not re.search(rf"^Socks5Proxy\s+127\.0\.0\.1:{port}\s*$", torrc, re.M):
        return set()
    with guarded(raw / "tor-control.jsonl").open() as fh:
        if not any(re.search(r"\bORCONN\s+\S+\s+CONNECTED\b",
                             json.loads(line).get("line", "")) for line in fh):
            return set()
    endpoints = set()
    for flow in r["views"]["pre"]["flows"]:
        a, b = tuple(flow["endpoint_a"]), tuple(flow["endpoint_b"])
        if flow["transport"] != "tcp" or not sum(flow.get("payload") or []):
            continue
        if a == ("127.0.0.1", port):
            endpoints.add(b)
        elif b == ("127.0.0.1", port):
            endpoints.add(a)
    return {target for inbound, target in logged_routes(raw / "client.log") if inbound in endpoints}


def target_links(raw, receipt, outer, proxy_port, protocol, paths):
    pre = verified_pre_destinations(raw, receipt)
    ingress = endpoint_packets(read_packets(paths["vps_ingress"], protocol),
                               receipt["server_start_state"]["nat_client"], proxy_port)
    mapped, witnesses, clock = joined_outer(outer, ingress)
    routes = [(peer, target) for peer, target in logged_routes(raw / "vps-connections.log")
              if peer[0] == receipt["server_start_state"]["nat_client"] and target in pre]
    targets = {target for _, target in routes}
    outgoing = defaultdict(lambda: defaultdict(list))
    for packet in read_packets(paths["vps_egress"], "tcp"):
        if packet.dest in targets:
            outgoing[packet.dest][packet.stream].append((packet, 0))
        if packet.source in targets:
            outgoing[packet.source][packet.stream].append((packet, 1))
    links = []
    for peer, target in routes:
        if peer not in mapped or len(outgoing[target]) != 1 or sum(t == target for _, t in routes) != 1:
            continue
        stream = next(iter(outgoing[target].values()))
        if not any(initiator(packet, direction) for packet, direction in stream):
            continue
        links.append((mapped[peer], stream))
    all_routed = (bool(links) and pre == targets and len(links) == len(routes)
                  and {stream for stream, _ in links} == {p.stream for p, _, _ in outer if p.size})
    return links, witnesses, clock, all_routed, len(pre), len(routes)


def target_state(proof, start, end):
    links, witnesses, bounds, all_routed, _, _ = proof
    if not bounds or not links:
        return "unresolved"
    lower, upper = bounds
    ambiguous = False
    for stream, packets in links:
        for packet, direction in packets:
            if not packet.size or packet.time < start + lower or packet.time >= end + upper:
                continue
            if not start + upper <= packet.time < end + lower:
                ambiguous = True
                continue
            if direction == 0:
                earliest = packet.time - upper - LINK_DELAY
                latest = packet.time - lower
            else:
                earliest = packet.time - upper
                latest = packet.time - lower + LINK_DELAY
            observed = witnesses.get((stream, direction), [])
            idx = bisect_left(observed, max(start, earliest))
            if idx < len(observed) and observed[idx] < min(end, latest):
                return "top_active"
            ambiguous = True
    return "top_inactive" if all_routed and not ambiguous else "unresolved"


def read_attempt(root, manifest_row, register, folds, positions):
    row = manifest_row
    attempt, carrier, region, condition = [row[k] for k in ("attempt_id", "carrier_id", "region", "condition")]
    result = dict(attempt=attempt, carrier=carrier, family=FAMILY[carrier], region=region,
                  condition=condition, pair=row["pair"], site=row["registered_domain"], fold=row["site_fold"],
                  windows={}, status="invalid")
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", attempt):
            raise ValueError("Invalid attempt ID")
        raw = root / W4M_MANIFEST.parents[2] / "regions" / region / "c5-workload-train" / "raw" / attempt
        if Path(row["raw_directory"]) != raw or guarded(raw) != raw:
            raise ValueError("Recording path differs from C5 allowlist")
        receipt_path = guarded(raw / "result.json")
        r = read_json(receipt_path)
        for k in ("attempt_id", "condition", "task_id", "pair_id", "carrier_id",
                  "region", "workload_type", "workload_variant", "session_mode", "permitted_use"):
            if r.get(k) != row[k]:
                raise ValueError(f"C5 result disagrees on {k}")
        if not r.get("eligible") or not r.get("pcap_retained"):
            raise ValueError("Recording failed acceptance")
        requests = r["http"]["requests"]
        sites = {register(urlsplit(x["url"]).hostname) for x in requests}
        if not r["http"]["application_ok"] or sites != {result["site"]} or folds[result["site"]] != result["fold"]:
            raise ValueError("Site or application receipt differs from the frozen registry")

        paths, hashes = {}, {}
        for view in VIEWS:
            p = guarded(raw / f"{view}.pcap")
            info = r["views"][view]
            if not info["parse_ok"] or (digest := file_digest(p)) != info["sha256"]:
                raise ValueError(f"{view} failed capture validation")
            paths[view], hashes[view] = p, digest
        result["view_sha256"] = hashes
        result["capture_receipt_sha256"] = file_digest(receipt_path)

        layout = re.fullmatch(r"host (\S+) and (tcp|udp) port (\d+)", r["capture_filters"]["client_outer"])
        if not layout or layout[1] != r["proxy_ip"] or (layout[2] == "udp") != (carrier == "hysteria2"):
            raise ValueError("Outer endpoint does not match the accepted stack")
        port = int(layout[3])
        outer = endpoint_packets(read_packets(paths["client_outer"], layout[2]),
                                 r["local_endpoint"], port, layout[1])
        if not outer:
            raise ValueError("No attributable outer endpoint frames")
        first, first_dir, _ = outer[0]
        start_epoch, last_epoch = first.time, outer[-1][0].time
        first_valid = (initiator(first, first_dir) if layout[2] == "tcp" else
                       first_dir == 0 and first.size > 0 and
                       r["outer_evidence"]["quic_long_headers"] > 0)
        phases = r["phases"]
        ready, request, finished, stopped = [time_ns(phases[k]) for k in
                                              ("captures_ready", "request_started",
                                               "request_finished", "captures_stopped")]
        if not ready <= request <= finished <= stopped:
            raise ValueError("Capture clock or request times are invalid")
        top = condition == "top"
        tor_start = time_ns(phases["tor_started"]) if top else None
        bootstrap = time_ns(phases["tor_bootstrapped"]) if top else None
        if top and not ready <= tor_start <= bootstrap <= request:
            raise ValueError("ToP startup and bootstrap are not resolved")
        if not top and phases.get("tor_started") is not None:
            raise ValueError("Pure receipt unexpectedly records Tor startup")
        result.update(
            status="measured", first_initiator_verified=first_valid,
            outer_span_s=(last_epoch-start_epoch)/NS, capture_span_s=(stopped-ready)/NS,
            request_start_s=(request-start_epoch)/NS, request_end_s=(finished-start_epoch)/NS,
            tor_start_s=(tor_start-start_epoch)/NS if top else None,
            bootstrap_end_s=(bootstrap-start_epoch)/NS if top else None,
        )
        proof = None
        if top:
            try:
                proof = target_links(raw, r, outer, port, layout[2], paths)
                links, _, clock, all_routed, pre_n, route_n = proof
                result.update(target_links=len(links), pre_destinations=pre_n, server_routes=route_n,
                              complete_target_linkage=all_routed, clock_width_ms=(clock[1]-clock[0])/1e6
                              if clock else None)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                result["attribution_issue"] = type(error).__name__
        else:
            result["pure_generation_verified"] = True
        beginnings = {}
        for p, d, _ in outer:
            if initiator(p, d) or layout[2] == "udp" and d == 0:
                beginnings.setdefault(p.stream, p.time)
        for phase, seconds in zip(PHASE, positions, strict=True):
            start = start_epoch + seconds * NS
            end = start + 10 * NS
            events = window_payload(outer, start, end)
            captured = end <= min(stopped, last_epoch)
            startup_compatible = first_valid if phase == "E" else start >= max(
                request, bootstrap if top else request
            )
            verified = captured and startup_compatible and bool(events)
            y = target_state(proof, start, end) if proof and captured else "unresolved"
            if not top and captured:
                y = "pure_verified"
            x = byte_and_timing_features(events)["timing"]
            if len(x) != len(FEATURES) or not np.isfinite(x).all():
                raise ValueError("The established feature definition changed")
            result["windows"][phase] = dict(
                covered=captured, valid=verified, phase_verified=startup_compatible,
                begins_after_app_start=start >= request,
                request_overlap_s=max(0, min(finished, end)-max(start, request))/NS,
                startup_overlap_s=max(0, min(request, end)-max(start, start_epoch))/NS,
                tor_bootstrap_overlap_s=max(0, min(bootstrap, end)-max(start, tor_start))/NS if top else 0,
                observed_connection_starts=sum(start <= x < end for x in beginnings.values()),
                event_count=len(events), up_events=sum(e.direction == 0 for e in events),
                payload_bytes=sum(event.payload for event in events),
                connection_count=len({event.connection for event in events}),
                target_state=y, features=x.tolist() if verified else None,
            )
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        result["status"] = "invalid"
        result["error"] = f"{type(error).__name__}: {error}"
    return result


def summarize(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["pair"]].append(row)
    for mates in grouped.values():
        common = all(r["status"] == "measured" and all(r["windows"][p]["valid"] for p in PHASE)
                     for r in mates)
        witnessed = common and all(
            r["windows"][p]["target_state"] == ("top_active" if r["condition"] == "top" else "pure_verified")
            for r in mates for p in PHASE
        )
        for r in mates:
            r["common"] = common
            r["witnessed"] = witnessed
    cells = {}
    for carrier in EXPECTED:
        cell = [r for r in rows if r["carrier"] == carrier]
        common, witnessed = ([r for r in cell if r[tag]] for tag in ("common", "witnessed"))
        by_fold = lambda seq: [len({r["pair"] for r in seq if r["fold"] == f}) for f in range(5)]
        fold_sites = lambda seq: [len({r["site"] for r in seq if r["fold"] == f}) for f in range(5)]
        cells[carrier] = dict(
            pairs=len(cell)//2, common=len(common)//2, witnessed=len(witnessed)//2,
            common_by_fold=by_fold(common), witnessed_by_fold=by_fold(witnessed),
            common_sites_by_fold=fold_sites(common), witnessed_sites_by_fold=fold_sites(witnessed),
            invalid=dict(Counter(r.get("error", "unknown") for r in cell if r["status"] != "measured")),
            target_links=Counter(str(r.get("target_links", -1)) for r in cell if r["condition"] == "top"),
            top_clock_resolved=sum(r.get("clock_width_ms") is not None for r in cell if r["condition"] == "top"),
            windows={},
        )
        for condition in ("pure", "top"):
            mates = [r for r in cell if r["condition"] == condition]
            for p in PHASE:
                w = [r["windows"].get(p, {}) for r in mates]
                sizes = {
                    k: np.quantile([t[k] for t in w if t.get("valid")], [.1, .5, .9]).tolist()
                    for k in ("event_count", "payload_bytes", "connection_count", "request_overlap_s")
                    if any(t.get("valid") for t in w)
                }
                cells[carrier]["windows"][f"{condition}/{p}"] = dict(
                    valid=sum(bool(t.get("valid")) for t in w),
                    covered=sum(bool(t.get("covered")) for t in w),
                    phase_verified=sum(bool(t.get("phase_verified")) for t in w),
                    includes_bootstrap=sum(t.get("tor_bootstrap_overlap_s", 0) > 0 for t in w),
                    includes_connection_start=sum(t.get("observed_connection_starts", 0) > 0 for t in w),
                    both_directions=sum(0 < t.get("up_events", 0) < t.get("event_count", 0) for t in w),
                    targets=dict(Counter(t.get("target_state", "unresolved") for t in w)),
                    p10_p50_p90=sizes,
                )
    return cells


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--output", type=Path)
    p.add_argument("--positions", nargs=3, type=int, default=(0, 30, 50))
    p.add_argument("--workers", type=int, default=12)
    p.add_argument("--smoke", action="store_true")
    args = p.parse_args()
    started = utc_now()
    positions = tuple(args.positions)
    if positions[0] != 0 or any(b < a + 10 for a, b in zip(positions, positions[1:])):
        p.error("Windows must be nonoverlapping ten-second intervals with E at zero")
    if not args.smoke and args.output is None:
        p.error("--output is required for full preflight")
    candidates = cohort(args.root)
    if args.smoke:
        keys = {next(row["pair"] for row in candidates if row["carrier_id"] == carrier)
                for carrier in EXPECTED}
        candidates = [row for row in candidates if row["pair"] in keys]
    register = registered_site_lookup(args.root)
    folds, _ = frozen_sites(args.root, register)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(lambda r: read_attempt(args.root, r, register, folds, positions), candidates))
    cells = summarize(rows)
    if args.smoke:
        for row in rows:
            print(json.dumps({k: row[k] for k in ("carrier", "condition", "status")}
                             | {"why": row.get("error", row.get("attribution_issue")),
                                "links": row.get("target_links"),
                                "pre": row.get("pre_destinations"),
                                "server": row.get("server_routes"), "clock_ms": row.get("clock_width_ms"),
                                "windows": {p: [v["valid"], v["target_state"]] for p, v in row["windows"].items()}}))
        return
    ledger = args.output / "window-audit.jsonl.gz"
    write_records(ledger, rows)
    metadata = dict(
        status="coverage_preflight_complete", started_utc=started, finished_utc=utc_now(),
        candidates=len(rows), positions=dict(zip(PHASE, positions, strict=True)), window_s=10,
        ledger_sha256=file_digest(ledger), feature_names=list(FEATURES), cells=cells,
        source_sha256=file_digest(Path(__file__)),
        input_sha256={str(path): file_digest(args.root / path)
                      for path in (W4M_MANIFEST, FOLD_SOURCE, PSL, SITE_CODE)},
        tshark=subprocess.check_output(["tshark", "-v"], text=True).splitlines()[0],
    )
    write_json(args.output / "preflight.json", metadata)
    print(json.dumps({k: {f: v[f] for f in ("pairs", "common", "witnessed")}
                      for k, v in cells.items()}, sort_keys=True))


if __name__ == "__main__":
    main()
