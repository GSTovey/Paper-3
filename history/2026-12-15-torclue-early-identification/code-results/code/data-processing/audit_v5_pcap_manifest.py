#!/usr/bin/env python3
"""Audit the existing V5 PCAP manifest without changing it or training models."""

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
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    frame = pd.read_parquet(args.manifest)
    required = {"sample_id", "source_pcap", "pcap_path_audit", "bag_id", "label_scope", "semantic_family", "split_group", "split"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")

    target = frame.loc[frame["source_pcap"].astype(str).str.contains("Tor_proxy_family", regex=False)].copy()
    parts = target["source_pcap"].astype(str).str.split("/", expand=True)
    target["group"] = parts[2]
    target["wrapper"] = parts[3]
    target["site"] = parts[4]
    target["file"] = parts[5]
    target["pair_key"] = target["wrapper"] + "/" + target["site"] + "/" + target["file"]

    top = target.loc[target["group"].eq("Tor_over_Proxy")].set_index("pair_key")
    pure = target.loc[target["group"].eq("Pure_Proxy")].set_index("pair_key")
    common = top.index.intersection(pure.index)
    same_split_group = int((top.loc[common, "split_group"].to_numpy() == pure.loc[common, "split_group"].to_numpy()).sum())
    same_split = int((top.loc[common, "split"].to_numpy() == pure.loc[common, "split"].to_numpy()).sum())
    split_overlap = int(target.groupby("split_group")["split"].nunique().gt(1).sum())

    summary = {
        "manifest": str(args.manifest),
        "manifest_sha256": sha256(args.manifest),
        "manifest_rows": int(len(frame)),
        "sample_id_unique": int(frame["sample_id"].nunique()),
        "source_pcap_unique": int(frame["source_pcap"].nunique()),
        "bag_id_unique": int(frame["bag_id"].nunique()),
        "tor_proxy_family_rows": int(len(target)),
        "tor_over_proxy_rows": int((target["group"] == "Tor_over_Proxy").sum()),
        "pure_proxy_rows": int((target["group"] == "Pure_Proxy").sum()),
        "traffic_pairs_rows": int((target["group"] == "Traffic_Pairs").sum()),
        "label_scope_counts": {str(k): int(v) for k, v in target["label_scope"].value_counts(dropna=False).items()},
        "family_counts": {str(k): int(v) for k, v in target["semantic_family"].value_counts(dropna=False).items()},
        "split_counts": {str(k): int(v) for k, v in target["split"].value_counts(dropna=False).items()},
        "split_group_split_overlap": split_overlap,
        "top_pure_common_path_keys": int(len(common)),
        "top_pure_common_same_split_group": same_split_group,
        "top_pure_common_same_split": same_split,
        "flow_label_status": "campaign_or_pcap_scope_only",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
