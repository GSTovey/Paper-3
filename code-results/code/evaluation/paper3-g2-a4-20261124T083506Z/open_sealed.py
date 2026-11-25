"""Hash-gated extraction, frozen scoring, and one-time opening receipts.

The rehearsal driver supplies development PCAPs. A real opening additionally
requires an explicitly authorized, frozen method specification.
"""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path

import numpy as np
import torch

from paper3_frozen_checkpoint import replay_cpu
from paper3_m0_prime_data import extract, read_json, rows, sha256, write_json, write_rows
from run_m0_prime import arrange_tests, evaluations
from run_m1_protocol import write_csv
import sealed_output_tables
from sealed_output_tables import OutputTables, cluster_record
import sealed_stage_runtime
from sealed_stage_runtime import claim_owner, execute_stage


class OpeningRejected(ValueError):
    def __init__(self, stage, reason):
        super().__init__(reason)
        self.stage = stage


def reject(stage, condition, reason):
    if not condition:
        raise OpeningRejected(stage, reason)


def preflight(freeze_path, manifest_path, out, resume_reason=None):
    reject(1, freeze_path.is_file(), "method_freeze.json is missing")
    freeze = read_json(freeze_path)
    reject(1, freeze.get("status") == "frozen", "method is not frozen")
    reject(1, freeze.get("mode") in {"rehearsal", "sealed"}, "unknown opening mode")
    reject(1, freeze["mode"] == "rehearsal" or freeze.get("opening_authorized") is True,
           "a real opening has not been authorized")
    reject(1, freeze["mode"] == "rehearsal" or
           (bool(freeze.get("opening_directory")) and out.resolve() == Path(freeze["opening_directory"]).resolve()),
           "the real opening output directory must match its frozen location")
    reject(1, bool(freeze.get("threshold_rule")) and bool(freeze.get("g2_grouping_decision")),
           "threshold and G2 decisions must be fixed")
    sources = freeze.get("source_sha256", {})
    reject(1, str(Path(__file__).resolve()) in sources, "opening source is not frozen")
    reject(1, str(Path(sealed_output_tables.__file__).resolve()) in sources,
           "output-table source is not frozen")
    reject(1, str(Path(sealed_stage_runtime.__file__).resolve()) in sources,
           "crash-recovery source is not frozen")
    for name, digest in sources.items():
        path = Path(name)
        reject(1, path.is_file() and sha256(path) == digest, f"source hash mismatch: {name}")
    reject(1, bool(freeze.get("methods")), "no frozen methods")
    for method in freeze["methods"]:
        reject(1, freeze["mode"] != "sealed" or bool(method.get("trained_carriers")),
               "trained carrier set is not frozen")
        reject(1, freeze["mode"] != "sealed" or bool(method.get("development_reference_metrics")),
               "development comparison is not frozen")
        selected = Path(method["selected"])
        reject(1, sha256(selected) == method["selected_sha256"], "selection hash mismatch")
        bundle = read_json(selected)
        reject(1, {x["seed"] for x in bundle["models"]} == {42, 43, 44}, "missing model seeds")
        for model in bundle["models"]:
            checkpoint = Path(model["checkpoint"])
            reject(1, sha256(checkpoint) == method["checkpoint_sha256"][str(model["seed"])],
                   "checkpoint hash mismatch")
            reject(1, str(model["seed"]) in method["thresholds"], "missing frozen threshold")
    identity = {"method_freeze_sha256": sha256(freeze_path),
                "sealed_manifest_sha256": sha256(manifest_path)}
    reject(1, not (out / "opening_receipt.json").exists(), "successful opening receipt already exists")
    started = out / "opening_started.json"
    if started.exists():
        old = read_json(started)
        reject(1, bool(resume_reason), "a crashed opening requires a recorded resume reason")
        reject(1, all(old[key] == value for key, value in identity.items()), "resume hashes differ")
        with (out / "resume_reasons.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(),
                                         reason=resume_reason, **identity)) + "\n")
    return freeze, identity


def verify_manifest(freeze, manifest_path):
    manifest = read_json(manifest_path)
    tasks = manifest["tasks"]
    reject(2, len({t["attempt_id"] for t in tasks}) == len(tasks), "duplicate attempt_id")
    reject(2, len({t["attempt_uid"] for t in tasks}) == len(tasks), "duplicate attempt_uid")
    allowed = {"W1", "W4"} if freeze["mode"] == "rehearsal" else {"W1", "W6", "W7"}
    for task in tasks:
        reject(2, task["workload_type"] in allowed, "unregistered workload in manifest")
        reject(2, freeze["mode"] != "rehearsal" or not task.get("sealed"),
               "rehearsal may only use development data")
        for name, digest in task["pcap_sha256"].items():
            path = Path(task["raw_directory"]) / name
            reject(2, not path.is_symlink() and path.is_file() and sha256(path) == digest,
                   f"PCAP hash mismatch: {task['attempt_id']}/{name}")
    return tasks


def stage_receipt(out, stage, paths):
    write_json(out / f"stage_{stage}.json", dict(
        stage=stage, completed_at=datetime.now(timezone.utc).isoformat(),
        outputs_sha256={str(path.relative_to(out)): sha256(path) for path in paths}))


