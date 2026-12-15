"""Construct the fixed W4m client_outer observation from accepted captures."""

from collections import Counter, defaultdict
from hashlib import sha256
import ipaddress
import json
from pathlib import Path
import re
import subprocess
from typing import NamedTuple
from urllib.parse import urlsplit

from paper3_carrier_stage1_audit import TCP_FIELDS, registered_site_lookup
from paper3_carrier_stage3_c4 import new_bytes


CAPTURE_ROOT = Path("Tor_crawl/data/recapture-v3")
CAMPAIGN = "c5-workload-train"
MANIFEST = Path(CAMPAIGN) / "metadata/accepted_capture_manifest.json"
ACCEPTED_COUNTS = {
    ("ss", "pure"): 100, ("ss", "top"): 100,
    ("trojan", "pure"): 100, ("trojan", "top"): 100,
    ("vmess", "pure"): 100, ("vmess", "top"): 99,
    ("vless", "pure"): 98, ("vless", "top"): 99,
}
CARRIERS = tuple(dict.fromkeys(carrier for carrier, _ in ACCEPTED_COUNTS))
NS = 1_000_000_000
WINDOWS = {"main": (10 * NS, 40 * NS), "offset": (15 * NS, 45 * NS)}
IDLE_GAP = NS // 2
FIELDS = ("frame.number", *TCP_FIELDS)
TSHARK_FIELDS = ["-Y", "tcp", "-T", "fields", "-E", "occurrence=f"]
for field in FIELDS:
    TSHARK_FIELDS.extend(("-e", field))


class Event(NamedTuple):
    time: int
    frame: int
    direction: int
    payload: int
    connection: str


def file_digest(path):
    hashed = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hashed.update(block)
    return hashed.hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def read_recording_manifest(root):
    root = root / CAPTURE_ROOT
    path = root / MANIFEST
    if path.resolve(strict=True) != path:
        raise ValueError("The accepted C5 manifest must resolve to its declared path")
    content = path.read_bytes()
    manifest = json.loads(content)
    if manifest["permitted_use"] != "dev_train":
        raise ValueError("The accepted C5 manifest is not development data")

    rows, folds, attempts = [], {}, set()
    for row in manifest["tasks"]:
        if (row.get("workload_type") != "W4" or row.get("workload_variant") != "multi_site"
                or row.get("carrier_id") not in CARRIERS):
            continue
        attempt, region = row["attempt_id"], row["region"]
        site = row["registered_domain"].lower().rstrip(".")
        fold = row["site_fold"]
        if (row["campaign_id"] != CAMPAIGN or row["permitted_use"] != "dev_train" or row.get("sealed")
                or row["site_partition"] not in {"train", "cal", "calibration", "dev_v3"}
                or row["eligible"] is not True or row["pcap_retained"] is not True
                or row["condition"] not in {"pure", "top"} or not row["pair_id"]):
            raise ValueError(f"Unapproved row in the fixed W4m selection: {attempt}")
        if (region not in {"chicago", "tokyo", "singapore"} or attempt in attempts
                or not re.fullmatch(r"[A-Za-z0-9_.-]+", attempt) or attempt in {".", ".."}):
            raise ValueError(f"Ambiguous recording identity: {attempt}")
        if (not site or type(fold) is not int or fold not in range(5)
                or folds.setdefault(site, fold) != fold):
            raise ValueError(f"Invalid frozen site fold: {attempt}")
        raw = root / "regions" / region / CAMPAIGN / "raw" / attempt
        if Path(row["raw_directory"]) != raw:
            raise ValueError(f"Unexpected raw path in the C5 selection: {attempt}")
        attempts.add(attempt)
        rows.append(dict(row, registered_domain=site))

    counts = Counter((row["carrier_id"], row["condition"]) for row in rows)
    if counts != ACCEPTED_COUNTS:
        raise ValueError(f"C5 W4m count differs from the fixed 796 candidates: {counts}")
    return sorted(rows, key=lambda row: row["attempt_id"]), folds, sha256(content).hexdigest()


def epoch_ns(value):
    whole, separator, fraction = value.partition(".")
    if not whole.isdigit() or (separator and (not fraction.isdigit() or len(fraction) > 9)):
        raise ValueError("Invalid capture epoch")
    return int(whole) * NS + int(fraction.ljust(9, "0"))


def decode_payload(lines, client_ip, proxy_ip, proxy_port):
    """Order endpoint frames by capture epoch and frame number, then deduplicate."""
    packets = []
    for line in lines:
        frame, ts, length, captured, src4, dst4, src6, dst6, stream, sp, dp, seq, size, syn, _ = line.split("\t")
        src, dst = src4 or src6, dst4 or dst6
        if src == client_ip and (dst, dp) == (proxy_ip, proxy_port):
            direction = 0
        elif dst == client_ip and (src, sp) == (proxy_ip, proxy_port):
            direction = 1
        else:
            continue
        if int(captured) < int(length) or not stream or not size:
            raise ValueError("Invalid or truncated endpoint TCP frame")
        count = int(size)
        sequence = int(seq) + int(syn == "1") if count else 0
        packets.append((epoch_ns(ts), int(frame), direction, count, stream, sequence))

    if not packets:
        raise ValueError("No attributable endpoint TCP frames")
    packets.sort()
    first, last = packets[0][0], packets[-1][0]
    intervals, anchors = defaultdict(list), {}
    events = []
    for time, frame, direction, count, connection, sequence in packets:
        if not count:
            continue
        key = connection, direction
        anchor = anchors.setdefault(key, sequence)
        start = (sequence - anchor + 2**31) % 2**32 - 2**31
        added = new_bytes(intervals[key], start, start + count)
        if added:
            events.append(Event(time - first, frame, direction, added, connection))
    return events, last - first


