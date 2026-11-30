"""Single-run feasibility screen for causal normalized second-order path features."""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import time
import warnings

import numpy as np

from paper3_nuisance_diagnostics import BASE_RUN, SCORE_RUN, SEEDS, file_digest, read_json, workload
from paper3_stage3b_distribution_attribution import Snapshot, digest_ids, write_json
from paper3_stage3b_statistics import Sample, aucs, operating_points, recall


FEATURE_WIDTHS = {"statistics": 9, "endpoint": 12, "antisymmetric": 18}
SCENARIOS = {"W2": "W2/default", "W4": "W4/multi_site"}
FOLD_GROUPS = {"exploration": (0, 1), "review": (2, 3, 4)}
TRAIN_BUDGETS = (16, 32, 64, 128, 256)
IDENTITIES = ("registered_domain", "attempt_id", "raw_directory", "pair_key", "session_id_steady")
ALPHA = .01
BOOTSTRAPS = 1000
BOOT_SEED = 42
AREA_I, AREA_J = np.triu_indices(4, k=1)
FIT_LIMIT = 30
SECONDS_LIMIT = 1800


def path_coordinates(raw):
    """Return prefix endpoints and the six normalized antisymmetric coordinates."""
    raw = np.asarray(raw)
    if raw.ndim != 2 or raw.shape[1] != 5 or not np.isfinite(raw).all():
        raise ValueError("Expected a single finite sequence of frozen five-dimensional event inputs")
    if np.any(raw[:, :3] < 0):
        raise ValueError("Frozen byte and capture interval features must be nonnegative")
    increments = np.column_stack((np.ones(len(raw)), np.expm1(raw[:, (2, 0, 1)].astype(np.float64))))
    endpoints = np.cumsum(increments, axis=0)
    previous = np.zeros_like(endpoints)
    previous[1:] = endpoints[:-1]
    wedge = previous[:, AREA_I] * increments[:, AREA_J] - previous[:, AREA_J] * increments[:, AREA_I]
    denominators = 2 * endpoints[:, AREA_I] * endpoints[:, AREA_J]
    values = np.divide(np.cumsum(wedge, axis=0), denominators,
                       out=np.zeros_like(denominators), where=denominators > 0)
    if not np.isfinite(endpoints).all() or not np.isfinite(values).all() or np.any(np.abs(values) > .5 + 1e-12):
        raise ArithmeticError("Invalid normalized area for a nondecreasing piecewise-linear path")
    return endpoints, values


def prefix_representation(raw, statistics):
    base = statistics(raw)
    if base.shape != (len(raw), FEATURE_WIDTHS["statistics"]):
        raise ValueError("M0 causal statistics no longer match their registered nine dimensions")
    endpoints, areas = path_coordinates(raw)
    return np.column_stack((base, np.log1p(endpoints[:, 1:]), areas))


def prefix_positions(length):
    if length < 1 or length > TRAIN_BUDGETS[-1]:
        raise ValueError("Unexpected training prefix length")
    return np.array(sorted({n - 1 for n in TRAIN_BUDGETS if n <= length} | {length - 1}))


def prefix_weights(flow_weights, prefix_counts):
    """Give every observed prefix an equal share of its own flow's weight."""
    n = np.asarray(prefix_counts, dtype=int)
    w = np.asarray(flow_weights, dtype=np.float64)
    if (w.shape != n.shape or not len(n) or np.any(n < 1)
            or not np.isfinite(w).all() or np.any(w <= 0)):
        raise ValueError("Every fitted flow must have positive weight and at least one prefix")
    return np.repeat(w / n, n)


@dataclass
class FitBudget:
    started: float
    used: int = 0

    def check(self):
        if time.monotonic() - self.started >= SECONDS_LIMIT:
            raise TimeoutError("Registered wall-clock budget was exhausted")

    def claim(self):
        self.check()
        if self.used >= FIT_LIMIT:
            raise RuntimeError("Registered linear fit budget was exhausted")
        self.used += 1


@dataclass
class LinearReadout:
    mean: np.ndarray
    scale: np.ndarray
    coefficient: np.ndarray
    intercept: float
    iterations: int

    def maxima(self, features):
        x = features[:, :len(self.mean)]
        return float(np.max(((x - self.mean) / self.scale) @ self.coefficient + self.intercept))

    def receipt(self):
        return dict(mean=self.mean, scale=self.scale, coefficient=self.coefficient, intercept=self.intercept,
                    iterations=self.iterations)


