#!/usr/bin/env python3
"""Bind permitted fresh-run pairs and extract existing full client_outer features."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import ipaddress
from itertools import combinations
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

import numpy as np

from paper3_carrier_stage1_audit import CORE, PSL, SITE_CODE, registered_site_lookup
from paper3_structure_feasibility import byte_and_timing_features
from paper3_w4m_structure_events import TSHARK_FIELDS, decode_payload, file_digest


V3 = Path("Tor_crawl/data/recapture-v3")
CORE_JOB = "d1-formal-20261104"
W1_JOB = "c2-pure-w1"
W2_JOB = "c2-w2-site-coverage"
W4M_JOB = "c5-workload-train"
W1_MANIFEST = Path("paper3/data/results/main-experiments/paper3-m0-20261112/task_manifest.jsonl")
W2_MANIFEST = V3 / W2_JOB / "metadata/accepted_w2_cohort.json"
W4M_MANIFEST = V3 / W4M_JOB / "metadata/accepted_capture_manifest.json"
FOLD_SOURCE = V3 / W4M_JOB / "registry/development_sites.json"
PARTITIONS = {"train", "cal", "calibration", "dev_v3"}
REGIONS = ("chicago", "tokyo", "singapore")
CARRIERS = ("ss", "trojan", "vmess", "vless")
LABELS = {"pure": 0, "top": 1}
FEATURES = (
    "log_up_bytes", "log_down_bytes", "log_up_events", "log_down_events",
    "log_connections", "up_log_size_mean", "up_log_size_std", "down_log_size_mean",
    "down_log_size_std", "up_log_gap_ms_mean", "up_log_gap_ms_std",
    "down_log_gap_ms_mean", "down_log_gap_ms_std",
)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    return json.loads(path.read_bytes())


def write_json(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")


def records(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        yield from map(json.loads, handle)


def write_records(path, rows):
    with path.open("xb") as handle, gzip.GzipFile(filename="", fileobj=handle, mode="wb", mtime=0) as compressed:
        for row in rows:
            compressed.write((json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n").encode())


def manifest_rows(root):
    for row in records(root / W1_MANIFEST):
        if row["campaign_id"] in {CORE_JOB, W1_JOB} and row["workload_type"] == "W1":
            yield "W1", row
    for workload, path, job, variant in (
        ("W2", W2_MANIFEST, W2_JOB, ("W2", "default")),
        ("W4m", W4M_MANIFEST, W4M_JOB, ("W4", "multi_site")),
    ):
        source = read_json(root / path)
        if source["permitted_use"] != "dev_train":
            raise ValueError(f"Unapproved manifest: {path}")
        for row in source["tasks"]:
            if row["campaign_id"] == job and (row["workload_type"], row["workload_variant"]) == variant:
                yield workload, row


def frozen_sites(root, register):
    folds, excluded = {}, []
    for row in read_json(root / FOLD_SOURCE)["sites"]:
        site = row["registered_domain"]
        fold = row["site_fold"]
        if (not site or type(fold) is not int or fold not in range(5)
                or row["site_partition"] not in PARTITIONS or site in folds or site in excluded):
            raise ValueError("Invalid development fold registry")
        if register(site) != site:
            excluded.append(site)
            continue
        folds[site] = fold
    return folds, excluded


def scoped_attempt(root, workload, row, register, folds):
    job, region, attempt, label = (row[k] for k in ("campaign_id", "region", "attempt_id", "condition"))
    carrier = row["carrier_id"]
    cell = "/".join((region, carrier, workload, job))
    audit = dict(cell=cell, attempt=attempt, label=label)
    if (row.get("sealed") or row.get("site_partition") not in PARTITIONS
            or row.get("permitted_use") != ("development" if workload == "W1" else "dev_train")
            or row.get("session_mode") != "fresh" or label not in LABELS):
        return dict(audit, status="not_fresh_development")
    raw = Path(row["raw_directory"])
    reused = bool(row.get("reused_capture"))
    source_job = "c2-workload-stress" if reused and workload == "W2" else job
    if (not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", attempt)
            or (reused and workload != "W2") or (job == CORE_JOB and region != "chicago")):
        raise ValueError("Invalid allowed recording identity")
    campaign = root / CORE if job == CORE_JOB else root / V3 / "regions" / region / source_job
    expected = campaign / "raw" / attempt
    if raw != expected or raw.resolve(strict=True) != raw:
        raise ValueError(f"File outside allowed capture root: {attempt}")
    receipt, pcap = raw / "result.json", raw / "client_outer.pcap"
    if receipt.resolve(strict=True) != receipt or pcap.resolve(strict=True) != pcap:
        raise ValueError(f"Linked recording input: {attempt}")
    receipt_data = receipt.read_bytes()
    data = json.loads(receipt_data)
    expected_task = row["source_task_id"] if reused else row["task_id"]
    if ((data.get("attempt_id"), data.get("task_id"), data.get("condition"), data.get("wrapper"))
            != (attempt, expected_task, label, carrier)):
        raise ValueError(f"Manifest and recording identities differ: {attempt}")
    if job != CORE_JOB and ((data.get("region"), data.get("campaign_id"), data.get("workload_type"),
                             data.get("session_mode"), data.get("carrier_id"))
                            != (region, source_job, "W4" if workload == "W4m" else workload, "fresh", carrier)):
        raise ValueError(f"Manifest and acquisition conditions differ: {attempt}")
    pair = data.get("pair_id") if workload == "W1" else row.get("pair_id")
    if workload != "W1" and (not pair or (not reused and pair != data.get("pair_id"))):
        raise ValueError(f"Manifest and recording pair differ: {attempt}")
    audit["pair"] = f"{cell}/{pair}" if pair else None

    http, view = data.get("http") or {}, (data.get("views") or {}).get("client_outer") or {}
    urls = [request.get("url") for request in http.get("requests", [])] if workload == "W4m" else [http.get("url")]
    actual_sites = {register(urlsplit(url or "").hostname) for url in urls}
    if len(actual_sites) != 1 or not actual_sites <= folds.keys():
        return dict(audit, status="site_outside_frozen_development_or_ambiguous")
    site = next(iter(actual_sites))
    if workload != "W1" and (row["registered_domain"], row["site_fold"]) != (site, folds[site]):
        return dict(audit, status="actual_site_or_fold_differs_from_acceptance")
    if (data.get("eligible") is not True or (job != CORE_JOB and data.get("pcap_retained") is not True)
            or view.get("parse_ok") is not True or not (data.get("quality_checks") or {}).get("client_outer")
            or not view.get("sha256") or pcap.stat().st_size <= 24):
        return dict(audit, status="outer_acceptance_missing")

    endpoint = (data.get("capture_filters") or {}).get("client_outer") or ""
    match = re.fullmatch(r"host (\S+) and (?:tcp )?port (\d+)", endpoint)
    if not match or match[1] != data.get("proxy_ip", match[1]):
        return dict(audit, status="outer_tcp_endpoint_unverified")
    local = data.get("local_endpoint")
    if job == CORE_JOB and not local:
        # Legacy receipts record the TCP endpoints without a separate local-IP field.
        proxy = [match[1], int(match[2])]
        peers = {b[0] for flow in view.get("flows", [])
                 for a, b in ((flow["endpoint_a"], flow["endpoint_b"]),
                              (flow["endpoint_b"], flow["endpoint_a"]))
                 if a == proxy and flow["transport"] == "tcp"}
        if len(peers) == 1:
            local = peers.pop()
    if not local:
        return dict(audit, status="outer_local_endpoint_missing")
    phases = data.get("phases") or {}
    for key in ("captures_ready", "captures_stopped"):
        if not isinstance(phases.get(key), (float, int)):
            return dict(audit, status="capture_clock_missing")
    span = phases["captures_stopped"] - phases["captures_ready"]
    if span <= 0:
        return dict(audit, status="capture_clock_invalid")

    return dict(audit, status="eligible", site=site, fold=folds[site], pcap=str(pcap),
                sha256=view["sha256"], receipt_sha256=sha256(receipt_data).hexdigest(),
                local_ip=str(ipaddress.ip_address(local)), outer_ip=match[1], outer_port=match[2],
                capture_span_s=span, session_mode="fresh", source_job=source_job, reused=reused)


def retain_pairs(rows):
    grouped = defaultdict(list)
    for row in rows:
        if row.get("pair"):
            grouped[row["pair"]].append(row)
        else:
            row["pair_status"] = "missing_pair_identity"
    for mates in grouped.values():
        if len(mates) != 2 or {row["label"] for row in mates} != set(LABELS):
            status = "not_one_run_per_class"
        elif any(row["status"] != "eligible" for row in mates):
            status = "mate_or_self_ineligible"
        elif len({(row["site"], row["fold"], row["outer_ip"], row["outer_port"], row["source_job"])
                  for row in mates}) != 1:
            status = "pair_conditions_differ"
        else:
            status = "included"
        for row in mates:
            row["pair_status"] = status
    paired = [row for row in rows if row["pair_status"] == "included"]
    if any(len({row[key] for row in paired}) != len(paired) for key in ("attempt", "pcap", "sha256")):
        raise ValueError("A selected physical capture would be counted twice")
    return paired


def fold_counts(rows, key):
    return [len({row[key] for row in rows if row["fold"] == f}) for f in range(5)]


def summarize(candidates, paired):
    cells, pairs_by_cell = defaultdict(list), defaultdict(list)
    for row in candidates:
        cells[row["cell"]].append(row)
    for row in paired:
        pairs_by_cell[row["cell"]].append(row)
    cell_counts = {}
    for cell, selected in sorted(cells.items()):
        valid = pairs_by_cell[cell]
        cell_counts[cell] = dict(
            candidates=dict(Counter(row["label"] for row in selected)),
            statuses=dict(Counter(row["status"] for row in selected)),
            pair_statuses=dict(Counter(row["pair_status"] for row in selected)),
            pairs_by_fold=fold_counts(valid, "pair"), sites_by_fold=fold_counts(valid, "site"),
            reused_pairs=len({row["pair"] for row in valid if row["reused"]}),
            endpoint_configurations=len({(row["outer_ip"], row["outer_port"]) for row in valid}),
        )
    overlaps = []
    for left, right in combinations(sorted(pairs_by_cell), 2):
        if left.split("/")[0] != right.split("/")[0]:
            continue
        a, b = pairs_by_cell[left], pairs_by_cell[right]
        a_configs = {(row["site"], row["outer_ip"], row["outer_port"]) for row in a}
        b_configs = {(row["site"], row["outer_ip"], row["outer_port"]) for row in b}
        common = {key[0] for key in a_configs} & {key[0] for key in b_configs}
        ma, mb = ([row for row in side if row["site"] in common] for side in (a, b))
        overlaps.append(dict(left=left, right=right, shared_sites_by_fold=fold_counts(ma, "site"),
                             left_pairs_by_fold=fold_counts(ma, "pair"), right_pairs_by_fold=fold_counts(mb, "pair"),
                             same_endpoint_shared_sites=len({key[0] for key in a_configs & b_configs})))
    return cell_counts, overlaps


def scope(root, output, workers):
    started = utc_now()
    register = registered_site_lookup(root)
    folds, excluded_sites = frozen_sites(root, register)
    candidates = [(workload, row) for workload, row in manifest_rows(root)
                  if row["carrier_id"] in CARRIERS and row["region"] in REGIONS]
    def verify(item):
        workload, row = item
        try:
            return scoped_attempt(root, workload, row, register, folds)
        except (OSError, ValueError, KeyError, TypeError) as error:
            cell = "/".join((row["region"], row["carrier_id"], workload, row["campaign_id"]))
            return dict(cell=cell, attempt=row["attempt_id"], label=row["condition"],
                        status="metadata_error", reason=f"{type(error).__name__}: {error}")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        measured = list(pool.map(verify, candidates))
    included = retain_pairs(measured)
    cells, overlap = summarize(measured, included)
    ledger = output / "allowed-pairs.jsonl.gz"
    write_records(ledger, included)
    write_records(output / "scope-exclusions.jsonl.gz", [row for row in measured if row["pair_status"] != "included"])
    write_json(output / "scope-summary.json", dict(
        started_utc=started, finished_utc=utc_now(), total_candidates=len(measured),
        total_eligible_attempts=sum(row["status"] == "eligible" for row in measured),
        total_pairs=len(included) // 2, frozen_registry_sites=len(folds),
        frozen_registry_noncanonical_entries=excluded_sites,
        input_sha256={str(path): file_digest(root / path) for path in
                      (W1_MANIFEST, W2_MANIFEST, W4M_MANIFEST, FOLD_SOURCE, PSL, SITE_CODE)},
        source_sha256=file_digest(Path(__file__)), allowed_pairs_sha256=file_digest(ledger),
        cells=cells, overlaps=overlap,
    ))


def extract_run(row):
    pcap = Path(row["pcap"])
    result = {key: row[key] for key in ("cell", "attempt", "pair", "site", "fold", "label",
                                       "sha256", "capture_span_s", "session_mode", "reused")}
    if pcap.resolve(strict=True) != pcap or file_digest(pcap) != row["sha256"]:
        raise ValueError(f"client_outer digest mismatch: {row['attempt']}")
    cmd = ["tshark", "-n", "-r", str(pcap), *TSHARK_FIELDS]
    decoded = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=180)
    try:
        events, span = decode_payload(decoded.stdout.splitlines(), row["local_ip"], row["outer_ip"], row["outer_port"])
    except ValueError as error:
        return dict(result, status="outer_decode_rejected", reason=str(error))
    if {event.direction for event in events} != {0, 1}:
        return dict(result, status="no_bidirectional_payload", outer_span_s=span / 1e9)
    x = byte_and_timing_features(events)["timing"]
    if x.shape != (len(FEATURES),) or not np.isfinite(x).all():
        raise ValueError(f"Invalid feature row: {row['attempt']}")
    return dict(result, status="eligible", outer_span_s=span / 1e9, features=x.tolist())


def features(scope_path, output, workers, cells):
    started = utc_now()
    scope_sha = file_digest(scope_path)
    rows = [row for row in records(scope_path) if row["cell"] in cells]
    if {row["cell"] for row in rows} != cells:
        raise ValueError("An extraction cell has no eligible pairs")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        measured = list(pool.map(extract_run, rows))
    good_pairs = {pair for pair, n in Counter(row["pair"] for row in measured if row["status"] == "eligible").items() if n == 2}
    eligible = [row for row in measured if row["pair"] in good_pairs]
    path = output / "features.jsonl.gz"
    write_records(path, eligible)
    write_records(output / "feature-exclusions.jsonl.gz", [row for row in measured if row["pair"] not in good_pairs])
    cells_out = {}
    for cell in sorted(cells):
        candidates = [row for row in measured if row["cell"] == cell]
        accepted = [row for row in eligible if row["cell"] == cell]
        durations = {}
        for name in ("capture_span_s", "outer_span_s"):
            durations[name] = {label: np.quantile([row[name] for row in accepted if row["label"] == label],
                                                  [.1, .5, .9]).tolist()
                               for label in LABELS} if accepted else {}
        cells_out[cell] = dict(candidates=len(candidates), statuses=dict(Counter(r["status"] for r in candidates)),
                               pairs_by_fold=fold_counts(accepted, "pair"), sites_by_fold=fold_counts(accepted, "site"),
                               duration_seconds_p10_p50_p90=durations)
    write_json(output / "feature-summary.json", dict(
        started_utc=started, finished_utc=utc_now(), scope_sha256=scope_sha, features_sha256=file_digest(path),
        feature_names=FEATURES, cells=cells_out, included_attempts=len(eligible),
        extractor_sha256=file_digest(Path(__file__)),
        tshark=subprocess.check_output(["tshark", "-v"], text=True).splitlines()[0],
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    audit = sub.add_parser("scope")
    audit.add_argument("--root", required=True, type=Path)
    audit.add_argument("--output", required=True, type=Path)
    audit.add_argument("--workers", type=int, default=12)
    extract = sub.add_parser("features")
    extract.add_argument("--scope", required=True, type=Path)
    extract.add_argument("--output", required=True, type=Path)
    extract.add_argument("--cell", action="append", required=True)
    extract.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    if args.command == "scope":
        scope(args.root, args.output, args.workers)
    else:
        features(args.scope, args.output, args.workers, set(args.cell))


if __name__ == "__main__":
    main()
