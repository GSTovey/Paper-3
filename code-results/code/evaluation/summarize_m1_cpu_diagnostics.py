"""Return compact G2/G3 tables while preserving their original run receipts."""

import argparse
from collections import defaultdict
import csv
import gzip
import json
from pathlib import Path

import numpy as np

from paper3_frozen_checkpoint import FrozenDevelopment
from paper3_m0_prime_data import read_json, sha256, write_json
from run_m1_protocol import write_csv
from run_target_recalibration import cases


def g2(data, run, root):
    complete = read_json(root / "complete.json")
    if read_json(root / "protocol.json")["method"] != "M0-prime":
        return
    if (root / "c2_comparison.csv").exists():
        return
    grouping = complete["c2_grouping"]
    cache, output = {}, []
    def baseline(row):
        context, seed = row["context"], int(row["seed"])
        key = (context, seed, row["target"], row["cohort"])
        if key not in cache:
            plan, _, _, tests = data.split(context)
            matching = [assess for cohort, target, _, assess in cases(data, plan, tests)
                        if target == row["target"] and cohort == row["cohort"]]
            if len(matching) != 1:
                raise ValueError("C2 case does not match its frozen target evaluation set")
            ids = [i for uid in matching[0] for i in data.flows_by_attempt[uid]]
            with np.load(run / "primary" / context / "scores.npz") as scores:
                lookup = dict(zip(scores["index"].tolist(), scores[f"C0:{seed}"].tolist()))
                cutoff = float(scores[f"C0:{seed}:full_source"])
            values = np.asarray([lookup[i] for i in ids])
            top = np.asarray([data.flows[i]["condition"] == "top" for i in ids])
            alert = np.isfinite(values) & (values >= cutoff)
            negative, positive = int((~top).sum()), int(top.sum())
            fp, tp = int((alert & ~top).sum()), int((alert & top).sum())
            cache[key] = dict(c0_full_source_fp=fp, c0_full_source_tp=tp,
                              c0_full_source_negative=negative, c0_full_source_positive=positive,
                              c0_full_source_fpr=fp / negative if negative else None,
                              c0_full_source_recall=tp / positive if positive else None)
        return cache[key]
    with (root / "recalibration_metrics.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["grouping"] != grouping or row["nmin"] != "500":
                continue
            row = dict(row, comparison="C2 versus C0 full_source on the identical G2 evaluation candidates",
                       count_summary="median across 200 mixtures; exact integer counts are retained in the remote per-repetition traces")
            if row["status"] == "evaluated":
                base = baseline(row)
                if int(row["negative"]) != base["c0_full_source_negative"] or int(row["positive"]) != base["c0_full_source_positive"]:
                    raise ValueError("C2 and C0 denominators differ")
                row.update(base)
                row["c2_fpr_delta_full_source"] = float(row["fpr"]) - base["c0_full_source_fpr"] if base["c0_full_source_fpr"] is not None else None
                row["c2_recall_delta_full_source"] = float(row["recall"]) - base["c0_full_source_recall"] if base["c0_full_source_recall"] is not None else None
            output.append(row)
    write_csv(root / "c2_comparison.csv", output)
    write_json(root / "comparison_receipt.json", dict(status="complete", rows=len(output),
               recalibration_sha256=sha256(root / "recalibration_metrics.csv"),
               c2_comparison_sha256=sha256(root / "c2_comparison.csv"),
               source_sha256=sha256(Path(__file__)), model="C0 M0-prime", baseline_threshold="full_source",
               sealed_inputs_used=False))
    print("G2_C2_COMPARISON_COMPLETE", len(output), flush=True)


def g3(root):
    if (root / "main_session_metrics.csv").exists():
        return
    def is_main(row):
        return row.get("workload", "C4") == "C4" and row.get("visit_start") == "7" and row.get("budget") == "256" and row.get("policy") == "start_reset"
    with (root / "rq2_metrics.csv").open(encoding="utf-8", newline="") as handle:
        main = [row for row in csv.DictReader(handle) if is_main(row)]
    for unit in ("session", "flow"):
        write_csv(root / f"main_{unit}_metrics.csv", [row for row in main if row["unit"] == unit])
    with (root / "limited_recall.csv").open(encoding="utf-8", newline="") as handle:
        curve = [row for row in csv.DictReader(handle) if is_main(row)]
    write_csv(root / "main_limited_recall.csv", curve)
    with gzip.open(root / "session_delays.csv.gz", "rt", encoding="utf-8", newline="") as incoming:
        reader = csv.DictReader(incoming)
        with gzip.open(root / "main_session_delays.csv.gz", "wt", encoding="utf-8", newline="") as outgoing:
            writer = csv.DictWriter(outgoing, fieldnames=reader.fieldnames)
            writer.writeheader()
            writer.writerows(row for row in reader if is_main(row))
    print("G3_MAIN_TABLES_COMPLETE", root.name, len(main), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--run", required=True, type=Path)
    args = parser.parse_args()
    diagnostic = args.run.parent.parent / "diagnostics"
    data = None
    for suffix in ("g2-m0-prime", "g2-m1"):
        root = diagnostic / (args.run.name + "-" + suffix)
        if (root / "complete.json").exists():
            data = data or FrozenDevelopment(args.base)
            g2(data, args.run, root)
    for suffix in ("g3-r1-m0-prime", "g3-m1"):
        root = diagnostic / (args.run.name + "-" + suffix)
        if (root / "complete.json").exists():
            g3(root)