def training_design(data, train, archived_m0):
    counts, positions, parts = [], [], []
    for row in train:
        n = data.lengths[row, 0]
        positions_for_row = prefix_positions(n)
        trace = prefix_representation(data.features[row, 0, :n], archived_m0.stats_trace)
        parts.append(trace[positions_for_row])
        counts.append(len(positions_for_row))
        positions.append(positions_for_row.tolist())
    source_weights = np.asarray(archived_m0.flow_weights(train, data.rows), dtype=np.float64)
    shares = prefix_weights(source_weights, counts)
    ends = np.cumsum([0, *counts[:-1]])
    error = float(np.max(np.abs(np.add.reduceat(shares, ends) - source_weights)))
    if not np.allclose(np.add.reduceat(shares, ends), source_weights, rtol=1e-14, atol=0):
        raise ArithmeticError("Expanded prefixes changed a training flow's total weight")
    shares = shares / shares.mean()
    labels = np.repeat(data.positive[train], counts)
    if not labels.any() or labels.all():
        raise ValueError("Original source training must cover both classes")
    design = np.vstack(parts)
    return design, labels, shares, dict(
        n_flows=len(train), n_prefixes=len(design), max_abs_flow_weight_error=error,
        train_ids_sha256=digest_ids(train.tolist()), prefix_positions_sha256=digest_ids(positions),
        unit_mean_prefix_weights_sha256=digest_ids(shares.tolist()),
    )


def fit_readouts(design, labels, weights, budget):
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.linear_model import LogisticRegression

    center = design.mean(axis=0)
    scale = np.maximum(design.std(axis=0), .1)
    columns = (design - center) / scale
    models = {}
    for name, width in FEATURE_WIDTHS.items():
        budget.claim()
        with warnings.catch_warnings():
            warnings.simplefilter("error", ConvergenceWarning)
            fitted = LogisticRegression(C=1., solver="lbfgs", max_iter=1000, random_state=42)
            fitted.fit(columns[:, :width], labels, sample_weight=weights)
        models[name] = LinearReadout(center[:width], scale[:width], fitted.coef_[0],
                                    float(fitted.intercept_[0]), int(fitted.n_iter_[0]))
    return models


def fixed_seed_roles(data, bundle, direction):
    # The archived M0' writes every seed under the selected fit identified by these
    # exact same train/calibration inputs. Verify the registry and G2 cache linkage.
    inputs = bundle.fit
    signature = digest_ids([inputs["train"], inputs["calibration"], data.protocol["hidden_grid"]])
    directory = data.base / "fits" / f"{direction}-base-{signature}"
    selection_path = directory / "selected.json"
    selected = read_json(selection_path)
    keys = {row["seed"] for row in selected["models"]}
    if (selected["mode"] != "base" or keys != set(SEEDS) or len(selected["models"]) != len(SEEDS)
            or selected["hidden"] != inputs["base"]["hidden"] or selected["train"] != len(inputs["train"])
            or selected["calibration"] != len(inputs["calibration"])):
        raise ValueError("Frozen seeds do not correspond to one registered fit")
    cache = read_json(data.cache_directory / "scores" / bundle.name / "provenance.json")
    for row in selected["models"]:
        checkpoint = Path(row["checkpoint"]).resolve(strict=True)
        cached = cache["model_records"][str(row["seed"])]
        if (checkpoint.parent != directory.resolve()
                or checkpoint != Path(cached["checkpoint"]).resolve(strict=True)
                or file_digest(checkpoint) != cached["checkpoint_sha256"]):
            raise ValueError("Archived seed and G2-A4 cache disagree on checkpoint identity")
    return dict(seeds=SEEDS, fit_signature=signature, selection_sha256=file_digest(selection_path),
                one_training_manifest=True)


def role_identities(data, uids):
    return {field: {data.tasks[u][field] for u in uids if data.tasks[u].get(field)} for field in IDENTITIES}


