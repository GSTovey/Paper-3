"""Summarize capture drift and collection failures without unsealing C6."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

import numpy as np

from paper3_m0_prime_data import (
    REGIONS, V3, added_metadata, extract, read_json, register_sites, rows, sha256, write_json,
)


ANCHORS = V3 / "c5-workload-train/metadata/accepted_anchor_manifest.json"
C5 = V3 / "c5-workload-train/metadata/accepted_capture_manifest.json"


def group_anchor(row):
    configuration = row["endpoint_configuration"]
    return (row["region"], row["wrapper"], row["condition"], row["registered_domain"],
            configuration["outer_filter"])


def measure(row):
    copy = dict(row, permitted_use="diagnostic_only")
    phases = copy["phases"]
    copy.update(observer_start_epoch=phases.get("request_started"),
                observer_end_epoch=phases.get("request_finished"))
    if "proxy_port" not in copy:
        capture_filter = copy["endpoint_configuration"]["outer_filter"] or ""
        endpoint = re.search(r"\bhost\s+(\S+).+\bport\s+(\d+)\b", capture_filter)
        if endpoint is None:
            return [], 0
        copy.update(proxy_ip=endpoint[1], proxy_port=int(endpoint[2]), local_endpoint="192.168.34.15")
    candidates, modeled, _ = extract(copy)
    return [shape for _, _, _, shape in modeled], len(candidates)


def distributions(tasks, measurements):
    values = [shape for task in tasks for shape in measurements[task["attempt_uid"]][0]]
    candidates = sum(measurements[task["attempt_uid"]][1] for task in tasks)
    output = dict(attempts=len(tasks), attributed_connections=len(values),
                  candidate_connections=candidates,
                  attribution_coverage=len(values) / candidates if candidates else None)
    for direction in ("up", "down"):
        output[direction] = {}
        for field in ("events", "span_seconds", "median_frame_length"):
            observed = [shape[direction][field] for shape in values if shape[direction][field] is not None]
            output[direction][field] = np.quantile(observed, [.1, .5, .9]).tolist() if observed else None
    return output


def anchor_audit(snapshot):
    canonical, protected, folds, _ = register_sites()
    accepted = [row for row in read_json(ANCHORS)["tasks"] if row["anchor_phase"] == "before"]
    if len(accepted) != 240:
        raise ValueError("Expected 240 accepted pre-collection anchors")
    anchors = [added_metadata(row, canonical, protected, folds) for row in accepted]
    allowed = [row for row in anchors if not row.get("exclusion")]
    keys = {group_anchor(row) for row in allowed}
    core = [row for row in rows(snapshot / "task_manifest.jsonl")
            if row["campaign_id"] == "d1-formal-20261104" and group_anchor(row) in keys]
    core_keys = {group_anchor(row) for row in core}
    overlap = [row for row in allowed if group_anchor(row) in core_keys]
    with ThreadPoolExecutor(max_workers=8) as pool:
        selected = core + overlap
        measurements = dict(zip((row["attempt_uid"] for row in selected), pool.map(measure, selected)))
    same_config = defaultdict(set)
    for row in core:
        value = row["endpoint_configuration"]["server_config_sha256"]
        if value:
            same_config[group_anchor(row)].add(value)
    matched_config_anchors = [row for row in overlap if
                              row["endpoint_configuration"]["server_config_sha256"]
                              in same_config[group_anchor(row)]]
    config_keys = {(group_anchor(row), row["endpoint_configuration"]["server_config_sha256"])
                   for row in matched_config_anchors}
    matched_config_core = [row for row in core
                           if (group_anchor(row), row["endpoint_configuration"]["server_config_sha256"])
                           in config_keys]
    by_condition = []
    for wrapper in ("ss", "trojan"):
        for label in ("pure", "top"):
            def subset(values):
                return [row for row in values if row["wrapper"] == wrapper and row["condition"] == label]

            by_condition.append(dict(
                carrier=wrapper, condition=label,
                anchor_listener_match=distributions(subset(overlap), measurements),
                core_listener_match=distributions(subset(core), measurements),
                anchor_identical_server_hash=distributions(subset(matched_config_anchors), measurements),
                core_identical_server_hash=distributions(subset(matched_config_core), measurements)))
    return dict(
        accepted_by_region=dict(Counter(row["region"] for row in accepted)),
        eligible_after_protected_site_exclusion=len(allowed),
        comparable_region="chicago", same_listener_groups=len(core_keys),
        identical_server_hash_groups=len(config_keys),
        anchor_listener_match=len(overlap), core_listener_match=len(core),
        exact_hash_anchor_matches=len(matched_config_anchors),
        exact_hash_core_matches=len(matched_config_core),
        quantiles=[0.1, 0.5, 0.9], distribution_by_carrier_condition=by_condition)


def failure_audit():
    accepted_c5 = {row["task_id"]: row for row in read_json(C5)["tasks"]}
    stats, last_failure_status = defaultdict(Counter), defaultdict(Counter)
    concentration = defaultdict(lambda: defaultdict(Counter))
    input_hashes = {str(C5): sha256(C5), str(ANCHORS): sha256(ANCHORS)}
    for region in REGIONS:
        for job, kinds in (("c5-workload-train", {"W2", "W4"}), ("c6-heldout-workload", {"W6", "W7"})):
            folder = V3 / "regions" / region / job / "metadata"
            schedule_path, attempts_path = folder / "schedule.json", folder / "attempts.jsonl"
            schedule = {row["task_id"]: row for row in read_json(schedule_path)
                        if row["workload_type"] in kinds}
            input_hashes.update({str(path): sha256(path) for path in (schedule_path, attempts_path)})
            journals = defaultdict(list)
            for row in rows(attempts_path):
                ident = row["task_id"]
                if ident in schedule:
                    journals[ident].append({
                        key: row.get(key) for key in ("status", "eligible", "pcap_retained", "end_epoch",
                                                      "destination_id", "registered_domain")
                    })
            for ident, task in schedule.items():
                records = sorted(journals[ident], key=lambda row: row.get("end_epoch") or 0)
                if job == "c5-workload-train":
                    accepted = accepted_c5.get(ident)
                else:
                    accepted = next((row for row in reversed(records)
                                     if row["eligible"] and row["pcap_retained"]), None)
                outcome = "accepted" if accepted else "failed" if records else "no_attempt"
                key = (task["workload_type"], task["carrier_id"], region, task["condition"])
                stats[key].update(scheduled=1, attempts=len(records))
                stats[key][outcome] += 1
                if outcome == "failed":
                    reason = records[-1]["status"]
                    reason = reason if reason in {"http_unsuccessful", "capture_or_transport_failed",
                                                  "not_eligible", "eligible_task"} else "other"
                    last_failure_status[key][reason or "other"] += 1
                if task["condition"] == "top" and task["workload_type"] in {"W4", "W7"}:
                    identity = accepted or (records[-1] if records else {}) or task
                    site = (identity.get("registered_domain") or identity.get("destination_id")
                            or task["registered_domain"])
                    for partition in (region, "all_regions"):
                        site_stats = concentration[task["workload_type"], partition][site]
                        site_stats["scheduled"] += 1
                        site_stats[outcome] += 1
    counts = [
        dict(workload=key[0], carrier_id=key[1], region=key[2], condition=key[3],
             scheduled=value["scheduled"], attempts=value["attempts"],
             accepted=value["accepted"], failed=value["failed"], no_attempt=value["no_attempt"],
             final_failure_status=dict(last_failure_status[key]))
        for key, value in sorted(stats.items())
    ]
    aggregated = []
    for (workload, region), sites in sorted(concentration.items()):
        ordered = sorted(sites.values(), key=lambda value: (-value["failed"], value["scheduled"]))
        failures = sum(value["failed"] for value in ordered)
        ranked = [dict(failed=value["failed"], scheduled=value["scheduled"],
                       failure_rate=value["failed"] / value["scheduled"])
                  for value in ordered if value["failed"]][:5]
        aggregated.append(dict(workload=workload, region=region, final_failures=failures,
                               scheduled=sum(value["scheduled"] for value in ordered),
                               sites_with_failures=sum(value["failed"] > 0 for value in ordered),
                               top_1_share=ranked[0]["failed"] / failures if failures else None,
                               top_5_share=sum(value["failed"] for value in ranked) / failures if failures else None,
                               ranked_site_counts_no_identity=ranked))
    return dict(by_workload_carrier_region_label=counts, top_site_concentration=aggregated,
                c6_source="schedule and application acceptance journals only; no endpoint or per-attempt output",
                c6_journal_accepted={workload: sum(row["accepted"] for row in counts if row["workload"] == workload)
                                     for workload in ("W6", "W7")},
                c6_expected_accepted={"W6": 1185, "W7": 1168}, c6_pcap_read=False,
                c6_sealed_manifest_read=False, input_sha256=input_hashes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    failure = failure_audit()
    anchors = anchor_audit(args.run / "snapshot")
    write_json(args.run / "capture_qa.json", dict(status="complete", failure_structure=failure, anchors=anchors))
    print("M0PRIME_CAPTURE_QA", "matched_anchors", anchors["anchor_listener_match"],
          "matched_core", anchors["core_listener_match"],
          "c6_journal_counts", failure["c6_journal_accepted"], flush=True)


if __name__ == "__main__":
    main()
