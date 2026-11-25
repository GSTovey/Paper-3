"""Unlabeled endpoint recalibration on frozen leave-load and leave-carrier targets."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import re

import numpy as np
import torch

import run_m0_baselines as m0
from paper3_frozen_checkpoint import COORDINATES, FrozenDevelopment, flow_maxima
from paper3_m0_prime_data import read_json, rows, sha256, write_json
from run_m1_protocol import write_csv
from unlabeled_mixture_calibrator import conservative_threshold


PREVALENCES = (.001, .005, .01, .05)
FRACTIONS = (.05, .2, .5)
MINIMUMS = (200, 500, 1000)
RULES = ("naive", "robust_actual", "robust_double", "robust_5pct")
REPETITIONS = 200


def workload(row):
    return f"{row['workload_type']}/{row['workload_variant']}"


def endpoint(flow, task):
    observed = flow.get("endpoint_b")
    if observed:
        return f"{observed[0]}:{observed[1]}"
    configuration = task.get("endpoint_configuration") or {}
    match = re.search(r"\bport\s+(\d+)\b", configuration.get("outer_filter") or "")
    host = configuration.get("proxy_ip")
    if host and match:
        return f"{host}:{match[1]}"
    return "unmapped"


def development_arrays(data, coordinate, ids, scores):
    indexes = np.asarray(ids, dtype=np.int64)
    flows = [data.flows[i] for i in ids]
    lengths = data.lengths[indexes, coordinate]
    iat = data.features[indexes, coordinate, :, 2]
    valid = np.arange(iat.shape[1])[None, :] < lengths[:, None]
    duration = np.sum(np.expm1(iat) * valid, axis=1) / 1000
    return dict(ids=indexes, score=np.asarray([scores.get(i, np.nan) for i in ids]),
                length=lengths, duration=duration,
                endpoint=np.asarray([endpoint(flow, data.tasks[flow["attempt_uid"]]) for flow in flows]),
                workload=np.asarray([workload(flow) for flow in flows]),
                task=np.asarray([flow["task_uid"] for flow in flows]),
                top=np.asarray([flow["condition"] == "top" for flow in flows], dtype=bool))


def half(task):
    identity = str(task.get("pair_key") or task["task_uid"])
    return hashlib.sha256(("42/" + identity).encode()).digest()[0] % 2


def cases(data, plan, evaluation):
    axis = plan["axis"]
    accepted = ({"heldout_load", "heldout_load_fixed"} if axis == "load"
                else {"heldout_carrier_and_site", "heldout_carrier_fixed"})
    groups = defaultdict(list)
    for cohort, targets in evaluation.items():
        if cohort in accepted:
            for uid in targets:
                row = data.tasks[uid]
                groups[(cohort, workload(row))].append(uid)
    for (cohort, target), evaluated in sorted(groups.items()):
        if not evaluated:
            continue
        fixed = data.tasks[evaluated[0]]["target_stratum"] == "fixed"
        fold = (plan["fold"] + 1) % 5
        reference = [uid for uid, row in data.tasks.items() if workload(row) == target
                     and (axis != "carrier" or row["wrapper"] == plan["heldout"])
                     and (half(row) == 0 if fixed else row["site_fold"] == fold)]
        if fixed:
            evaluated = [uid for uid in evaluated if half(data.tasks[uid]) == 1]
        if set(reference) & set(evaluated):
            raise ValueError("Recalibration reference overlaps the evaluation set")
        yield cohort, target, reference, evaluated


def mixed_pure(rng, arrays, target, source, fraction):
    if fraction == 1.:
        return target
    common = sorted(set(arrays["endpoint"][target]) & set(arrays["endpoint"][source]) - {"unmapped"})
    groups = []
    for group in common:
        left = target[arrays["endpoint"][target] == group]
        right = source[arrays["endpoint"][source] == group]
        combined = int(min(len(left) / fraction, len(right) / (1 - fraction)))
        count = int(round(combined * fraction))
        if 0 < count < combined:
            groups.extend((rng.choice(left, count, replace=False),
                           rng.choice(right, combined - count, replace=False)))
    return np.concatenate(groups) if groups else np.array([], dtype=np.int64)


def contaminant_tasks(arrays, ref):
    groups = defaultdict(list)
    for index in ref:
        if arrays["top"][index]:
            groups[arrays["task"][index]].append(index)
    return [np.asarray(group, dtype=np.int64) for group in groups.values()]


def mixture(rng, pure, tasks, prevalence):
    remaining = int(math.floor(len(pure) * prevalence / (1 - prevalence)))
    portions = [pure]
    for index in rng.permutation(len(tasks)):
        group = tasks[index]
        if len(group) <= remaining:
            portions.append(group)
            remaining -= len(group)
        if remaining == 0:
            break
    return np.concatenate(portions)


def group_arrays(arrays, ref, evaluation, grouping):
    reference_endpoint = arrays["endpoint"][ref]
    target_endpoint = arrays["endpoint"][evaluation]
    if grouping == "G0":
        return ["global"] * len(ref), ["global"] * len(evaluation), {}
    if grouping == "G1":
        return reference_endpoint, target_endpoint, {}
    if grouping == "G3":
        return ([f"{e}|{w}" for e, w in zip(reference_endpoint, arrays["workload"][ref])],
                [f"{e}|{w}" for e, w in zip(target_endpoint, arrays["workload"][evaluation])], {})
    bins = {}
    for feature in ("duration", "length"):
        edge = np.quantile(arrays[feature][ref], [1 / 3, 2 / 3])
        bins[feature] = edge.tolist()

    def shapes(indices, endpoints):
        span = np.searchsorted(bins["duration"], arrays["duration"][indices], side="right")
        size = np.searchsorted(bins["length"], arrays["length"][indices], side="right")
        return [f"{e}|{d}|{n}" for e, d, n in zip(endpoints, span, size)]

    return shapes(ref, reference_endpoint), shapes(evaluation, target_endpoint), bins


def fit_cutoff(values, rule, contamination):
    if rule == "naive":
        return m0.threshold(values)
    upper = {"robust_actual": contamination, "robust_double": 2 * contamination, "robust_5pct": .05}[rule]
    return conservative_threshold(values, .01 * (1 - upper))


def resampled(arrays, ref, assessment, grouping, nmin, rule, fitted):
    reference_groups, evaluation_groups, bins = fitted
    values = arrays["score"][ref]
    contamination = float(arrays["top"][ref].mean())
    global_cutoff = fit_cutoff(values, rule, contamination)
    pools = defaultdict(list)
    for score, key, parent in zip(values, reference_groups, arrays["endpoint"][ref]):
        pools[key].append(score)
        if grouping == "G2":
            pools[f"endpoint:{parent}"].append(score)
    results = {}
    for key in set(evaluation_groups):
        scope, size = key, len(pools[key])
        if grouping == "G0":
            scope = "global"
        elif size < nmin or key.split("|", 1)[0] == "unmapped":
            parent = f"endpoint:{key.split('|', 1)[0]}"
            scope = parent if grouping == "G2" and len(pools[parent]) >= nmin and "unmapped" not in parent else "global"
        cutoff = global_cutoff if scope == "global" else fit_cutoff(pools[scope], rule, contamination)
        results[key] = (cutoff, size, scope)
    thresholds = np.asarray([results[key][0] for key in evaluation_groups])
    score = arrays["score"][assessment]
    top = arrays["top"][assessment]
    alerts = np.isfinite(score) & (score >= thresholds)
    fp, tp = int((alerts & ~top).sum()), int((alerts & top).sum())
    positive, negative = int(top.sum()), int((~top).sum())
    return dict(fp=fp, tp=tp, negative=negative, positive=positive,
                fpr=fp / negative if negative else None, recall=tp / positive if positive else None,
                alert_fraction=float(alerts.mean()), coverage=float(np.isfinite(score).mean()),
                scored_negative=int((np.isfinite(score) & ~top).sum()), scored_positive=int((np.isfinite(score) & top).sum()),
                reference_size=len(ref), reference_contamination=contamination,
                fallback_groups=sum(key != scope for key, (_, _, scope) in results.items()),
                group_thresholds={key: dict(threshold=cutoff if math.isfinite(cutoff) else None,
                                            size=size, selected_scope=scope)
                                  for key, (cutoff, size, scope) in results.items()},
                global_threshold=global_cutoff if math.isfinite(global_cutoff) else None,
                shape_bins=bins)


def summarize_trial(metadata, trials):
    record = dict(metadata, repetitions=len(trials), status="evaluated")
    for field in ("fp", "tp", "fpr", "recall", "alert_fraction", "standardized_alert_fraction",
                  "reference_size", "reference_contamination", "target_fraction_realized", "fallback_groups", "coverage"):
        values = [row[field] for row in trials if row[field] is not None]
        if values:
            low, median, high = np.quantile(values, [.025, .5, .975])
            record.update({field: float(median), field + "_low": float(low), field + "_high": float(high)})
    for field in ("negative", "positive", "scored_negative", "scored_positive", "source_fp", "source_tp",
                  "source_fpr", "source_recall", "seen_source_recall"):
        record[field] = trials[0][field]
    for field in ("fpr", "recall"):
        if field in record and record["source_" + field] is not None:
            record[field + "_delta"] = record[field] - record["source_" + field]
    return record


def run_case(metadata, arrays, ref, source, assessment, source_cutoff, trace_file):
    negative = ~arrays["top"]
    available = np.isfinite(arrays["score"])
    scorable = ref[available[ref]]
    pure = scorable[negative[scorable]]
    source = source[(available & negative)[source]]
    tasks = contaminant_tasks(arrays, scorable)
    source_alert = arrays["score"][assessment] >= source_cutoff
    top = arrays["top"][assessment]
    fp, tp, n, p = int((source_alert & ~top).sum()), int((source_alert & top).sum()), int((~top).sum()), int(top.sum())
    valid = np.isfinite(arrays["score"][assessment])
    baseline = dict(source_fp=fp, source_tp=tp, source_fpr=fp / n if n else None,
                    source_recall=tp / p if p else None, seen_source_recall=metadata.get("seen_source_recall"))
    fractions = (1., *FRACTIONS) if metadata["axis"] == "load" else (1.,)
    summaries = []
    for fraction in fractions:
        for prevalence in PREVALENCES:
            rng = np.random.default_rng(42)
            combinations = defaultdict(list)
            groupings = ("G0", "G1", "G2", "G3") if fraction == 1. else ("G1", "G2", "G3")
            for repetition in range(REPETITIONS):
                remaining_pure = mixed_pure(rng, arrays, pure, source, fraction)
                if not len(remaining_pure):
                    break
                reference = mixture(rng, remaining_pure, tasks, prevalence)
                realized = float(np.mean(arrays["workload"][remaining_pure] == metadata["target"]))
                for grouping in groupings:
                    fitted = group_arrays(arrays, reference, assessment, grouping)
                    minimums = (500,) if grouping == "G0" else MINIMUMS
                    for nmin in minimums:
                        for rule in RULES:
                            result = resampled(arrays, reference, assessment, grouping, nmin, rule, fitted)
                            fpr, recall = result["fpr"], result["recall"]
                            row = dict(result, **baseline, target_fraction_realized=realized,
                                       standardized_alert_fraction=((1 - prevalence) * fpr + prevalence * recall
                                                                    if fpr is not None and recall is not None else None))
                            trace_file.write(json.dumps(dict(metadata, grouping=grouping, nmin=nmin, rule=rule,
                                                            target_fraction=fraction, prevalence=prevalence,
                                                            repetition=repetition, **row), allow_nan=False) + "\n")
                            combinations[(grouping, nmin, rule)].append(
                                {k: v for k, v in row.items() if k not in {"group_thresholds", "shape_bins"}})
            for grouping in groupings:
                for nmin in ((500,) if grouping == "G0" else MINIMUMS):
                    for rule in RULES:
                        labels = dict(metadata, grouping=grouping, nmin=nmin, rule=rule,
                                      target_fraction=fraction, prevalence=prevalence, source_threshold=source_cutoff)
                        values = combinations[(grouping, nmin, rule)]
                        summaries.append(summarize_trial(labels, values) if values else dict(
                            labels, status="insufficient_reference", negative=n, positive=p,
                            scored_negative=int((valid & ~top).sum()), scored_positive=int((valid & top).sum()),
                            **{k: v for k, v in baseline.items() if k not in labels}))
    return summaries


def seen_recall(base, g1):
    groups = defaultdict(list)
    sources = ([list(rows(path)) for path in (g1 / "primary").glob("site-*/metrics.jsonl")] if g1 else None)
    if sources is None:
        with (base / "metrics.csv").open(newline="") as handle:
            sources = [[row for row in csv.DictReader(handle)
                        if row["arm"] == "m0_prime_full" and row["method"] == "bce_gru"
                        and row["view"] == "base" and row["threshold_source"] == "common_source"
                        and row["axis"] == "site" and row["unit"] == "flow"]]
    for records in sources:
        for row in records:
            if (row["unit"] == "flow" and row["cohort"] in {"heldout_site", "fixed_target"}
                    and row["carrier_id"] == "ALL" and row.get("recall") not in ("", None)
                    and (not g1 or (row["method"] == "M1" and row["threshold_source"] == "full_source"))):
                groups[(f"{row['workload']}/{row['variant']}", row["direction"])].append(float(row["recall"]))
    return {key: float(np.mean(values)) for key, values in groups.items()}


def deployment_decision(records):
    eligible = [r for r in records if r["axis"] == "load" and r["nmin"] == 500
                and r["target_fraction"] in FRACTIONS and r["prevalence"] <= .005]
    decisions = []
    for grouping in ("G1", "G2", "G3"):
        for rule in RULES:
            cells = defaultdict(list)
            for row in eligible:
                if row["grouping"] == grouping and row["rule"] == rule:
                    cells[(row["target_fraction"], row["prevalence"])].append(row)
            outcomes = []
            for fraction in FRACTIONS:
                for prevalence in PREVALENCES[:2]:
                    group = cells[(fraction, prevalence)]
                    usable = [r for r in group if r["status"] == "evaluated" and
                              r.get("fpr") is not None and r.get("recall") is not None and
                              r.get("seen_source_recall") is not None]
                    delta = float(np.mean([r["recall"] - r["seen_source_recall"] for r in usable])) if usable else None
                    fpr = float(np.mean([r["fpr"] for r in usable])) if usable else None
                    outcomes.append(dict(target_fraction=fraction, prevalence=prevalence, evaluated=len(usable),
                                         registered=len(group), mean_fpr=fpr, recall_delta=delta,
                                         passes=bool(usable and len(usable) == len(group) and fpr <= .02 and delta >= -.05)))
            decisions.append(dict(grouping=grouping, rule=rule, passed=all(row["passes"] for row in outcomes),
                                  outcomes=outcomes))
    g1_valid = any(row["grouping"] == "G1" and row["passed"] for row in decisions)
    return dict(deployment_effective=any(row["grouping"] in {"G1", "G2"} and row["passed"] for row in decisions),
                c2_grouping="G1" if g1_valid else "G2", decisions=decisions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--g1", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    data = FrozenDevelopment(args.base)
    args.out.mkdir()
    method = "M1" if args.g1 else "M0-prime"
    write_json(args.out / "protocol.json", dict(
        status="frozen", frozen_at=datetime.now(timezone.utc).isoformat(), run_id=args.out.name, method=method,
        base_run=args.base.name, snapshot_sha256=data.protocol["snapshot_sha256"],
        split_plan_sha256=data.protocol["split_plan_sha256"], model_run=str(args.g1 or args.base),
        source_sha256={file: sha256(Path(__file__).with_name(file))
                       for file in (Path(__file__).name, "unlabeled_mixture_calibrator.py")},
        prevalences=list(PREVALENCES), fractions=list(FRACTIONS), minimums=list(MINIMUMS),
        repetitions=REPETITIONS, seed=42, fixed_reference_split_seed=42,
        evaluation_uses_only_frozen_development=True, target_mixture_unit="complete ToP task",
        source_mixture_sampling="matched endpoint with target/source Pure without replacement",
        sealed_inputs_used=False))
    seen = seen_recall(args.base, args.g1)
    summaries, contexts, skipped = [], [], []
    for context, plan in data.plan.items():
        if plan["axis"] not in {"load", "carrier"}:
            continue
        _, _, fit, evaluation = data.split(context)
        path = args.g1 / "primary" / context / "M1" / "selected.json" if args.g1 else None
        if path is not None and not path.is_file():
            skipped.append(context)
            continue
        bundle, models = data.selected(context, path)
        split = list(cases(data, plan, evaluation))
        coordinate = COORDINATES[plan["direction"]]
        source_ids = fit["expanded_calibration"]
        every_uid = {uid for _, _, ref, assess in split for uid in (*ref, *assess)}
        all_ids = sorted(set(source_ids).union(*(data.flows_by_attempt[uid] for uid in every_uid)))
        positions = {index: position for position, index in enumerate(all_ids)}
        source = np.asarray([positions[index] for index in source_ids], dtype=np.int64)
        with gzip.open(args.out / (context + "-thresholds.jsonl.gz"), "wt", encoding="utf-8") as trace:
            for seed, model in models.items():
                scores, inferred = flow_maxima(data, context, bundle, model, all_ids, reuse_m0_scores=not args.g1)
                arrays = development_arrays(data, coordinate, all_ids, scores)
                common = fit["expanded_calibration" if args.g1 else "calibration"]
                cutoff = m0.threshold([scores[i] for i in common if i in scores and data.flows[i]["condition"] == "pure"])
                for cohort, target, references, evaluated in split:
                    ref, assess = (np.asarray([positions[i] for uid in ids for i in data.flows_by_attempt[uid]],
                                              dtype=np.int64) for ids in (references, evaluated))
                    if not len(assess):
                        continue
                    metadata = dict(method=method, context=context, axis=plan["axis"], heldout=plan["heldout"],
                                    target=target, cohort=cohort, direction=plan["direction"], seed=seed,
                                    inferred_flows=inferred, seen_source_recall=seen.get((target, plan["direction"])))
                    summaries.extend(run_case(metadata, arrays, ref, source, assess, cutoff, trace))
        contexts.append(context)
        print("G2_CONTEXT_COMPLETE", context, len(contexts), flush=True)
    write_csv(args.out / "recalibration_metrics.csv", summaries)
    decision = deployment_decision(summaries)
    write_json(args.out / "deployment_decision.json", decision)
    (args.out / "handoff.md").write_text(
        f"# G2 {method}\n\n有效负载混合重校准：{decision['deployment_effective']}。"
        f"C2 分组使用 {decision['c2_grouping']}。\n\n"
        "参考池组名与分数进入校准器。固定目标按配对任务哈希分半。形态分档的边界仅来自参考池。\n",
        encoding="utf-8")
    write_json(args.out / "complete.json", dict(status="complete", contexts=contexts, skipped=skipped,
                                                metrics=len(summaries), sealed_inputs_used=False, **decision))


if __name__ == "__main__":
    main()