def evaluation_roles(data, bundle, fold, target):
    case, = [entry for entry in bundle.cases if entry["target"] == target]
    target_uids = case["target_evaluation"]
    if not target_uids or any(workload(data.tasks[u]) != target or data.tasks[u]["site_fold"] != fold
                              or data.tasks[u]["target_stratum"] != "public" for u in target_uids):
        raise ValueError("The original target role does not match the registered public challenge")
    target_ids = data.indices(target_uids)
    train = np.asarray(bundle.fit["train"], dtype=int)
    if len(np.unique(train)) != len(train) or not np.all(data.lengths[train, 0] > 0):
        raise ValueError("Unexpected candidates in the original source fit")
    heldout_load = target.split("/")[0]
    if any(data.rows[i]["workload_type"] == heldout_load for i in train):
        raise ValueError("The training role contains the held-out workload")
    used = set(target_uids)
    for field in ("train", "calibration", "expanded_calibration"):
        used.update(data.visits[bundle.fit[field]].tolist())
    blocked = role_identities(data, used)
    candidates = []
    for uid in case["source_evaluation"]:
        row = data.tasks[uid]
        if workload(row) == "W1/default" and row["condition"] == "pure" and uid not in used and all(
            row.get(field) not in blocked[field] for field in IDENTITIES
        ):
            candidates.append(uid)
    source = data.indices(candidates)
    cal = source[data.lengths[source, 0] > 0]
    if len(cal) < 100 or data.positive[cal].any() or not bundle.present[np.r_[cal, target_ids]].all():
        raise ValueError("The verified independent Pure calibration or target cache is incomplete")
    scope = dict(source_candidate_count=len(source), source_domains=len(np.unique(data.clusters[cal])),
                 source_scorable=len(cal), source_ids_sha256=digest_ids(cal.tolist()),
                 target_ids_sha256=digest_ids(target_ids.tolist()), identity_audit_fields=IDENTITIES)
    return train, cal, target_ids, scope


def score_linears(data, ids, models, statistics):
    scores = {name: np.full(len(ids), np.nan) for name in models}
    for position, i in enumerate(ids):
        n = data.lengths[i, 0]
        if not n:
            continue
        trace = prefix_representation(data.features[i, 0, :n], statistics)
        for name, model in models.items():
            scores[name][position] = model.maxima(trace)
    return scores


def samples(y, values, cluster_ids, visits):
    return tuple(Sample(values[m], cluster_ids[m], visits[m], np.zeros(int(m.sum()), dtype=int)) for m in (~y, y))


def fixed_point(y, values, cutoff):
    flags = np.isfinite(values) & (values >= cutoff)
    pure, top = int((~y).sum()), int(y.sum())
    fp, tp = int((flags & ~y).sum()), int((flags & y).sum())
    return dict(fp=fp, tp=tp, pure=pure, top=top, fpr=fp / pure if pure else None,
                tpr=tp / top if top else None)


def metric_for_scope(y, values, cutoffs, codes, visits, draws):
    estimates = {}
    for name, score in values.items():
        neg, pos = samples(y, score, codes, visits)
        point, = operating_points(neg, pos, np.ones(len(neg.scores)), np.ones(len(pos.scores)), [.01], True)
        estimates[name] = dict(oracle_1pct=point, fixed_source=fixed_point(y, score, cutoffs[name]),
                               **aucs(neg, pos))
    boot = {}
    # Recompute the target diagnostic cutoff on the same sampled sites for all scorers.
    for name, score in values.items():
        neg, pos = samples(y, score, codes, visits)
        boot[name] = recall(neg, pos, neg.weights(draws), pos.weights(draws),
                            [ALPHA], integer_budget=True)[:, 0]
    return estimates, boot


