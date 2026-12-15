#!/usr/bin/env python3
"""Audit whether the TorVerse paired PCAP assets support Paper 3 replay."""

from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

import pandas as pd


def tshark_events(pcap: Path, tshark: str) -> list[dict[str, object]]:
    command = [
        tshark,
        "-n",
        "-r",
        str(pcap),
        "-Y",
        "tcp",
        "-T",
        "fields",
        "-E",
        "separator=\t",
        "-E",
        "quote=n",
        "-e",
        "frame.time_epoch",
        "-e",
        "ip.src",
        "-e",
        "ip.dst",
        "-e",
        "ipv6.src",
        "-e",
        "ipv6.dst",
        "-e",
        "tcp.srcport",
        "-e",
        "tcp.dstport",
        "-e",
        "tcp.len",
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    events: list[dict[str, object]] = []
    for line in result.stdout.splitlines():
        fields = line.split("\t")
        if len(fields) != 8:
            continue
        try:
            timestamp = float(fields[0])
            src = fields[1] or fields[3]
            dst = fields[2] or fields[4]
            src_port = fields[5]
            dst_port = fields[6]
            payload_len = int(fields[7] or 0)
        except (TypeError, ValueError):
            continue
        if not src or not dst or not src_port or not dst_port:
            continue
        events.append(
            {
                "timestamp": timestamp,
                "src": src,
                "dst": dst,
                "src_port": src_port,
                "dst_port": dst_port,
                "payload_len": payload_len,
            }
        )
    return events


def summarize(row: pd.Series, pcap: Path, events: list[dict[str, object]]) -> dict[str, object]:
    start = float(row["window_start"])
    window_events = [event for event in events if start <= float(event["timestamp"]) < start + 30.0]
    tuples = {
        (event["src"], event["src_port"], event["dst"], event["dst_port"])
        for event in window_events
    }
    flow_path = Path(str(row["flow_path_audit"]))
    return {
        "sample_id": row["sample_id"],
        "pair_id": row["pair_id"],
        "wrapper_family": row["wrapper_family"],
        "semantic_background": row["semantic_background"],
        "y_true": int(row["y_true"]),
        "source_pcap": row["source_pcap"],
        "pcap": str(pcap),
        "pcap_exists": pcap.exists(),
        "flow_path_audit": str(flow_path),
        "flow_path_exists": flow_path.exists(),
        "window_start": start,
        "window_event_count": len(window_events),
        "window_payload_event_count": sum(int(event["payload_len"]) > 0 for event in window_events),
        "window_tuple_count": len(tuples),
        "window_first_timestamp": min((float(event["timestamp"]) for event in window_events), default=None),
        "window_last_timestamp": max((float(event["timestamp"]) for event in window_events), default=None),
        "pcap_event_count": len(events),
        "pcap_payload_event_count": sum(int(event["payload_len"]) > 0 for event in events),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--wrapper", default="ss")
    parser.add_argument("--max-pairs", type=int, default=30)
    parser.add_argument("--tshark", default="tshark")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)

    metadata = pd.read_parquet(args.metadata)
    paired = metadata.loc[
        (metadata["wrapper_family"] == args.wrapper)
        & metadata["pair_id"].astype(str).ne("")
        & metadata["semantic_background"].isin(["tor_positive", "tor_like"])
    ].copy()
    pair_ids = sorted(paired["pair_id"].unique())[: args.max_pairs]
    selected = paired[paired["pair_id"].isin(pair_ids)].sort_values(["pair_id", "y_true"])

    rows: list[dict[str, object]] = []
    failures: list[dict[str, str]] = []
    for row in selected.itertuples(index=False):
        row_series = pd.Series(row._asdict())
        pcap = args.raw_root / str(row_series["source_pcap"])
        try:
            events = tshark_events(pcap, args.tshark) if pcap.exists() else []
            rows.append(summarize(row_series, pcap, events))
        except Exception as exc:
            failures.append({"sample_id": str(row_series["sample_id"]), "error": repr(exc)})

    audit = pd.DataFrame(rows)
    audit.to_csv(args.output / "pcap_pair_audit.csv", index=False)
    pair_check = (
        audit.groupby("pair_id", dropna=False)
        .agg(rows=("sample_id", "size"), labels=("y_true", lambda values: ",".join(map(str, sorted(values)))))
        .reset_index()
    )
    pair_check.to_csv(args.output / "pair_balance_audit.csv", index=False)
    summary = {
        "metadata": str(args.metadata),
        "raw_root": str(args.raw_root),
        "wrapper": args.wrapper,
        "requested_pairs": int(len(pair_ids)),
        "selected_rows": int(len(selected)),
        "audited_rows": int(len(audit)),
        "tshark_failures": failures,
        "pair_row_counts": Counter(audit["pair_id"].tolist()).most_common() if not audit.empty else [],
        "label_counts": Counter(audit["semantic_background"].tolist()) if not audit.empty else {},
        "pcap_exists_count": int(audit["pcap_exists"].sum()) if not audit.empty else 0,
        "flow_path_exists_count": int(audit["flow_path_exists"].sum()) if not audit.empty else 0,
        "nonempty_window_count": int((audit["window_event_count"] > 0).sum()) if not audit.empty else 0,
        "nonempty_payload_window_count": int((audit["window_payload_event_count"] > 0).sum()) if not audit.empty else 0,
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