def window_events(events, capture_span):
    windows, coverage = {}, {}
    for name, (start, end) in WINDOWS.items():
        inside = [event for event in events if start <= event.time < end]
        windows[name] = inside
        coverage[name] = {
            "covered": capture_span >= end, "events": len(inside),
            "up_bytes": sum(event.payload for event in inside if event.direction == 0),
            "down_bytes": sum(event.payload for event in inside if event.direction == 1),
            "connections": len({event.connection for event in inside}),
        }
    return windows, coverage


def extract_attempt(row, site_lookup, folds):
    ledger = {key: row[key] for key in ("attempt_id", "pair_id", "region", "condition", "site_fold", "carrier_id")}
    ledger["registered_site"] = row["registered_domain"]
    raw = Path(row["raw_directory"])
    windows = {}
    try:
        receipt_path = raw / "result.json"
        if receipt_path.resolve(strict=True) != receipt_path:
            raise ValueError("Unexpected C5 result path")
        result = read_json(receipt_path)
        ledger["result_sha256"] = file_digest(receipt_path)
        if (any(result.get(key) != row[key] for key in ("attempt_id", "task_id", "condition", "pair_id"))
                or result.get("eligible") is not True or result.get("pcap_retained") is not True):
            raise ValueError("C5 result disagrees with the accepted recording")

        # Application logs validate the site and development fold, independent of the clock origin.
        requests = (result.get("http") or {}).get("requests") or []
        sites = {site_lookup(urlsplit(request.get("url") or "").hostname) for request in requests}
        if len(sites) != 1 or not sites <= folds.keys():
            raise ValueError("Actual W4m request site is ambiguous or outside the development registry")
        site = next(iter(sites))
        ledger.update(site=site, site_fold=folds[site], session_mode=result.get("session_mode"),
                      tor_started=(result.get("phases") or {}).get("tor_started") is not None)

        pcap = raw / "client_outer.pcap"
        if pcap.resolve(strict=True) != pcap:
            raise ValueError("Unexpected C5 PCAP path")
        expected = ((result.get("views") or {}).get("client_outer") or {}).get("sha256")
        actual = file_digest(pcap)
        if not expected or actual != expected:
            raise ValueError("C5 client_outer SHA-256 disagrees with its capture receipt")
        ledger["pcap_sha256"] = actual
        client_ip = str(ipaddress.ip_address(result["local_endpoint"]))
        proxy_ip = str(ipaddress.ip_address(result["proxy_ip"]))
        capture_filter = (result.get("capture_filters") or {}).get("client_outer") or ""
        matched = re.fullmatch(r"host (\S+) and tcp port (\d+)", capture_filter)
        if not matched or matched[1] != proxy_ip:
            raise ValueError("C5 client_outer filter differs from the recorded proxy endpoint")

        decoded = subprocess.run(["tshark", "-n", "-r", str(pcap), *TSHARK_FIELDS],
                                 check=True, capture_output=True, text=True, timeout=180)
        events, capture_span = decode_payload(decoded.stdout.splitlines(), client_ip, proxy_ip, matched[2])
        windows, coverage = window_events(events, capture_span)
        ledger.update(capture_span_ns=capture_span, coverage=coverage, status="eligible")
        if not all(value["covered"] and value["events"] for value in coverage.values()):
            ledger["status"] = "window_coverage"
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        ledger.update(status="input_error", error=f"{type(error).__name__}: {error}")
    return {"ledger": ledger, "windows": windows}


def validated_pairs(attempts):
    by_pair = defaultdict(list)
    for attempt in attempts:
        by_pair[attempt["ledger"]["pair_id"]].append(attempt)
    kept = []
    for pair in by_pair.values():
        rows = [attempt["ledger"] for attempt in pair]
        if len(rows) != 2 or {row["condition"] for row in rows} != {"pure", "top"}:
            reason = "missing_class_mate"
        elif not all(row["status"] == "eligible" for row in rows):
            reason = "mate_or_self_ineligible"
        elif len({(row["site"], row["site_fold"], row["region"], row["carrier_id"]) for row in rows}) != 1:
            reason = "pair_identity_mismatch"
        else:
            reason = "included"
            kept.extend(pair)
        for row in rows:
            row["pair_status"] = reason
    return sorted(kept, key=lambda attempt: attempt["ledger"]["attempt_id"])


def idle_groups(events):
    groups = []
    for event in events:
        if not groups or event.time - groups[-1][-1].time > IDLE_GAP:
            groups.append([])
        groups[-1].append(event)
    return groups