def context_result(data, archived_m0, scene, fold, budget):
    name = f"load-{scene}-up-f{fold}"
    bundle = data.bundle(name)
    seed_roles = fixed_seed_roles(data, bundle, "up")
    train, cal, target, support = evaluation_roles(data, bundle, fold, SCENARIOS[scene])
    prep_started = time.monotonic()
    design, y, weights, training = training_design(data, train, archived_m0)
    design_seconds = time.monotonic() - prep_started
    fit_started = time.monotonic()
    models = fit_readouts(design, y, weights, budget)
    fit_seconds = time.monotonic() - fit_started
    score_started = time.monotonic()
    combined = np.r_[cal, target]
    scores = score_linears(data, combined, models, archived_m0.stats_trace)
    for seed in SEEDS:
        scores[f"m0prime_{seed}"] = bundle.vector(combined, seed)
    expected = data.lengths[combined, 0] > 0
    for model, vector in scores.items():
        if not np.array_equal(np.isfinite(vector), expected):
            raise ValueError(f"Scoring coverage differs from the frozen candidate mask: {name}/{model}")
    cutoffs = {model: archived_m0.threshold(vector[:len(cal)]) for model, vector in scores.items()}
    calibration_fp = {model: int((vector[:len(cal)] >= cutoffs[model]).sum()) for model, vector in scores.items()}
    if any(k > int(np.floor(ALPHA * len(cal))) for k in calibration_fp.values()):
        raise ArithmeticError("An independent source threshold violates its integer budget")
    vectors = {model: v[len(cal):] for model, v in scores.items()}
    y = data.positive[target]
    domain_names, codes = np.unique(data.clusters[target], return_inverse=True)
    if len(domain_names) < 2:
        raise ValueError("Paired site resampling requires independent target sites")
    rng = np.random.default_rng(np.random.SeedSequence([BOOT_SEED, int(scene[1:]), fold]))
    draws = rng.multinomial(len(domain_names), np.full(len(domain_names), 1 / len(domain_names)), size=BOOTSTRAPS)
    scopes = {"all_candidates": np.ones(len(target), dtype=bool), "joint_scorable": expected[len(cal):]}
    estimates, bootstrap = {}, {}
    for scope, present in scopes.items():
        estimates[scope], bootstrap[scope] = metric_for_scope(
            y[present], {k: v[present] for k, v in vectors.items()}, cutoffs, codes[present],
            data.visits[target][present], draws,
        )
    return dict(
        scene=scene, fold=fold, direction="up", context=name, seed_roles=seed_roles,
        training=training, evaluation=support, target_sites=len(domain_names),
        source_thresholds=cutoffs, source_calibration_fp=calibration_fp,
        models={k: v.receipt() for k, v in models.items()}, metrics=estimates,
        design_seconds=design_seconds, fit_seconds=fit_seconds, eval_seconds=time.monotonic() - score_started,
    ), bootstrap


def collect_scopes(rows, bootstraps):
    result = {}
    comparisons = ("statistics", "endpoint", "m0prime")
    for scope in ("all_candidates", "joint_scorable"):
        exact = [row["metrics"][scope] for row in rows]
        curves = [row[scope] for row in bootstraps]
        keys = (*FEATURE_WIDTHS, "m0prime")
        methods = dict((key, (key,)) for key in FEATURE_WIDTHS)
        methods["m0prime"] = tuple(f"m0prime_{s}" for s in SEEDS)
        points = {}
        for key in keys:
            members = [row[m] for row in exact for m in methods[key]]
            points[key] = {
                "oracle_tpr": float(np.mean([v["oracle_1pct"]["tpr"] for v in members])),
                "oracle_actual_fpr": float(np.mean([v["oracle_1pct"]["fpr"] for v in members])),
                "fixed_tpr": float(np.mean([v["fixed_source"]["tpr"] for v in members])),
                "fixed_fpr": float(np.mean([v["fixed_source"]["fpr"] for v in members])),
                "auroc": float(np.mean([v["auroc"] for v in members])),
                "partial_auroc": float(np.mean([v["partial_auroc"] for v in members])),
            }
        differences = {}
        for other in comparisons:
            draws = np.mean([v["antisymmetric"] - np.mean([v[m] for m in methods[other]], axis=0)
                             for v in curves], axis=0)
            valid = draws[np.isfinite(draws)]
            differences[other] = dict(
                estimate=points["antisymmetric"]["oracle_tpr"] - points[other]["oracle_tpr"],
                ci95=np.quantile(valid, [.025, .975]).tolist() if len(valid) else [None, None],
                valid_bootstraps=len(valid),
            )
        result[scope] = dict(points=points, paired_differences=differences)
    return result


def promotion_gate(scenarios):
    w2 = scenarios["W2"]
    review = w2["review"]["all_candidates"]["paired_differences"]
    w4 = scenarios["W4"]["review"]["all_candidates"]["paired_differences"]["m0prime"]["estimate"]

    def excludes_zero(record):
        lo = record["ci95"][0]
        return lo is not None and lo > 0

    def positive_in(scopes):
        return all(scope["paired_differences"][k]["estimate"] > 0
                   for scope in scopes for k in ("m0prime", "endpoint"))

    checks = {
        "w2_review_gain_at_least_5pp": review["m0prime"]["estimate"] >= .05,
        "w2_review_m0prime_interval_above_zero": excludes_zero(review["m0prime"]),
        "w2_review_endpoint_interval_above_zero": excludes_zero(review["endpoint"]),
        "w2_review_better_than_statistics": review["statistics"]["estimate"] > 0,
        "w2_exploration_same_positive_direction": positive_in((w2["exploration"]["all_candidates"],)),
        "w2_scorable_same_positive_direction": positive_in(tuple(w2[g]["joint_scorable"] for g in FOLD_GROUPS)),
        "w4_review_decline_at_most_2pp": w4 >= -.02,
    }
    points = w2["review"]["all_candidates"]["points"]
    candidate, baseline = points["antisymmetric"], points["m0prime"]
    fpr_diff = candidate["fixed_fpr"] - baseline["fixed_fpr"]
    tpr_diff = candidate["fixed_tpr"] - baseline["fixed_tpr"]
    return dict(passed=all(checks.values()), criteria=checks, workpoint=dict(
        empirical_pareto_improved=(fpr_diff <= 0 and tpr_diff >= 0 and (fpr_diff < 0 or tpr_diff > 0)),
        empirical_target_fpr_at_most_one_percent=candidate["fixed_fpr"] <= ALPHA,
        candidate_fpr=candidate["fixed_fpr"], candidate_tpr=candidate["fixed_tpr"],
        fpr_difference=fpr_diff, tpr_difference=tpr_diff,
    ))


