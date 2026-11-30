"""Read-only pairing and score diagnostics on the frozen Paper#3 development snapshot."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
from itertools import combinations
import json
from pathlib import Path

import numpy as np


BASE_RUN = "paper3-m0-prime-20261120T083542Z"
SCORE_RUN = "paper3-g2-a4-20261124T083506Z"
WORKLOADS = ("W1/default", "W2/default", "W4/multi_site", "W4/ny_fixed")
DIRECTIONS = ("up", "down")
LABELS = ("pure", "top")
EXPLORATION = (0, 1)
FIXED_CANDIDATE = (2, 3, 4)
BUDGETS = (16, 32, 64, 128, 256)
FEATURES = ("log_span_ms", "mean_log_frame", "sd_log_frame", "mean_log_payload",
            "mean_log_frame_change", "log_event_count")
SEEDS = (42, 43, 44)
REPEATS = 300


def read_json(path):
    return json.loads(path.read_bytes())


def file_digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def snapshot_rows(path, expected):
    digest = hashlib.sha256()
    records = []
    with path.open("rb") as handle:
        for line in handle:
            digest.update(line)
            if line.strip():
                records.append(json.loads(line))
    if digest.hexdigest() != expected:
        raise ValueError(f"Frozen manifest hash mismatch: {path.name}")
    return records


def workload(row):
    return f"{row['workload_type']}/{row['workload_variant']}"


def cluster(task):
    if task["target_stratum"] == "fixed":
        return task["pair_key"] or task["task_uid"]
    return task["registered_domain"]


def support_key(task):
    return task["registered_domain"], task["region"], task["carrier_id"]


def verified_pairs(tasks):
    pairs = defaultdict(list)
    for task in tasks:
        if task.get("pair_key"):
            pairs[task["pair_key"]].append(task)
    accepted, counts = [], defaultdict(Counter)
    for rows in pairs.values():
        tags = {workload(row) for row in rows}
        if len(tags) != 1:
            counts["cross_workload"]["shared_keys"] += 1
            continue
        counter = counts[next(iter(tags))]
        if len(rows) == 1:
            counter[f"{rows[0]['condition']}_only"] += 1
            continue
        by_label = {row["condition"]: row for row in rows}
        if len(rows) != 2 or set(by_label) != set(LABELS):
            counter["ambiguous_key"] += 1
            continue
        pure, top = (by_label[label] for label in LABELS)
        metadata = ("region", "registered_domain", "carrier_id", "wrapper", "arm_id",
                    "campaign_id", "site_fold", "target_stratum")
        if any(pure.get(key) != top.get(key) for key in metadata):
            counter["metadata_mismatch"] += 1
            continue
        counter["complete"] += 1
        accepted.append((pure, top))
    return accepted, {key: dict(value) for key, value in counts.items()}


def task_support(tasks, flows_by_attempt, lengths):
    rows = []
    for dimension, direction in enumerate(DIRECTIONS):
        for label in LABELS:
            members = [task for task in tasks if task["condition"] == label]
            candidates = [index for task in members for index in flows_by_attempt[task["attempt_uid"]]]
            count = lengths[candidates, dimension]
            rows.append(dict(direction=direction, label=label,
                             visits=len(members), candidates=len(candidates),
                             clusters=len({cluster(task) for task in members}),
                             eligible_clusters=len({cluster(task) for task in members
                                 if any(lengths[i, dimension] for i in flows_by_attempt[task["attempt_uid"]])}),
                             scored=int(np.count_nonzero(count)),
                             **{f"at{n}": int((count >= n).sum()) for n in BUDGETS}))
    return rows


def joint_support(tasks, pairs, flows_by_attempt, lengths):
    result = []
    for name, folds in (("all", range(5)), ("exploration", EXPLORATION), ("fixed_candidate", FIXED_CANDIDATE)):
        members = [t for t in tasks if t["site_fold"] in folds and t["target_stratum"] == "public"]
        cells = defaultdict(Counter)
        for task in members:
            cells[support_key(task)][workload(task), task["condition"]] += 1
        paired = defaultdict(Counter)
        for pure, top in pairs:
            if pure["site_fold"] not in folds or pure["target_stratum"] != "public":
                continue
            key = support_key(pure)
            names = workload(pure)
            paired[key][names, "both"] += 1
            visits = [flows_by_attempt[t["attempt_uid"]] for t in (pure, top)]
            for d, direction in enumerate(DIRECTIONS):
                for budget in BUDGETS:
                    if all(any(lengths[i, d] >= budget for i in group) for group in visits):
                        paired[key][names, direction, budget] += 1
        for a, b in combinations(WORKLOADS[:3], 2):
            complete = [key for key, counts in cells.items() if all(counts[w, label]
                        for w in (a, b) for label in LABELS)]
            usable = [key for key in complete if all(paired[key][w, "both"] for w in (a, b))]
            result.append(dict(role=name, left=a, right=b, four_cell_strata=len(complete),
                               domains=len({key[0] for key in complete}), two_pair_strata=len(usable),
                               two_pair_domains=len({key[0] for key in usable}),
                               supported_pair_strata={f"{d}-{n}": sum(all(paired[key][w, d, n] for w in (a, b))
                                                      for key in usable) for d in DIRECTIONS for n in BUDGETS}))
    return result


def carrier_support(tasks, flows, flows_by_attempt):
    cells = defaultdict(Counter)
    for task in tasks:
        if workload(task) != WORKLOADS[0] or task["target_stratum"] != "public":
            continue
        transports = {flows[i]["transport"] for i in flows_by_attempt[task["attempt_uid"]]}
        for transport in transports & {"tcp", "udp"}:
            key = task["registered_domain"], task["region"], transport
            cells[key][task["wrapper"], task["condition"]] += 1
    result = Counter()
    for (_, _, transport), counts in cells.items():
        carriers = {name for name, _ in counts if all(counts[name, label] for label in LABELS)}
        for left, right in combinations(sorted(carriers), 2):
            result[transport, left, right] += 1
    return [dict(transport=t, left=a, right=b, four_cell_strata=n)
            for (t, a, b), n in sorted(result.items())]


def stage_zero(root, tasks, flows, flows_by_attempt, lengths):
    members = [task for task in tasks.values() if workload(task) in WORKLOADS]
    if any(task["permitted_use"] not in {"development", "dev_train"} for task in members):
        raise ValueError("Unexpected data-use role in declared development workloads")
    sites = defaultdict(set)
    for task in members:
        if task["target_stratum"] == "public":
            sites[task["registered_domain"]].add(task["site_fold"])
    if any(len(folds) != 1 for folds in sites.values()):
        raise ValueError("Effective public domain crosses station folds")
    for key in ("attempt_id", "raw_directory"):
        if len({row[key] for row in members}) != len(members):
            raise ValueError(f"Repeated physical capture by {key}")
    pairs, pair_counts = verified_pairs(members)
    capture = root / "Tor_crawl/data/recapture-v3"
    references = {
        "W2_accepted": capture / "c2-w2-site-coverage/metadata/eligible_cohort.json",
        "C5_accepted": capture / "c5-workload-train/metadata/accepted_capture_manifest.json",
    }
    accepted = {}
    by_raw = {task["raw_directory"]: task for task in members}
    for name, path in references.items():
        rows = read_json(path)["tasks"]
        matches = [by_raw.get(row["raw_directory"]) for row in rows]
        checked = [act for row, act in zip(rows, matches) if act is not None and
                   all(act[key] == row[key] for key in ("attempt_id", "condition", "carrier_id",
                                                       "workload_type", "workload_variant"))]
        accepted[name] = dict(visits=len(rows), distinct_raw=len({r["raw_directory"] for r in rows}),
                              reuse=sum(bool(r.get("reused_capture")) for r in rows),
                              matching_frozen_rows=len(checked), sha256=file_digest(path))
    support = []
    for tag in WORKLOADS:
        workload_rows = [task for task in members if workload(task) == tag]
        fixed = tag == "W4/ny_fixed"
        if fixed:
            by_role = {"all": workload_rows,
                       "exploration": [t for t in workload_rows if fixed_half(t) == 1],
                       "fixed_candidate": [t for t in workload_rows if fixed_half(t) == 0]}
        else:
            by_role = {"all": workload_rows,
                       "exploration": [t for t in workload_rows if t["site_fold"] in EXPLORATION],
                       "fixed_candidate": [t for t in workload_rows if t["site_fold"] in FIXED_CANDIDATE]}
        support.extend(dict(workload=tag, role=role, **row) for role, subset in by_role.items()
                       for row in task_support(subset, flows_by_attempt, lengths))
    return dict(accepted=accepted, pairs=pair_counts, unnamed_visits={tag: sum(
                    workload(t) == tag and not t.get("pair_key") for t in members) for tag in WORKLOADS},
                support=support, cross_workload=joint_support(members, pairs, flows_by_attempt, lengths),
                same_transport_W1=carrier_support(members, flows, flows_by_attempt),
                active_pressure_c4_visits=sum(t["workload_type"] == "C4" for t in tasks.values()))


def score_cache(directory, protocol, flow_count):
    complete = read_json(directory / "complete.json")
    if any(file_digest(directory / name) != expected
           for name, expected in complete["outputs_sha256"].items()):
        raise ValueError(f"Frozen score bundle hash mismatch: {directory.name}")
    provenance = read_json(directory / "provenance.json")
    if (provenance["sealed_inputs_used"] or provenance["context"] != directory.name or
            any(provenance[key] != protocol[key] for key in ("snapshot_sha256", "split_plan_sha256"))):
        raise ValueError(f"Invalid cache provenance: {directory.name}")
    with np.load(directory / "maxima.npz") as saved:
        ids = saved["index"]
        if (ids.min() < 0 or ids.max() >= flow_count or len(np.unique(ids)) != len(ids) or
                any(saved[str(seed)].shape != ids.shape for seed in SEEDS)):
            raise ValueError(f"Malformed cache index: {directory.name}")
        present = np.zeros(flow_count, dtype=bool)
        present[ids] = True
        scores = np.full((len(SEEDS), flow_count), np.nan)
        for s, seed in enumerate(SEEDS):
            scores[s, ids] = saved[str(seed)]
    return present, scores, read_json(directory / "cases.json"), read_json(directory / "source_thresholds.json")


def score_summary(labels, scores, threshold):
    from sklearn.metrics import roc_auc_score
    from paper3_g2_a4_calibration import oracle_point

    valid = np.isfinite(scores)
    seen = scores[valid]
    true = labels[valid]
    alerts = valid & (scores >= threshold)
    fp, tp = int((alerts & ~labels).sum()), int((alerts & labels).sum())
    negative, positive = int((~labels).sum()), int(labels.sum())
    return dict(pure=negative, top=positive, pure_scored=int((~true).sum()), top_scored=int(true.sum()),
                threshold=threshold, fp=fp, tp=tp, fpr=fp / negative if negative else None,
                recall=tp / positive if positive else None, oracle_all=oracle_point(labels, scores),
                oracle_scorable=oracle_point(true, seen),
                auroc=float(roc_auc_score(true, seen)) if len(set(true)) == 2 else None)


def score_shapes(labels, scores):
    groups = {}
    for label, values in zip(LABELS, (scores[~labels], scores[labels])):
        values = values[np.isfinite(values)]
        quantiles = (0.5, 0.9, 0.95, 0.99) if label == "pure" else (0.1, 0.5, 0.9)
        groups[label] = dict(n=len(values), **{f"p{round(q * 100)}": float(np.quantile(values, q))
                                             if len(values) else None for q in quantiles})
    return groups


def prefix_shape(data, count):
    mask = np.arange(data.shape[1])[None, :] < count[:, None]
    frame = data[:, :, 0]
    mean_frame = (frame * mask).sum(axis=1) / count
    span = np.log1p((np.expm1(data[:, :, 2]) * mask).sum(axis=1))
    dispersion = np.sqrt((((frame - mean_frame[:, None]) ** 2) * mask).sum(axis=1) / count)
    payload = (data[:, :, 1] * mask).sum(axis=1) / count
    change = (np.abs(np.diff(frame, axis=1)) * mask[:, 1:]).sum(axis=1) / np.maximum(1, count - 1)
    return np.stack((span, mean_frame, dispersion, payload, change, np.log1p(count)), axis=1)


def tail_summary(ids, labels, scores, tasks, flows, tensors, lengths, direction, source_reference):
    pure_ids = ids[~labels & np.isfinite(scores)]
    pure_scores = scores[~labels & np.isfinite(scores)]
    report = score_shapes(labels, scores)
    reference_scores = source_reference[np.isfinite(source_reference)]
    reference_iqr = float(np.subtract.reduce(np.quantile(reference_scores, [.75, .25]))) if len(reference_scores) else 0
    report["source_pure_iqr"] = reference_iqr
    if len(pure_scores):
        p40, p60, p99 = np.quantile(pure_scores, [.4, .6, .99])
        bands = {"center": pure_ids[(pure_scores >= p40) & (pure_scores <= p60)],
                 "tail": pure_ids[pure_scores >= p99]}
        for name, indices in bands.items():
            count = lengths[indices, direction]
            shapes = prefix_shape(tensors[indices, direction, :, :3], count) if len(indices) else []
            report[name] = dict(n=len(indices),
                                visits=len({flows[i]["attempt_uid"] for i in indices}),
                                clusters=len({cluster(tasks[flows[i]["attempt_uid"]]) for i in indices}),
                                capped=int((count >= 256).sum()),
                                median_events=float(np.median(count)) if len(indices) else None,
                                median_span_ms=float(np.median(np.expm1(shapes[:, 0]))) if len(indices) else None,
                                median_log_frame=float(np.median(shapes[:, 1])) if len(indices) else None)
        report["pure_tail_spread_source_iqr"] = (
            (report["pure"]["p99"] - report["pure"]["p50"]) / reference_iqr if reference_iqr > 0 else None)
    return report


def bootstrap_rank(labels, scores, clusters):
    from paper3_g2_a4_calibration import interval

    names, index = np.unique(clusters, return_inverse=True)
    cluster_weights = np.random.default_rng(42).multinomial(
        len(names), np.full(len(names), 1 / len(names)), size=REPEATS)
    weights = cluster_weights[:, index]
    n_pure, n_top = weights[:, ~labels].sum(axis=1), weights[:, labels].sum(axis=1)
    common = np.isfinite(scores).all(axis=0)
    oracle, auc = [], []
    for values in scores:
        valid = np.flatnonzero(np.isfinite(values))
        ordered = valid[np.argsort(-values[valid], kind="stable")]
        ends = np.flatnonzero(np.r_[values[ordered][1:] != values[ordered][:-1], True])
        tp = np.cumsum(weights[:, ordered] * labels[ordered], axis=1)[:, ends]
        fp = np.cumsum(weights[:, ordered] * ~labels[ordered], axis=1)[:, ends]
        best = np.where(fp <= (n_pure // 100)[:, None], tp, 0).max(axis=1)
        oracle.append(np.divide(best, n_top, out=np.full(REPEATS, np.nan),
                                where=(n_top > 0) & (n_pure > 0)))
        ordered = ordered[common[ordered]]
        ends = np.flatnonzero(np.r_[values[ordered][1:] != values[ordered][:-1], True])
        tp = np.cumsum(weights[:, ordered] * labels[ordered], axis=1)[:, ends]
        fp = np.cumsum(weights[:, ordered] * ~labels[ordered], axis=1)[:, ends]
        prior_tp = np.pad(tp[:, :-1], ((0, 0), (1, 0)))
        increments_fp = np.diff(fp, axis=1, prepend=0)
        area = (increments_fp * (tp + prior_tp)).sum(axis=1) / 2
        denom = tp[:, -1] * fp[:, -1]
        auc.append(np.divide(area, denom, out=np.full(REPEATS, np.nan), where=denom > 0))
    return dict(clusters=len(names), recall_at_1_delta_ci=interval(oracle[0] - oracle[1]),
                common_auroc_delta_ci=interval(auc[0] - auc[1]))


def paired_win(ids, scores, pairs, flows):
    maxima = {}
    for i, score in zip(ids, scores):
        if np.isfinite(score):
            attempt = flows[i]["attempt_uid"]
            maxima[attempt] = max(maxima.get(attempt, -np.inf), score)
    comparisons = [(maxima[p["attempt_uid"]], maxima[t["attempt_uid"]]) for p, t in pairs
                   if p["attempt_uid"] in maxima and t["attempt_uid"] in maxima]
    return dict(n=len(comparisons), win_rate=float(np.mean([float(b > a) + .5 * (b == a)
                          for a, b in comparisons])) if comparisons else None)


def scenario_scores(directory, protocol, tasks, flows, flows_by_attempt, lengths, tensors, pairs):
    from sklearn.metrics import roc_auc_score

    rows, aligned = [], []
    family = {
        "load-W2": {WORKLOADS[1]},
        "load-W4": set(WORKLOADS[2:]),
        "carrier-anytls": {WORKLOADS[0]},
        "carrier-hysteria2": {WORKLOADS[0]},
        "site": {WORKLOADS[0]},
    }
    for direction, name in enumerate(DIRECTIONS):
        for fold in EXPLORATION:
            seen_name = f"site-{name}-f{fold}"
            seen_present, seen, _, seen_thresholds = score_cache(directory / seen_name, protocol, len(flows))
            for model, targets in family.items():
                context = f"{model}-{name}-f{fold}"
                present, values, cases, thresholds = score_cache(directory / context, protocol, len(flows))
                for case in cases:
                    target = case["target"]
                    if target not in targets:
                        continue
                    ids = np.asarray(sorted(i for uid in case["target_evaluation"]
                                            for i in flows_by_attempt[uid]), dtype=int)
                    if not len(ids):
                        continue
                    if not (present[ids].all() and seen_present[ids].all()):
                        raise ValueError(f"Uncovered cached target indices: {context}/{target}")
                    labels = np.asarray([flows[i]["condition"] == "top" for i in ids])
                    clusters = [cluster(tasks[flows[i]["attempt_uid"]]) for i in ids]
                    reference = np.asarray([i for i in case["source_reference"]
                                            if flows[i]["condition"] == "pure"], dtype=int)
                    for s, seed in enumerate(SEEDS):
                        current, comparison = values[s, ids], seen[s, ids]
                        common = np.isfinite(current) & np.isfinite(comparison)
                        record = dict(context=context, fold=fold, direction=name, target=target, seed=seed,
                                      seen_context=seen_name, clusters=len(set(clusters)),
                                      coverage_matches=bool(np.array_equal(np.isfinite(current), np.isfinite(comparison))),
                                      heldout=score_summary(labels, current, thresholds[str(seed)]["full_source"]),
                                      seen=score_summary(labels, comparison, seen_thresholds[str(seed)]["full_source"]),
                                      scored_pair_win=paired_win(ids, current, pairs, flows),
                                      tail=tail_summary(ids, labels, current, tasks, flows, tensors,
                                                        lengths, direction, values[s, reference]))
                        if len(set(labels[common])) == 2:
                            record["common_auroc_delta"] = float(roc_auc_score(labels[common], current[common])
                                - roc_auc_score(labels[common], comparison[common]))
                            if model != "site":
                                record.update(bootstrap_rank(labels, np.stack((current, comparison)), clusters))
                        rows.append(record)
                    if model == "load-W4" and target == WORKLOADS[2]:
                        aligned.extend(aligned_score_shapes(case, ids, tasks, flows,
                                                           flows_by_attempt, values, context))
    return rows, aligned


def aligned_score_shapes(case, target_ids, tasks, flows, flows_by_attempt, values, context):
    cells = defaultdict(lambda: defaultdict(list))
    for i in target_ids:
        row = tasks[flows[i]["attempt_uid"]]
        if np.isfinite(values[:, i]).all():
            cells[support_key(row)][workload(row), row["condition"]].append(i)
    for uid in case["source_evaluation"]:
        row = tasks[uid]
        if workload(row) not in WORKLOADS[:2]:
            continue
        key = support_key(row)
        if key in cells:
            cells[key][workload(row), row["condition"]].extend(
                i for i in flows_by_attempt[uid] if np.isfinite(values[:, i]).all())
    comparison = []
    for source in WORKLOADS[:2]:
        tags = (source, case["target"])
        keys = [key for key, entries in cells.items() if all(entries[w, label]
                for w in tags for label in LABELS)]
        if not keys:
            continue
        selections = {}
        for tag in tags:
            pure = [i for key in keys for i in cells[key][tag, "pure"]]
            top = [i for key in keys for i in cells[key][tag, "top"]]
            selections[tag] = (pure + top, np.asarray([False] * len(pure) + [True] * len(top)))
        for seed, vector in zip(SEEDS, values):
            comparison.append(dict(context=context, seed=seed, source=source, target=case["target"],
                                   joint_blocks=len(keys), domains=len({key[0] for key in keys}),
                                   samples={w: score_shapes(flags, vector[ids])
                                            for w, (ids, flags) in selections.items()}))
    return comparison


def feature_contrasts(tasks, flows_by_attempt, tensors, lengths, pairs):
    rows = []
    eligible_pairs = [(p, t) for p, t in pairs if p["site_fold"] in EXPLORATION
                      and p["target_stratum"] == "public"]
    domain_folds = {p["registered_domain"]: p["site_fold"] for p, _ in eligible_pairs}
    all_indices = sorted({i for pair in eligible_pairs for task in pair for i in flows_by_attempt[task["attempt_uid"]]})
    for direction, name in enumerate(DIRECTIONS):
        for budget in (1, *BUDGETS):
            indices = np.asarray([i for i in all_indices if lengths[i, direction] >= budget])
            if not len(indices):
                continue
            width = budget if budget > 1 else 256
            count = np.minimum(lengths[indices, direction], width)
            features = prefix_shape(tensors[indices, direction, :width, :3], count)
            by_flow = dict(zip(indices, features))
            vectors = {}
            for pure, top in eligible_pairs:
                for task in (pure, top):
                    uid = task["attempt_uid"]
                    found = [by_flow[i] for i in flows_by_attempt[uid] if i in by_flow]
                    if found:
                        vectors[uid] = np.mean(found, axis=0)
            block = defaultdict(lambda: defaultdict(list))
            for pure, top in eligible_pairs:
                first, second = pure["attempt_uid"], top["attempt_uid"]
                if first in vectors and second in vectors:
                    block[support_key(pure)][workload(pure)].append((vectors[first], vectors[second]))
            for left, right in combinations(WORKLOADS[:3], 2):
                per_domain = defaultdict(list)
                for key, cell in block.items():
                    if cell[left] and cell[right]:
                        pair_means = np.stack([np.mean(cell[tag], axis=0) for tag in (left, right)])
                        per_domain[key[0]].append(pair_means)
                if not per_domain:
                    continue
                domains = sorted(per_domain)
                by_domain = np.stack([np.mean(per_domain[domain], axis=0) for domain in domains])
                category = by_domain[:, :, 1] - by_domain[:, :, 0]
                shifts = by_domain[:, 1] - by_domain[:, 0]
                interaction = shifts[:, 1] - shifts[:, 0]
                sampled = interaction[np.random.default_rng(42).integers(
                    0, len(domains), size=(REPEATS, len(domains)))].mean(axis=1)
                folds = np.asarray([domain_folds[domain] for domain in domains])
                rows.append(dict(direction=name, at_budget=budget if budget > 1 else "up_to_256",
                                 left=left, right=right, domains=len(domains),
                                 paired_strata=sum(map(len, per_domain.values())),
                                 category_means=category.mean(axis=0),
                                 category_sign_agreement=np.mean(np.sign(category[:, 0]) == np.sign(category[:, 1]), axis=0),
                                 class_moves=shifts.mean(axis=0), interaction=interaction.mean(axis=0),
                                 interaction_ci=np.quantile(sampled, [.025, .975], axis=0),
                                 interaction_by_fold={fold: interaction[folds == fold].mean(axis=0)
                                                      for fold in EXPLORATION if (folds == fold).any()},
                                 common_axis=common_axis_diagnostic(by_domain, shifts, category, folds),
                                 between_domain_covariance=[np.cov(by_domain[:, e, y].T) if len(domains) > 1 else None
                                                            for e in range(2) for y in range(2)]))
    return rows


def common_axis_diagnostic(by_domain, shifts, category, folds):
    fit, evaluation = folds == EXPLORATION[0], folds == EXPLORATION[1]
    if fit.sum() < 2 or evaluation.sum() < 2:
        return None
    scale = by_domain[fit, 0].reshape(-1, len(FEATURES)).std(axis=0)
    active = scale > 1e-8
    if not active.any():
        return None
    reference_move = (shifts[fit][..., active] / scale[active]).mean(axis=(0, 1))
    size = np.linalg.norm(reference_move)
    if size <= 1e-8:
        return None
    axis = reference_move / size
    eval_shifts = shifts[evaluation][..., active] / scale[active]
    eval_class = category[evaluation, 1][:, active] / scale[active]

    def energy_fraction(x):
        denominator = (x ** 2).sum()
        return float(((x @ axis) ** 2).sum() / denominator) if denominator > 0 else None

    removed = energy_fraction(eval_class)
    return dict(fit_domains=int(fit.sum()), evaluation_domains=int(evaluation.sum()),
                pure_move_projected_energy=energy_fraction(eval_shifts[:, 0]),
                top_move_projected_energy=energy_fraction(eval_shifts[:, 1]),
                target_class_energy_remaining=1 - removed if removed is not None else None)


def stage_one(results, base, protocol, receipt, tasks, flows, flows_by_attempt, lengths):
    from paper3_g2_a4_calibration import clean

    features = base / "snapshot/features.npy"
    if file_digest(features) != receipt["files_sha256"][features.name]:
        raise ValueError("Frozen prefix feature hash mismatch")
    tensors = np.load(features, mmap_mode="r")
    if tensors.shape != (len(flows), 2, 256, 5):
        raise ValueError("Unexpected frozen prefix feature shape")
    pairs, _ = verified_pairs([t for t in tasks.values() if workload(t) in WORKLOADS])
    scenario, aligned = scenario_scores(results / "diagnostics" / SCORE_RUN / "scores",
                                        protocol, tasks, flows, flows_by_attempt, lengths, tensors, pairs)
    return clean(dict(scores=scenario, same_model_common_support=aligned, features=FEATURES,
                      interactions=feature_contrasts(tasks, flows_by_attempt, tensors, lengths, pairs),
                      covariance_order=("left_pure", "left_top", "right_pure", "right_top"),
                      score_run=SCORE_RUN, exploration_folds=EXPLORATION,
                      fixed_candidate_fold_outcomes_computed=False, protected_raw_read=False,
                      bootstraps=REPEATS, bootstrap_seed=42, model_seeds=SEEDS))


def fixed_half(task):
    reference = task["pair_key"] or task["task_uid"]
    return hashlib.sha256(f"42/{reference}".encode()).digest()[0] % 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--stage", choices=("support", "diagnose", "both"), default="support")
    parser.add_argument("--source-sha256")
    args = parser.parse_args()
    results = args.root / "paper3/data/results"
    base = results / "main-experiments" / BASE_RUN
    receipt = read_json(base / "snapshot.json")
    protocol = read_json(base / "protocol.json")
    if receipt["protected_inputs_read"] or protocol["heldout_C6_S0_S1_used"]:
        raise ValueError("Expected the prior authorized development snapshot")
    if receipt["snapshot_sha256"] != protocol["snapshot_sha256"]:
        raise ValueError("M0-prime source receipts disagree")
    directory = base / "snapshot"
    hashes = receipt["files_sha256"]
    task_rows = snapshot_rows(directory / "task_manifest.jsonl", hashes["task_manifest.jsonl"])
    tasks = {row["attempt_uid"]: row for row in task_rows}
    if len(tasks) != len(task_rows) or any(row.get("sealed") for row in tasks.values()):
        raise ValueError("Unexpected duplicate or sealed task in frozen development data")
    flows = snapshot_rows(directory / "flow_manifest.jsonl", hashes["flow_manifest.jsonl"])
    lengths_path = directory / "lengths.npy"
    if file_digest(lengths_path) != hashes[lengths_path.name]:
        raise ValueError("Frozen length index hash mismatch")
    lengths = np.load(lengths_path, mmap_mode="r")
    if lengths.shape != (len(flows), 2):
        raise ValueError("Frozen length index does not align with the manifest")
    flows_by_attempt = defaultdict(list)
    for index, flow in enumerate(flows):
        task = tasks[flow["attempt_uid"]]
        if flow["condition"] != task["condition"]:
            raise ValueError("Flow and task disagree on class")
        flows_by_attempt[flow["attempt_uid"]].append(index)
    result = {}
    if args.stage in {"support", "both"}:
        result["stage0"] = stage_zero(args.root, tasks, flows, flows_by_attempt, lengths)
    if args.stage in {"diagnose", "both"}:
        result["stage1"] = stage_one(results, base, protocol, receipt, tasks, flows, flows_by_attempt, lengths)
    result.update(data_status="development_diagnostic", source_run=BASE_RUN,
                  snapshot_sha256=protocol["snapshot_sha256"],
                  split_plan_sha256=protocol["split_plan_sha256"],
                  source_sha256=args.source_sha256 or file_digest(Path(__file__)),
                  generated_at=datetime.now(timezone.utc).isoformat(), raw_pcap_opened=False)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
