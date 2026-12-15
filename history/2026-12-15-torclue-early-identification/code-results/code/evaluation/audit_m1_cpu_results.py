"""Check G2/G3 denominators, frozen partitions, time curves and provenance."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
import json
import math
from pathlib import Path

from paper3_frozen_checkpoint import FrozenDevelopment
from paper3_m0_prime_data import read_json, sha256, write_json
from run_target_recalibration import cases


def close(actual, expected):
    return math.isclose(float(actual), expected, rel_tol=1e-9, abs_tol=1e-11)


def counts(row):
    n, p, fp, tp, sn, sp = (float(row[key]) for key in
                            ("negative", "positive", "fp", "tp", "scored_negative", "scored_positive"))
    assert all(value.is_integer() for value in (n, p, sn, sp))
    assert 0 <= fp <= sn <= n and 0 <= tp <= sp <= p
    if n:
        assert close(row["fpr"], fp / n)
    if p:
        assert close(row["recall"], tp / p)
    if n + p and row.get("coverage", "") != "":
        assert close(row["coverage"], (sn + sp) / (n + p))
    return n, p


def audit_sources(root, run):
    protocol = read_json(root / "protocol.json")
    for name, digest in protocol["source_sha256"].items():
        if name == "paper3_frozen_checkpoint.py":
            path = run / "source/evaluation" / name
        else:
            path = run / "cpu-source" / name
        assert sha256(path) == digest, str(path)
    assert protocol["sealed_inputs_used"] is False
    return protocol


def g2(data, run, root):
    complete = read_json(root / "complete.json")
    protocol = audit_sources(root, run)
    m1 = protocol["method"] == "M1"
    relevant = [c for c, p in data.plan.items() if p["axis"] in {"load", "carrier"}]
    eligible = [c for c in relevant if not m1 or (run / "primary" / c / "M1/selected.json").exists()]
    assert complete["contexts"] == eligible
    assert complete["skipped"] == [c for c in relevant if c not in eligible]
    denominators, split_checks = {}, 0
    for context in eligible:
        plan, _, _, evaluations = data.split(context)
        for cohort, target, reference, evaluation in cases(data, plan, evaluations):
            assert not set(reference) & set(evaluation)
            ids = [i for uid in evaluation for i in data.flows_by_attempt[uid]]
            denominators[(context, cohort, target)] = Counter(data.flows[i]["condition"] for i in ids)
            split_checks += 1
    count, statuses, fallbacks, identities = 0, Counter(), defaultdict(list), set()
    with (root / "recalibration_metrics.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            assert row["context"] in eligible and int(row["seed"]) in (42, 43, 44)
            key = tuple(row[field] for field in ("context", "seed", "cohort", "target", "grouping", "nmin",
                                                "rule", "target_fraction", "prevalence"))
            assert key not in identities
            identities.add(key)
            denominator = denominators[(row["context"], row["cohort"], row["target"])]
            assert int(row["negative"]) == denominator["pure"] and int(row["positive"]) == denominator["top"]
            assert int(row["nmin"]) in (200, 500, 1000)
            assert float(row["prevalence"]) in (.001, .005, .01, .05)
            assert float(row["target_fraction"]) in (1., .05, .2, .5)
            if row["status"] == "evaluated":
                assert int(row["repetitions"]) == 200
                counts(row)
                for field in ("fp", "tp", "fpr", "recall", "coverage", "fallback_groups", "reference_size"):
                    if row.get(field, "") != "":
                        assert float(row[field + "_low"]) <= float(row[field]) <= float(row[field + "_high"])
                fallbacks[(row["grouping"], row["nmin"])].append(float(row["fallback_groups"]))
            else:
                assert row["status"] == "insufficient_reference"
            for metric, numerator, denominator in (("source_fpr", "source_fp", "negative"),
                                                   ("source_recall", "source_tp", "positive")):
                if int(row[denominator]):
                    assert close(row[metric], int(row[numerator]) / int(row[denominator]))
            statuses[row["status"]] += 1
            count += 1
    assert count == complete["metrics"]
    return dict(status="pass", context_count=len(eligible), missing_eligible_contexts=len(complete["skipped"]),
                metric_rows=count, row_statuses=dict(statuses), disjoint_reference_evaluation_cases=split_checks,
                fallback_groups_mean={"/".join(key): sum(v) / len(v) for key, v in fallbacks.items()},
                deployment_effective=complete["deployment_effective"],
                result_sha256=sha256(root / "recalibration_metrics.csv"),
                source_sha256=protocol["source_sha256"], sealed_inputs_used=False)


def g3(data, run, root):
    complete = read_json(root / "complete.json")
    protocol = audit_sources(root, run)
    contexts = [c for c, p in data.plan.items() if p["axis"] == "site"]
    eligible = [c for c in contexts if protocol["method"] != "M1" or
                (run / "primary" / c / "M1/selected.json").exists()]
    assert complete["contexts"] == eligible and complete["skipped"] == [c for c in contexts if c not in eligible]
    sessions = [task for task in data.tasks.values() if task["workload_type"] == "C4"]
    support = Counter(task["condition"] for task in sessions)
    assert len(sessions) == 212
    denominator = {carrier: Counter(task["condition"] for task in sessions if carrier == "ALL" or task["carrier_id"] == carrier)
                   for carrier in ["ALL", *sorted({t["carrier_id"] for t in sessions})]}
    count, policies = 0, defaultdict(dict)
    with (root / "rq2_metrics.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            counts(row)
            assert row["context"] in eligible
            if row["workload"] == "C4":
                assert int(row["budget"]) in (16, 32, 64, 128, 256)
                assert int(row["visit_start"]) in (2, 4, 7, 10)
                key = tuple(row[k] for k in ("context", "seed", "visit_start", "budget", "carrier_id", "unit"))
                without_policy = {k: v for k, v in row.items() if k != "policy"}
                policies[key][row["policy"]] = without_policy
                if row["unit"] == "session":
                    d = denominator[row["carrier_id"]]
                    assert int(row["negative"]) == d["pure"] and int(row["positive"]) == d["top"]
                    hours = float(row["pure_observation_hours"])
                    if hours:
                        assert close(row["false_alerts_per_hour"], int(row["false_flow_alerts"]) / hours)
            count += 1
    assert count == complete["metrics"]
    assert all(set(values) == {"start_reset", "continuous_accumulation"} and
               values["start_reset"] == values["continuous_accumulation"] for values in policies.values())
    curves, curve_count = defaultdict(list), 0
    with (root / "limited_recall.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            d = denominator[row["carrier_id"]]
            assert int(row["positive"]) == d["top"] and 0 <= int(row["tp"]) <= d["top"]
            if d["top"]:
                assert close(row["recall"], int(row["tp"]) / d["top"])
            key = tuple(row[k] for k in ("context", "seed", "visit_start", "budget", "carrier_id", "policy"))
            curves[key].append((int(row["seconds"]), int(row["tp"])))
            curve_count += 1
    for values in curves.values():
        values.sort()
        assert [s for s, _ in values] == [5, 10, 30, 60, 120]
        assert all(left[1] <= right[1] for left, right in zip(values, values[1:]))
    delay_count = 0
    with gzip.open(root / "session_delays.csv.gz", "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["delay_seconds"] != "":
                assert 0 <= float(row["delay_seconds"]) <= float(row["exposure_seconds"])
                assert int(row["observed_events"]) == int(row["input_events"]) + 32
                assert 1 <= int(row["input_events"]) <= int(row["budget"])
                assert int(row["observed_bytes"]) > 0 and int(row["alert_flows"]) > 0
            else:
                assert int(row["alert_flows"]) == 0
            delay_count += 1
    assert delay_count == len(eligible) * 3 * 4 * 5 * 2 * 212
    return dict(status="pass", context_count=len(eligible), skipped=len(complete["skipped"]),
                metric_rows=count, monotone_limit_curves=len(curves), curve_rows=curve_count,
                delay_rows=delay_count, independent_sessions=212, session_class_support=dict(support),
                equivalent_policy_pairs=len(policies), result_sha256=sha256(root / "rq2_metrics.csv"),
                source_sha256=protocol["source_sha256"], sealed_inputs_used=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    args = parser.parse_args()
    data = FrozenDevelopment(args.run.parent / "paper3-m0-prime-20261120T083542Z")
    diagnostics = args.run.parent.parent / "diagnostics"
    results = {}
    for label, suffix, action in (("G2_M0", "g2-m0-prime", g2), ("G2_M1", "g2-m1", g2),
                                  ("G3_M0", "g3-r1-m0-prime", g3), ("G3_M1", "g3-m1", g3)):
        root = diagnostics / (args.run.name + "-" + suffix)
        assert read_json(root / "complete.json")["status"] == "complete"
        results[label] = action(data, args.run, root)
        print("CPU_RESULTS_AUDIT_PASS", label, results[label]["metric_rows"], flush=True)
    write_json(args.run / "cpu_results_audit.json", dict(
        status="pass", verified_at=datetime.now(timezone.utc).isoformat(), run_id=args.run.name,
        source_sha256=sha256(Path(__file__)), results=results, sealed_inputs_used=False))


if __name__ == "__main__":
    main()