def run(args):
    import os
    import platform
    import sklearn
    from threadpoolctl import threadpool_info, threadpool_limits
    import run_m0_baselines as archived_m0

    budget = FitBudget(time.monotonic())
    if len(os.sched_getaffinity(0)) > 2:
        raise ValueError("Start this CPU run under a two-core taskset affinity")
    registered_source = args.base / "source" / "evaluation" / "run_m0_baselines.py"
    if Path(archived_m0.__file__).resolve() != registered_source.resolve():
        raise ValueError("Use the baseline helper archived with M0-prime")
    snapshot = Snapshot(args.base, args.cache)
    baseline_hash = file_digest(registered_source)
    if baseline_hash != snapshot.protocol["source_hashes"]["source/evaluation/run_m0_baselines.py"]:
        raise ValueError("The archived causal statistics source has changed")
    args.output.mkdir(exist_ok=False)
    rows, samples_by_case = {}, {}
    with threadpool_limits(limits=2):
        native_threads = threadpool_info()
        if any(x["num_threads"] > 2 for x in native_threads):
            raise ValueError("A loaded native library exceeds the registered CPU thread allowance")
        for scene in SCENARIOS:
            for fold in range(5):
                budget.check()
                row, bench = context_result(snapshot, archived_m0, scene, fold, budget)
                rows[scene, fold], samples_by_case[scene, fold] = row, bench
                print(f"completed {row['context']} ({budget.used}/{FIT_LIMIT} linear fits)", flush=True)

    if budget.used != FIT_LIMIT:
        raise RuntimeError("The declared fixed matrix is incomplete")
    scenarios = {scene: {group: collect_scopes([rows[scene, f] for f in folds],
                                                [samples_by_case[scene, f] for f in folds])
                         for group, folds in FOLD_GROUPS.items()}
                 for scene in SCENARIOS}
    gate = promotion_gate(scenarios)
    write_json(args.output / "per_context.json.gz", list(rows.values()))
    write_json(args.output / "summary.json", dict(status="development_diagnostic", scenarios=scenarios, gate=gate))
    budget.check()
    write_json(args.output / "complete.json", dict(
        status="complete", use="development_diagnostic", generated_at=datetime.now(timezone.utc).isoformat(),
        gate=gate, source_run=BASE_RUN, cache_run=SCORE_RUN, input_hashes=snapshot.hashes,
        snapshot_sha256=snapshot.protocol["snapshot_sha256"], split_plan_sha256=snapshot.protocol["split_plan_sha256"],
        preregistration_sha256=file_digest(args.registration), baseline_source_sha256=baseline_hash,
        source_sha256={p.name: file_digest(p) for p in sorted(Path(__file__).parent.glob("*.py"))},
        artifacts_sha256={k: file_digest(args.output / k) for k in ("per_context.json.gz", "summary.json")},
        resources=dict(wall_seconds=time.monotonic() - budget.started, cpu_affinity=sorted(os.sched_getaffinity(0)),
                       native_thread_counts={x["prefix"]: x["num_threads"] for x in native_threads},
                       performed_fits=budget.used, fit_limit=FIT_LIMIT, wall_limit_seconds=SECONDS_LIMIT),
        runtime=dict(python=platform.python_version(), sklearn=sklearn.__version__, numpy=np.__version__),
        input_view=snapshot.protocol["mask_view"], primary_alpha=ALPHA, m0prime_seeds=SEEDS,
        bootstrap_seed=BOOT_SEED, bootstraps=BOOTSTRAPS, feature_dimensions=FEATURE_WIDTHS,
        protected_read=False, raw_pcap_read=False, gpu=False, m0prime_retrained=False,
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "cache", "registration", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
