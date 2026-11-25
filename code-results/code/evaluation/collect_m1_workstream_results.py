"""Build small result mappings; keep checkpoints, PCAPs and full traces remote."""

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import shutil


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collect(run, destination):
    destination.mkdir(exist_ok=True)
    mapping = []

    def add(source, relative):
        if not source.is_file():
            return
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        compressed = source.stat().st_size > 2 * 1024 * 1024 and source.suffix in {".csv", ".json", ".jsonl"}
        if compressed:
            target = target.with_name(target.name + ".gz")
        source_hash = sha256(source)
        if compressed:
            with source.open("rb") as incoming, target.open("wb") as outgoing:
                with gzip.GzipFile(filename="", mode="wb", fileobj=outgoing, mtime=0) as zipped:
                    shutil.copyfileobj(incoming, zipped)
        elif not target.exists() or sha256(target) != source_hash:
            shutil.copyfile(source, target)
        mapping.append(dict(local_relative=str(target.relative_to(destination)), remote_source=str(source),
                            remote_sha256=source_hash, remote_bytes=source.stat().st_size,
                            mapped_sha256=sha256(target), mapped_bytes=target.stat().st_size,
                            encoding="gzip" if compressed else "identity"))

    main_names = ("protocol.json", "recovery_protocol.json", "relative_protocol.json", "g1_primary_gate.json",
                  "threshold_sensitivity.json", "threshold_sensitivity_by_environment.csv",
                  "comparison-primary.csv", "environment_comparison-primary.csv", "summary-primary.json",
                  "metrics-primary.jsonl.gz", "selection-primary.jsonl.gz", "tail-trace-primary.jsonl.gz",
                  "primary_counts_receipt.json",
                  "integrity_audit.json", "completion_audit.json", "method_coverage.csv", "cpu_results_audit.json",
                  "all_workstreams_complete.json",
                  "metrics.csv", "comparison.csv", "environment_comparison.csv", "summary.json",
                  "selection_log.jsonl", "tail_trace.jsonl", "handoff.md", "complete.json")
    for name in main_names:
        add(run / name, Path("G1") / name)
    for folder in ("source", "cpu-source", "recovery-source", "opening-source"):
        for path in sorted((run / folder).rglob("*.py")):
            add(path, Path("source") / folder / path.relative_to(run / folder))
    for path in sorted(run.glob("*.sh")):
        add(path, Path("source/launchers") / path.name)
    diagnostic = run.parent.parent / "diagnostics"
    names = dict(G2_M0="g2-m0-prime", G2_M1="g2-m1", G3_M0="g3-r1-m0-prime",
                 G3_M1="g3-m1", G4="g4-rehearsal")
    states = {}
    result_names = ("protocol.json", "complete.json", "handoff.md", "deployment_decision.json",
                    "recalibration_metrics.csv", "rq2_metrics.csv", "limited_recall.csv", "session_delays.csv.gz",
                    "negative_tests.json", "method_freeze.template.json", "extraction_regression.json",
                    "regression.json", "summary.json", "c2_comparison.csv", "main_session_metrics.csv",
                    "main_flow_metrics.csv", "main_limited_recall.csv", "main_session_delays.csv.gz",
                    "comparison_receipt.json", "output_tables_validation.json", "opening_source_manifest.json",
                    "crash_recovery_validation.json")
    for key, suffix in names.items():
        root = diagnostic / (run.name + "-" + suffix)
        for name in result_names:
            add(root / name, Path(key) / name)
        if key == "G4":
            for name in ("opening_receipt.json", "regression.json", "extraction_regression.json",
                         "summary.json", "macro_worst_metrics.csv", "sealed_metrics.csv"):
                add(root / "rehearsal" / name, Path(key) / "rehearsal" / name)
            for name in ("regression.json", "summary.json", "macro_worst_metrics.csv", "site_metrics.csv",
                         "conditional_request_metrics.csv", "confirmation_carrier_metrics.csv",
                         "confirmation_vs_development.csv", "method_freeze.json"):
                add(root / "reporting-regression" / name, Path(key) / "reporting-regression" / name)
            for name in ("regression.json", "summary.json", "stage_3.json", "stage_4.json", "stage_5.json",
                         "opening_receipt.json"):
                add(root / "recovery-validation" / name, Path(key) / "recovery-validation" / name)
        complete = read_json(root / "complete.json") if (root / "complete.json").exists() else None
        states[key] = dict(remote_root=str(root), status="complete" if complete else "running_or_pending",
                           receipt=complete)
        if key == "G4" and (root / "output_tables_validation.json").is_file():
            states[key]["output_tables_validation"] = read_json(root / "output_tables_validation.json")
        if key == "G4" and (root / "crash_recovery_validation.json").is_file():
            states[key]["crash_recovery_validation"] = read_json(root / "crash_recovery_validation.json")
    for label, prefix in (("primary_recovery", "train-recovery"), ("primary_summary", "summary-primary"),
                           ("relative_training", "relative"), ("final_summary", "summary-final"),
                           ("G2_M1", "g2-m1"), ("G3_M1", "g3-m1"), ("G4", "g4"),
                           ("G4_output_tables", "g4-tables"), ("G4_crash_recovery", "g4-recovery")):
        path = run / (prefix + ".exit")
        code = int(path.read_text().strip()) if path.is_file() else None
        states.setdefault(label, {})["exit_code"] = code
        states[label]["process_status"] = "finished" if code == 0 else "failed" if code is not None else "active_or_queued"
    status = dict(captured_at=datetime.now(timezone.utc).isoformat(), remote_run=str(run),
                  run_id=run.name, tmux_session=run.name, states=states,
                  G5="not executed", sealed_inputs_used=False,
                  omitted_large_files="All checkpoints, raw PCAPs, extracted tensors, and G2 per-repetition threshold traces remain at the remote source.")
    (destination / "remote_status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (destination / "mapping_manifest.json").write_text(json.dumps(dict(
        captured_at=status["captured_at"], remote_run=str(run), files=mapping), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps(dict(status="mapped", files=len(mapping),
                          bytes=sum(r["mapped_bytes"] for r in mapping), destination=str(destination))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    collect(args.run, args.destination)
