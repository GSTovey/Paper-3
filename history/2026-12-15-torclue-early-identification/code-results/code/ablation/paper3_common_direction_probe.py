"""One frozen CPU comparison for the shared nuisance direction hypothesis."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from paper3_frozen_checkpoint import FrozenDevelopment
from paper3_g2_a4_analysis import ranking_bootstrap
from paper3_g2_a4_calibration import clean, interval
from paper3_nuisance_diagnostics import (
    BASE_RUN, DIRECTIONS, FEATURES, FIXED_CANDIDATE, REPEATS, SCORE_RUN, SEEDS, WORKLOADS,
    cluster, file_digest, fixed_half, prefix_shape, score_cache, score_summary, support_key,
    verified_pairs, workload,
)
from run_m0_baselines import threshold


PROBES = ("raw", "balanced", "random_rank1", "matched_rank1")
TARGETS = (
    ("load-W4", WORKLOADS[2], None, FIXED_CANDIDATE),
    ("load-W4", WORKLOADS[3], None, (0,)),
    ("load-W2", WORKLOADS[1], None, FIXED_CANDIDATE),
    ("carrier-anytls", WORKLOADS[0], "tcp", FIXED_CANDIDATE),
    ("carrier-hysteria2", WORKLOADS[0], "udp", FIXED_CANDIDATE),
    ("site", WORKLOADS[0], None, FIXED_CANDIDATE),
)


def batches(indices, width=512):
    for start in range(0, len(indices), width):
        yield indices[start:start + width]


def terminal_features(data, dim):
    result = np.full((len(data.flows), len(FEATURES)), np.nan)
    valid = np.asarray([i for i, row in enumerate(data.flows)
                        if workload(row) in WORKLOADS and data.lengths[i, dim] > 0])
    for ids in batches(valid):
        result[ids] = prefix_shape(data.features[ids, dim, :, :3], data.lengths[ids, dim])
    return result


def matching_direction(standard, train, flows, pairs, workloads):
    by_visit = defaultdict(list)
    for i, vector in zip(train, standard):
        by_visit[flows[i]["attempt_uid"]].append(vector)
    visits = {uid: np.mean(values, axis=0) for uid, values in by_visit.items()}
    cells = defaultdict(lambda: defaultdict(list))
    for pure, top in pairs:
        first, second = pure["attempt_uid"], top["attempt_uid"]
        if workload(pure) in workloads and first in visits and second in visits:
            cells[support_key(pure)][workload(pure)].append((visits[first], visits[second]))
    domains = defaultdict(list)
    left, right = workloads
    for key, cell in cells.items():
        if cell[left] and cell[right]:
            domains[key[0]].append(np.mean(cell[right], axis=0) - np.mean(cell[left], axis=0))
    if len(domains) < 2:
        return None, len(domains), sum(map(len, domains.values()))
    moves = np.stack([np.mean(domain, axis=0) for domain in domains.values()]).mean(axis=0)
    move = moves.mean(axis=0)
    magnitude = np.linalg.norm(move)
    return (move / magnitude if magnitude > 1e-12 else None), len(domains), sum(map(len, domains.values()))


def equal_weights(train, flows, groups):
    visits = [flows[i]["attempt_uid"] for i in train]
    multiplicity = Counter(visits)
    weights = np.asarray([1 / multiplicity[uid] for uid in visits])
    totals = Counter()
    for group, weight in zip(groups, weights):
        totals[group] += weight
    weights /= [totals[group] for group in groups]
    return weights / weights.mean()


def fit_probes(terminal, train, flows, pairs, source_loads):
    source = terminal[train]
    if not np.isfinite(source).all():
        raise ValueError("Nonfinite source features")
    center, scale = source.mean(axis=0), np.maximum(source.std(axis=0), 1e-6)
    standard = (source - center) / scale
    y = np.asarray([flows[i]["condition"] == "top" for i in train])
    raw_weights = equal_weights(train, flows, y)
    group_weights = equal_weights(train, flows, [(workload(flows[i]), label) for i, label in zip(train, y)])
    axis, domains, strata = matching_direction(standard, train, flows, pairs, source_loads)
    eye = np.eye(len(FEATURES))
    random = np.random.default_rng(42).normal(size=len(FEATURES))
    random /= np.linalg.norm(random)
    projections = (eye, eye, eye - np.outer(random, random),
                   eye - np.outer(axis, axis) if axis is not None else None)
    coefficients = []
    attainable = []
    for name, matrix, weights in zip(PROBES, projections, (raw_weights, group_weights, group_weights, group_weights)):
        if matrix is None:
            continue
        model = LogisticRegression(C=1.0, max_iter=250, solver="lbfgs")
        model.fit(standard @ matrix, y, sample_weight=weights)
        coefficients.append(np.r_[matrix @ model.coef_[0], model.intercept_[0]])
        attainable.append(name)
    return (attainable, np.column_stack(coefficients), center, scale,
            dict(domains=domains, strata=strata, source_loads=source_loads, matched_axis=axis))


def prefix_maxima(data, indices, dim, coefs, center, scale):
    maxima = np.full((len(data.flows), coefs.shape[1]), np.nan)
    active = indices[data.lengths[indices, dim] > 0]
    times = np.arange(1, 257)
    delta_counts = np.maximum(times - 1, 1)
    count_feature = np.log1p(times)
    for ids in batches(active):
        x = data.features[ids, dim, :, :3].astype(float)
        frame = x[:, :, 0]
        means = np.cumsum(frame, axis=1) / times
        variances = np.cumsum(frame ** 2, axis=1) / times - means ** 2
        shape = np.stack((
            np.log1p(np.cumsum(np.expm1(x[:, :, 2]), axis=1)),
            means,
            np.sqrt(np.maximum(variances, 0)),
            np.cumsum(x[:, :, 1], axis=1) / times,
            np.cumsum(np.abs(np.diff(frame, axis=1, prepend=frame[:, :1])), axis=1) / delta_counts,
            np.broadcast_to(count_feature, frame.shape),
        ), axis=2)
        values = ((shape - center) / scale) @ coefs[:-1] + coefs[-1]
        values[times > data.lengths[ids, dim, None]] = -np.inf
        maxima[ids] = values.max(axis=1)
    return maxima


def compare_context(data, scores_root, pairs, terminal, dim, family, target, transport, fold):
    direction = DIRECTIONS[dim]
    name = f"{family}-{direction}-f{fold}"
    present, base, cases, thresholds = score_cache(scores_root / name, data.protocol, len(data.flows))
    case, = (row for row in cases if row["target"] == target)
    _, _, split, _ = data.split(name)
    target_uids = case["target_reference"] if target == WORKLOADS[3] else case["target_evaluation"]
    if target == WORKLOADS[3] and any(fixed_half(data.tasks[uid]) != 0 for uid in target_uids):
        raise ValueError("Unexpected role for the fixed-target candidate evaluation")
    selected = {
        "train": split["train"],
        "calibration": split["expanded_calibration"],
        "evaluation": sorted(i for uid in target_uids for i in data.flows_by_attempt[uid]),
    }
    roles = {key: np.asarray([i for i in ids if transport is None or data.flows[i]["transport"] == transport])
             for key, ids in selected.items()}
    for key, ids in roles.items():
        if not len(ids):
            raise ValueError(f"{name} lacks {key} support")
    train, cal, ids = (roles[r] for r in ("train", "calibration", "evaluation"))
    role_uids = [{data.flows[i]["attempt_uid"] for i in seq} for seq in (train, cal, ids)]
    if role_uids[0] & (role_uids[1] | role_uids[2]) or role_uids[1] & role_uids[2]:
        raise ValueError(f"{name} has overlap between its fit, calibration and evaluation cohorts")
    if not present[ids].all():
        raise ValueError(f"Missing frozen M0-prime scores: {name}")
    source = (WORKLOADS[0], WORKLOADS[2] if family == "load-W2" else WORKLOADS[1])
    methods, coefs, center, scale, matching = fit_probes(terminal, train, data.flows, pairs, source)
    pure_cal = np.asarray([i for i in cal if data.flows[i]["condition"] == "pure"])
    maxima = prefix_maxima(data, np.unique(np.r_[pure_cal, ids]), dim, coefs, center, scale)
    labels = np.asarray([data.flows[i]["condition"] == "top" for i in ids])
    clusters = [cluster(data.tasks[data.flows[i]["attempt_uid"]]) for i in ids]
    rows = dict(context=name, target=target, workload=family, direction=direction, fold=fold,
                transport=transport, same_transport_only_fit=transport is not None,
                pure_calibration=len(pure_cal), fit_flows=len(train), clusters=len(set(clusters)),
                matching=matching, model=dict(features=FEATURES, coefs=coefs, methods=methods,
                                                center=center, scale=scale))
    rows["m0_prime"] = [score_summary(labels, base[s, ids], thresholds[str(seed)]["full_source"])
                       for s, seed in enumerate(SEEDS)]
    rows["probes"] = {method: score_summary(labels, maxima[ids, i], threshold(maxima[pure_cal, i]))
                      for i, method in enumerate(methods)}
    names = sorted(set(clusters))
    universe = {name: i for i, name in enumerate(names)}
    weights = np.random.default_rng(42 + fold).multinomial(
        len(names), np.full(len(names), 1 / len(names)), size=REPEATS)

    def draws(values):
        return ranking_bootstrap(labels, values, clusters, universe, weights)

    deltas = {}
    if "matched_rank1" in methods:
        matched = draws(maxima[ids, methods.index("matched_rank1")])
        balanced = draws(maxima[ids, methods.index("balanced")])
        m0 = np.nanmean([draws(b) for b in base[:, ids]], axis=0)
        deltas = dict(matched_minus_m0=matched - m0, matched_minus_balanced=matched - balanced)
        rows["delta_ci"] = {key: interval(values) for key, values in deltas.items()}
    return rows, deltas


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--probe-sha256")
    parser.add_argument("--diagnostic-sha256")
    args = parser.parse_args()
    results = args.root / "paper3/data/results"
    data = FrozenDevelopment(results / "main-experiments" / BASE_RUN)
    source_path = results / "diagnostics" / SCORE_RUN / "scores"
    pairs, _ = verified_pairs([t for t in data.tasks.values() if workload(t) in WORKLOADS])
    records, intervals = [], []
    for dim, direction in enumerate(DIRECTIONS):
        terminal = terminal_features(data, dim)
        for family, target, transport, folds in TARGETS:
            draws = defaultdict(list)
            for fold in folds:
                row, deltas = compare_context(data, source_path, pairs, terminal, dim, family, target, transport, fold)
                records.append(row)
                for key, values in deltas.items():
                    draws[key].append(values)
            intervals.append(dict(workload=family, target=target, direction=direction,
                                  paired_cluster_ci={key: interval(np.nanmean(values, axis=0))
                                                     for key, values in draws.items() if len(values) == len(folds)}))
    print(json.dumps(clean(dict(status="development_prototype", source_run=BASE_RUN, score_run=SCORE_RUN,
                                snapshot_sha256=data.protocol["snapshot_sha256"],
                                split_plan_sha256=data.protocol["split_plan_sha256"], budget=256, beta=.01,
                                random_projection_seed=42, model_seeds=SEEDS, bootstrap_repeats=REPEATS,
                                boot_seed_base=42, records=records, intervals=intervals,
                                source_sha256=args.probe_sha256 or file_digest(Path(__file__)),
                                diagnostic_sha256=args.diagnostic_sha256,
                                generated_at=datetime.now(timezone.utc).isoformat(),
                                protected_inputs_used=False)), ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