def stage_completed(out, stage):
    path = out / f"stage_{stage}.json"
    if not path.exists():
        return False
    for name, digest in read_json(path)["outputs_sha256"].items():
        reject(stage, sha256(out / name) == digest, f"resume output hash mismatch: {name}")
    return True


def extract_inputs(freeze, tasks, out):
    directory = out / "extracted"
    directory.mkdir(exist_ok=True)
    legacy_path = Path(freeze["legacy_w1_extractor"])
    spec = importlib.util.spec_from_file_location("opening_legacy_w1", legacy_path)
    legacy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(legacy)
    legacy.FLOW_BY_TASK = {}

    def one(task):
        if task["workload_type"] == "W1":
            metadata, features, lengths, error = legacy.task_features(task)
            reject(3, error is None, f"W1 extraction failed: {error}")
            return metadata, features, lengths
        _, modeled, _ = extract(task, directory / "events")
        return ([flow for flow, _, _, _ in modeled], [x for _, x, _, _ in modeled],
                [n for _, _, n, _ in modeled])

    metadata, features, lengths = [], [], []
    with ThreadPoolExecutor(max_workers=freeze.get("workers", 4)) as pool:
        for number, (flow_rows, values, lens) in enumerate(pool.map(one, tasks), 1):
            metadata.extend(flow_rows)
            features.extend(values)
            lengths.extend(lens)
            if number % 100 == 0:
                print("G4_EXTRACT", number, len(tasks), flush=True)
    features = np.asarray(features, dtype=np.float32)
    lengths = np.asarray(lengths, dtype=np.int32)
    reject(3, len({r["candidate_id"] for r in metadata}) == len(metadata), "duplicate flow identity")
    write_rows(directory / "task_manifest.jsonl", tasks)
    write_rows(directory / "flow_manifest.jsonl", metadata)
    np.save(directory / "features.npy", features)
    np.save(directory / "lengths.npy", lengths)
    if freeze["mode"] == "rehearsal":
        reference = Path(freeze["reference_snapshot"])
        task_ids = {t["attempt_uid"] for t in tasks}
        expected = {r["candidate_id"]: i for i, r in enumerate(rows(reference / "flow_manifest.jsonl"))
                    if r["attempt_uid"] in task_ids}
        reject(3, set(expected) == {r["candidate_id"] for r in metadata}, "re-extracted flow set differs")
        indices = [expected[r["candidate_id"]] for r in metadata]
        old_x = np.load(reference / "features.npy", mmap_mode="r")
        old_n = np.load(reference / "lengths.npy", mmap_mode="r")
        reject(3, np.array_equal(lengths, old_n[indices]), "re-extracted event counts differ")
        reject(3, np.array_equal(features, old_x[indices]), "re-extracted features differ")
        write_json(out / "extraction_regression.json", dict(
            status="pass", tasks=len(tasks), flows=len(metadata), features_exact=True, lengths_exact=True))
    stage_receipt(out, 3, [directory / n for n in
                           ("task_manifest.jsonl", "flow_manifest.jsonl", "features.npy", "lengths.npy")])


def score_inputs(freeze, out):
    directory = out / "extracted"
    tasks = {r["attempt_uid"]: r for r in rows(directory / "task_manifest.jsonl")}
    flows = list(rows(directory / "flow_manifest.jsonl"))
    features = np.load(directory / "features.npy", mmap_mode="r")
    lengths = np.load(directory / "lengths.npy", mmap_mode="r")
    grouped = defaultdict(list)
    for i, flow in enumerate(flows):
        grouped[flow["attempt_uid"]].append(i)
    groups = arrange_tests({"heldout_site" if freeze["mode"] == "rehearsal" else "sealed": list(tasks)},
                           tasks, grouped)
    groups = [(stratum, [cluster_record(r) for r in task_rows], flow_ids)
              for stratum, task_rows, flow_ids in groups]
    reporting_flows = [cluster_record(r) for r in flows]
    tables = OutputTables(tasks, flows)
    metrics = []
    for method in freeze["methods"]:
        coordinate = {"up": 0, "down": 1}[method["direction"]]
        bundle = read_json(Path(method["selected"]))
        for model in bundle["models"]:
            traces = replay_cpu(bundle, model, features[:, coordinate], lengths[:, coordinate])
            values = np.full(len(flows), np.nan)
            for i, trace in traces.items():
                values[i] = np.max(trace)
            cutoff = method["thresholds"][str(model["seed"])]
            meta = dict(context=method["context"], method=method["name"], seed=model["seed"],
                        direction=method["direction"], threshold=cutoff)
            metrics.extend(evaluations(groups, reporting_flows, values, cutoff, meta))
            tables.add(method, meta, values, cutoff)
            print("G4_SCORED", method["context"], model["seed"], flush=True)
    write_csv(out / "sealed_metrics.csv", metrics)
    write_rows(out / "sealed_metrics.jsonl", metrics)
    extra = tables.write(out)
    stage_receipt(out, 4, [out / "sealed_metrics.csv", out / "sealed_metrics.jsonl", *extra])


