"""Exercise mid-stage and mid-commit crashes without deleting partial files."""

import argparse
import ast
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

import open_sealed
import numpy as np
from paper3_frozen_checkpoint import FrozenDevelopment
from paper3_m0_prime_data import read_json, sha256, write_json
from run_m0_prime import arrange_tests, evaluations
import sealed_stage_runtime as runtime


def recovery_checks(root):
    identity = dict(method_freeze_sha256="fixture-method", sealed_manifest_sha256="fixture-manifest")
    owner_root = root / "owner-test"
    owner_root.mkdir()
    code = "from pathlib import Path; from sealed_stage_runtime import claim_owner; claim_owner(Path(__import__('sys').argv[1]), {'method_freeze_sha256':'fixture-method','sealed_manifest_sha256':'fixture-manifest'}, None)"
    subprocess.run([sys.executable, "-c", code, str(owner_root)], check=True)
    try:
        runtime.claim_owner(owner_root, identity, None)
    except ValueError:
        pass
    else:
        raise AssertionError("A dead owner was resumed without a reason")
    try:
        runtime.claim_owner(owner_root, dict(identity, method_freeze_sha256="different"), "fixture crash")
    except ValueError:
        pass
    else:
        raise AssertionError("Changed hashes were accepted")
    runtime.claim_owner(owner_root, identity, "fixture child exited")
    try:
        runtime.claim_owner(owner_root, identity, "second attempt while alive")
    except ValueError:
        pass
    else:
        raise AssertionError("A live owner was accepted")
    stage_root = root / "partial-stage-test"
    stage_root.mkdir()
    partial = []
    def crash(workspace):
        p = workspace / "partial.txt"
        p.write_text("retained partial evidence", encoding="utf-8")
        partial.append(p)
        raise RuntimeError("intentional fixture crash")
    try:
        runtime.execute_stage(stage_root, 3, crash)
    except RuntimeError:
        pass
    def finish(workspace):
        p = workspace / "finished.txt"
        p.write_text("complete", encoding="utf-8")
        open_sealed.stage_receipt(workspace, 3, [p])
    runtime.execute_stage(stage_root, 3, finish)
    assert partial[0].read_text() == "retained partial evidence"
    assert (stage_root / "finished.txt").read_text() == "complete"
    commit_root = root / "partial-commit-test"
    commit_root.mkdir()
    def result(workspace):
        p = workspace / "committed.txt"
        p.write_text("commit evidence", encoding="utf-8")
        open_sealed.stage_receipt(workspace, 3, [p])
    real_link = runtime.os.link
    def crash_before_receipt(source, target, *args, **kwargs):
        if Path(target) == commit_root / "stage_3.json":
            raise RuntimeError("intentional commit fixture crash")
        return real_link(source, target, *args, **kwargs)
    runtime.os.link = crash_before_receipt
    try:
        runtime.execute_stage(commit_root, 3, result)
    except RuntimeError:
        pass
    finally:
        runtime.os.link = real_link
    assert (commit_root / "stage_3.pending.json").exists()
    runtime.execute_stage(commit_root, 3, lambda _: (_ for _ in ()).throw(AssertionError("completed work was repeated")))
    assert (commit_root / "committed.txt").read_text() == "commit evidence"
    return ["resume reason required", "changed resume hashes refused", "live owner refused",
            "mid-stage crash retains partial file", "mid-commit crash resumes without recomputation"]


