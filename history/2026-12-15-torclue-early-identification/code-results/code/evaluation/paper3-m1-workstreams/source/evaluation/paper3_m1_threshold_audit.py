"""Confirm the full-source threshold sensitivity from the frozen M0-prime metrics."""

import argparse
from collections import defaultdict
import csv
from datetime import datetime
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

from paper3_m0_prime_data import read_json, sha256, write_json


BASE_RUN = "paper3-m0-prime-20261120T083542Z"
SNAPSHOT_SHA = "ae47e79a7b90b56d58f2af28eba7e67a8c817688d09e052ece696de13da9904d"
SPLIT_SHA = "e4cfa2e1916a0e14a090639e3df5ec4b0811711d8dde393207c4478e43bb213d"
SOURCES = {"common_source": "w1_common", "all_source_pure": "full_source"}
IDENTITY = ("context", "axis", "heldout", "fold", "seed", "direction", "cohort", "workload",
            "variant", "carrier_id", "unit")
COUNTS = ("fp", "negative", "tp", "positive", "scored_negative", "scored_positive")


def evaluation_layer(axis, cohort):
    if axis == "load" and cohort in {"heldout_load", "heldout_load_fixed"}:
        return "B"
    if cohort == "heldout_site" or cohort in {"heldout_carrier_and_site",
                                              "heldout_carrier_other_site_folds",
                                              "heldout_carrier_fixed"}:
        return "A"
    if cohort == "pressure":
        return "side_effect"
    if axis == "w4_transfer":
        return "target_transfer"
    return "additional"


def checked_metrics(base):
    protocol = read_json(base / "protocol.json")
    summary = read_json(base / "summary.json")
    complete = read_json(base / "complete.json")
    metrics = base / "metrics.csv"
    digest = sha256(metrics)
    if (base.name != BASE_RUN or summary["run_id"] != BASE_RUN
            or complete["status"] != "complete" or protocol["context_count"] != 144
            or protocol["snapshot_sha256"] != SNAPSHOT_SHA or protocol["split_plan_sha256"] != SPLIT_SHA
            or sha256(base / "split_plan.json") != SPLIT_SHA
            or sha256(base / "summary.json") != complete["summary_sha256"]
            or digest != summary["result_hashes"]["metrics.csv"]):
        raise ValueError("The M0-prime protocol, split plan, or metrics do not match the frozen run")
    return metrics, digest


def paired_rows(base, path):
    grouped = defaultdict(dict)
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if (row["arm"] == "m0_prime_full" and row["view"] == "base"
                    and row["method"] == "bce_gru" and row["threshold_source"] in SOURCES
                    and row["unit"] in {"flow", "visit"}
                    and evaluation_layer(row["axis"], row["cohort"]) == "A"):
                key = tuple(row[field] for field in IDENTITY)
                source = SOURCES[row["threshold_source"]]
                if source in grouped[key]:
                    raise ValueError(f"Duplicate threshold result: {key} / {source}")
                grouped[key][source] = row
    if not grouped:
        raise ValueError("The frozen metrics contain no layer A records")
    same_calibration = {}
    for key, alternatives in sorted(grouped.items()):
        original = alternatives["w1_common"]
        pooled = alternatives.get("full_source")
        if pooled is None:
            context = original["context"]
            if context not in same_calibration:
                fit = read_json(base / "contexts" / context / "split.json")["training"]["m0_prime_full"]
                same_calibration[context] = fit["calibration"] == fit["expanded_calibration"]
            if not same_calibration[context]:
                raise ValueError(f"Missing full-source sensitivity for {key}")
            pooled = original
        for field in ("negative", "positive", "scored_negative", "scored_positive"):
            if original[field] != pooled[field]:
                raise ValueError(f"Unequal denominator for {key}: {field}")
        yield dict(zip(IDENTITY, key),
                   **{f"{source}_{field}": row[field]
                      for source, row in (("w1_common", original), ("full_source", pooled))
                      for field in (*COUNTS, "coverage", "fpr", "recall", "threshold", "calibration_pure")})


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[(row["unit"], row["direction"], row["workload"], row["variant"],
                row["carrier_id"], row["axis"], row["cohort"])].append(row)
    dimensions = ("unit", "direction", "workload", "variant", "carrier_id", "axis", "cohort")
    cells = []
    for key, group in sorted(groups.items()):
        means = {}
        for name in SOURCES.values():
            for metric in ("fpr", "recall"):
                values = [float(row[f"{name}_{metric}"]) for row in group if row[f"{name}_{metric}"]]
                means[f"{name}_{metric}"] = mean(values) if values else None
        cells.append(dict(zip(dimensions, key), specifications=len(group), **means))
    aggregate = []
    for unit in ("flow", "visit"):
        for direction in ("up", "down"):
            relevant = [row for row in cells if row["unit"] == unit and row["direction"] == direction
                        and row["carrier_id"] != "ALL"]
            record = dict(unit=unit, direction=direction, environment_strata=len(relevant))
            for source in SOURCES.values():
                for metric in ("fpr", "recall"):
                    field = f"{source}_{metric}"
                    values = [row[field] for row in relevant if row[field] is not None]
                    record[field] = mean(values) if values else None
                field = f"{source}_fpr"
                record[f"{source}_worst"] = max(
                    (row for row in relevant if row[field] is not None),
                    key=lambda row: row[field], default=None)
            aggregate.append(record)
    return cells, aggregate


def write_csv(path, rows):
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def audit(base, out):
    metrics, digest = checked_metrics(base)
    paired = list(paired_rows(base, metrics))
    cells, aggregate = summarize(paired)
    write_csv(out / "threshold_sensitivity_paired.csv", paired)
    write_csv(out / "threshold_sensitivity_by_environment.csv", cells)
    receipt = dict(
        status="complete", finished_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        base_run=BASE_RUN, metrics_path=str(metrics), metrics_sha256=digest,
        snapshot_sha256=SNAPSHOT_SHA, split_plan_sha256=SPLIT_SHA, pairs=len(paired),
        primary_threshold="full_source", sensitivity_threshold="w1_common",
        layer_a="Held-out carrier or site in a trained workload; W4 variants reported separately",
        aggregation="Mean across repeated model specifications within each environment stratum, then across strata",
        aggregate=aggregate,
    )
    write_json(out / "threshold_sensitivity.json", receipt)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    audit(args.base, args.out)
