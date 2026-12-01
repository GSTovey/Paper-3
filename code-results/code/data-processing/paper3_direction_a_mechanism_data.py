"""Audit eligible C1 visits and reuse the frozen Direction A feature extractor."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from paper3_a1_stage_data import endpoint_packets, guarded, read_packets, time_ns, window_payload
from paper3_budgeted_transfer_data import LABELS, REGIONS, V3, read_json, records, utc_now, write_json, write_records
from paper3_carrier_stage1_audit import PSL, SITE_CODE, registered_site_lookup
from paper3_direction_a_features import build_features
from paper3_w4m_structure_events import file_digest


CONFIGURATIONS = (
    ("anytls-pad-default", "anytls-pad-off"),
    ("anytls-pad-default", "anytls-pad-shift"),
    ("hy2-base", "hy2-salamander"),
    ("hy2-base", "hy2-cc-alt"),
)
ARMS = tuple(dict.fromkeys(arm for pair in CONFIGURATIONS for arm in pair))
ARM_REGISTRY = V3 / "registry/arm_registry_v3.json"
ARM_ACCEPTANCE = V3 / "reports/c1_intervention_acceptance.json"
SITE_REGISTRY = V3 / "registry/c1_sites.json"
LEGACY = V3 / "c1-intervention/formal"
HISTORICAL_WS1 = Path("paper3/data/results/diagnostics/paper3-workstreams-20261111/ws1_scores_physical_fixed3.jsonl")
FOLD_SEED = 20261201
VIEWS = ("client_outer", "pre", "vps_ingress", "vps_egress")


def randomized_site_folds(sites):
    ordered = sorted(sites, key=lambda s: sha256(f"{FOLD_SEED}/{s}".encode()).digest())
    return {site: i % 5 for i, site in enumerate(ordered)}


def role_filtered_outer(outer, metadata, protocol):
    observed = {}
    for packet, direction, peer in outer:
        observed.setdefault(packet.stream, packet.time)
    if protocol == "tcp":
        if metadata.get("anytls_session_reuse", {}).get("warmup_to_target") is not False:
            raise ValueError("AnyTLS warmup and target separation was not confirmed")
        cutoff = time_ns(metadata["phases"]["warmup_closed"])
        if not time_ns(metadata["phases"]["captures_ready"]) <= cutoff <= time_ns(metadata["phases"]["request_started"]):
            raise ValueError("Invalid AnyTLS warmup close time")
        selected = {stream for stream, first in observed.items() if first >= cutoff}
    else:
        selected = set(observed)
    recorded = {key for key, evidence in metadata["outer_evidence"]["connections"].items()
                if evidence["connection_role"] == "target_lifetime"}
    if {f"{protocol}:{s}" for s in selected} != recorded:
        raise ValueError("Replayed outer connection roles differ from the accepted capture")
    return [triple for triple in outer if triple[0].stream in selected], len(observed) - len(selected)


def source_recording(root, accepted, details, legacy_registry, resolve_site):
    attempt, arm, region = (accepted[k] for k in ("attempt_id", "carrier_id", "region"))
    if (arm not in ARMS or region not in REGIONS or not re.fullmatch(r"[A-Za-z0-9_.-]+", attempt)
            or accepted["site_partition"] != "train" or accepted["workload_type"] != "W1"
            or accepted["session_mode"] != "fresh" or accepted["condition"] not in LABELS):
        raise ValueError("Unexpected C1 accepted identity or permission")
    fields = ("attempt_id", "carrier_id", "region", "condition", "domain", "pair_id",
              "session_mode", "site_partition", "task_id", "workload_type")
    if (any(accepted[k] != details[k] for k in fields) or details["campaign_id"] != "c1"
            or details["arm_id"] != arm or details.get("sealed") or details.get("permitted_use") not in (None, "dev_train")
            or not details["eligible"] or not details["pcap_retained"]):
        raise ValueError(f"Accepted row and C1 attempt disagree: {attempt}")

    declared = root / V3 / "regions" / region / "c1-intervention/raw" / attempt
    adopted = bool(details.get("legacy_adopted"))
    original = root / LEGACY / "raw" / attempt if adopted else declared
    if (Path(accepted["raw_directory"]) != declared or Path(details["raw_directory"]) != declared
            or declared.resolve(strict=True) != original):
        raise ValueError(f"C1 path differs from the accepted provenance: {attempt}")
    if adopted:
        if (region != "chicago" or not legacy_registry
                or Path(legacy_registry["source"]) != root / LEGACY / "metadata/attempts.jsonl"
                or Path(details["legacy_result_path"]) != original / "result.json"):
            raise ValueError(f"Undeclared legacy adoption: {attempt}")

    receipt_path = guarded(original / "result.json")
    receipt = read_json(receipt_path)
    fields_in_receipt = ("attempt_id", "carrier_id", "arm_id", "condition", "domain",
                         "session_mode", "site_partition", "workload_type", "repeat")
    if (any(details[k] != receipt[k] for k in fields_in_receipt) or receipt.get("region") != (None if adopted else region)
            or receipt["campaign_id"] != "c1" or not receipt["eligible"] or not receipt["pcap_retained"]
            or receipt.get("sealed") or receipt.get("permitted_use") not in (None, "dev_train")):
        raise ValueError(f"Raw result does not match the accepted C1 metadata: {attempt}")
    for key in ("task_id", "pair_id"):
        expected = accepted[key].removeprefix("chicago-") if adopted else accepted[key]
        if receipt[key] != expected:
            raise ValueError(f"C1 original {key} was not matched: {attempt}")
    protocol = "tcp" if arm.startswith("anytls") else "udp"
    capture = re.fullmatch(r"host (\S+) and (tcp|udp) port (\d+)", receipt["capture_filters"]["client_outer"])
    if not capture or capture[2] != protocol:
        raise ValueError(f"C1 outer transport is inconsistent: {attempt}")
    if not receipt["http"]["application_ok"]:
        raise ValueError(f"C1 accepted task lacks application success: {attempt}")
    actual = resolve_site(urlsplit(receipt["http"]["url"]).hostname)
    scheduled = resolve_site(accepted["domain"])
    if not actual or not scheduled:
        raise ValueError(f"C1 actual or scheduled site is unresolved: {attempt}")
    phases = receipt["phases"]
    if not phases["captures_ready"] <= phases["request_started"] < phases["request_finished"] <= phases["captures_stopped"]:
        raise ValueError(f"C1 observation times are invalid: {attempt}")
    inputs = {}
    for view in VIEWS:
        evidence = receipt["views"][view]
        path = guarded(original / f"{view}.pcap")
        if (not evidence["sha256"] or evidence["sha256"] != details["views"][view]["sha256"]
                or not evidence["parse_ok"] or path.stat().st_size <= 24
                or not receipt["quality_checks"][view] or evidence.get("kernel_drops") not in (0, None)):
            raise ValueError(f"C1 accepted view is not consistent: {attempt}/{view}")
        inputs[view] = evidence["sha256"]
    pcap = original / "client_outer.pcap"
    if file_digest(pcap) != inputs["client_outer"]:
        raise ValueError(f"C1 client_outer digest differs from acceptance: {attempt}")

    endpoint = endpoint_packets(read_packets(pcap, protocol), receipt["local_endpoint"], int(capture[3]), capture[1])
    endpoint, warmup_streams = role_filtered_outer(endpoint, receipt, protocol)
    info = dict(
        attempt=attempt, task_id=accepted["task_id"], region=region, site=actual, scheduled_site=scheduled,
        repeat=receipt["repeat"], pair=accepted["pair_id"], carrier=arm, condition=accepted["condition"],
        block=f'{region}/{scheduled}/{receipt["repeat"]}', transport=protocol, workload="W1",
        phase="full", anchor_s=None, adopted=adopted, sha256=inputs["client_outer"], warmup_streams=warmup_streams,
        capture_receipt_sha256=file_digest(receipt_path), start=receipt["start_epoch"],
        capture_span_s=phases["captures_stopped"]-phases["captures_ready"], view_count=len(inputs),
        observed_family=receipt["observable_family"], hy2_cc=receipt.get("hy2_cc"), hy2_obfs=receipt.get("hy2_obfs"),
        padding_scheme_sha256=receipt.get("padding_scheme_sha256"),
        configuration_sha256=receipt["carrier_config_sha256"],
    )
    if not endpoint:
        return info | {"status": "no_target_endpoint_frames"}
    first, last = endpoint[0][0].time, endpoint[-1][0].time + 1
    events = window_payload(endpoint, first, last)
    if {event.direction for event in events} != {0, 1}:
        return info | {"status": "no_bidirectional_target_payload"}
    return info | build_features(events, last - first, info["sha256"], "full") | {"status": "scorable"}


def paired_records(rows):
    by_pair = defaultdict(list)
    for row in rows:
        by_pair[row["pair"]].append(row)
    eligible = []
    for mates in by_pair.values():
        if len(mates) == 1:
            continue
        if len(mates) != 2 or {row["condition"] for row in mates} != set(LABELS):
            raise ValueError("Unexpected duplicate C1 class or pair")
        shared = ("block", "carrier", "site", "transport", "adopted", "configuration_sha256")
        if len({tuple(row[k] for k in shared) for row in mates}) != 1:
            raise ValueError("The two C1 visits differ on pairing conditions")
        if all(row["status"] == "scorable" for row in mates):
            eligible.extend(mates)
    sites = randomized_site_folds({r["site"] for r in eligible})
    for row in eligible:
        row["fold"] = sites[row["site"]]
    return sorted(eligible, key=lambda r: (r["carrier"], r["fold"], r["block"], r["condition"]))


def matched_blocks(rows, source, target):
    cells = defaultdict(dict)
    for r in rows:
        if r["carrier"] in (source, target):
            cells[r["block"]][r["carrier"], r["condition"]] = r
    out = []
    for block in sorted(cells):
        observed = cells[block]
        if len(observed) != 4:
            continue
        values = [observed[arm, label] for arm in (source, target) for label in ("top", "pure")]
        if len({(v["site"], v["fold"], v["region"], v["adopted"]) for v in values}) != 1:
            raise ValueError("C1 configuration block differs on site, region or adoption")
        out.append(tuple(values))
    return out


def extract(args):
    start = utc_now()
    root = args.root
    resolve_site = registered_site_lookup(root)
    registry = read_json(guarded(root / ARM_REGISTRY))
    acceptance = read_json(guarded(root / ARM_ACCEPTANCE))
    if (set(registry) != set(ARMS) or acceptance.get("all_arms_passed") is not True
            or acceptance["arm_registry_sha256"] != file_digest(root / ARM_REGISTRY)):
        raise ValueError("The accepted C1 arm registry changed")
    files = [ARM_REGISTRY, ARM_ACCEPTANCE, SITE_REGISTRY, PSL, SITE_CODE, HISTORICAL_WS1]
    candidates = []
    for region in REGIONS:
        folder = V3 / "regions" / region / "c1-intervention/metadata"
        accepted_file, audit_file = (folder / name for name in ("collection_accepted_manifest.jsonl", "attempts.jsonl"))
        files.extend((accepted_file, audit_file))
        legacy = None
        if region == "chicago":
            legacy_file = folder / "legacy_adoption.json"
            legacy = read_json(guarded(root / legacy_file))
            files.append(legacy_file)
        audit = {row["attempt_id"]: row for row in records(guarded(root / audit_file))
                 if row.get("eligible") and row.get("pcap_retained")}
        accepted = list(records(guarded(root / accepted_file)))
        if len(accepted) != len(audit) or {r["attempt_id"] for r in accepted} != audit.keys():
            raise ValueError("C1 acceptance manifest and eligible attempts are not identical")
        candidates.extend((row, audit[row["attempt_id"]], legacy) for row in accepted)
    if len(candidates) != 4317:
        raise ValueError("The C1 acceptance set differs from the historical scope")

    def one(candidate):
        accepted, details, legacy = candidate
        return source_recording(root, accepted, details, legacy, resolve_site)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        measured = list(pool.map(one, candidates))
    for field in ("task_id", "sha256"):
        if len({r[field] for r in measured}) != len(measured):
            raise ValueError("An accepted physical C1 recording would be counted twice")
    rows = paired_records(measured)
    summaries = []
    for arm in ARMS:
        observed = [r for r in measured if r["carrier"] == arm]
        kept = [r for r in rows if r["carrier"] == arm]
        summaries.append(dict(arm=arm, accepted=len(observed), paired=len(kept)//2,
                              paired_visits=len(kept), statuses=dict(Counter(r["status"] for r in observed)),
                              region_pairs={region: sum(r["region"] == region for r in kept)//2 for region in REGIONS},
                              observable_families=dict(Counter(r["observed_family"] for r in observed)),
                              configurations=sorted({r["configuration_sha256"] for r in observed})))
    comparable = []
    for left, right in CONFIGURATIONS:
        groups = matched_blocks(rows, left, right)
        comparable.append(dict(source=left, target=right, matched_blocks=len(groups),
                               sites=len({b[0]["site"] for b in groups}),
                               region_blocks=dict(Counter(b[0]["region"] for b in groups)),
                               folds=dict(Counter(b[0]["fold"] for b in groups)),
                               median_block_start_span_s=sorted(max(r["start"] for r in b)-min(r["start"] for r in b)
                                                               for b in groups)[len(groups)//2] if groups else None))
    prior = {(row["region"], row["attempt_id"]) for row in records(guarded(root / HISTORICAL_WS1))}
    identities = {(r["region"], r["attempt"]) for r in measured}
    ledger = args.output / "features.jsonl.gz"
    write_records(ledger, rows)
    retained = {r["task_id"] for r in rows}
    write_records(args.output / "exclusions.jsonl.gz", [
        {k: v for k, v in r.items() if k not in {"stats", "representations", "counts"}}
        for r in measured if r["task_id"] not in retained
    ])
    write_json(args.output / "coverage.json", dict(
        status="extracted_c1_development", accepted=len(measured), scorable=sum(r["status"] == "scorable" for r in measured),
        paired_visits=len(rows), actual_sites=len({r["site"] for r in measured}),
        scheduled_sites=len({r["scheduled_site"] for r in measured}), adopted_visits=sum(r["adopted"] for r in measured),
        previously_scored_ws1=len(prior & identities), all_recorded_views=sum(r["view_count"] == 4 for r in measured),
        warmup_excluded_visits=sum(r["warmup_streams"] > 0 for r in measured),
        data_sha256=file_digest(ledger), source_sha256=file_digest(Path(__file__)),
        input_sha256={str(f): file_digest(root / f) for f in files}, arms=summaries, comparisons=comparable,
        started_utc=start, finished_utc=utc_now(), tshark=subprocess.check_output(["tshark","-v"], text=True).splitlines()[0],
    ))
    print("C1 accepted", len(measured), "paired visits", len(rows), "matched", [x["matched_blocks"] for x in comparable], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    extract(parser.parse_args())


if __name__ == "__main__":
    main()