def cli_checks(root, out, freeze, source, run):
    base = run.parent / "paper3-m0-prime-20261120T083542Z"
    data = FrozenDevelopment(base)
    subset = []
    for condition in ("pure", "top"):
        subset.append(next(task for task in read_json(root / "sealed_manifest.json")["tasks"]
                           if task["workload_type"] == "W4" and task["carrier_id"] == "ss"
                           and task["condition"] == condition and data.flows_by_attempt[task["attempt_uid"]]))
    tasks = {task["attempt_uid"]: task for task in subset}
    expected = []
    groups = arrange_tests({"heldout_site": list(tasks)}, tasks, data.flows_by_attempt)
    for method in freeze["methods"]:
        for seed in (42, 43, 44):
            saved = data.stored_maxima(method["context"], seed)
            scores = np.full(len(data.flows), np.nan)
            for uid in tasks:
                for index in data.flows_by_attempt[uid]:
                    scores[index] = saved.get(index, np.nan)
            meta = dict(context=method["context"], method=method["name"], seed=seed,
                        direction=method["direction"], threshold=method["thresholds"][str(seed)])
            expected.extend(evaluations(groups, data.flows, scores, meta["threshold"], meta))
    fixture = out / "cli-input"
    fixture.mkdir()
    method_path, manifest_path = fixture / "method_freeze.json", fixture / "sealed_manifest.json"
    small_freeze = dict(freeze, expected_metrics=expected)
    write_json(method_path, small_freeze)
    write_json(manifest_path, dict(mode="rehearsal", tasks=subset))
    output = out / "cli-rehearsal"
    def call(frozen, manifest, target, expected_exit):
        result = subprocess.run([sys.executable, str(source), "--freeze", str(frozen),
                                 "--manifest", str(manifest), "--out", str(target)],
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print(result.stdout, end="", flush=True)
        assert result.returncode == expected_exit, result.stdout
    call(method_path, manifest_path, output, 0)
    assert read_json(output / "regression.json")["status"] == "pass"
    call(fixture / "absent-freeze.json", manifest_path, out / "cli-missing-freeze", 11)
    bad = dict(small_freeze, source_sha256={**small_freeze["source_sha256"], str(source): "0" * 64})
    write_json(fixture / "bad-source.json", bad)
    call(fixture / "bad-source.json", manifest_path, out / "cli-bad-source", 11)
    wrong = json.loads(json.dumps(subset))
    wrong[0]["pcap_sha256"]["client_outer.pcap"] = "0" * 64
    write_json(fixture / "bad-manifest.json", dict(mode="rehearsal", tasks=wrong))
    call(method_path, fixture / "bad-manifest.json", out / "cli-bad-pcap", 12)
    call(method_path, manifest_path, output, 11)
    return dict(tasks=2, regression=read_json(output / "regression.json"),
                negative_tests=4, full_cli_runtime_passed=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    args = parser.parse_args()
    root = args.run.parent.parent / "diagnostics" / (args.run.name + "-g4-rehearsal")
    out = root / "recovery-validation"
    out.mkdir()
    checks = recovery_checks(out)
    source = Path(open_sealed.__file__).resolve()
    original = args.run / "recovery-source/open_sealed.py"
    def extraction(path):
        return ast.dump(next(n for n in ast.parse(path.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == "extract_inputs"))
    assert extraction(source) == extraction(original)
    freeze = read_json(root / "reporting-regression/method_freeze.json")
    sources = [source, Path(runtime.__file__).resolve(), Path(__file__).resolve()]
    freeze["source_sha256"].update({str(p): sha256(p) for p in sources})
    freeze["frozen_at"] = datetime.now(timezone.utc).isoformat()
    freeze["opening_directory"] = str(out)
    freeze_path = out / "method_freeze.json"
    write_json(freeze_path, freeze)
    _, identity = open_sealed.preflight(freeze_path, root / "sealed_manifest.json", out)
    owner = runtime.claim_owner(out, identity, None)
    write_json(out / "opening_started.json", dict(identity, mode="rehearsal", opening_owner=owner))
    reused = out / ".validated-extraction"
    reused.mkdir()
    (reused / "extracted").symlink_to(root / "rehearsal/extracted", target_is_directory=True)
    for name in ("stage_3.json", "extraction_regression.json"):
        os.link(root / "rehearsal" / name, reused / name)
    runtime.publish_stage(out, reused, 3)
    runtime.execute_stage(out, 4, lambda workspace: open_sealed.score_inputs(freeze, workspace))
    runtime.execute_stage(out, 5, lambda workspace: open_sealed.summarize(freeze, workspace))
    regression = read_json(out / "regression.json")
    write_json(out / "opening_receipt.json", dict(status="complete", mode="rehearsal", sealed_inputs_used=False,
               methods="M0-prime development fixture", opening_owner=owner, **identity))
    try:
        open_sealed.preflight(freeze_path, root / "sealed_manifest.json", out)
    except open_sealed.OpeningRejected as error:
        assert error.stage == 1 and "receipt" in str(error)
    else:
        raise AssertionError("Completed opening was accepted again")
    checks.append("successful receipt refused again")
    cli = cli_checks(root, out, freeze, source, args.run)
    receipt = dict(status="pass", completed_at=datetime.now(timezone.utc).isoformat(),
                   source_sha256={str(p): sha256(p) for p in sources}, checks=checks,
                   extraction_function_unchanged=True, reused_extraction_receipt_sha256=sha256(root / "rehearsal/stage_3.json"),
                   regression=regression, cli_fixture=cli, sealed_inputs_used=False, deleted_files=0)
    write_json(root / "crash_recovery_validation.json", receipt)
    manifest = dict(
        current_entrypoint=str(source), source_sha256=freeze["source_sha256"],
        full_pcap_rehearsal_receipt=str(root / "rehearsal/opening_receipt.json"),
        report_validation=str(root / "output_tables_validation.json"),
        crash_recovery_validation=str(root / "crash_recovery_validation.json"), real_opening_authorized=False)
    (root / "opening_source_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    template = read_json(root / "method_freeze.template.json")
    template.update(source_sha256=freeze["source_sha256"], opening_directory=None)
    (root / "method_freeze.template.json").write_text(json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("G4_CRASH_RECOVERY_VALIDATION_COMPLETE", regression["cells"], flush=True)


if __name__ == "__main__":
    main()
