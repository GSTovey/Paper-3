"""Audit counts and explicitly report layers with no eligible checkpoint."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path

from paper3_m0_prime_data import read_json, sha256, write_json
from paper3_m1_threshold_audit import evaluation_layer


def main(run):
    def invalid(value):
        raise ValueError("Nonstandard summary JSON: " + value)
    summary = json.loads((run / "summary.json").read_text(encoding="utf-8"), parse_constant=invalid)
    complete = read_json(run / "complete.json")
    for name, digest in complete["outputs_sha256"].items():
        assert sha256(run / name) == digest, name
    base = run.parent / "paper3-m0-prime-20261120T083542Z"
    plan = read_json(base / "split_plan.json")
    assert len(plan) == summary["contexts_per_phase"] == 144
    coverage, totals = [], {}
    for method, phase in (("M1", "primary"), ("C1", "primary"), ("M1-rel", "relative")):
        available = {}
        for item in plan:
            path = run / phase / item["context"]
            assert read_json(path / "complete.json")["status"] == "complete"
            choice = read_json(path / method / "selection.json")
            selected = (path / method / "selected.json").is_file()
            assert selected == (choice["status"] == "selected")
            available[item["context"]] = selected
        totals[method] = dict(selected=sum(available.values()), no_eligible_weight=144-sum(available.values()))
        assert totals[method] == summary["selections"][method]
        for layer in ("A", "B", "side_effect", "target_transfer", "additional"):
            for direction in ("up", "down"):
                required = [p["context"] for p in plan if p["direction"] == direction and
                            any(evaluation_layer(p["axis"], cohort) == layer for cohort in p["tests"])]
                eligible = [c for c in required if available[c]]
                missing = [c for c in required if not available[c]]
                status = ("not_in_protocol" if not required else "no_eligible_model" if not eligible else
                          "partially_eligible" if missing else "all_eligible")
                coverage.append(dict(method=method, phase=phase, layer=layer, direction=direction,
                                     required_contexts=len(required), eligible_contexts=len(eligible),
                                     missing_contexts=len(missing), evaluation_status=status,
                                     missing_context_ids=json.dumps(missing)))
    with (run / "method_coverage.csv").open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(coverage[0]))
        writer.writeheader()
        writer.writerows(coverage)
    counts, total = Counter(), 0
    with (run / "metrics.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            n, p, fp, tp, sn, sp = (int(row[key]) for key in
                                    ("negative", "positive", "fp", "tp", "scored_negative", "scored_positive"))
            assert 0 <= fp <= sn <= n and 0 <= tp <= sp <= p
            for value, numerator, denominator in ((row["fpr"], fp, n), (row["recall"], tp, p),
                                                   (row["coverage"], sn + sp, n + p)):
                assert (math.isclose(float(value), numerator / denominator, rel_tol=1e-10, abs_tol=1e-12)
                        if denominator else value == "")
            assert int(row["seed"]) in (42, 43, 44)
            counts[row["method"]] += 1
            total += 1
    receipt = dict(status="pass", verified_at=datetime.now(timezone.utc).isoformat(),
                   run_id=run.name, source_sha256=sha256(Path(__file__)),
                   snapshot_sha256=summary["snapshot_sha256"], split_plan_sha256=summary["split_plan_sha256"],
                   selections=totals, metric_rows=total, by_method=dict(counts),
                   strict_summary_json=True, integer_counts_and_rates_consistent=True,
                   complete_receipt_hashes_match=True, coverage_sha256=sha256(run / "method_coverage.csv"),
                   unavailable_layers=[r for r in coverage if r["evaluation_status"] == "no_eligible_model"],
                   sealed_inputs_used=False)
    write_json(run / "completion_audit.json", receipt)
    print(json.dumps(dict(status="pass", metric_rows=total, selections=totals,
                          unavailable_layers=receipt["unavailable_layers"])), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    main(parser.parse_args().run)
