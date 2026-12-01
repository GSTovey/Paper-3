"""Build the Direction A development ledger from explicitly approved outer captures."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

import numpy as np

from paper3_a1_stage_data import (
    EXPECTED, MANIFEST_SHA, NS, PHASE, cohort, endpoint_packets, guarded, read_packets, window_payload,
)
from paper3_budgeted_transfer_data import (
    FOLD_SOURCE, LABELS, PARTITIONS, REGIONS, V3, W4M_MANIFEST, frozen_sites, read_json,
    records, utc_now, write_json, write_records,
)
from paper3_carrier_stage1_audit import PSL, SITE_CODE, registered_site_lookup
from paper3_direction_a_features import build_features
from paper3_w4m_structure_events import file_digest


W2_JOB = "c2-w2-site-coverage"
W4M_JOB = "c5-workload-train"
W2_APPROVAL = V3 / W2_JOB / "metadata/eligible_cohort.json"
W2_POLICY = V3 / W2_JOB / "registry/execution.json"
W2_SHA = "1b9ce7fb1b2d695fae5b3d707ba681f4af9126642c425b6e630b9318d9c65567"
A1_LEDGER_SHA = "5de6dcb7b43151d64de033640e446a697fa178c2bafeb184f0c9ff86f0657952"
POSITIONS = dict(zip(PHASE, (0, 30, 50), strict=True))


def w2_manifest(root):
    path = guarded(root / W2_APPROVAL)
    if file_digest(path) != W2_SHA:
        raise ValueError("The shared W2 development allowlist differs from the audited snapshot")
    rows = [row for row in read_json(path)["tasks"] if row["carrier_id"] in EXPECTED]
    if len(rows) != 710:
        raise ValueError("The approved six-carrier W2 scope changed")
    for row in rows:
        row["pair"] = f'{row["region"]}/{row["carrier_id"]}/{row["pair_id"]}'
    return rows


def read_a1(path):
    path = guarded(path)
    if file_digest(path) != A1_LEDGER_SHA:
        raise ValueError("The A1 window ledger differs from the audited snapshot")
    rows = list(records(path))
    if len(rows) != 1192 or sum(row["common"] and row["witnessed"] for row in rows) != 1174:
        raise ValueError("The historical A1 window scope changed")
    return {row["attempt"]: row for row in rows}


def authorized_recording(root, workload, row, register, folds, archived):
    attempt, region, carrier = (row[key] for key in ("attempt_id", "region", "carrier_id"))
    task_type, variant = ("W2", "default") if workload == "W2" else ("W4", "multi_site")
    campaign = W2_JOB if workload == "W2" and carrier != "vless-reality" else W4M_JOB
    reused = row["reused_capture"]
    if (not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", attempt)
            or region not in REGIONS or row["campaign_id"] != campaign
            or (row["workload_type"], row["workload_variant"]) != (task_type, variant)
            or row["permitted_use"] != "dev_train" or row.get("sealed")
            or row["site_partition"] not in PARTITIONS or row["session_mode"] != "fresh"
            or row["condition"] not in LABELS or not row["eligible"] or not row["pair_complete"]
            or not row["pcap_retained"]):
        raise ValueError(f"Non-development or unexpected capture identity: {attempt}")
    if reused and (campaign != W2_JOB or Path(row["shared_w2_policy"]) != root / W2_POLICY
                   or not row.get("source_task_id")):
        raise ValueError(f"Capture reuse lacks an approved W2 identity: {attempt}")

    source = "c2-workload-stress" if reused else campaign
    raw = root / V3 / "regions" / region / source / "raw" / attempt
    if Path(row["raw_directory"]) != raw or guarded(raw) != raw:
        raise ValueError(f"Recording path differs from the authorized manifest: {attempt}")
    receipt = guarded(raw / "result.json").read_bytes()
    metadata = json.loads(receipt)
    receipt_sha = sha256(receipt).hexdigest()
    matched = {
        "attempt_id": attempt, "region": region, "carrier_id": carrier, "condition": row["condition"],
        "campaign_id": source, "workload_type": task_type, "session_mode": "fresh",
        "task_id": row["source_task_id"] if reused else row["task_id"],
        "permitted_use": "evaluation_only" if reused else "dev_train",
    }
    if any(metadata.get(key) != value for key, value in matched.items()):
        raise ValueError(f"Recording provenance disagrees with its approval: {attempt}")
    if not reused and (metadata["workload_variant"] != variant or metadata["pair_id"] != row["pair_id"]):
        raise ValueError(f"Recording condition differs from the manifest: {attempt}")
    if not metadata["eligible"] or not metadata["pcap_retained"] or metadata.get("sealed"):
        raise ValueError(f"Recording is not eligible for outer extraction: {attempt}")

    http = metadata["http"]
    urls = [http.get("url")] if workload == "W2" else [request.get("url") for request in http["requests"]]
    sites = {register(urlsplit(url or "").hostname) for url in urls}
    if sites != {row["registered_domain"]} or folds.get(row["registered_domain"]) != row["site_fold"]:
        raise ValueError(f"Actual site and fold do not match the approved pair: {attempt}")

    info = metadata["views"]["client_outer"]
    layout = re.fullmatch(r"host (\S+) and (tcp|udp) port (\d+)", metadata["capture_filters"]["client_outer"])
    if (not layout or layout[1] != metadata["proxy_ip"] or not info["parse_ok"]
            or not metadata["quality_checks"]["client_outer"] or not info.get("sha256")):
        raise ValueError(f"Outer observation cannot be verified: {attempt}")
    if archived is not None:
        keys = (attempt, carrier, region, row["condition"], row["pair"], row["registered_domain"], row["site_fold"])
        archived_keys = tuple(archived[key] for key in ("attempt", "carrier", "region", "condition", "pair", "site", "fold"))
        if (keys != archived_keys or receipt_sha != archived["capture_receipt_sha256"]
                or info["sha256"] != archived["view_sha256"]["client_outer"]):
            raise ValueError(f"Recording differs from the A1 freeze: {attempt}")

    pcap = guarded(raw / "client_outer.pcap")
    if file_digest(pcap) != info["sha256"]:
        raise ValueError(f"Outer capture digest mismatch: {attempt}")
    outer = endpoint_packets(read_packets(pcap, layout[2]), metadata["local_endpoint"], int(layout[3]), layout[1])
    if outer and {packet.protocol for packet, _, _ in outer} != {layout[2]}:
        raise ValueError(f"Conflicting observable transport types: {attempt}")
    observed = outer[0][0].protocol if outer else None
    return outer, observed, info["sha256"], receipt_sha, source


def extract_recording(root, workload, row, register, folds, archived):
    outer, transport, pcap_sha, receipt_sha, source = authorized_recording(root, workload, row, register, folds, archived)
    common = dict(attempt=row["attempt_id"], carrier=row["carrier_id"], region=row["region"],
                  site=row["registered_domain"], fold=row["site_fold"], condition=row["condition"],
                  pair=f'{workload}/{row["pair"]}', workload=workload, transport=transport,
                  source_campaign=source, reused=row["reused_capture"], sha256=pcap_sha,
                  capture_receipt_sha256=receipt_sha)
    observations = []
    if outer:
        first, last = outer[0][0].time, outer[-1][0].time + 1
        full = window_payload(outer, first, last)
        if {event.direction for event in full} == {0, 1}:
            observations.append(dict(common, phase="full", anchor_s=None,
                                     **build_features(full, last - first, pcap_sha, "full")))
    if archived is not None and archived["common"] and archived["witnessed"]:
        if not outer or not archived["first_initiator_verified"]:
            raise ValueError("An A1 common recording has no verified outer anchor")
        for phase, position in POSITIONS.items():
            start = first + position * NS
            end = start + 10 * NS
            events = window_payload(outer, start, end)
            measured = build_features(events, end - start, pcap_sha, phase)
            original = archived["windows"][phase]
            if (last < end or not original["valid"] or not events
                    or not np.allclose(measured["stats"], original["features"], rtol=0, atol=1e-10)):
                raise ValueError(f"A1 historical features or coverage changed: {common['attempt']}/{phase}")
            observations.append(dict(common, phase=phase, anchor_s=position, **measured))
    return common, observations


def extract(root, a1_path, output, workers):
    started = utc_now()
    register = registered_site_lookup(root)
    folds, _ = frozen_sites(root, register)
    a1 = read_a1(a1_path)
    w4m = cohort(root)
    if set(a1) != {row["attempt_id"] for row in w4m}:
        raise ValueError("A1 and the C5 development manifest disagree")
    candidates = [("W2", row, None) for row in w2_manifest(root)]
    candidates += [("W4m", row, a1[row["attempt_id"]]) for row in w4m]
    identities = defaultdict(list)
    for workload, row, _ in candidates:
        identities[workload, row["pair"]].append(row)
    if any(len(mates) != 2 or {m["condition"] for m in mates} != set(LABELS)
           or len({(m["registered_domain"], m["site_fold"]) for m in mates}) != 1
           for mates in identities.values()):
        raise ValueError("Pair metadata disagrees on sites, identities, or labels")

    def extract_one(item):
        workload, row, archived = item
        return extract_recording(root, workload, row, register, folds, archived)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        measured = list(pool.map(extract_one, candidates))
    captures = [record for record, _ in measured]
    for key in ("attempt", "sha256"):
        if len({row[key] for row in captures}) != len(captures):
            raise ValueError("Physical capture was counted twice in the approved scope")
    groups = defaultdict(list)
    for _, observations in measured:
        for row in observations:
            groups[(row["pair"], row["phase"])].append(row)
    retained = []
    for mates in groups.values():
        if len(mates) == 2 and {m["condition"] for m in mates} == set(LABELS):
            if len({(m["transport"], m["site"], m["fold"], m["region"]) for m in mates}) != 1:
                raise ValueError("Evaluation pair differs on observed transport or acquisition block")
            retained.extend(mates)
    retained.sort(key=lambda r: (r["phase"], r["carrier"], r["workload"], r["fold"], r["pair"], r["condition"]))
    windows = [r for r in retained if r["phase"] != "full"]
    if len(windows) != 1174 * 3:
        raise ValueError("Frozen A1 window observations are missing")
    available = Counter((r["workload"], r["carrier"], r["region"], r["phase"]) for r in retained)
    requested = Counter((r["workload"], r["carrier"], r["region"], "full") for r in captures)
    requested.update((r["workload"], r["carrier"], r["region"], phase)
                     for r in captures if r["workload"] == "W4m" for phase in PHASE)
    coverage = [dict(workload=w, carrier=c, region=z, phase=p, candidates=n // 2,
                     paired=available[w, c, z, p] // 2)
                for (w, c, z, p), n in sorted(requested.items())]
    ledger = output / "features.jsonl.gz"
    write_records(ledger, retained)
    write_json(output / "coverage.json", dict(
        status="extracted", started_utc=started, finished_utc=utc_now(),
        approved_recordings=len(candidates), retained_observations=len(retained),
        data_sha256=file_digest(ledger), inputs={str(p): file_digest(root / p)
                                               for p in (W2_APPROVAL, W2_POLICY, W4M_MANIFEST, FOLD_SOURCE, PSL, SITE_CODE)},
        a1_ledger_sha256=file_digest(a1_path), c5_manifest_sha256=MANIFEST_SHA,
        approved_w2_reuse=sum(r["reused"] for r in captures), coverage=coverage,
        tshark=subprocess.check_output(["tshark", "-v"], text=True).splitlines()[0],
    ))
    print(f"Extracted {len(retained)} paired observations from {len(candidates)} approved recordings", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--a1-ledger", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    extract(args.root, args.a1_ledger, args.output, args.workers)


if __name__ == "__main__":
    main()
