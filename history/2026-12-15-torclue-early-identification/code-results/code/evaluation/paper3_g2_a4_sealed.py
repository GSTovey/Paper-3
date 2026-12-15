"""Frozen G2-A4 opening: metadata intake, extraction, scores, calibration, evaluation."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
import csv
import gzip
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import uuid
from types import SimpleNamespace
from urllib.parse import urlsplit

import numpy as np
import torch
from scipy.sparse import csr_matrix
from sklearn.metrics import roc_auc_score

from paper3_frozen_checkpoint import FrozenDevelopment, replay_cpu
from paper3_m0_prime_data import (read_json, rows, sha256, write_json, write_rows,
                                  register_sites, extract)
from run_m0_prime import arrange_tests, evaluations
from paper3_g2_a4_calibration import (BETA, PREVALENCES, FRACTIONS, MINIMUMS, RULES, GROUPINGS,
    clean, canonical_carrier, policy, metrics, oracle_point, bootstrap_layout, bootstrap_rates, interval)
from paper3_g2_a4_development import (now, dump_csv, write_line, workload, digest_ids,
    cached_scores, development_arrays, mix_pure, add_top_tasks, scenario_scopes, summarize_trials,
    new_workspace, finish_workspace)
from sealed_stage_runtime import claim_owner, publish_stage, validate_stage, load as runtime_load


CAPTURE = Path("/mnt/data/zcx/Tor_crawl/data")
V3 = CAPTURE / "recapture-v3"
M0 = Path("/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112")
LEGACY_EXTRACTOR = M0 / "source/prepare_m0_development.py"
PROTECTED = {"confirm_s0", "confirm_s1", "s0", "s1", "confirmation", "sealed_workload"}
VIEWS = ("client_outer", "pre", "vps_ingress", "vps_egress")


def fold42(identity):
    return int.from_bytes(hashlib.sha256(("42/" + str(identity)).encode()).digest()[:8], "big") % 5


def normalize_metadata(row, canonical, train_sites):
    raw = Path(row["raw_directory"])
    result = read_json(raw / "result.json")
    if result["attempt_id"] != row["attempt_id"] or result["condition"] != row["condition"]:
        raise ValueError("Capture registration mismatch")
    if result.get("pcap_retained") is False or result.get("status") not in {"eligible_task", "eligible"} and not result.get("eligible"):
        raise ValueError("The accepted metadata references an unsuccessful capture")
    load = row.get("workload_type", "W1")
    region = row.get("region", result.get("region", "chicago"))
    campaign = row.get("campaign_id") or result.get("campaign_id") or raw.parent.parent.name
    phase = result.get("phases") or row.get("phases") or {}
    if load == "W6":
        domain = "ny_fixed"
    else:
        http = result.get("http") or {}
        url = http.get("url")
        if not url and http.get("requests"):
            url = http["requests"][-1].get("url")
        domain = canonical(urlsplit(url or "").hostname) or row.get("registered_domain") or canonical(row.get("domain"))
    if not domain:
        raise ValueError("Missing registered destination")
    proxy = result.get("proxy_ip") or row.get("proxy_ip")
    outer = (result.get("capture_filters") or {}).get("client_outer", "")
    matched = re.search(r"\bport\s+(\d+)\b", outer)
    if not proxy or not matched:
        raise ValueError("Missing observable proxy endpoint")
    task_id = row.get("task_id") or result["task_id"]
    pair_id = row.get("pair_id") or result.get("pair_id")
    identity = f"{region}/{campaign}/{row['attempt_id']}"
    pair = f"{region}/{campaign}/{pair_id}" if pair_id else None
    expected = {Path(r["path"]).name: r["sha256"] for r in row.get("pcaps", [])}
    paths = {view + ".pcap": str(raw / (view + ".pcap")) for view in VIEWS}
    for path in paths.values():
        if not Path(path).is_file() or Path(path).is_symlink():
            raise ValueError("Missing or linked registered capture")
    top = row["condition"] == "top"
    start, end = phase.get("request_started"), phase.get("request_finished")
    if top and phase.get("tor_bootstrapped") is not None and start is not None and start < phase["tor_bootstrapped"]:
        start = None
    task = dict(region=region, campaign_id=campaign, attempt_id=row["attempt_id"], task_id=task_id,
        attempt_uid=identity, task_uid=f"{region}/{campaign}/{task_id}", pair_id=pair_id, pair_key=pair,
        condition=row["condition"], wrapper=row.get("wrapper") or result["wrapper"],
        carrier_id=row.get("carrier_id") or result.get("carrier_id") or result["wrapper"],
        arm_id=row.get("arm_id") or result.get("arm_id"), domain=row.get("domain"), registered_domain=domain,
        declared_domain=row.get("registered_domain") or row.get("domain"),
        site_partition=row.get("site_partition") or result.get("site_partition"),
        site_fold=row.get("site_fold"), workload_type=load,
        workload_variant=row.get("workload_variant") or "default", target_stratum="fixed" if load == "W6" else "public",
        session_id_steady=identity if load == "W6" else None, session_mode=row.get("session_mode", "fresh"),
        raw_directory=str(raw), source_dataset=f"recapture-v3/{region}/{campaign}",
        proxy_ip=proxy, local_endpoint=result.get("local_endpoint", "192.168.34.15"), proxy_port=int(matched[1]),
        phases=phase, observer_start_epoch=start, observer_end_epoch=end,
        permitted_use="sealed_evaluation", sealed=True, capture_snaplen=result.get("capture_snaplen"),
        site_exposure="seen_destination" if domain in train_sites else "new_destination",
        conditional_request_supported=result.get("conditional_support", (row.get("workload_options") or {}).get("conditional_support", "unknown")),
        request_count=result.get("request_count"), reconnect_count=result.get("reconnect_count"),
        endpoint_configuration=dict(proxy_ip=proxy, outer_filter=outer),
        pcap_paths=paths, pcap_sha256=expected,
        pcap_hash_registration="capture_seal" if len(expected) == 4 else "first_hash_only_registration_after_method_freeze",
        result_metadata_sha256=sha256(raw / "result.json"),
        capture_flow_metadata_count=len(((result.get("views") or {}).get("client_outer") or {}).get("flows", [])))
    return task


def collect_metadata(base, run):
    data = FrozenDevelopment(base)
    target, directory = new_workspace(run, "metadata", "sealed")
    if directory is None:
        return
    canonical, protected, _, registries = register_sites()
    train_sites = {r["registered_domain"] for r in data.tasks.values()}
    physical_dev = {str((Path(r["raw_directory"]) / "client_outer.pcap").resolve()) for r in data.tasks.values()}
    snapshot_excluded = {r["attempt_id"] for r in rows(data.snapshot / "exclusions.jsonl")
                         if r.get("reason") == "effective_domain_reserved"}
    source_hashes = {str(p): sha256(p) for p in registries}
    accepted = {}
    for region in ("chicago", "tokyo", "singapore"):
        for job in ("c1-intervention", "c2-pure-w1", "c3-carrier-family", "c3-success-fill"):
            root = V3 / "regions" / region / job
            manifest = root / "metadata/collection_accepted_manifest.jsonl"
            if not manifest.exists():
                manifest = root / "metadata/attempts.jsonl"
            source_hashes[str(manifest)] = sha256(manifest)
            for row in rows(manifest):
                if "status" in row and row["status"] != "eligible_task":
                    continue
                if row.get("pcap_retained") is False:
                    continue
                if str(row.get("site_partition", "")).lower() not in PROTECTED and row["attempt_id"] not in snapshot_excluded:
                    continue
                row = dict(row, region=region, campaign_id=job,
                           raw_directory=row.get("raw_directory") or str(root / "raw" / row["attempt_id"]))
                key = (region, job, row["task_id"])
                old = accepted.get(key)
                if old is None or (row.get("end_epoch") or 0) > (old.get("end_epoch") or 0):
                    accepted[key] = row
    # The physical core confirmation captures are registered in the original WS0
    # task table. Their original result metadata is rechecked, never their events.
    legacy = Path("/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws0-physical-input/task_manifest.jsonl")
    source_hashes[str(legacy)] = sha256(legacy)
    for row in rows(legacy):
        if row.get("source_dataset") == "d1-formal-20261104" and row.get("sealed"):
            accepted[(row["region"], row["campaign_id"], row["task_id"])] = row
    sealed = V3 / "c6-heldout-workload/registry/sealed_manifest.json"
    source_hashes[str(sealed)] = sha256(sealed)
    capture_seal = read_json(sealed)
    if capture_seal.get("model_features_extracted") is not False or capture_seal["accepted_tasks"] != 2353:
        raise ValueError("Unexpected C6 seal state")
    candidates = list(accepted.values()) + capture_seal["attempts"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        tasks = list(pool.map(lambda row: normalize_metadata(row, canonical, train_sites), candidates))
    selected, exclusions, seen_paths, seen_attempts = [], [], set(), set()
    for task in tasks:
        physical = str((Path(task["raw_directory"]) / "client_outer.pcap").resolve())
        if physical in physical_dev:
            exclusions.append(dict(attempt_uid=task["attempt_uid"], reason="already_in_development_snapshot"))
            continue
        if physical in seen_paths or task["attempt_id"] in seen_attempts:
            exclusions.append(dict(attempt_uid=task["attempt_uid"], reason="duplicate_physical_capture"))
            continue
        if task["workload_type"] == "W1" and str(task["site_partition"]).lower() not in PROTECTED and task["registered_domain"] not in protected:
            exclusions.append(dict(attempt_uid=task["attempt_uid"], reason="effective_destination_not_reserved"))
            continue
        seen_paths.add(physical); seen_attempts.add(task["attempt_id"]); selected.append(task)
    domain_folds = {}
    for task in selected:
        if task["workload_type"] != "W6" and task.get("site_fold") in range(5):
            domain = task["registered_domain"]
            if domain in domain_folds and domain_folds[domain] != task["site_fold"]:
                raise ValueError("Conflicting registered sealed site fold")
            domain_folds[domain] = task["site_fold"]
    for task in selected:
        if task["workload_type"] == "W6":
            task["site_fold"] = fold42(task.get("pair_key") or task["task_uid"])
        else:
            task["site_fold"] = domain_folds.setdefault(task["registered_domain"], fold42(task["registered_domain"]))
    groups = defaultdict(list)
    for task in selected:
        groups[(task["workload_type"], canonical_carrier(task))].append(task)
    counts = []
    for (load, carrier), members in sorted(groups.items()):
        for fold in range(5):
            reference = [r for r in members if r["site_fold"] != fold]
            evaluation = [r for r in members if r["site_fold"] == fold]
            assert not {r["attempt_uid"] for r in reference} & {r["attempt_uid"] for r in evaluation}
            counts.append(dict(workload=load, carrier=carrier, fold=fold,
                reference_visits=len(reference), reference_pure_visits=sum(r["condition"] == "pure" for r in reference),
                reference_top_visits=sum(r["condition"] == "top" for r in reference), evaluation_visits=len(evaluation),
                capture_level_flow_metadata=sum(r["capture_flow_metadata_count"] for r in reference),
                scorable_reference_flow_count=None, reference_support_exact=False,
                n_min_100_status="requires_scoring_then_explicit_source_policy_if_insufficient",
                n_min_200_status="sensitivity_only"))
    write_rows(directory / "tasks.jsonl", selected)
    write_rows(directory / "exclusions.jsonl", exclusions)
    dump_csv(directory / "reference_quantity.csv", counts)
    write_json(directory / "domain_folds.json", domain_folds)
    receipt = dict(registered_at=now(), tasks=len(selected),
        source_metadata_sha256=source_hashes, task_manifest_sha256=sha256(directory / "tasks.jsonl"),
        reference_quantity_sha256=sha256(directory / "reference_quantity.csv"),
        by_workload=dict(Counter(t["workload_type"] for t in selected)),
        by_partition=dict(Counter(str(t["site_partition"]) for t in selected)),
        metadata_only=True, pcap_content_read=False, model_features_extracted=False,
        support_statement="Visit counts and capture-level flow metadata do not certify scoreable per-group support.")
    finish_workspace(target, directory, ["tasks.jsonl", "exclusions.jsonl", "reference_quantity.csv", "domain_folds.json"], **receipt)
    print("G2_A4_SEALED_METADATA_REGISTERED", len(selected), receipt["by_workload"], flush=True)


def legacy_module():
    spec = importlib.util.spec_from_file_location("g2_a4_w1_extractor", LEGACY_EXTRACTOR)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    module.FLOW_BY_TASK = {}
    return module


def extract_one(task, legacy):
    if task["workload_type"] == "W1":
        metadata, features, lengths, error = legacy.task_features(task)
        if error:
            raise ValueError(f"W1 extraction failed: {error}")
        return metadata, features, lengths
    _, modeled, _ = extract(task)
    return ([flow for flow, _, _, _ in modeled], [x for _, x, _, _ in modeled],
            [n for _, _, n, _ in modeled])


def stage_receipt(directory, stage, outputs):
    write_json(directory / f"stage_{stage}.json", dict(stage=stage, completed_at=now(),
        outputs_sha256={str(Path(name)): sha256(directory / name) for name in outputs}))


def hash_inputs(freeze, tasks, directory):
    records = []
    if freeze["mode"] == "rehearsal" and not freeze.get("raw_path_rehearsal"):
        snapshot = Path(freeze["base"]) / "snapshot"
        source = read_json(Path(freeze["base"]) / "snapshot.json")
        for name in ("features.npy", "lengths.npy", "task_manifest.jsonl", "flow_manifest.jsonl"):
            digest = sha256(snapshot / name)
            if digest != source["files_sha256"][name]:
                raise ValueError("Rehearsal source hash differs")
            records.append(dict(path=str(snapshot / name), sha256=digest, registration="immutable development snapshot"))
        receipt = Path(freeze["verified_development_pcap_receipt"])
        if sha256(receipt) != freeze["verified_development_pcap_receipt_sha256"]:
            raise ValueError("Development PCAP regression receipt differs")
        records.append(dict(path=str(receipt), sha256=sha256(receipt), registration="previous full PCAP extraction proof"))
        write_rows(directory / "pcap_hashes.jsonl", records)
        stage_receipt(directory, 2, ["pcap_hashes.jsonl"])
        return
    for index, task in enumerate(tasks, 1):
        for name, registered in task["pcap_paths"].items():
            path = Path(registered)
            if path != Path(task["raw_directory"]) / name or path.is_symlink():
                raise ValueError("Unregistered capture path")
            digest = sha256(path)
            expected = task["pcap_sha256"].get(name)
            if expected and expected != digest:
                raise ValueError("Sealed PCAP hash mismatch: " + task["attempt_uid"] + "/" + name)
            records.append(dict(attempt_uid=task["attempt_uid"], view=name, path=str(path), sha256=digest,
                                registration=task["pcap_hash_registration"]))
        if index % 1000 == 0:
            print("SEALED_HASH", index, len(tasks), flush=True)
    write_rows(directory / "pcap_hashes.jsonl", records)
    stage_receipt(directory, 2, ["pcap_hashes.jsonl"])


def extract_inputs(freeze, tasks, directory):
    output = directory / "extracted"; output.mkdir()
    if freeze["mode"] == "rehearsal" and not freeze.get("raw_path_rehearsal"):
        base = Path(freeze["base"])
        snapshot = base / "snapshot"
        verified = read_json(base / "snapshot.json")
        for name in ("features.npy", "lengths.npy", "flow_manifest.jsonl", "task_manifest.jsonl"):
            if sha256(snapshot / name) != verified["files_sha256"][name]:
                raise ValueError("Development rehearsal snapshot changed")
        old_receipt = Path(freeze["verified_development_pcap_receipt"])
        if sha256(old_receipt) != freeze["verified_development_pcap_receipt_sha256"]:
            raise ValueError("Original development PCAP rehearsal receipt changed")
        originals = {task["original_attempt_uid"]: task for task in tasks}
        indices, metadata = [], []
        for i, flow in enumerate(rows(snapshot / "flow_manifest.jsonl")):
            task = originals.get(flow["attempt_uid"])
            if task is not None:
                indices.append(i)
                row = dict(flow, original_candidate_id=flow["candidate_id"], candidate_id="rehearsal/" + flow["candidate_id"],
                           attempt_uid=task["attempt_uid"], task_uid=task["task_uid"], pair_key=task.get("pair_key"))
                metadata.append(row)
        values = np.load(snapshot / "features.npy", mmap_mode="r")[indices]
        lengths = np.load(snapshot / "lengths.npy", mmap_mode="r")[indices]
        basis = "Immutable frozen development tensors; original full PCAP extraction receipt verified. New raw-path checks are separate."
    else:
        legacy = legacy_module()
        metadata, values, lengths = [], [], []
        with ThreadPoolExecutor(max_workers=8) as pool:
            for index, (flows, x, n) in enumerate(pool.map(lambda task: extract_one(task, legacy), tasks), 1):
                metadata.extend(flows); values.extend(x); lengths.extend(n)
                if index % 250 == 0:
                    print("SEALED_EXTRACT", index, len(tasks), flush=True)
        values = np.asarray(values, dtype=np.float32); lengths = np.asarray(lengths, dtype=np.int32)
        basis = "Same frozen legacy W1 / M0-prime physical extractor, applied once after method freeze."
    if len({r["candidate_id"] for r in metadata}) != len(metadata):
        raise ValueError("Duplicate extracted flow identity")
    write_rows(output / "task_manifest.jsonl", tasks)
    write_rows(output / "flow_manifest.jsonl", metadata)
    np.save(output / "features.npy", values); np.save(output / "lengths.npy", lengths)
    write_json(output / "provenance.json", dict(tasks=len(tasks), flows=len(metadata), extraction_basis=basis,
        features_shape=list(values.shape), scorable_up=int((lengths[:, 0] > 0).sum()),
        scorable_down=int((lengths[:, 1] > 0).sum()), extraction_code_sha256=sha256(Path(__file__))))
    stage_receipt(directory, 3, ["extracted/" + name for name in
        ("task_manifest.jsonl", "flow_manifest.jsonl", "features.npy", "lengths.npy", "provenance.json")])


def execute_pipeline_stage(out, stage, inputs, action):
    if (out / f"stage_{stage}.json").exists():
        validate_stage(out, stage); return
    pending = out / f"stage_{stage}.pending.json"
    if pending.exists():
        publish_stage(out, Path(runtime_load(pending)["workspace"]), stage); return
    workspace = out / ".stage-workspaces" / f"stage-{stage}" / uuid.uuid4().hex
    workspace.mkdir(parents=True)
    for name in inputs:
        source = out / name
        (workspace / name).symlink_to(source.resolve(), target_is_directory=source.is_dir())
    action(workspace)
    publish_stage(out, workspace, stage)


def score_context_payload(job):
    method, extracted, output = job
    extracted, output = Path(extracted), Path(output)
    bundle = read_json(Path(method["selected"]))
    for model in bundle["models"]:
        if sha256(Path(model["checkpoint"])) != method["checkpoint_sha256"][str(model["seed"])]:
            raise ValueError("Frozen checkpoint changed")
    features = np.load(extracted / "features.npy", mmap_mode="r")
    lengths = np.load(extracted / "lengths.npy", mmap_mode="r")
    coordinate = 0 if method["direction"] == "up" else 1
    values = {}
    for model in bundle["models"]:
        traces = replay_cpu(bundle, model, features[:, coordinate], lengths[:, coordinate])
        maxima = np.full(len(lengths), np.nan, dtype=np.float32)
        for i, trace in traces.items():
            maxima[i] = float(np.max(trace))
        if not np.isfinite(maxima[lengths[:, coordinate] > 0]).all():
            raise ValueError("Nonfinite frozen-model score")
        values[str(model["seed"])] = maxima
    np.savez_compressed(output / (method["context"] + ".npz"), **values)
    return method["context"]


def initialize_scoring():
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)


def score_inputs(freeze, directory):
    output = directory / "model_scores"; output.mkdir()
    jobs = [(method, str(directory / "extracted"), str(output)) for method in freeze["models"]]
    with ProcessPoolExecutor(max_workers=8, initializer=initialize_scoring) as executor:
        for future in as_completed([executor.submit(score_context_payload, job) for job in jobs]):
            print("SEALED_SCORE", future.result(), flush=True)
    write_json(output / "provenance.json", dict(model_count=len(jobs), checkpoint_selection="frozen five folds and three seeds; no target selection",
                                               calibration_score="per-flow maximum over frozen causal prefix", completed_at=now()))
    stage_receipt(directory, 4, [str(p.relative_to(directory)) for p in sorted(output.iterdir())])


def population(task):
    return "confirmation_W1" if task["workload_type"] == "W1" else "C6_" + task["workload_type"]


def load_target(directory):
    extracted = Path(directory) / "extracted"
    tasks = {row["attempt_uid"]: row for row in rows(extracted / "task_manifest.jsonl")}
    flows = list(rows(extracted / "flow_manifest.jsonl"))
    values = np.load(extracted / "features.npy", mmap_mode="r")
    lengths = np.load(extracted / "lengths.npy", mmap_mode="r")
    groups = defaultdict(list)
    for i, flow in enumerate(flows):
        groups[flow["attempt_uid"]].append(i)
    return tasks, flows, values, lengths, groups


def arrays_for_model(freeze, method, seed, directory, data, target):
    tasks, flows, values, lengths, by_attempt = target
    coordinate = 0 if method["direction"] == "up" else 1
    with np.load(Path(directory) / "model_scores" / (method["context"] + ".npz")) as saved:
        scores = saved[str(seed)].astype(float)
    plan, _, fit, evaluations_map = data.split(method["context"])
    source_evaluation = [i for uid in evaluations_map["heldout_site"] for i in data.flows_by_attempt[uid]]
    source_ids = sorted(set(fit["expanded_calibration"]) | set(source_evaluation))
    dev_scores = cached_scores(data, freeze["development_run"], method["context"], seed)
    original_scores = dev_scores[source_ids]
    if np.any((data.lengths[source_ids, coordinate] > 0) & ~np.isfinite(original_scores)):
        raise ValueError("The frozen development score cache is incomplete")
    n = lengths[:, coordinate]
    duration = np.sum(np.expm1(values[:, coordinate, :, 2]) * (np.arange(256)[None, :] < n[:, None]), axis=1) / 1000
    def cluster(task):
        return "session:" + task["attempt_uid"] if task["workload_type"] == "W6" else "site:" + task["registered_domain"]
    arrays = dict(score=np.concatenate((scores, original_scores)),
        top=np.asarray([row["condition"] == "top" for row in flows] + [data.flows[i]["condition"] == "top" for i in source_ids]),
        carrier=np.asarray([canonical_carrier(tasks[r["attempt_uid"]]) for r in flows] + [canonical_carrier(data.flows[i]) for i in source_ids]),
        endpoint=np.asarray([(str(tasks[r["attempt_uid"]]["proxy_ip"]) + ":" + str(tasks[r["attempt_uid"]]["proxy_port"]))
                             if tasks[r["attempt_uid"]].get("proxy_ip") and tasks[r["attempt_uid"]].get("proxy_port")
                             else "unmapped" for r in flows] + ["source" for _ in source_ids]),
        workload=np.asarray([workload(tasks[r["attempt_uid"]]) for r in flows] + [workload(data.flows[i]) for i in source_ids]),
        task=np.asarray([r["task_uid"] for r in flows] + [data.flows[i]["task_uid"] for i in source_ids]),
        cluster=np.asarray([cluster(tasks[r["attempt_uid"]]) for r in flows] + [cluster(data.tasks[data.flows[i]["attempt_uid"]]) for i in source_ids]),
        duration=np.concatenate((duration, np.zeros(len(source_ids)))),
        length=np.concatenate((n, data.lengths[source_ids, coordinate])),
        target_origin=np.arange(len(flows) + len(source_ids)) < len(flows))
    source_positions = {i: len(flows) + p for p, i in enumerate(source_ids)}
    source_ref = np.asarray([source_positions[i] for i in fit["expanded_calibration"]], dtype=np.int64)
    source_eval = np.asarray([source_positions[i] for i in source_evaluation], dtype=np.int64)
    return arrays, source_ref, source_eval


def calibrate_context(job):
    freeze, method, directory = job
    directory = Path(directory)
    data = FrozenDevelopment(Path(freeze["base"]))
    target = load_target(directory)
    tasks, flows, _, _, by_attempt = target
    output = directory / "calibrators" / (method["context"] + ".jsonl.gz")
    fold = method["fold"]
    populations = sorted({population(t) for t in tasks.values()})
    with gzip.open(output, "xt", encoding="utf-8", compresslevel=1) as handle:
        count = 0
        for seed in (42, 43, 44):
            arrays, source_ref, source_evaluation = arrays_for_model(freeze, method, seed, directory, data, target)
            for pop in populations:
                ref_tasks = [uid for uid, task in tasks.items() if population(task) == pop and task["site_fold"] != fold]
                eval_tasks = [uid for uid, task in tasks.items() if population(task) == pop and task["site_fold"] == fold]
                if not eval_tasks:
                    continue
                reference = np.asarray([i for uid in ref_tasks for i in by_attempt[uid]], dtype=np.int64)
                assessed = np.asarray([i for uid in eval_tasks for i in by_attempt[uid]], dtype=np.int64)
                assessed = np.unique(np.concatenate((assessed, source_evaluation)))
                if set(ref_tasks) & set(eval_tasks):
                    raise ValueError("Opening reference/evaluation overlap")
                pure = reference[~arrays["top"][reference]]
                source_pure = source_ref[~arrays["top"][source_ref]]
                contaminants = [np.asarray(by_attempt[uid], dtype=np.int64) for uid in sorted(ref_tasks)
                                if tasks[uid]["condition"] == "top"]
                for fraction in (1., *FRACTIONS):
                    for prevalence in PREVALENCES:
                        rng = np.random.default_rng(42)
                        for repetition in range(200):
                            chosen = mix_pure(rng, arrays, pure, source_pure, fraction)
                            all_reference = add_top_tasks(rng, arrays, chosen, contaminants, prevalence)
                            reference_scores = all_reference[np.isfinite(arrays["score"][all_reference])]
                            contamination = float(arrays["top"][reference_scores].mean()) if len(reference_scores) else 0.
                            for n_min in (100, 200):
                                _, _, groups, _ = policy(arrays, reference_scores, assessed, "carrier", n_min,
                                    "naive", method["thresholds"][str(seed)]["w1_common"], contamination)
                                write_line(handle, dict(context=method["context"], direction=method["direction"],
                                    fold=fold, seed=seed, population=pop, target_fraction=fraction,
                                    prevalence=prevalence, repetition=repetition, n_min=n_min,
                                    primary=n_min == 100 and fraction == 1 and prevalence == .001,
                                    source_threshold=method["thresholds"][str(seed)]["w1_common"],
                                    reference_candidates=len(all_reference), reference_scored=len(reference_scores),
                                    reference_sha256=digest_ids(all_reference.tolist()),
                                    reference_actual_contamination=contamination,
                                    reference_target_fraction=float(arrays["target_origin"][reference_scores].mean()) if len(reference_scores) else None,
                                    reference_role="all four non-evaluation target folds; independent source calibration only",
                                    groups=groups))
                                count += 1
    return method["context"], count


def calibrate_inputs(freeze, directory):
    (directory / "calibrators").mkdir()
    jobs = [(freeze, method, str(directory)) for method in freeze["models"]]
    totals = {}
    with ProcessPoolExecutor(max_workers=8) as executor:
        for future in as_completed([executor.submit(calibrate_context, job) for job in jobs]):
            context, count = future.result(); totals[context] = count
            print("SEALED_CALIBRATED", context, count, flush=True)
    write_json(directory / "calibrators/provenance.json", dict(instances=totals,
        grouping="canonical carrier, never endpoint", rules="naive 99% quantile", n_min=[100, 200],
        reference_prevalences=list(PREVALENCES), source_fallback="frozen original source threshold; not global recalibration"))
    stage_receipt(directory, 5, [str(p.relative_to(directory)) for p in sorted((directory / "calibrators").iterdir())])


def evaluation_scopes(arrays, target_ids, source_eval, fraction, tasks, flows, method):
    assessed, initial = scenario_scopes(arrays, target_ids, source_eval, fraction)
    scopes = {key: assessed[pos] for key, pos in initial.items()}
    for key in list(scopes):
        if key.startswith("target_carrier:") or key.startswith("pool_carrier:"):
            continue
        if key.startswith("pool_workload:"):
            continue
    if fraction == 1:
        strata = defaultdict(list)
        for i in target_ids:
            task = tasks[flows[int(i)]["attempt_uid"]]
            if task["workload_type"] in {"W1", "W7"}:
                strata["site:" + task["registered_domain"]].append(int(i))
            if task["workload_type"] == "W1":
                strata["partition:" + str(task["site_partition"])].append(int(i))
                strata["carrier_exposure:" + ("seen" if canonical_carrier(task) in method["trained_carriers"] else "new")].append(int(i))
                strata["destination_exposure:" + ("seen" if task["registered_domain"] in method.get("trained_sites", []) else "new")].append(int(i))
            if task["workload_type"] == "W7":
                strata["conditional_support:" + str(task["conditional_request_supported"])].append(int(i))
            strata["region:" + task["region"]].append(int(i))
        scopes.update({key: np.asarray(ids, dtype=np.int64) for key, ids in strata.items()})
    union = np.unique(np.concatenate(list(scopes.values())))
    positions = {int(i): p for p, i in enumerate(union)}
    scopes = {key: np.asarray([positions[int(i)] for i in ids]) for key, ids in scopes.items()}
    return union, scopes


def group_counter(arrays, assessed, scopes):
    names = list(scopes)
    row_ids = np.concatenate([np.repeat(i, len(scopes[name])) for i, name in enumerate(names)])
    col_ids = np.concatenate([scopes[name] for name in names])
    matrix = csr_matrix((np.ones(len(row_ids), dtype=np.int8), (row_ids, col_ids)), shape=(len(names), len(assessed)))
    top = arrays["top"][assessed]; scored = np.isfinite(arrays["score"][assessed])
    denominators = matrix @ np.stack((~top, top, scored & ~top, scored & top), axis=1).astype(np.int64)
    auc = []
    for name in names:
        selected = scopes[name]
        valid = scored[selected]
        labels = top[selected][valid]
        auc.append(float(roc_auc_score(labels, arrays["score"][assessed[selected]][valid])) if len(set(labels)) == 2 else None)
    return names, matrix, denominators, top, scored, auc


def count_alerts(counter, alerts, active):
    names, matrix, denominator, top, scored, auc = counter
    values = matrix @ np.stack((alerts & ~top, alerts & top,
                                active & ~top, active & top, alerts & active & ~top,
                                alerts & active & top), axis=1).astype(np.int64)
    result = []
    for i, name in enumerate(names):
        n, p, sn, sp = (int(v) for v in denominator[i]); fp, tp, an, ap, afp, atp = (int(v) for v in values[i])
        result.append(dict(scope=name, negative=n, positive=p, scored_negative=sn, scored_positive=sp,
            fp=fp, tp=tp, fpr=fp/n if n else None, recall=tp/p if p else None,
            coverage=(sn+sp)/(n+p) if n+p else None, alert_fraction=(fp+tp)/(n+p) if n+p else None,
            calibration_coverage=(an+ap)/(n+p) if n+p else 0., calibrated_negative=an, calibrated_positive=ap,
            calibrated_fp=afp, calibrated_tp=atp, source_fallback_negative=n-an, source_fallback_positive=p-ap,
            source_fallback_fp=fp-afp, source_fallback_tp=tp-atp, auroc=auc[i]))
    return result


def task_view(tasks, flows, assessed, arrays, population_name, fold, method):
    ids = [uid for uid, task in tasks.items() if population(task) == population_name and task["site_fold"] == fold]
    position = {uid: i for i, uid in enumerate(ids)}
    local, owner = [], []
    for column, index in enumerate(assessed):
        if index < len(flows):
            uid = flows[int(index)]["attempt_uid"]
            if uid in position:
                local.append(column); owner.append(position[uid])
    local, owner = np.asarray(local, dtype=np.int64), np.asarray(owner, dtype=np.int64)
    matrix = csr_matrix((np.ones(len(local), np.int8), (owner, local)), shape=(len(ids), len(assessed)))
    values = np.full(len(ids), -np.inf)
    if len(local):
        np.maximum.at(values, owner, np.nan_to_num(arrays["score"][assessed[local]], nan=-np.inf))
    values[~np.isfinite(values)] = np.nan
    scopes = {"target": np.arange(len(ids), dtype=np.int64)}
    strata = defaultdict(list)
    for i, uid in enumerate(ids):
        task = tasks[uid]
        strata["target_carrier:" + canonical_carrier(task)].append(i)
        strata["region:" + task["region"]].append(i)
        if task["workload_type"] in {"W1", "W7"}:
            strata["site:" + task["registered_domain"]].append(i)
        if task["workload_type"] == "W1":
            strata["partition:" + str(task["site_partition"])].append(i)
            strata["carrier_exposure:" + ("seen" if canonical_carrier(task) in method["trained_carriers"] else "new")].append(i)
            strata["destination_exposure:" + ("seen" if task["registered_domain"] in method.get("trained_sites", []) else "new")].append(i)
        if task["workload_type"] == "W7":
            strata["conditional_support:" + str(task["conditional_request_supported"])].append(i)
    scopes.update({key: np.asarray(v, dtype=np.int64) for key, v in strata.items()})
    tiny = dict(score=values, top=np.asarray([tasks[uid]["condition"] == "top" for uid in ids]))
    counter = group_counter(tiny, np.arange(len(ids)), scopes)
    return ids, matrix, counter


def evaluate_context_payload(job):
    freeze, method, directory = job
    directory = Path(directory); data = FrozenDevelopment(Path(freeze["base"])); target = load_target(directory)
    tasks, flows, _, _, by_attempt = target
    fold = method["fold"]; output = directory / "evaluation" / method["context"]; output.mkdir()
    collected, support, predictions = defaultdict(list), [], {}
    caches = {}
    with gzip.open(directory / "calibrators" / (method["context"] + ".jsonl.gz"), "rt", encoding="utf-8") as incoming, \
         gzip.open(output / "repetitions.jsonl.gz", "xt", encoding="utf-8", compresslevel=1) as trace:
        for line in incoming:
            instance = json.loads(line); seed, pop = instance["seed"], instance["population"]
            fraction, prevalence, n_min = instance["target_fraction"], instance["prevalence"], instance["n_min"]
            cache_key = (seed, pop, fraction)
            if cache_key not in caches:
                arrays, _, source_eval = arrays_for_model(freeze, method, seed, directory, data, target)
                ids = np.asarray([i for uid, task in tasks.items() if population(task) == pop and task["site_fold"] == fold for i in by_attempt[uid]], dtype=np.int64)
                assessed, scopes = evaluation_scopes(arrays, ids, source_eval, fraction, tasks, flows, method)
                counter = group_counter(arrays, assessed, scopes)
                source_threshold = method["thresholds"][str(seed)]["w1_common"]
                base_alerts = np.isfinite(arrays["score"][assessed]) & (arrays["score"][assessed] >= source_threshold)
                full_threshold = method["thresholds"][str(seed)]["full_source"]
                full_alerts = np.isfinite(arrays["score"][assessed]) & (arrays["score"][assessed] >= full_threshold)
                baseline = {r["scope"]: r for r in count_alerts(counter, base_alerts, np.zeros(len(assessed), bool))}
                full_baseline = {r["scope"]: r for r in count_alerts(counter, full_alerts, np.zeros(len(assessed), bool))}
                task_data = None
                if fraction == 1:
                    task_ids, task_matrix, task_counter = task_view(tasks, flows, assessed, arrays, pop, fold, method)
                    task_original = np.asarray(task_matrix @ base_alerts.astype(np.int64)).ravel() > 0
                    task_full = np.asarray(task_matrix @ full_alerts.astype(np.int64)).ravel() > 0
                    task_base = {r["scope"]: r for r in count_alerts(task_counter, task_original, np.zeros(len(task_ids), bool))}
                    task_full_base = {r["scope"]: r for r in count_alerts(task_counter, task_full, np.zeros(len(task_ids), bool))}
                    task_data = task_ids, task_matrix, task_counter, task_base, task_full_base
                caches[cache_key] = arrays, assessed, scopes, counter, baseline, full_baseline, base_alerts, task_data
            arrays, assessed, scopes, counter, baseline, full_baseline, base_alerts, task_data = caches[cache_key]
            carriers = arrays["carrier"][assessed]
            threshold = np.asarray([instance["groups"].get(str(c), {}).get("threshold", instance["source_threshold"]) for c in carriers], dtype=float)
            threshold[np.isnan(threshold)] = float("inf")
            active = np.asarray([instance["groups"].get(str(c), {}).get("calibrated", False) for c in carriers])
            alerts = np.isfinite(arrays["score"][assessed]) & (arrays["score"][assessed] >= threshold)
            primary = instance["primary"]
            for result in count_alerts(counter, alerts, active):
                scope = result["scope"]
                detail_scope = scope.startswith(("site:", "partition:", "carrier_exposure:", "destination_exposure:", "conditional_support:", "region:"))
                if detail_scope and not primary:
                    continue
                base = baseline[scope]
                result.update(source_fp=base["fp"], source_tp=base["tp"], source_fpr=base["fpr"], source_recall=base["recall"],
                    full_source_fp=full_baseline[scope]["fp"], full_source_tp=full_baseline[scope]["tp"],
                    full_source_fpr=full_baseline[scope]["fpr"], full_source_recall=full_baseline[scope]["recall"],
                    source_threshold=instance["source_threshold"], seen_source_recall=None,
                    reference_size=instance["reference_scored"], reference_candidates=instance["reference_candidates"],
                    reference_contamination=instance["reference_actual_contamination"],
                    target_fraction_realized=instance["reference_target_fraction"],
                    calibrated_groups=sum(g["calibrated"] for g in instance["groups"].values()),
                    source_fallback_groups=sum(not g["calibrated"] for g in instance["groups"].values()))
                key = (seed, pop, fraction, prevalence, n_min, scope, "flow")
                collected[key].append(result)
                write_line(trace, dict(context=method["context"], direction=method["direction"], fold=fold,
                    seed=seed, population=pop, target_fraction=fraction, prevalence=prevalence,
                    n_min=n_min, repetition=instance["repetition"], primary=primary, unit="flow", **result))
            if primary and task_data is not None:
                task_ids, task_matrix, task_counter, task_base, task_full_base = task_data
                task_alert = np.asarray(task_matrix @ alerts.astype(np.int64)).ravel() > 0
                task_active = np.asarray([instance["groups"].get(canonical_carrier(tasks[uid]), {}).get("calibrated", False) for uid in task_ids])
                for result in count_alerts(task_counter, task_alert, task_active):
                    scope = result["scope"]; base_row = task_base[scope]; full_row = task_full_base[scope]
                    result.update(source_fp=base_row["fp"], source_tp=base_row["tp"], source_fpr=base_row["fpr"],
                        source_recall=base_row["recall"], full_source_fp=full_row["fp"], full_source_tp=full_row["tp"],
                        full_source_fpr=full_row["fpr"], full_source_recall=full_row["recall"],
                        source_threshold=instance["source_threshold"], seen_source_recall=None,
                        reference_size=instance["reference_scored"], reference_candidates=instance["reference_candidates"],
                        reference_contamination=instance["reference_actual_contamination"],
                        target_fraction_realized=instance["reference_target_fraction"])
                    unit = "session" if pop == "C6_W6" else "visit"
                    key = (seed, pop, fraction, prevalence, n_min, scope, unit)
                    collected[key].append(result)
                    write_line(trace, dict(context=method["context"], direction=method["direction"], fold=fold,
                        seed=seed, population=pop, target_fraction=fraction, prevalence=prevalence,
                        n_min=n_min, repetition=instance["repetition"], primary=True, unit=unit, **result))
            if primary:
                ids = assessed[scopes["target"]]
                target_alerts = alerts[scopes["target"]]
                pred_key = f"{seed}:{pop}"
                if pred_key not in predictions:
                    predictions[pred_key] = np.zeros((200, len(ids)), dtype=np.bool_)
                    predictions[pred_key + ":index"] = ids
                    predictions[pred_key + ":source"] = base_alerts[scopes["target"]]
                    predictions[pred_key + ":score"] = arrays["score"][ids].astype(np.float32)
                predictions[pred_key][instance["repetition"]] = target_alerts
                if instance["repetition"] == 0:
                    support.extend(dict(context=method["context"], direction=method["direction"], fold=fold,
                        seed=seed, population=pop, carrier=key, **value) for key, value in instance["groups"].items())
    records = []
    for key, values in collected.items():
        seed, pop, fraction, prevalence, n_min, scope, unit = key
        records.append(summarize_trials(dict(context=method["context"], direction=method["direction"], fold=fold,
            seed=seed, population=pop, target_fraction=fraction, prevalence=prevalence, n_min=n_min,
            rule="naive", grouping="carrier", scope=scope, unit=unit,
            primary=n_min==100 and fraction==1 and prevalence==.001), values))
    dump_csv(output / "metrics.csv", records)
    dump_csv(output / "group_support.csv", support)
    np.savez_compressed(output / "primary_predictions.npz", **predictions)
    write_json(output / "complete.json", dict(status="complete", metric_rows=len(records),
        outputs_sha256={name: sha256(output / name) for name in
            ["metrics.csv", "group_support.csv", "primary_predictions.npz", "repetitions.jsonl.gz"]}))
    return method["context"], len(records)


def evaluate_inputs(freeze, directory):
    (directory / "evaluation").mkdir()
    jobs = [(freeze, method, str(directory)) for method in freeze["models"]]
    with ProcessPoolExecutor(max_workers=8) as executor:
        for future in as_completed([executor.submit(evaluate_context_payload, job) for job in jobs]):
            print("SEALED_EVALUATED", *future.result(), flush=True)
    output = [p for p in sorted((directory / "evaluation").rglob("*")) if p.is_file()]
    stage_receipt(directory, 6, [str(p.relative_to(directory)) for p in output])


def summarize_inputs(freeze, directory):
    records, support = [], []
    for path in sorted((directory / "evaluation").glob("*/metrics.csv")):
        with path.open(encoding="utf-8", newline="") as handle:
            records.extend(csv.DictReader(handle))
        with (path.parent / "group_support.csv").open(encoding="utf-8", newline="") as handle:
            support.extend(csv.DictReader(handle))
    dump_csv(directory / "opening_metrics.csv", records)
    dump_csv(directory / "opening_group_support.csv", support)
    target = load_target(directory)
    tasks, flows, _, _, _ = target
    populations = sorted({population(task) for task in tasks.values()})
    summaries = []
    for direction in ("up", "down"):
        methods = [m for m in freeze["models"] if m["direction"] == direction]
        for seed in (42, 43, 44):
            for pop in populations:
                ids = np.asarray([i for i, flow in enumerate(flows) if population(tasks[flow["attempt_uid"]]) == pop], dtype=np.int64)
                if not len(ids):
                    continue
                positions = {int(i): p for p, i in enumerate(ids)}
                predicted = np.zeros((200, len(ids)), dtype=np.bool_)
                original = np.zeros(len(ids), dtype=np.bool_)
                scores = np.full(len(ids), np.nan)
                filled = np.zeros(len(ids), bool)
                for method in methods:
                    path = directory / "evaluation" / method["context"] / "primary_predictions.npz"
                    with np.load(path) as saved:
                        key = f"{seed}:{pop}"
                        if key not in saved:
                            continue
                        active = saved[key + ":index"]
                        local = np.asarray([positions[int(i)] for i in active])
                        if filled[local].any():
                            raise ValueError("A final evaluation candidate appears in multiple folds")
                        filled[local] = True
                        predicted[:, local] = saved[key]
                        original[local] = saved[key + ":source"]
                        scores[local] = saved[key + ":score"]
                if not filled.all():
                    raise ValueError("A final evaluation candidate was silently dropped")
                selected_flows = [flows[int(i)] for i in ids]
                top = np.asarray([r["condition"] == "top" for r in selected_flows])
                clusters = ["session:" + tasks[r["attempt_uid"]]["attempt_uid"] if pop == "C6_W6" else
                            "site:" + tasks[r["attempt_uid"]]["registered_domain"] for r in selected_flows]
                layout = bootstrap_layout(clusters, top)
                points = np.asarray([[metrics(top, scores, alert)[k] for k in ("fp", "tp", "fpr", "recall")]
                                     for alert in predicted], dtype=float)
                baseline = metrics(top, scores, original)
                bootstrap = np.asarray([bootstrap_rates(layout, top, alert) for alert in predicted])
                cluster_rates = np.ma.median(np.ma.masked_invalid(bootstrap), axis=0).filled(np.nan)
                row = dict(direction=direction, seed=seed, population=pop, unit="flow",
                    negative=int((~top).sum()), positive=int(top.sum()), scored=int(np.isfinite(scores).sum()),
                    original_fp=baseline["fp"], original_tp=baseline["tp"], original_fpr=baseline["fpr"],
                    original_recall=baseline["recall"], fp_median=float(np.median(points[:, 0])),
                    tp_median=float(np.median(points[:, 1])), fpr_median=float(np.median(points[:, 2])),
                    recall_median=float(np.median(points[:, 3])), independent_clusters=len(set(clusters)),
                    oracle=oracle_point(top, scores))
                for column, name in ((0, "fpr"), (1, "recall")):
                    row[name + "_mixture_interval"] = interval(points[:, column + 2])
                    row[name + "_cluster_interval"] = interval(cluster_rates[:, column])
                summaries.append(clean(row))
    write_json(directory / "opening_summary.json", dict(status="complete", completed_at=now(),
        mode=freeze["mode"], method="M0-prime + G2-A4 carrier naive q99 n100",
        main_configuration=dict(prevalence=.001, target_fraction=1., n_min=100),
        raw_metric_rows=len(records), summaries=summaries,
        sealed_inputs_used=freeze["mode"] == "sealed",
        repeated_models="Each target fold is evaluated by its frozen corresponding source model; aggregate unique candidates within each seed.",
        interpretation="Source-policy fallback is part of operational FPR; unsupported groups do not test the recalibration prediction."))
    stage_receipt(directory, 7, ["opening_metrics.csv", "opening_group_support.csv", "opening_summary.json"])


def freeze_models(base, development):
    data = FrozenDevelopment(base)
    models = []
    for context, plan in data.plan.items():
        if plan["axis"] != "site":
            continue
        bundle, selected = data.selected(context)
        fit = data.split(context)[2]
        # The selected path is located from the recorded fit rather than inferred
        # from checkpoint filenames, whose layouts differ between old and new runs.
        from run_m0_prime import digest_indices
        key = digest_indices(fit["train"], fit["calibration"], data.protocol["hidden_grid"])
        path = base / "fits" / f"{plan['direction']}-base-{key}" / "selected.json"
        cutoffs = read_json(development / "scores" / context / "source_thresholds.json")
        models.append(dict(context=context, fold=plan["fold"], direction=plan["direction"],
            selected=str(path), selected_sha256=sha256(path),
            checkpoint_sha256={str(seed): sha256(Path(record["checkpoint"])) for seed, record in selected.items()},
            thresholds=cutoffs, trained_carriers=sorted({canonical_carrier(data.flows[i]) for i in fit["train"]}),
            trained_sites=sorted({data.flows[i]["registered_domain"] for i in fit["train"]}),
            trained_workloads=sorted({workload(data.flows[i]) for i in fit["train"]})))
    return models


def code_hashes():
    import paper3_frozen_checkpoint, paper3_m0_prime_data, run_m0_baselines, outer_gate_models
    import ws0_physical_data, paper3_g2_a4_calibration, paper3_g2_a4_development, sealed_stage_runtime
    import run_m0_prime, paper3_m0_prime_protocol, paper3_m0_prime_preflight, paper3_supplement_sites
    import paper3_m1_threshold_audit, summarize_m0_prime
    modules = [paper3_frozen_checkpoint, paper3_m0_prime_data, run_m0_baselines, outer_gate_models,
               ws0_physical_data, paper3_g2_a4_calibration, paper3_g2_a4_development, sealed_stage_runtime,
               run_m0_prime, paper3_m0_prime_protocol, paper3_m0_prime_preflight, paper3_supplement_sites,
               paper3_m1_threshold_audit, summarize_m0_prime]
    paths = {Path(module.__file__).resolve() for module in modules}
    paths.update((Path(__file__).resolve(), LEGACY_EXTRACTOR))
    paths.update((Path(__file__).with_name("open_sealed.py"), Path(__file__).with_name("sealed_output_tables.py")))
    return {str(p): sha256(p) for p in sorted(paths)}


def prepare_rehearsal(base, development, run):
    target_path, root = new_workspace(run, "rehearsal", "pipeline")
    if root is None:
        return target_path / "method_freeze.json"
    data = FrozenDevelopment(base)
    tasks = []
    for original in data.tasks.values():
        if original["workload_type"] not in {"W1", "W4"} or original["target_stratum"] == "fixed":
            continue
        task = dict(original, original_attempt_uid=original["attempt_uid"],
            attempt_uid="rehearsal/" + original["attempt_uid"], task_uid="rehearsal/" + original["task_uid"],
            pair_key="rehearsal/" + original["pair_key"] if original.get("pair_key") else None,
            pcap_paths={view + ".pcap": str(Path(original["raw_directory"]) / (view + ".pcap")) for view in VIEWS},
            pcap_sha256={}, pcap_hash_registration="verified_development_snapshot",
            proxy_ip=original.get("proxy_ip") or (original.get("endpoint_configuration") or {}).get("proxy_ip"),
            proxy_port=original.get("proxy_port"), site_exposure="development_fixture",
            conditional_request_supported="not_applicable", sealed=False)
        if task["proxy_port"] is None:
            mapped = re.search(r"\bport\s+(\d+)\b", (original.get("endpoint_configuration") or {}).get("outer_filter") or "")
            if not mapped:
                raise ValueError("Missing fixture proxy endpoint")
            task["proxy_port"] = int(mapped[1])
        tasks.append(task)
    manifest = root / "manifest.jsonl"; write_rows(manifest, tasks)
    previous = base.parent / "paper3-m1-20261123T090709Z"
    receipt = previous.parent.parent / "diagnostics" / (previous.name + "-g4-rehearsal/rehearsal/opening_receipt.json")
    freeze = dict(status="frozen", mode="rehearsal", opening_authorized=False, frozen_at=now(),
        amendment_id="G2-A4", base=str(base), development_run=str(development), opening_directory=str(root / "output"),
        task_manifest=str(manifest), task_manifest_sha256=sha256(manifest), source_sha256=code_hashes(),
        models=freeze_models(base, development), verified_development_pcap_receipt=str(receipt),
        verified_development_pcap_receipt_sha256=sha256(receipt),
        checkpoint_policy="all 5 source folds x 3 seeds x both directions; no target model selection",
        primary=dict(grouping="carrier", rule="naive", n_min=100, beta=.01),
        entrypoint=str(Path(__file__).with_name("open_sealed.py")),
        source_policy="Frozen original w1_common threshold for unsupported carrier groups; no global recalibration fallback",
        predictions=dict(C6_W6="supported groups: FPR repair with recall loss",
                         C6_W7="supported groups: FPR repair with recall loss",
                         confirmation_W1="seen carriers/new destinations: recall noninferiority within 5 percentage points"))
    write_json(root / "method_freeze.json", freeze)
    return root / "method_freeze.json"


def preflight(path):
    freeze = read_json(path)
    if freeze["status"] != "frozen" or freeze["mode"] not in {"rehearsal", "sealed"}:
        raise ValueError("Method is not frozen")
    if freeze["mode"] == "sealed" and freeze.get("opening_authorized") is not True:
        raise ValueError("Real opening is not authorized")
    if freeze['primary'] != dict(grouping='carrier',rule='naive',n_min=100,beta=.01):
        raise ValueError('The prespecified primary method changed')
    if freeze['mode']=='sealed' and {m['context'] for m in freeze['models']}!={f'site-{d}-f{f}' for d in ('up','down') for f in range(5)}:
        raise ValueError('The frozen model matrix is incomplete')
    for name, digest in freeze["source_sha256"].items():
        if sha256(Path(name)) != digest:
            raise ValueError("Frozen source hash mismatch: " + name)
    if sha256(Path(freeze["task_manifest"])) != freeze["task_manifest_sha256"]:
        raise ValueError("Frozen metadata manifest changed")
    for method in freeze["models"]:
        if sha256(Path(method["selected"])) != method["selected_sha256"]:
            raise ValueError("Frozen checkpoint selection changed")
        for model in read_json(Path(method["selected"]))["models"]:
            if sha256(Path(model["checkpoint"])) != method["checkpoint_sha256"][str(model["seed"])]:
                raise ValueError("Frozen checkpoint bytes changed")
    output = Path(freeze["opening_directory"])
    if (output / "opening_receipt.json").exists():
        raise ValueError("Successful opening receipt exists; repeat opening refused")
    tasks = list(rows(Path(freeze["task_manifest"])))
    if len({t["attempt_uid"] for t in tasks}) != len(tasks):
        raise ValueError("Duplicate opening attempt identity")
    if freeze["mode"] == "rehearsal" and any(t.get("sealed") for t in tasks):
        raise ValueError("The rehearsal references a protected task")
    return freeze, output, tasks


def open_once(path, resume_reason=None):
    freeze, output, tasks = preflight(path)
    output.mkdir(parents=True, exist_ok=True)
    identity = dict(method_freeze_sha256=sha256(path), task_manifest_sha256=freeze["task_manifest_sha256"])
    owner = claim_owner(output, identity, resume_reason)
    if freeze['mode']=='sealed':
        for task in tasks:
            if sha256(Path(task['raw_directory'])/'result.json')!=task['result_metadata_sha256']:
                raise ValueError('Accepted capture metadata changed after method freeze')
        if (output/'stage_2.json').exists():
            validate_stage(output,2)
            for registered in rows(output/'pcap_hashes.jsonl'):
                if sha256(Path(registered['path']))!=registered['sha256']:
                    raise ValueError('Registered capture bytes changed before crash recovery')
    if not (output / "opening_started.json").exists():
        write_json(output / "opening_started.json", dict(started_at=now(), **identity))
    stages = [(2, (), lambda d: hash_inputs(freeze, tasks, d)),
              (3, (), lambda d: extract_inputs(freeze, tasks, d)),
              (4, ("extracted",), lambda d: score_inputs(freeze, d)),
              (5, ("extracted", "model_scores"), lambda d: calibrate_inputs(freeze, d)),
              (6, ("extracted", "model_scores", "calibrators"), lambda d: evaluate_inputs(freeze, d)),
              (7, ("extracted", "model_scores", "evaluation"), lambda d: summarize_inputs(freeze, d))]
    for stage, inputs, action in stages:
        execute_pipeline_stage(output, stage, inputs, action)
        print("OPEN_STAGE_COMPLETE", stage, flush=True)
    write_json(output / "opening_receipt.json", dict(status="complete", opened_at=now(), mode=freeze["mode"],
        sealed_inputs_used=freeze["mode"] == "sealed", owner=owner, resume_reason=resume_reason, **identity,
        stages_sha256={str(stage): sha256(output / f"stage_{stage}.json") for stage, _, _ in stages},
        outputs_sha256={name: sha256(output / name) for name in
            ["pcap_hashes.jsonl", "opening_metrics.csv", "opening_group_support.csv", "opening_summary.json"]}))
    print("G2_A4_OPENING_COMPLETE", output, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("metadata", "prepare-rehearsal", "open"))
    parser.add_argument("--base", type=Path)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--freeze", type=Path)
    parser.add_argument("--resume-reason")
    args = parser.parse_args()
    if args.phase == "metadata": collect_metadata(args.base, args.run)
    elif args.phase == "prepare-rehearsal": print(prepare_rehearsal(args.base, args.run, args.run))
    else: open_once(args.freeze, args.resume_reason)
