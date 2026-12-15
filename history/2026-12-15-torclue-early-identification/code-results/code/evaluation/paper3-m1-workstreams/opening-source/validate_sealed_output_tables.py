"""Validate added report strata against the completed development rehearsal."""

import argparse
import ast
from datetime import datetime, timezone
import json
from pathlib import Path

import numpy as np

import open_sealed
from paper3_m0_prime_data import read_json, rows, sha256, write_json
from run_m0_prime import score_metrics
from sealed_output_tables import OutputTables, cluster_record


def engineering_checks():
    tasks = {}
    for workload in ("W1", "W7"):
        for site in ("a.test", "b.test"):
            for carrier in ("seen", "new"):
                for condition in ("pure", "top"):
                    uid = f"{workload}-{site}-{carrier}-{condition}"
                    tasks[uid] = dict(attempt_uid=uid, task_uid=uid, condition=condition,
                                      workload_type=workload, registered_domain=site,
                                      carrier_id=carrier, target_stratum="public",
                                      site_partition="confirm_S0" if site == "a.test" else "confirm_S1",
                                      conditional_request_supported=site == "a.test")
    flows = list(tasks.values())
    scores = np.asarray([.9 if row["condition"] == "top" else .1 for row in flows])
    tables = OutputTables(tasks, flows)
    reference = [dict(carrier_id=carrier, unit=unit, seed=42, workload="W1", fpr=.01, recall=.8)
                 for carrier in ("seen", "new") for unit in ("visit", "flow")]
    tables.add(dict(trained_carriers=["seen"], development_reference_metrics=reference),
               dict(method="engineering_fixture", context="fixture", seed=42, direction="up"), scores, .5)
    site = [r for r in tables.site if r["workload"] == "W7" and r["unit"] == "visit" and r["carrier_id"] == "ALL"]
    assert len(site) == 2 and all(r["negative"] == r["positive"] == r["tp"] == 2 and r["fp"] == 0 for r in site)
    support = [r for r in tables.conditional if r["unit"] == "visit" and r["carrier_id"] == "ALL"]
    assert {r["stratum"] for r in support} == {"True", "False"}
    assert sum(r["negative"] for r in support) == 4
    confirmation = [r for r in tables.confirmation if r["unit"] == "visit" and r["carrier_id"] == "ALL"]
    assert len(confirmation) == 4 and sum(r["negative"] for r in confirmation) == 4
    assert {r["stratum"].split("/")[-1] for r in confirmation} == {"seen", "new"}
    assert tables.development and all(abs(r["recall_delta_development"] - .2) < 1e-12 for r in tables.development)
    sessions = [dict(row, workload_type="W6", target_stratum="fixed", session_id_steady="same-session")
                for row in flows[:4]]
    assert score_metrics([cluster_record(r) for r in sessions], scores[:4], .5)["clusters"] == 1
    return ["W7 site integer counts", "W7 conditional support strata", "S0/S1 seen-new carrier strata",
            "confirmation versus frozen development", "W6 session clustering"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    root = args.run.parent.parent / "diagnostics" / (args.run.name + "-g4-rehearsal")
    old = root / "rehearsal"
    complete = read_json(root / "complete.json")
    assert complete["status"] == "complete" and sha256(old / "opening_receipt.json") == complete["receipt_sha256"]
    original = args.run / "recovery-source/open_sealed.py"
    def function_source(path, name):
        return ast.dump(next(n for n in ast.parse(path.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == name))
    assert function_source(original, "extract_inputs") == function_source(Path(open_sealed.__file__), "extract_inputs")
    stage = read_json(old / "stage_3.json")
    assert all(sha256(old / path) == digest for path, digest in stage["outputs_sha256"].items())
    out = root / "reporting-regression"
    out.mkdir()
    (out / "extracted").symlink_to(old / "extracted", target_is_directory=True)
    freeze = read_json(root / "method_freeze.json")
    source = Path(open_sealed.__file__).resolve()
    source_paths = [source, source.with_name("sealed_output_tables.py"), Path(__file__).resolve()]
    freeze["source_sha256"].update({str(p): sha256(p) for p in source_paths})
    base = args.run.parent / "paper3-m0-prime-20261120T083542Z"
    metadata = list(rows(base / "snapshot/flow_manifest.jsonl"))
    for method in freeze["methods"]:
        split = read_json(base / "contexts" / method["context"] / "split.json")
        ids = split["training"]["m0_prime_full"]["train"]
        method["trained_carriers"] = sorted({metadata[i]["carrier_id"] for i in ids})
        method["development_reference_metrics"] = [r for r in freeze["expected_metrics"] if r["context"] == method["context"]]
    freeze_path = out / "method_freeze.json"
    write_json(freeze_path, freeze)
    manifest = root / "sealed_manifest.json"
    open_sealed.preflight(freeze_path, manifest, out)
    checks = engineering_checks()
    negative = []
    def rejected(name, action, expected):
        try:
            action()
        except open_sealed.OpeningRejected as error:
            assert error.stage == expected
            negative.append(dict(test=name, status="pass", rejected_at_stage=expected))
        else:
            raise AssertionError(name + " was accepted")
    rejected("missing_freeze", lambda: open_sealed.preflight(root / "absent_freeze.json", manifest, out), 1)
    changed = source.with_name("nonexecuted_altered_source.py")
    changed.write_text(source.read_text() + "\n# hash rejection fixture\n", encoding="utf-8")
    bad = dict(freeze, source_sha256={**freeze["source_sha256"], str(changed): sha256(source)})
    bad_path = out / "source_mismatch_freeze.json"
    write_json(bad_path, bad)
    rejected("changed_source", lambda: open_sealed.preflight(bad_path, manifest, out), 1)
    rejected("pcap_hash_mismatch", lambda: open_sealed.verify_manifest(freeze, root / "pcap_mismatch_manifest.json"), 2)
    rejected("existing_receipt", lambda: open_sealed.preflight(freeze_path, manifest, old), 1)
    open_sealed.score_inputs(freeze, out)
    open_sealed.summarize(freeze, out)
    regression = read_json(out / "regression.json")
    receipt = dict(status="pass", completed_at=datetime.now(timezone.utc).isoformat(),
                   source_sha256={str(p): sha256(p) for p in source_paths},
                   reused_extraction_receipt_sha256=sha256(old / "stage_3.json"),
                   extraction_function_unchanged=True, metrics_regression=regression,
                   engineering_checks=checks, negative_tests=negative, sealed_inputs_used=False)
    write_json(root / "output_tables_validation.json", receipt)
    write_json(root / "opening_source_manifest.json", dict(
        current_entrypoint=str(source), source_sha256=receipt["source_sha256"],
        full_pcap_rehearsal_receipt=str(old / "opening_receipt.json"),
        output_regression_receipt=str(root / "output_tables_validation.json"),
        real_opening_authorized=False))
    template = dict(status="draft", mode="sealed", opening_authorized=False, source_sha256=freeze["source_sha256"],
                    threshold_rule=None, g2_grouping_decision=None,
                    methods=[dict(name=None, context=None, direction=None, selected=None, selected_sha256=None,
                                  checkpoint_sha256={}, thresholds={}, trained_carriers=[], development_reference_metrics=[])],
                    legacy_w1_extractor=freeze["legacy_w1_extractor"], workers=4)
    (root / "method_freeze.template.json").write_text(json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("G4_OUTPUT_TABLE_VALIDATION_COMPLETE", regression["cells"], flush=True)


if __name__ == "__main__":
    main()
