#!/usr/bin/env python3
"""Materialize a user-confirmed operational-scope flow manifest.

This script is intentionally explicit about the remaining limitation: labels
are inherited from the user-confirmed successful capture condition after
filtering to the paired common proxy endpoint. It does not claim independent
connection-log verification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate_csv", type=Path)
    parser.add_argument("v5_manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)

    candidates = pd.read_csv(args.candidate_csv, low_memory=False)
    v5 = pd.read_parquet(args.v5_manifest, columns=["source_pcap", "capture_id", "split_group", "split"])
    v5["source_pcap"] = v5["source_pcap"].astype(str).str.replace("\\", "/", regex=False)
    v5 = v5.drop_duplicates("source_pcap")
    # Normalize absolute raw paths to the V5 manifest form.
    candidates["source_pcap"] = candidates["pcap_path"].astype(str).str.replace(r"^.*?/Raw_Pcap/", "Raw_Pcap/", regex=True)
    merged = candidates.merge(v5, on="source_pcap", how="left", validate="many_to_one")
    if merged["split_group"].isna().any():
        raise ValueError("candidate flow has no V5 split-group mapping")
    merged["flow_label"] = merged["group"].map({"Tor_over_Proxy": 1, "Pure_Proxy": 0}).astype("int8")
    merged["flow_label_name"] = merged["group"].map({"Tor_over_Proxy": "ToP", "Pure_Proxy": "PureProxy"})
    merged["label_source"] = "user_confirmed_successful_capture_condition"
    merged["capture_success_condition"] = True
    merged["pcap_failures_saved"] = False
    merged["proxy_generation"] = "Clash_or_V2Ray_node"
    merged["target_flow_definition"] = "every_tcp_stream_to_paired_common_proxy_endpoint"
    merged["target_endpoint_evidence"] = "ToP_Pure_common_IP_port_intersection"
    merged["connection_log_available"] = False
    merged["flow_label_status"] = "user_confirmed_operational_scope_conditional"
    merged["event_order_status"] = "capture_time_order_only"
    merged["arrival_order_available"] = False
    merged["payload_status"] = merged["payload_packet_count"].gt(0).map({True: "payload_present", False: "no_payload_packets"})
    merged["candidate_manifest_sha256"] = sha256(args.candidate_csv)
    merged.to_parquet(args.output / "flow_manifest_user_confirmed_scope.parquet", index=False, compression="zstd")
    merged.to_csv(args.output / "flow_manifest_user_confirmed_scope.csv", index=False)

    overlap = int(merged.groupby("split_group")["split"].nunique().gt(1).sum())
    summary = {
        "candidate_csv": str(args.candidate_csv),
        "candidate_csv_sha256": sha256(args.candidate_csv),
        "v5_manifest": str(args.v5_manifest),
        "rows": int(len(merged)),
        "unique_candidate_ids": int(merged["candidate_id"].nunique()),
        "label_counts": {str(k): int(v) for k, v in merged["flow_label"].value_counts().items()},
        "wrapper_counts": {str(k): int(v) for k, v in merged["wrapper"].value_counts().items()},
        "payload_status_counts": {str(k): int(v) for k, v in merged["payload_status"].value_counts().items()},
        "split_group_split_overlap": overlap,
        "pairs": int(merged["pair_key"].nunique()),
        "both_conditions_per_pair": int(merged.groupby("pair_key")["condition"].nunique().eq(2).sum()),
        "connection_log_available": False,
        "flow_label_status": "user_confirmed_operational_scope_conditional",
        "event_order_status": "capture_time_order_only",
        "accepted_as_final_dataset": False,
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
