"""E1: fixed-M0-prime persistence and score-block order on frozen development data."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from itertools import permutations
from pathlib import Path

import numpy as np

from paper3_nuisance_diagnostics import (
    BASE_RUN, SCORE_RUN, SEEDS, cluster, file_digest, read_json, score_cache, verified_pairs, workload,
)
from paper3_stage3b_statistics import Sample, aucs, operating_points


ORDERINGS = np.asarray(list(permutations(range(4))))
HORIZON = 16
CALIPER = .5
MAXIMA_ATOL = 2e-4
N_BOOT = 1000
BOOT_SEED = 42
GROUPS = {"exploration": (0, 1), "review": (2, 3, 4)}
SCORES = ("last", "max", "repeat", "adjacent", "order_gain")
SIGNS = ("repeat", "adjacent", "order_gain", "shuffled", "adjacent_minus_shuffle")


def trajectory_statistics(traces):
    """Each row is exactly 16 frozen logits. Shuffling preserves the four blocks."""
    if traces.ndim != 2 or traces.shape[1] != HORIZON or not np.isfinite(traces).all():
        raise ValueError("Expected finite frozen scores at exactly 16 events")
    peaks = traces.astype(np.float64, copy=False).reshape(len(traces), 4, 4).max(axis=2)
    permuted = peaks[:, ORDERINGS]
    adjacent_shuffled = np.minimum(permuted[:, :, :-1], permuted[:, :, 1:]).max(axis=2)
    largest = peaks.max(axis=1)
    second = np.partition(peaks, -2, axis=1)[:, -2]
    adjacent = adjacent_shuffled[:, 0]
    return dict(last=traces[:, -1], max=largest, repeat=second, adjacent=adjacent,
                order_gain=(adjacent[:, None] - adjacent_shuffled).mean(axis=1),
                shuffle_centered=adjacent_shuffled - largest[:, None])


def closest_match(pure, top, shape, scales):
    if not len(pure) or not len(top):
        return None
    # Caller passes sorted frozen indices. Row-major argmin breaks ties deterministically.
    diff = np.abs(shape[pure, None, :] - shape[None, top, :])
    distances = np.divide(diff, scales, out=np.full_like(diff, np.inf), where=scales > 0)
    distances[(diff == 0) & (scales == 0)] = 0
    sup = distances.max(axis=2)
    row, col = np.unravel_index(np.argmin(sup), sup.shape)
    if sup[row, col] > CALIPER:
        return None
    return int(pure[row]), int(top[col]), distances[row, col]


def win(x, y):
    return (np.sign(np.asarray(x) - y) + 1) / 2


def distribution(values):
    values = np.asarray(values)
    return dict(n=len(values), p25=float(np.quantile(values, .25)) if len(values) else None,
                median=float(np.median(values)) if len(values) else None,
                p75=float(np.quantile(values, .75)) if len(values) else None,
                max=float(values.max()) if len(values) else None)


def flow_metric(labels, scores, domains, visits):
    samples = [Sample(scores[take], domains[take], visits[take], np.zeros(take.sum(), dtype=int))
               for take in (~labels, labels)]
    point, = operating_points(*samples, np.ones((~labels).sum()), np.ones(labels.sum()), [.01], True)
    return dict(oracle_1pct=point, **aucs(*samples))


def source_metric(labels, scores, threshold):
    alerts = np.isfinite(scores) & (scores >= threshold)
    return dict(fp=int((alerts & ~labels).sum()), tp=int((alerts & labels).sum()),
                pure=int((~labels).sum()), top=int(labels.sum()))


def candidate_rows(data, uids):
    ids = sorted(i for uid in uids for i in data.flows_by_attempt[uid])
    if len(set(ids)) != len(ids):
        raise ValueError("Repeated target candidate")
    return np.asarray(ids, dtype=int)


def matching(data, scoped, valid_pairs, stats, shape, scales, all_uids):
    by_attempt = defaultdict(list)
    for j, i in enumerate(scoped):
        by_attempt[data.flows[i]["attempt_uid"]].append(j)
    groups, selected, absolute, signed = defaultdict(list), [], [], []
    matched_sides = [[], []]
    real, eligible = 0, 0
    centered_d = stats["repeat"] - stats["max"]
    centered_a = stats["adjacent"] - stats["max"]
    for negative, positive in valid_pairs:
        puid, tuid = negative["attempt_uid"], positive["attempt_uid"]
        if puid not in all_uids or tuid not in all_uids:
            continue
        real += 1
        if not by_attempt[puid] or not by_attempt[tuid]:
            continue
        eligible += 1
        closest = closest_match(np.asarray(by_attempt[puid]), np.asarray(by_attempt[tuid]), shape, scales)
        if closest is None:
            continue
        p, t, distance = closest
        d = float(win(centered_d[t], centered_d[p]))
        a = float(win(centered_a[t], centered_a[p]))
        order = float(win(stats["order_gain"][t], stats["order_gain"][p]))
        shuffled = float(win(stats["shuffle_centered"][t, :, None], stats["shuffle_centered"][p, None, :]).mean())
        domain = cluster(negative)
        groups[domain].append((d, a, order, shuffled, a - shuffled))
        selected.append([int(scoped[p]), int(scoped[t])])
        absolute.append(distance)
        signed.append(shape[t] - shape[p])
        for dest, ix in zip(matched_sides, (p, t)):
            dest.append((centered_d[ix], centered_a[ix], stats["order_gain"][ix]))
    distances = np.asarray(absolute).reshape(-1, 2)
    differences = np.asarray(signed).reshape(-1, 2)
    paired = np.asarray([v for group in groups.values() for v in group]).reshape(-1, len(SIGNS))
    return dict(
        real_pairs=real, both_reached16=eligible, matched=len(selected), sites=len(groups),
        rate_among_reached=len(selected) / eligible if eligible else None,
        rate_among_all_real=len(selected) / real if real else None,
        scale_iqr=dict(zip(("max", "log_capture_span"), scales)),
        signed_difference={k: distribution(differences[:, j]) for j, k in enumerate(("max", "log_capture_span"))},
        absolute_distance_in_iqr={k: distribution(distances[:, j]) for j, k in enumerate(("max", "log_capture_span"))},
        matched_distributions={label: {name: distribution(np.asarray(v).reshape(-1, 3)[:, j])
            for j, name in enumerate(("repeat_minus_max", "adjacent_minus_max", "order_gain"))}
            for label, v in zip(("pure", "top"), matched_sides)},
        wins=dict(zip(SIGNS, paired.mean(axis=0))) if len(paired) else None,
        pairs_sha256=digest_value(selected),
        domain_counts={key: len(v) for key, v in groups.items()},
    ), dict(groups)


def digest_value(value):
    import hashlib
    import json

    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def mean_valid_stack(samples):
    return np.mean(np.stack(samples), axis=0) if samples else np.full(len(SIGNS), np.nan)


def aggregate_pairs(by_fold_seed, folds):
    current = {k: v for k, v in by_fold_seed.items() if k[0] in folds and v}
    if not current:
        return dict(folds=[], sites=0, point={}, ci95={}, leave_one_range={}, valid_bootstraps=0)
    fold_groups = {fold: sorted({site for (f, _), groups in current.items() if f == fold for site in groups})
                   for fold in folds}
    samples = []
    estimates = []
    per_delete = []
    support_folds = [f for f in folds if fold_groups[f]]
    for fold in support_folds:
        domains = fold_groups[fold]
        n = len(domains)
        rng = np.random.default_rng(np.random.SeedSequence([BOOT_SEED, fold]))
        weights = rng.multinomial(n, np.full(n, 1 / n), size=N_BOOT)
        fold_point, fold_boot, fold_excluded = [], [], []
        for (f, seed), groups in current.items():
            if f != fold:
                continue
            sizes = np.asarray([len(groups.get(key, ())) for key in domains], dtype=float)
            totals = np.stack([np.sum(groups[key], axis=0) if key in groups else np.zeros(len(SIGNS))
                               for key in domains])
            all_count, all_totals = sizes.sum(), totals.sum(axis=0)
            fold_point.append(all_totals / all_count)
            total_mass = (weights * sizes).sum(axis=1)
            fold_boot.append(np.divide((weights[:, :, None] * totals).sum(axis=1), total_mass[:, None],
                                       out=np.full((N_BOOT, len(SIGNS)), np.nan),
                                       where=total_mass[:, None] > 0))
            omitted = all_count - sizes
            fold_excluded.append(np.divide(all_totals - totals, omitted[:, None],
                                           out=np.full(totals.shape, np.nan),
                                           where=omitted[:, None] > 0))
        estimates.append(mean_valid_stack(fold_point))
        samples.append(mean_valid_stack(fold_boot))
        per_delete.append(mean_valid_stack(fold_excluded))
    baseline = mean_valid_stack(estimates)
    boot = mean_valid_stack(samples)
    n_folds = len(support_folds)
    loo = np.concatenate([(ex + np.sum([estimates[i] for i in range(n_folds) if i != j], axis=0)) /
                          n_folds for j, ex in enumerate(per_delete)], axis=0)
    usable = np.isfinite(boot).all(axis=1)
    interval = np.quantile(boot[usable], [.025, .975], axis=0).T if usable.any() else np.full((len(SIGNS), 2), np.nan)
    margins = np.asarray([.5, .5, .5, .5, 0])
    return dict(
        folds=support_folds, sites=sum(map(len, fold_groups.values())), valid_bootstraps=int(usable.sum()),
        point=dict(zip(SIGNS, baseline)), effect=dict(zip(SIGNS, baseline - margins)),
        ci95=dict(zip(SIGNS, interval - margins[:, None])),
        leave_one_range=dict(zip(SIGNS, np.stack((loo.min(axis=0), loo.max(axis=0)), axis=1) - margins[:, None])),
    )


def decision(groups):
    e, r = (groups[k] for k in GROUPS)
    sufficient = all(len(g["folds"]) >= 2 and g["sites"] > 1 for g in (e, r))

    def stable(key):
        return (sufficient and e["effect"][key] > 0 and r["effect"][key] > 0
                and r["ci95"][key][0] > 0 and e["leave_one_range"][key][0] > 0
                and r["leave_one_range"][key][0] > 0)

    repeat = bool(stable("repeat"))
    order = bool(stable("order_gain") and all(g["effect"]["adjacent"] > 0
                 and g["effect"]["adjacent_minus_shuffle"] > 0 for g in (e, r)))
    return dict(repeat=repeat, order=order, sufficient_support=sufficient,
                launch_e2=repeat or order,
                branch="repeat_and_order" if repeat and order else "repeat" if repeat else "order" if order else "stop")


def prepare_archive_replay(data, context, bundle, fit):
    import torch

    with np.load(data.base / "contexts" / context / "score_arrays.npz", allow_pickle=False) as stored:
        evaluation = [int(i) for i in stored["index"] if data.lengths[i, 0] > 0]
    ids = sorted(set(fit["calibration"] + fit["expanded_calibration"] + evaluation))
    allowed = {"W1/default", "W2/default", "W4/multi_site", "W4/ny_fixed"}
    if any(workload(data.tasks[data.flows[i]["attempt_uid"]]) not in allowed for i in ids):
        raise ValueError(f"Unsupported workload in archived replay layout: {context}")
    device = torch.device("cuda:0")
    features = torch.as_tensor(np.array(data.features[ids, 0]), device=device)
    mean = torch.as_tensor(bundle["mean"], dtype=features.dtype, device=device)
    std = torch.as_tensor(bundle["std"], dtype=features.dtype, device=device)
    features[:, :, :3] = (features[:, :, :3] - mean) / std
    return features, data.lengths[ids, 0], {i: j for j, i in enumerate(ids)}


def replay(data, archive, record, rows):
    import run_m0_baselines as m0

    features, lengths, position = archive
    traces = m0.neural_traces(record, features, lengths, list(range(len(lengths))), features.device, 256)
    out = np.full((len(rows), 256), np.nan, dtype=np.float32)
    active = data.lengths[rows, 0]
    for j, (i, n) in enumerate(zip(rows, active)):
        if n:
            out[j, :n] = traces[position[i]]
    if not np.array_equal(np.isfinite(out).sum(axis=1), active):
        raise ArithmeticError("Frozen replay mask differs from recorded event counts")
    return out, active


def suffix_invariance(archive, record):
    import run_m0_baselines as m0

    features, lengths, _ = archive
    ids = np.flatnonzero(lengths >= 32)[:8]
    shortened = features[ids, :32].clone()
    altered = shortened.clone()
    altered[:, 16:, :3] += 7.
    common_lengths = np.full(len(ids), 32)
    a, b = (m0.neural_traces(record, x, common_lengths, list(range(len(ids))), x.device, 256)
            for x in (shortened, altered))
    error = max(float(np.max(np.abs(a[i][:16] - b[i][:16]))) for i in range(len(ids)))
    if error > 1e-5:
        raise ArithmeticError("Changing subsequent events altered earlier GRU outputs")
    return dict(candidates=len(ids), fixed_tensor_shape=True, max_abs_error=error)


def scope_arr(traces, lengths):
    return trajectory_statistics(traces[lengths >= HORIZON, :HORIZON])


def log_span(data, scoped):
    return np.log1p(np.expm1(data.features[scoped, 0, :HORIZON, 2].astype(np.float64)).sum(axis=1))


def empirical_rollup(measurements, scenario, folds):
    current = [r for r in measurements if r["scenario"] == scenario and r["fold"] in folds]
    totals = defaultdict(dict)
    for group in ("all_candidates", "reached16"):
        for method in current[0]["metrics"][group]:
            relevant = [r["metrics"][group][method] for r in current]
            points = [x["oracle_1pct"] for x in relevant]
            totals[group][method] = {
                "tpr": float(np.mean([p["tpr"] for p in points])),
                "fpr": float(np.mean([p["fpr"] for p in points])),
                "auroc": float(np.mean([p["auroc"] for p in relevant])),
            }
    return dict(
        means=totals, independent_case_folds=len({r["fold"] for r in current}),
        median_pairs_per_context=int(np.median([r["matching"]["matched"] for r in current])),
        match_rates=[r["matching"]["rate_among_reached"] for r in current],
        repeated_fits=len(current),
    )


def run(args):
    import torch

    from paper3_frozen_checkpoint import FrozenDevelopment
    from paper3_stage3b_distribution_attribution import write_json

    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    if not torch.cuda.is_available():
        raise RuntimeError("The archived score replay requires the original CUDA device type")
    data = FrozenDevelopment(args.base)
    cache_protocol = read_json(args.cache / "protocol.json")
    if (args.cache.name != SCORE_RUN or cache_protocol["base_run"] != BASE_RUN
            or cache_protocol["sealed_inputs_used"]
            or any(cache_protocol[k] != data.protocol[k] for k in ("snapshot_sha256", "split_plan_sha256"))):
        raise ValueError("G2-A4 cache does not match the frozen development snapshot")
    authorized = [row for row in data.tasks.values()
                  if workload(row) in {"W1/default", "W2/default", "W4/multi_site", "W4/ny_fixed"}]
    if any(row.get("sealed") or row["permitted_use"] not in {"development", "dev_train"} for row in authorized):
        raise ValueError("Unexpected data role")
    pairs, _ = verified_pairs(authorized)
    args.output.mkdir(exist_ok=False)
    archives = args.output / "trajectories"
    archives.mkdir()
    measurements, custodies = [], {}
    by_scenario = defaultdict(dict)
    prefix_proof = None
    for load, target in (("W2", "W2/default"), ("W4", "W4/multi_site")):
        for fold in range(5):
            context = f"load-{load}-up-f{fold}"
            bundle, records = data.selected(context)
            _, _, fit, _ = data.split(context)
            folder = args.cache / "scores" / context
            exists, maxima, cases, thresholds = score_cache(folder, data.protocol, len(data.flows))
            custodies[context] = dict(scores=read_json(folder / "complete.json")["outputs_sha256"], checkpoints={})
            provenance = read_json(folder / "provenance.json")
            case, = [c for c in cases if c["target"] == target]
            uids = case["target_evaluation"]
            if any(workload(data.tasks[u]) != target or data.tasks[u]["site_fold"] != fold or
                   data.tasks[u]["target_stratum"] != "public" for u in uids):
                raise ValueError(f"Wrong target evaluation context {context}")
            target_ids = candidate_rows(data, uids)
            source_ids = np.asarray(fit["calibration"], dtype=int)
            if (case["source_reference"] != fit["expanded_calibration"]
                    or not exists[np.r_[target_ids, source_ids]].all()
                    or any(workload(data.tasks[data.flows[i]["attempt_uid"]]) != "W1/default" for i in source_ids)):
                raise ValueError(f"Frozen registration differs for {context}")
            target_visits = set(uids)
            if target_visits & {data.flows[i]["attempt_uid"] for i in fit["train"] + fit["expanded_calibration"]}:
                raise ValueError(f"Target overlaps source visits for {context}")
            ids = np.concatenate((target_ids, source_ids))
            archive = prepare_archive_replay(data, context, bundle, fit)
            labels = np.asarray([data.flows[i]["condition"] == "top" for i in target_ids])
            visits = np.asarray([data.flows[i]["attempt_uid"] for i in target_ids])
            domains = np.asarray([cluster(data.tasks[u]) for u in visits])
            for j, seed in enumerate(SEEDS):
                record = records[seed]
                checkpoint_hash = file_digest(Path(record["checkpoint"]))
                if checkpoint_hash != provenance["model_records"][str(seed)]["checkpoint_sha256"]:
                    raise ValueError(f"Checkpoint cache identity differs {context}/{seed}")
                custodies[context]["checkpoints"][str(seed)] = checkpoint_hash
                scores, lengths = replay(data, archive, record, ids)
                n = len(target_ids)
                target_trace, target_lengths = scores[:n], lengths[:n]
                peak = np.where(target_lengths > 0, np.max(np.where(np.isfinite(target_trace),
                                target_trace, -np.inf), axis=1), np.nan)
                original = maxima[j, target_ids]
                cutoff = thresholds[str(seed)]["full_source"]
                if not np.array_equal(np.isfinite(peak), np.isfinite(original)):
                    raise ArithmeticError(f"Score coverage mismatch {context}/{seed}")
                error = float(np.nanmax(np.abs(peak - original)))
                existing = flow_metric(labels, original, domains, visits)["oracle_1pct"]
                recovered = flow_metric(labels, peak, domains, visits)["oracle_1pct"]
                original_alarms = np.isfinite(original) & (original >= cutoff)
                replay_alarms = np.isfinite(peak) & (peak >= cutoff)
                if (error > MAXIMA_ATOL or not np.array_equal(original_alarms, replay_alarms)
                        or any(recovered[k] != existing[k] for k in ("fp", "tp", "pure_n", "top_n"))):
                    raise ArithmeticError(f"Frozen peak/alert regression {context}/{seed}, max error {error}")
                if prefix_proof is None:
                    prefix_proof = suffix_invariance(archive, record)
                reach = target_lengths >= HORIZON
                stats = scope_arr(target_trace, target_lengths)
                src_trace, src_lengths = scores[n:], lengths[n:]
                src_reach = source_ids[src_lengths >= HORIZON]
                src_max = scope_arr(src_trace, src_lengths)["max"]
                source_shape = np.column_stack((src_max, log_span(data, src_reach)))
                scales = np.diff(np.quantile(source_shape, [.25, .75], axis=0), axis=0)[0]
                shape = np.column_stack((stats["max"], log_span(data, target_ids[reach])))
                matched, groups = matching(data, target_ids[reach], pairs, stats, shape, scales, target_visits)
                by_scenario[target][fold, seed] = groups
                metrics = dict(reached16={}, all_candidates={"max256": flow_metric(labels, peak, domains, visits)})
                for name in SCORES:
                    x = stats[name]
                    vector = np.full(len(labels), np.nan)
                    vector[reach] = x
                    metrics["reached16"][name] = flow_metric(labels[reach], x, domains[reach], visits[reach])
                    metrics["all_candidates"][name] = flow_metric(labels, vector, domains, visits)
                raw = {label: {"repeat_minus_max": distribution((stats["repeat"] - stats["max"])[m]),
                               "adjacent_minus_max": distribution((stats["adjacent"] - stats["max"])[m]),
                               "order_gain": distribution(stats["order_gain"][m])}
                       for label, m in (("pure", ~labels[reach]), ("top", labels[reach]))}
                measurements.append(dict(
                    scenario=target, context=context, fold=fold, seed=seed, metrics=metrics,
                    target_ids_sha256=digest_value(target_ids.tolist()), matching=matched, distributions=raw,
                    cached_peak_max_abs_error=error, original_fixed_source=source_metric(labels, original, cutoff),
                ))
                path = archives / f"{context}-s{seed}.npz"
                with path.open("xb") as f:
                    np.savez_compressed(f, indices=target_ids, lengths=target_lengths, scores=target_trace)
                custodies[context].setdefault("trajectories", {})[str(seed)] = file_digest(path)
            del archive
            print(f"E1 completed {context}", flush=True)

    by_results = {}
    for scenario, values in by_scenario.items():
        effect = {role: aggregate_pairs(values, folds) for role, folds in GROUPS.items()}
        by_results[scenario] = dict(
            trajectory_effect=effect, descriptive_screen=decision(effect),
            metrics={role: empirical_rollup(measurements, scenario, folds) for role, folds in GROUPS.items()},
        )
    summary = dict(status="development_diagnostic", primary="W2/default",
                   gate=by_results["W2/default"]["descriptive_screen"], scenarios=by_results,
                   units=len(measurements), prefix_invariance=prefix_proof)
    write_json(args.output / "per_context.json.gz", measurements)
    write_json(args.output / "summary.json", summary)
    write_json(args.output / "complete.json", dict(
        status="complete", base_run=BASE_RUN, score_run=SCORE_RUN,
        snapshot_sha256=data.protocol["snapshot_sha256"], split_plan_sha256=data.protocol["split_plan_sha256"],
        reference_sha256=file_digest(args.registration),
        source_sha256={p.name: file_digest(p) for p in sorted(Path(__file__).parent.glob("*.py"))},
        input_hashes=custodies, artifacts_sha256={k: file_digest(args.output / k)
                                                 for k in ("per_context.json.gz", "summary.json")},
        python_torch=torch.__version__, threads=args.threads, bootstraps=N_BOOT, bootstrap_seed=BOOT_SEED,
        generated_at=datetime.now(timezone.utc).isoformat(), protected_opened=False, trained=False,
        cpu_only=False, capture_order=True, replay_device=torch.cuda.get_device_name(0),
        cudnn_tf32=torch.backends.cudnn.allow_tf32, archive_layout=True, gate=summary["gate"],
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "cache", "registration", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=2)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
