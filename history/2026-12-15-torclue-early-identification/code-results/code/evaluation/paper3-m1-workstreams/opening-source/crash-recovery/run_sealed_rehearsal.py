"""Rehearse the one-time opening using only frozen W1/W4 development folds."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

from paper3_frozen_checkpoint import FrozenDevelopment
from paper3_m0_prime_data import read_json, rows, sha256, write_json


def invoke(source, freeze, manifest, out, expected=0):
    result = subprocess.run([sys.executable, str(source), "--freeze", str(freeze),
                             "--manifest", str(manifest), "--out", str(out)],
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(result.stdout, end="", flush=True)
    if result.returncode != expected:
        raise RuntimeError(f"Opening returned {result.returncode}, expected {expected}")
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    data = FrozenDevelopment(args.base)
    args.out.mkdir()
    source = Path(__file__).with_name("open_sealed.py").resolve()
    selected = [task for task in data.tasks.values()
                if task["site_fold"] == 0 and (task["workload_type"] == "W1" or
                   (task["workload_type"] == "W4" and task["workload_variant"] == "multi_site"))]
    for task in selected:
        assert not task.get("sealed")
        task["pcap_sha256"] = {name: sha256(Path(task["raw_directory"]) / name) for name in
                               ("client_outer.pcap", "pre.pcap", "vps_ingress.pcap", "vps_egress.pcap")}
    manifest = args.out / "sealed_manifest.json"
    write_json(manifest, dict(mode="rehearsal", tasks=selected))
    source_paths = [source, Path(__file__).resolve()]
    for module in ("paper3_frozen_checkpoint", "paper3_m0_prime_data", "ws0_physical_data",
                   "run_m0_prime", "run_m0_baselines", "outer_gate_models", "run_m1_protocol",
                   "sealed_output_tables", "sealed_stage_runtime"):
        source_paths.append(Path(importlib.import_module(module).__file__).resolve())
    legacy = Path("/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112/source/prepare_m0_development.py")
    source_paths.append(legacy)
    methods, expected = [], []
    for direction in ("up", "down"):
        context = f"site-{direction}-f0"
        bundle, models = data.selected(context)
        selected_path = Path(models[42]["checkpoint"]).parent / "selected.json"
        assert selected_path.is_file()
        records = [r for r in rows(args.base / "contexts" / context / "metrics.jsonl")
                   if r["arm"] == "m0_prime_full" and r["method"] == "bce_gru" and r["view"] == "base"
                   and r["threshold_source"] == "common_source" and r["cohort"] == "heldout_site"
                   and r["workload"] in {"W1", "W4"}]
        expected.extend(records)
        cutoffs = {str(r["seed"]): r["threshold"] for r in records}
        methods.append(dict(name="M0-prime-full", context=context, direction=direction,
                            selected=str(selected_path), selected_sha256=sha256(selected_path),
                            checkpoint_sha256={str(seed): sha256(Path(model["checkpoint"]))
                                               for seed, model in models.items()}, thresholds=cutoffs,
                            trained_carriers=sorted({data.flows[i]["carrier_id"] for i in data.split(context)[2]["train"]}),
                            development_reference_metrics=records))
    freeze = dict(status="frozen", mode="rehearsal", opening_authorized=False,
                  frozen_at=datetime.now(timezone.utc).isoformat(), methods=methods,
                  threshold_rule="frozen M0-prime w1_common, ever-alert beta=0.01",
                  g2_grouping_decision="not enabled in the M0-prime pipeline regression",
                  source_sha256={str(p): sha256(p) for p in source_paths},
                  legacy_w1_extractor=str(legacy), reference_snapshot=str(data.snapshot),
                  snapshot_sha256=data.protocol["snapshot_sha256"],
                  split_plan_sha256=data.protocol["split_plan_sha256"], expected_metrics=expected, workers=4)
    freeze_path = args.out / "method_freeze.json"
    write_json(freeze_path, freeze)
    write_json(args.out / "protocol.json", dict(
        status="frozen", frozen_at=freeze["frozen_at"], remote_run=str(args.out),
        base_run=args.base.name, methods="M0-prime-full", seeds=[42, 43, 44],
        snapshot_sha256=freeze["snapshot_sha256"], split_plan_sha256=freeze["split_plan_sha256"],
        source_sha256=freeze["source_sha256"], tasks=len(selected),
        by_workload=dict(Counter(t["workload_type"] for t in selected)), sealed_inputs_used=False))
    negative = []
    def test(name, method_file, manifest_file, output, stage):
        text = invoke(source, method_file, manifest_file, output, 10 + stage)
        assert f'"stage": {stage}' in text
        negative.append(dict(test=name, status="pass", rejected_at_stage=stage))

    # Absence and corruption are constructed in separate cases; no input is deleted.
    test("missing_method_freeze", args.out / "absent_method_freeze.json", manifest,
         args.out / "missing-freeze-case", 1)
    changed = args.out / "altered_source.py"
    changed.write_text(source.read_text() + "\n# negative-test mutation\n", encoding="utf-8")
    bad = dict(freeze, source_sha256={**freeze["source_sha256"], str(changed): sha256(source)})
    bad_path = args.out / "source_mismatch_freeze.json"
    write_json(bad_path, bad)
    test("changed_source", bad_path, manifest, args.out / "changed-source-case", 1)
    bad_manifest = dict(mode="rehearsal", tasks=[dict(t) for t in selected])
    bad_manifest["tasks"][0] = dict(bad_manifest["tasks"][0], pcap_sha256={
        **selected[0]["pcap_sha256"], "client_outer.pcap": "0" * 64})
    bad_manifest_path = args.out / "pcap_mismatch_manifest.json"
    write_json(bad_manifest_path, bad_manifest)
    test("pcap_hash_mismatch", freeze_path, bad_manifest_path, args.out / "pcap-hash-case", 2)
    invoke(source, freeze_path, manifest, args.out / "rehearsal")
    test("receipt_prevents_second_opening", freeze_path, manifest, args.out / "rehearsal", 1)
    write_json(args.out / "negative_tests.json", dict(status="pass", tests=negative))
    template = dict(status="draft", mode="sealed", opening_authorized=False, opening_directory=None, methods=[],
                    threshold_rule=None, g2_grouping_decision=None, source_sha256={},
                    legacy_w1_extractor=str(legacy), workers=4)
    write_json(args.out / "method_freeze.template.json", template)
    regression = read_json(args.out / "rehearsal/regression.json")
    (args.out / "handoff.md").write_text(
        "# G4 开封流程开发集预演\n\n"
        f"W1 与 W4 multi_site 第 0 折共 {len(selected)} 次访问；直接重读开发 PCAP，"
        f"重建特征逐值一致，{regression['cells']} 个指标单元的六项整数计数完全一致。\n\n"
        "四项负面测试通过。未读取 C6 或 S0/S1。缺文件测试通过构造不存在的路径完成，"
        "全部原始文件保留。正式开封模板保持 draft，opening_authorized=false。\n", encoding="utf-8")
    write_json(args.out / "complete.json", dict(
        status="complete", completed_at=datetime.now(timezone.utc).isoformat(), tasks=len(selected),
        regression=regression, negative_tests=negative, sealed_inputs_used=False,
        receipt_sha256=sha256(args.out / "rehearsal/opening_receipt.json")))
    print("G4_REHEARSAL_COMPLETE", args.out, flush=True)


if __name__ == "__main__":
    main()