def summarize(freeze, out):
    metrics = list(rows(out / "sealed_metrics.jsonl"))
    if freeze["mode"] == "rehearsal":
        expected = {tuple(r[k] for k in ("context", "seed", "workload", "variant", "carrier_id", "unit")): r
                    for r in freeze["expected_metrics"]}
        fields = ("fp", "negative", "tp", "positive", "scored_negative", "scored_positive")
        matched = []
        for row in metrics:
            key = tuple(row[k] for k in ("context", "seed", "workload", "variant", "carrier_id", "unit"))
            reject(5, key in expected, f"unexpected regression cell: {key}")
            reject(5, all(row[k] == expected[key][k] for k in fields), f"integer regression mismatch: {key}")
            matched.append(key)
        reject(5, len(matched) == len(set(matched)) == len(expected), "regression cells are incomplete")
        write_json(out / "regression.json", dict(status="pass", cells=len(matched), exact_fields=list(fields)))
    grouped = defaultdict(list)
    for row in metrics:
        if row["carrier_id"] != "ALL":
            grouped[(row["method"], row["direction"], row["workload"], row["variant"], row["unit"])].append(row)
    macro = []
    for key, records in sorted(grouped.items()):
        by_carrier = defaultdict(list)
        for row in records:
            by_carrier[row["carrier_id"]].append(row)
        values = {}
        for carrier, specifications in by_carrier.items():
            values[carrier] = {name: np.mean([r[name] for r in specifications if r[name] is not None])
                               if any(r[name] is not None for r in specifications) else None
                               for name in ("fpr", "recall", "auroc", "coverage")}
        record = dict(zip(("method", "direction", "workload", "variant", "unit"), key))
        record.update(carriers=len(values), model_specifications=len(records),
                      single_target=key[2] == "W6")
        for name in ("fpr", "recall", "auroc", "coverage"):
            supported = [r[name] for r in values.values() if r[name] is not None]
            record[f"macro_{name}"] = float(np.mean(supported)) if supported else None
            record[f"worst_{name}"] = float(max(supported) if name == "fpr" else min(supported)) if supported else None
        macro.append(record)
    write_csv(out / "macro_worst_metrics.csv", macro)
    write_json(out / "summary.json", dict(
        status="complete", mode=freeze["mode"], metric_rows=len(metrics),
        sealed_inputs_used=freeze["mode"] == "sealed",
        aggregate=macro,
        intervals="Per-carrier FPR/recall cluster intervals in sealed_metrics.csv; model specifications are not independent observations.",
        outputs="Frozen workload/carrier/direction, task/flow and seed tables; macro/worst carrier table."))
    stage_receipt(out, 5, [out / "summary.json", out / "macro_worst_metrics.csv"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--resume-reason")
    args = parser.parse_args()
    if args.freeze.is_file() and read_json(args.freeze).get("amendment_id") == "G2-A4":
        from paper3_g2_a4_sealed import open_once
        frozen = read_json(args.freeze)
        if args.out.resolve() != Path(frozen["opening_directory"]).resolve():
            raise ValueError("Opening output differs from the frozen G2-A4 directory")
        if args.manifest.resolve() != Path(frozen["task_manifest"]).resolve():
            raise ValueError("Opening manifest differs from the frozen G2-A4 manifest")
        open_once(args.freeze, args.resume_reason)
        return
    try:
        torch.set_num_threads(4)
        torch.set_num_interop_threads(1)
        freeze, identity = preflight(args.freeze, args.manifest, args.out, args.resume_reason)
        tasks = verify_manifest(freeze, args.manifest)
        args.out.mkdir(parents=True, exist_ok=True)
        try:
            owner = claim_owner(args.out, identity, args.resume_reason)
        except ValueError as error:
            raise OpeningRejected(1, str(error)) from error
        if not (args.out / "opening_started.json").exists():
            write_json(args.out / "opening_started.json", dict(
                started_at=datetime.now(timezone.utc).isoformat(), **identity))
        for stage, action in ((3, lambda directory: extract_inputs(freeze, tasks, directory)),
                              (4, lambda directory: score_inputs(freeze, directory)),
                              (5, lambda directory: summarize(freeze, directory))):
            execute_stage(args.out, stage, action)
        outputs = [p for p in args.out.iterdir() if p.is_file()]
        write_json(args.out / "opening_receipt.json", dict(
            status="complete", opened_at=datetime.now(timezone.utc).isoformat(), **identity,
            mode=freeze["mode"], attempts=len(tasks), source_sha256=freeze["source_sha256"],
            opening_owner=owner, resume_reason=args.resume_reason,
            pcap_hashes={t["attempt_uid"]: t["pcap_sha256"] for t in tasks},
            outputs_sha256={p.name: sha256(p) for p in outputs}))
        print("G4_OPENING_COMPLETE", args.out, flush=True)
    except OpeningRejected as exc:
        print(json.dumps(dict(status="rejected", stage=exc.stage, reason=str(exc))), flush=True)
        raise SystemExit(10 + exc.stage)


if __name__ == "__main__":
    main()
