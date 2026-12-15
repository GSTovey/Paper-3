"""CPU execution of G2-A4 on the immutable M0-prime development snapshot."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
import csv
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import uuid

import numpy as np
import torch

from paper3_frozen_checkpoint import FrozenDevelopment, COORDINATES, flow_maxima
from paper3_m0_prime_data import read_json, rows, sha256, write_json
from paper3_g2_a4_calibration import (BETA, PREVALENCES, FRACTIONS, MINIMUMS, RULES, GROUPINGS,
    clean, canonical_carrier, policy, metrics, oracle_point, bootstrap_layout, bootstrap_rates, interval)


BASE_RUN = "paper3-m0-prime-20261120T083542Z"
OLD_RUN = "paper3-m1-20261123T090709Z"
DATA = None


def now():
    return datetime.now(timezone.utc).isoformat()


def dump_csv(path, records):
    if not records:
        raise ValueError(f"No records: {path}")
    columns = list(dict.fromkeys(k for row in records for k in row))
    with Path(path).open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(clean(records))


def digest_ids(ids):
    return hashlib.sha256(json.dumps(sorted(ids), separators=(",", ":")).encode()).hexdigest()


def write_line(handle, record):
    handle.write(json.dumps(clean(record), ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")


def workload(task):
    return task["workload_type"] + "/" + task["workload_variant"]


def half(task):
    return hashlib.sha256(("42/" + str(task.get("pair_key") or task["task_uid"])).encode()).digest()[0] % 2


def new_workspace(run, phase, context):
    target = run / phase / context
    if (target / "complete.json").exists():
        complete = read_json(target / "complete.json")
        if not all(sha256(target / name) == digest for name, digest in complete["outputs_sha256"].items()):
            raise ValueError("Existing completed output hash mismatch")
        return target, None
    directory = run / "workspaces" / phase / context / uuid.uuid4().hex
    directory.mkdir(parents=True)
    return target, directory


def finish_workspace(target, directory, outputs, **metadata):
    write_json(directory / "complete.json", dict(status="complete", completed_at=now(),
        outputs_sha256={name: sha256(directory / name) for name in outputs}, **metadata))
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise ValueError(f"An uncommitted canonical output exists: {target}")
    target.symlink_to(directory.resolve(), target_is_directory=True)


def initialize(base):
    global DATA
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    DATA = FrozenDevelopment(Path(base))


def case_plan(data, context):
    plan, _, fit, evaluations = data.split(context)
    axis = plan["axis"]
    accepted = ({"heldout_load", "heldout_load_fixed"} if axis == "load" else
                {"heldout_carrier_and_site", "heldout_carrier_fixed"} if axis == "carrier" else
                {"heldout_site", "fixed_target"} if axis == "site" else {"w4_target_migration"})
    groups = defaultdict(list)
    for cohort, uids in evaluations.items():
        if cohort in accepted:
            for uid in uids:
                groups[(cohort, workload(data.tasks[uid]))].append(uid)
    train_uids = {data.flows[i]["attempt_uid"] for i in fit["train"]}
    trained_workloads = {data.tasks[uid]["workload_type"] for uid in train_uids}
    cases = []
    for (cohort, target_load), evaluated in sorted(groups.items()):
        fixed = data.tasks[evaluated[0]]["target_stratum"] == "fixed"
        if fixed:
            assessed = [uid for uid in evaluated if half(data.tasks[uid]) == 1]
        elif axis == "w4_transfer":
            assessed = [uid for uid in evaluated if data.tasks[uid]["site_fold"] == 0]
        else:
            assessed = list(evaluated)
        if not assessed:
            continue
        domains = {data.tasks[uid]["registered_domain"] for uid in assessed}
        reference = []
        for uid, task in data.tasks.items():
            if workload(task) != target_load or (axis == "carrier" and task["wrapper"] != plan["heldout"]):
                continue
            if fixed:
                valid = half(task) == 0
            else:
                valid = task["site_fold"] != (0 if axis == "w4_transfer" else plan["fold"])
                valid = valid and task["registered_domain"] not in domains
            if valid and uid not in train_uids:
                reference.append(uid)
        if set(reference) & set(assessed):
            raise ValueError("Target reference/evaluation overlap")
        reserved = set(reference) | set(assessed)
        source_eval = [uid for uid, task in data.tasks.items()
                       if task["workload_type"] in trained_workloads and task["workload_type"] in {"W1", "W2", "W4"}
                       and task["site_fold"] == plan["fold"] and task["target_stratum"] != "fixed"
                       and uid not in train_uids and uid not in reserved]
        if axis != "load":
            source_eval = []
        source_ref = list(fit["expanded_calibration"])
        assert not set(source_ref) & set(fit["train"])
        assessed_flow = {i for uid in assessed + source_eval for i in data.flows_by_attempt[uid]}
        assert not assessed_flow & set(source_ref)
        cases.append(dict(cohort=cohort, target=target_load, fixed=fixed,
                          target_reference=reference, target_evaluation=assessed,
                          source_evaluation=source_eval, source_reference=source_ref,
                          diagnostic_only=axis not in {"load", "carrier"},
                          evaluation_subset="seed42 pair half=1" if fixed else
                          "target site fold 0" if axis == "w4_transfer" else "unchanged frozen evaluation fold"))
    return cases


def source_cutoffs(data, context):
    _, arm, fit, _ = data.split(context)
    found = defaultdict(dict)
    for row in rows(data.base / "contexts" / context / "metrics.jsonl"):
        if row["arm"] == arm and row["method"] == "bce_gru" and row["view"] == "base":
            found[int(row["seed"])][row["threshold_source"]] = row["threshold"]
    output = {}
    for seed in (42, 43, 44):
        primary = found[seed]["common_source"]
        output[str(seed)] = dict(w1_common=primary, full_source=found[seed].get("all_source_pure", primary))
        if "all_source_pure" not in found[seed] and fit["calibration"] != fit["expanded_calibration"]:
            raise ValueError("Missing recorded full-source threshold")
    return output


def cache_context(base, run, context):
    data = DATA
    run = Path(run)
    target, directory = new_workspace(run, "scores", context)
    if directory is None:
        return context, "reused"
    plan, _, fit, _ = data.split(context)
    cases = case_plan(data, context)
    wanted = set(fit["expanded_calibration"]) | set(fit["calibration"])
    for case in cases:
        for uid in case["target_reference"] + case["target_evaluation"] + case["source_evaluation"]:
            wanted.update(data.flows_by_attempt[uid])
    bundle, models = data.selected(context)
    cutoff = source_cutoffs(data, context)
    output = {"index": np.asarray(sorted(wanted), dtype=np.int64)}
    provenance = {}
    for seed, model in models.items():
        scores, inferred = flow_maxima(data, context, bundle, model, wanted, reuse_m0_scores=True)
        output[str(seed)] = np.asarray([scores.get(i, np.nan) for i in sorted(wanted)], np.float32)
        provenance[str(seed)] = dict(checkpoint=model["checkpoint"], checkpoint_sha256=sha256(Path(model["checkpoint"])),
                                      hidden=model["hidden"], inferred_flows=inferred)
    np.savez_compressed(directory / "maxima.npz", **output)
    write_json(directory / "source_thresholds.json", cutoff)
    write_json(directory / "cases.json", cases)
    write_json(directory / "provenance.json", dict(context=context, model_records=provenance,
        bundle_normalization=dict(mean=bundle["mean"], std=bundle["std"]),
        snapshot_sha256=data.protocol["snapshot_sha256"], source_sha256=sha256(Path(__file__)),
        split_plan_sha256=data.protocol["split_plan_sha256"], wanted_sha256=digest_ids(wanted), sealed_inputs_used=False))
    finish_workspace(target, directory, ["maxima.npz", "source_thresholds.json", "cases.json", "provenance.json"], context=context)
    return context, "complete"


def cached_scores(data, run, context, seed):
    with np.load(Path(run) / "scores" / context / "maxima.npz") as saved:
        vector = np.full(len(data.flows), np.nan, dtype=float)
        vector[saved["index"]] = saved[str(seed)]
    return vector


def endpoint(flow, task):
    observed = flow.get("endpoint_b")
    if observed:
        return str(observed[0]) + ":" + str(observed[1])
    import re
    config = task.get("endpoint_configuration") or {}
    port = re.search(r"\bport\s+(\d+)\b", config.get("outer_filter") or "")
    return str(config["proxy_ip"]) + ":" + port[1] if config.get("proxy_ip") and port else "unmapped"


def development_arrays(data, coordinate, scores):
    n = np.asarray(data.lengths[:, coordinate])
    iat = np.asarray(data.features[:, coordinate, :, 2])
    duration = np.sum(np.expm1(iat) * (np.arange(256)[None, :] < n[:, None]), axis=1) / 1000
    def cluster(flow):
        task = data.tasks[flow["attempt_uid"]]
        if task["target_stratum"] == "fixed":
            return "task:" + str(task.get("pair_key") or task["task_uid"])
        return "site:" + task["registered_domain"]
    return dict(score=scores, top=np.asarray([r["condition"] == "top" for r in data.flows]),
                carrier=np.asarray([canonical_carrier(r) for r in data.flows]),
                endpoint=np.asarray([endpoint(r, data.tasks[r["attempt_uid"]]) for r in data.flows]),
                workload=np.asarray([workload(r) for r in data.flows]), duration=duration, length=n,
                task=np.asarray([r["task_uid"] for r in data.flows]),
                cluster=np.asarray([cluster(r) for r in data.flows]))


def mix_pure(rng, arrays, target, source, fraction):
    target, source = np.asarray(target, dtype=np.int64), np.asarray(source, dtype=np.int64)
    if fraction == 1:
        return target.copy()
    groups = []
    common = sorted(set(arrays["carrier"][target]) & set(arrays["carrier"][source]))
    for carrier in common:
        left = target[arrays["carrier"][target] == carrier]
        right = source[arrays["carrier"][source] == carrier]
        total = int(min(len(left) / fraction, len(right) / (1 - fraction)))
        count = int(round(total * fraction))
        if 0 < count < total:
            groups.extend((rng.choice(left, count, replace=False), rng.choice(right, total - count, replace=False)))
    return np.concatenate(groups) if groups else np.asarray([], dtype=np.int64)


def add_top_tasks(rng, arrays, pure, task_pools, prevalence):
    budget = int(math.floor(len(pure) * prevalence / (1 - prevalence)))
    selected = [pure]
    for position in rng.permutation(len(task_pools)):
        group = task_pools[position]
        if len(group) <= budget:
            selected.append(group)
            budget -= len(group)
        if budget == 0:
            break
    return np.concatenate(selected)


def scenario_scopes(arrays, target, source_evaluation, fraction):
    target = np.asarray(target, dtype=np.int64)
    source = np.asarray(source_evaluation, dtype=np.int64)
    top = arrays["top"]
    pure = mix_pure(np.random.default_rng(42017), arrays, target[~top[target]], source[~top[source]], fraction)
    if fraction == 1:
        pool = target.copy()
    else:
        carriers = set(arrays["carrier"][pure])
        positive = np.asarray([i for i in np.concatenate((target[top[target]], source[top[source]]))
                               if arrays["carrier"][i] in carriers], dtype=np.int64)
        pool = np.unique(np.concatenate((pure, positive)))
    scopes = {"target": target}
    if len(pool):
        scopes["pool"] = pool
        for name in sorted(set(arrays["workload"][pool])):
            scopes["pool_workload:" + name] = pool[arrays["workload"][pool] == name]
    for name in sorted(set(arrays["carrier"][target])):
        scopes["target_carrier:" + name] = target[arrays["carrier"][target] == name]
    if len(pool):
        for name in sorted(set(arrays["carrier"][pool])):
            scopes["pool_carrier:" + name] = pool[arrays["carrier"][pool] == name]
    union = np.unique(np.concatenate(list(scopes.values())))
    positions = {int(i): p for p, i in enumerate(union)}
    return union, {key: np.asarray([positions[int(i)] for i in ids]) for key, ids in scopes.items()}


def summarize_trials(metadata, trials):
    out = dict(metadata, repetitions=len(trials), status="evaluated")
    fixed = ("negative", "positive", "scored_negative", "scored_positive", "source_fp", "source_tp",
             "source_fpr", "source_recall", "source_threshold", "seen_source_recall",
             "full_source_fp", "full_source_tp", "full_source_fpr", "full_source_recall")
    for name in fixed:
        values = [r.get(name) for r in trials]
        if any(v != values[0] for v in values[1:]):
            raise ValueError("Evaluation or source denominator changed across mixtures: " + name)
        out[name] = values[0]
    for field in trials[0]:
        if field in fixed or isinstance(trials[0][field], (str, dict, list)):
            continue
        values = [r[field] for r in trials if r.get(field) is not None]
        if values:
            lo, med, hi = np.quantile(values, [.025, .5, .975])
            out.update({field: float(med), field + "_low": float(lo), field + "_high": float(hi)})
    out["calibration_evaluation_status"] = ("inactive" if out.get("calibration_coverage", 0) == 0 else
                                            "partial" if out.get("calibration_coverage", 0) < 1 else "active")
    out["fpr_delta"] = out["fpr"] - out["source_fpr"] if out.get("fpr") is not None and out.get("source_fpr") is not None else None
    out["recall_delta"] = out["recall"] - out["source_recall"] if out.get("recall") is not None and out.get("source_recall") is not None else None
    return clean(out)


def evaluate_case(arrays, case, data, metadata, source_threshold, seen_scores, seen_threshold,
                  traces, threshold_trace, repetitions=200, full_source_threshold=None):
    full_source_threshold = source_threshold if full_source_threshold is None else full_source_threshold
    target = np.asarray([i for uid in case["target_evaluation"] for i in data.flows_by_attempt[uid]], dtype=np.int64)
    ref = np.asarray([i for uid in case["target_reference"] for i in data.flows_by_attempt[uid]], dtype=np.int64)
    source_ref = np.asarray(case["source_reference"], dtype=np.int64)
    source_eval = np.asarray([i for uid in case["source_evaluation"] for i in data.flows_by_attempt[uid]], dtype=np.int64)
    if not len(target):
        return [], []
    pure_ref = ref[~arrays["top"][ref]]
    source_pure = source_ref[~arrays["top"][source_ref]]
    contaminant = defaultdict(list)
    for i in ref[arrays["top"][ref]]:
        contaminant[arrays["task"][i]].append(i)
    contaminant = [np.asarray(ids, dtype=np.int64) for _, ids in sorted(contaminant.items())]
    fractions = (1., *FRACTIONS) if metadata["axis"] == "load" else (1.,)
    prevalences = (.001,) if case["diagnostic_only"] else PREVALENCES
    groupings = ("global", "carrier") if case["diagnostic_only"] else GROUPINGS
    rules = ("naive",) if case["diagnostic_only"] else RULES
    summaries, decomposition = [], []
    for fraction in fractions:
        assessment, scopes = scenario_scopes(arrays, target, source_eval, fraction)
        source_alerts = np.isfinite(arrays["score"][assessment]) & (arrays["score"][assessment] >= source_threshold)
        base = {scope: metrics(arrays["top"][assessment[pos]], arrays["score"][assessment[pos]], source_alerts[pos])
                for scope, pos in scopes.items()}
        full_alerts = np.isfinite(arrays["score"][assessment]) & (arrays["score"][assessment] >= full_source_threshold)
        full_base = {scope: metrics(arrays["top"][assessment[pos]], arrays["score"][assessment[pos]], full_alerts[pos])
                     for scope, pos in scopes.items()}
        seen_recall = {}
        for scope, pos in scopes.items():
            ids = assessment[pos]
            positives = arrays["top"][ids]
            seen_alert = np.isfinite(seen_scores[ids]) & (seen_scores[ids] >= seen_threshold)
            seen_recall[scope] = float((seen_alert & positives).sum() / positives.sum()) if positives.any() else None
        layouts = {scope: bootstrap_layout(arrays["cluster"][assessment[pos]], arrays["top"][assessment[pos]])
                   for scope, pos in scopes.items() if scope in {"target", "pool"}}
        baseline_boot = {scope: bootstrap_rates(layouts[scope], arrays["top"][assessment[scopes[scope]]], source_alerts[scopes[scope]])
                         for scope in layouts}
        for prevalence in prevalences:
            trials = defaultdict(list)
            boots = defaultdict(list)
            rng = np.random.default_rng(42)
            for repeat in range(repetitions):
                chosen_pure = mix_pure(rng, arrays, pure_ref, source_pure, fraction)
                candidate_reference = add_top_tasks(rng, arrays, chosen_pure, contaminant, prevalence)
                reference = candidate_reference[np.isfinite(arrays["score"][candidate_reference])]
                contamination = float(arrays["top"][reference].mean()) if len(reference) else 0.
                target_realized = float((arrays["workload"][chosen_pure] == case["target"]).mean()) if len(chosen_pure) else None
                for grouping in groupings:
                    minimums = (0,) if grouping == "global" else (100,) if case["diagnostic_only"] else MINIMUMS
                    for n_min in minimums:
                        for rule in rules:
                            alerts, active, group_details, bins = policy(arrays, reference, assessment, grouping, n_min,
                                                                        rule, source_threshold, contamination)
                            primary = grouping == "carrier" and n_min == 100 and rule == "naive"
                            for scope, pos in scopes.items():
                                if not primary and scope not in {"target", "pool"}:
                                    continue
                                ids = assessment[pos]
                                result = metrics(arrays["top"][ids], arrays["score"][ids], alerts[pos], active[pos])
                                result.update(source_fp=base[scope]["fp"], source_tp=base[scope]["tp"],
                                    source_fpr=base[scope]["fpr"], source_recall=base[scope]["recall"],
                                    source_threshold=source_threshold, seen_source_recall=seen_recall[scope],
                                    full_source_fp=full_base[scope]["fp"], full_source_tp=full_base[scope]["tp"],
                                    full_source_fpr=full_base[scope]["fpr"], full_source_recall=full_base[scope]["recall"],
                                    reference_size=len(reference), reference_candidates=len(candidate_reference),
                                    reference_contamination=contamination, target_fraction_realized=target_realized,
                                    calibrated_groups=sum(r["calibrated"] for r in group_details.values()),
                                    source_fallback_groups=sum(not r["calibrated"] for r in group_details.values()))
                                key = (grouping, n_min, rule, scope)
                                trials[key].append(result)
                                if traces is not None:
                                    write_line(traces, dict(metadata, grouping=grouping, n_min=n_min, rule=rule,
                                        scope=scope, target_fraction=fraction, prevalence=prevalence, repetition=repeat, **result))
                                if primary and scope in layouts:
                                    boots[scope].append(bootstrap_rates(layouts[scope], arrays["top"][ids], alerts[pos]))
                            if primary and threshold_trace is not None:
                                write_line(threshold_trace, dict(metadata, target_fraction=fraction, prevalence=prevalence,
                                    repetition=repeat, reference_size=len(reference), groups=group_details, shape_bins=bins))
            for (grouping, n_min, rule, scope), values in trials.items():
                record = summarize_trials(dict(metadata, grouping=grouping, n_min=n_min, rule=rule, scope=scope,
                    target_fraction=fraction, prevalence=prevalence), values)
                if grouping == "carrier" and n_min == 100 and rule == "naive" and scope in boots:
                    resampled = np.ma.median(np.ma.masked_invalid(np.asarray(boots[scope])), axis=0).filled(np.nan)
                    for column, name in enumerate(("fpr", "recall")):
                        low, high = interval(resampled[:, column])
                        dlo, dhi = interval(resampled[:, column] - baseline_boot[scope][:, column])
                        record.update({name + "_cluster_low": low, name + "_cluster_high": high,
                                       name + "_delta_cluster_low": dlo, name + "_delta_cluster_high": dhi,
                                       name + "_bootstrap_valid": int(np.isfinite(resampled[:, column]).sum())})
                summaries.append(record)
                if fraction == 1 and prevalence == .001 and grouping == "carrier" and n_min == 100 and rule == "naive" and scope.startswith("target"):
                    ids = assessment[scopes[scope]]
                    target_oracle = oracle_point(arrays["top"][ids], arrays["score"][ids])
                    seen_ids = ids
                    comparator_kind = "same evaluation candidates, M0-prime site checkpoint trained on the target carrier/workload"
                    if metadata["axis"] == "site":
                        seen_ids = source_ref[arrays["workload"][source_ref] == case["target"]]
                        if scope.startswith("target_carrier:"):
                            seen_ids = seen_ids[arrays["carrier"][seen_ids] == scope.split(":", 1)[1]]
                        comparator_kind = "same checkpoint, independent source calibration candidates matched by workload and carrier"
                    seen_oracle = oracle_point(arrays["top"][seen_ids], seen_scores[seen_ids])
                    difference = (target_oracle["recall"] - seen_oracle["recall"] if target_oracle["recall"] is not None and seen_oracle["recall"] is not None else None)
                    detail = dict(metadata, scope=scope, candidates_sha256=digest_ids(ids.tolist()),
                        original_fpr=record["source_fpr"], recalibrated_operational_fpr=record.get("fpr"),
                        full_source_fpr=record["full_source_fpr"],
                        recalibrated_operational_recall=record.get("recall"),
                        calibration_coverage=record.get("calibration_coverage"),
                        grouped_calibration_status=record["calibration_evaluation_status"],
                        equal_fpr_recall_delta=difference, seen_comparator_kind=comparator_kind,
                        seen_candidates_sha256=digest_ids(seen_ids.tolist()),
                        target_oracle=target_oracle, seen_oracle=seen_oracle)
                    decomposition.append(clean(detail))
    return summaries, decomposition


def evaluate_context(base, run, context):
    data, run = DATA, Path(run)
    target, directory = new_workspace(run, "contexts", context)
    if directory is None:
        return context, "reused"
    plan = data.plan[context]
    cases = read_json(run / "scores" / context / "cases.json")
    cutoffs = read_json(run / "scores" / context / "source_thresholds.json")
    seen_context = f"site-{plan['direction']}-f{plan['fold']}"
    seen_cutoffs = read_json(run / "scores" / seen_context / "source_thresholds.json")
    collected, decomposition = [], []
    with (directory / "repetitions.jsonl.gz").open("xb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=1, mtime=0) as zipped:
        import io
        with io.TextIOWrapper(zipped, encoding="utf-8") as trace:
            with gzip.open(directory / "threshold_trajectories.jsonl.gz", "xt", encoding="utf-8", compresslevel=1) as thresholds:
                for seed in (42, 43, 44):
                    scores = cached_scores(data, run, context, seed)
                    seen = cached_scores(data, run, seen_context, seed)
                    arrays = development_arrays(data, COORDINATES[plan["direction"]], scores)
                    for case in cases:
                        meta = dict(context=context, axis=plan["axis"], heldout=plan["heldout"], fold=plan["fold"],
                                    direction=plan["direction"], seed=seed, target=case["target"], cohort=case["cohort"],
                                    evaluation_subset=case["evaluation_subset"], diagnostic_only=case["diagnostic_only"])
                        records, diag = evaluate_case(arrays, case, data, meta, cutoffs[str(seed)]["w1_common"],
                                                      seen, seen_cutoffs[str(seed)]["w1_common"], trace, thresholds,
                                                      full_source_threshold=cutoffs[str(seed)]["full_source"])
                        collected.extend(records); decomposition.extend(diag)
    dump_csv(directory / "recalibration_metrics.csv", collected)
    with (directory / "decomposition.jsonl").open("x", encoding="utf-8") as handle:
        for record in decomposition:
            write_line(handle, record)
    finish_workspace(target, directory, ["recalibration_metrics.csv", "decomposition.jsonl", "repetitions.jsonl.gz",
        "threshold_trajectories.jsonl.gz"], context=context, metric_rows=len(collected), decomposition_rows=len(decomposition),
        source_sha256=sha256(Path(__file__)), sealed_inputs_used=False)
    return context, "complete"


def old_group_audit(previous):
    with (Path(previous) / "recalibration_metrics.csv").open(encoding="utf-8", newline="") as handle:
        old = list(csv.DictReader(handle))
    identity = ("context", "seed", "target", "cohort", "prevalence", "rule", "target_fraction")
    global_rows = {tuple(row[k] for k in identity): row for row in old if row["grouping"] == "G0"}
    compared = different = unmatched = 0
    for row in old:
        if row["grouping"] == "G0":
            continue
        other = global_rows.get(tuple(row[k] for k in identity))
        if other is None:
            unmatched += 1
            continue
        compared += 1
        different += any(float(row[k]) != float(other[k]) for k in ("fp", "tp"))
    if compared != 148608 or different:
        raise ValueError("The registered invalid-grouping evidence has changed")
    return dict(compared_grouped_rows=compared, different_fp_tp=different,
                grouped_rows_without_global_counterpart=unmatched,
                interpretation="Grouping mechanism was not evaluated separately from global fallback; not a negative grouped-calibration finding.")


def prepare(base, run):
    run.mkdir()
    data = FrozenDevelopment(base)
    previous = run.parent.parent / "diagnostics" / (OLD_RUN + "-g2-m0-prime")
    audit = old_group_audit(previous)
    write_json(run / "old_grouping_audit.json", audit)
    sources = {str(p): sha256(p) for p in sorted(Path(__file__).parent.glob("*.py"))}
    write_json(run / "protocol.json", dict(status="frozen", amendment_id="G2-A4", frozen_at=now(),
        run_id=run.name, base_run=base.name, snapshot_sha256=data.protocol["snapshot_sha256"],
        split_plan_sha256=data.protocol["split_plan_sha256"], source_sha256=sources,
        primary=dict(grouping="carrier", rule="naive", n_min=100, beta=.01, source_threshold="w1_common",
                     unsupported="explicit frozen source-threshold policy"),
        source_reference="independent expanded_calibration only; never fitted samples",
        target_reference="all non-evaluation target folds, excluding fitted task identities",
        fixed_target="seed42 paired-task halves, evaluation half 1",
        mixtures=list(FRACTIONS), prevalences=list(PREVALENCES), minimums=list(MINIMUMS),
        sensitivity_groupings=list(GROUPINGS), rules=list(RULES), repetitions=200, seed=42,
        bootstrap_repetitions=300, bootstrap_seed=42, seeds=[42, 43, 44],
        workers=8, inference_threads=2, training=False, gpu=False,
        success_rule="pi<=0.005, each target fraction 0.05/0.2/0.5: target FPR<=0.02 and recall>=seen source recall-0.05",
        diagnostic_subsets="Site contexts use independent non-fit reference; target migration uses fixed pair halves or target site fold 0.",
        sealed_inputs_used=False))
    print("G2_A4_REGISTERED", run, flush=True)


def run_phase(base, run, phase, workers=8, limit=None):
    protocol = read_json(run / "protocol.json")
    for name, expected in protocol["source_sha256"].items():
        if sha256(Path(name)) != expected:
            raise ValueError("Frozen development source changed: " + name)
    plan = read_json(base / "split_plan.json")
    contexts = [p["context"] for p in plan]
    if limit:
        contexts = contexts[:limit]
    function = cache_context if phase == "cache" else evaluate_context
    with ProcessPoolExecutor(max_workers=workers, initializer=initialize, initargs=(str(base),)) as executor:
        futures = {executor.submit(function, str(base), str(run), context): context for context in contexts}
        for number, future in enumerate(as_completed(futures), 1):
            context, state = future.result()
            print("G2_A4_CONTEXT", phase, number, len(contexts), context, state, flush=True)
    write_json(run / (phase + "_complete.json"), dict(status="complete", contexts=contexts,
                                                     completed_at=now(), sealed_inputs_used=False))


def summarize(run):
    protocol = read_json(run / "protocol.json")
    contexts = read_json(run / "evaluate_complete.json")["contexts"]
    records, decomposition = [], []
    for context in contexts:
        directory = run / "contexts" / context
        complete = read_json(directory / "complete.json")
        assert all(sha256(directory / name) == digest for name, digest in complete["outputs_sha256"].items())
        with (directory / "recalibration_metrics.csv").open(encoding="utf-8", newline="") as handle:
            group = list(csv.DictReader(handle))
        assert len(group) == complete["metric_rows"]
        records.extend(group)
        decomposition.extend(rows(directory / "decomposition.jsonl"))
    dump_csv(run / "recalibration_metrics.csv", records)
    flat = []
    for record in decomposition:
        row = {k: v for k, v in record.items() if k not in {"target_oracle", "seen_oracle"}}
        for name in ("target_oracle", "seen_oracle"):
            row.update({name + "_" + k: v for k, v in record[name].items()})
        flat.append(row)
    dump_csv(run / "failure_decomposition.csv", flat)
    support = [r for r in records if r["grouping"] == "carrier" and r["n_min"] == "100" and r["rule"] == "naive"]
    dump_csv(run / "group_support.csv", support)
    decisions = []
    primary = [r for r in support if r["axis"] == "load" and r["scope"] == "target"
               and float(r["target_fraction"]) in FRACTIONS and float(r["prevalence"]) <= .005]
    for fraction in FRACTIONS:
        for prevalence in PREVALENCES[:2]:
            selected = [r for r in primary if float(r["target_fraction"]) == fraction and float(r["prevalence"]) == prevalence]
            active = [r for r in selected if float(r.get("calibration_coverage") or 0) > 0 and r.get("seen_source_recall")]
            fpr = np.mean([float(r["fpr"]) for r in active]) if active else None
            delta = np.mean([float(r["recall"]) - float(r["seen_source_recall"]) for r in active]) if active else None
            decisions.append(clean(dict(target_fraction=fraction, prevalence=prevalence, registered=len(selected),
                active_with_seen_reference=len(active), macro_fpr=fpr, recall_delta=delta,
                passes=bool(active and len(active) == len(selected) and fpr <= .02 and delta >= -.05))))
    valid_groups = sum(float(r.get("calibrated_groups") or 0) > 0 for r in support)
    if not valid_groups:
        raise ValueError("The revised primary grouping never activated")
    result = dict(status="complete", completed_at=now(), run_id=run.name, contexts=len(contexts),
        metric_rows=len(records), decomposition_rows=len(flat), primary_active_rows=valid_groups,
        primary_rows=len(support), deployment_effective=all(r["passes"] for r in decisions), decisions=decisions,
        protocol_sha256=sha256(run / "protocol.json"), snapshot_sha256=protocol["snapshot_sha256"],
        split_plan_sha256=protocol["split_plan_sha256"], sealed_inputs_used=False,
        interpretation="Active grouped calibration and explicit source-threshold fallback are reported separately.")
    write_json(run / "summary.json", result)
    products = ["recalibration_metrics.csv", "failure_decomposition.csv", "group_support.csv", "summary.json"]
    write_json(run / "complete.json", dict(status="complete", completed_at=now(),
        outputs_sha256={name: sha256(run / name) for name in products}, sealed_inputs_used=False))
    print("G2_A4_DEVELOPMENT_COMPLETE", len(contexts), len(records), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "cache", "evaluate", "summarize"))
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if args.phase == "prepare": prepare(args.base, args.run)
    elif args.phase == "summarize": summarize(args.run)
    else: run_phase(args.base, args.run, args.phase, args.workers, args.limit)
