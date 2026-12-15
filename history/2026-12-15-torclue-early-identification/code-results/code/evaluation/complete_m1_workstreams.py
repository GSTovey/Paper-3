"""Write execution completion only after every authorized workstream is audited."""

import argparse
from datetime import datetime, timezone
from pathlib import Path

from paper3_m0_prime_data import read_json, sha256, write_json


def main(run):
    required = ("train-recovery", "relative", "summary-final", "g2-m1", "g3-m1", "g4", "g4-tables", "g4-recovery", "closeout")
    assert all((run / (stage + ".exit")).read_text().strip() == "0" for stage in required)
    base = run.parent / "paper3-m0-prime-20261120T083542Z"
    protocol = read_json(base / "protocol.json")
    main_complete = read_json(run / "complete.json")
    assert all(sha256(run / name) == digest for name, digest in main_complete["outputs_sha256"].items())
    assert read_json(run / "completion_audit.json")["status"] == "pass"
    assert read_json(run / "cpu_results_audit.json")["status"] == "pass"
    artifacts = {name: sha256(run / name) for name in
                 ("protocol.json", "recovery_protocol.json", "relative_protocol.json", "complete.json",
                  "completion_audit.json", "cpu_results_audit.json", "method_coverage.csv", "summary.json")}
    diagnostics = run.parent.parent / "diagnostics"
    results = {}
    for label, suffix in (("G2_M0", "g2-m0-prime"), ("G2_M1", "g2-m1"),
                           ("G3_M0", "g3-r1-m0-prime"), ("G3_M1", "g3-m1"), ("G4", "g4-rehearsal")):
        root = diagnostics / (run.name + "-" + suffix)
        complete = read_json(root / "complete.json")
        source = read_json(root / "protocol.json")
        assert complete["status"] == "complete" and complete["sealed_inputs_used"] is False
        assert source["snapshot_sha256"] == protocol["snapshot_sha256"]
        assert source["split_plan_sha256"] == protocol["split_plan_sha256"]
        record = dict(remote_root=str(root), complete_sha256=sha256(root / "complete.json"),
                      protocol_sha256=sha256(root / "protocol.json"), status="complete")
        if "contexts" in complete:
            record.update(evaluated_contexts=len(complete["contexts"]),
                          skipped_no_eligible_checkpoint=len(complete.get("skipped", [])))
        if label.startswith("G2"):
            record["deployment_effective"] = complete["deployment_effective"]
            record["recalibration_metrics_sha256"] = sha256(root / "recalibration_metrics.csv")
        if label == "G4":
            assert read_json(root / "negative_tests.json")["status"] == "pass"
            assert len(read_json(root / "negative_tests.json")["tests"]) == 4
            for name in ("output_tables_validation.json", "crash_recovery_validation.json"):
                validation = read_json(root / name)
                assert validation["status"] == "pass" and validation["sealed_inputs_used"] is False
                record[name + "_sha256"] = sha256(root / name)
                assert all(sha256(Path(path)) == digest for path, digest in validation["source_sha256"].items())
            assert sha256(root / "rehearsal/opening_receipt.json") == complete["receipt_sha256"]
            template = read_json(root / "method_freeze.template.json")
            assert template["status"] == "draft" and template["opening_authorized"] is False
        results[label] = record
    summary = read_json(run / "summary.json")
    receipt = dict(status="complete", completed_at=datetime.now(timezone.utc).isoformat(),
                   run_id=run.name, remote_root=str(run), source_sha256=sha256(Path(__file__)),
                   snapshot_sha256=protocol["snapshot_sha256"], split_plan_sha256=protocol["split_plan_sha256"],
                   seeds=[42, 43, 44], bootstrap_seed=42, bootstrap_repetitions=300,
                   g1_selections=summary["selections"], g1_eligible_subset_is_full_matrix=False,
                   g1_method_success=False, g1_relative_method_success=False,
                   G1_artifact_sha256=artifacts, workstreams=results, required_exits={stage: 0 for stage in required},
                   G5="not executed", sealed_inputs_used=False,
                   local_mapping="Verify mapping_manifest.json and local_mapping.json after download.")
    assert not any(row["layer_success"] for row in summary["comparisons"]
                   if row["comparator"] == "C0" and row["method"] in {"M1", "M1-rel"}
                   and row["layer"] in {"A", "B"})
    write_json(run / "all_workstreams_complete.json", receipt)
    print("ALL_G1_G4_EXECUTION_AND_AUDITS_COMPLETE", run.name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    main(parser.parse_args().run)
