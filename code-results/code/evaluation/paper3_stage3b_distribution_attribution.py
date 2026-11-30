"""Stage 3B diagnostics on the frozen development snapshot and cached scores."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import platform

import numpy as np

from paper3_nuisance_diagnostics import (
    BASE_RUN, SCORE_RUN, SEEDS, cluster, fixed_half, read_json, score_cache,
    score_shapes, snapshot_rows, support_key, verified_pairs, workload,
)
from paper3_stage3b_statistics import (
    ALPHA, BOOTSTRAPS, BOOTSTRAP_SEED, BUDGETS, Mixture, Sample, ScoreAnchor,
    anchored_effects, aucs, operating_points, recall,
)


DIRECTIONS = ("up", "down")
WORKLOADS = ("W1/default", "W2/default", "W4/multi_site", "W4/ny_fixed")
E2 = (("load-W4", WORKLOADS[2]), ("load-W2", WORKLOADS[1]))
E3 = (*E2, ("load-W4", WORKLOADS[3]), ("carrier-anytls", WORKLOADS[0]))
EFFECTS = ("composition", "pure", "top", "interaction")
ANCHORS = ("midrank", "median_iqr")
PRIMARY_INDEX = int(np.flatnonzero(BUDGETS == ALPHA)[0])
POINT_INDICES = (PRIMARY_INDEX, len(BUDGETS) - 1)
BATCH_SIZE = 48


def digest_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def digest_ids(ids):
    return hashlib.sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest()


def clean(value):
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [clean(v) for v in value]
    if isinstance(value, np.ndarray):
        return clean(value.tolist())
    if isinstance(value, (int, bool, str)) or value is None:
        return value
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    raise TypeError(type(value))


@dataclass
class Bundle:
    name: str
    present: np.ndarray
    values: np.ndarray
    cases: list
    thresholds: dict
    fit: dict

    def vector(self, ids, seed):
        if not self.present[ids].all():
            raise ValueError(f"Missing score indices in {self.name}")
        return self.values[SEEDS.index(seed), ids]


class Snapshot:
    def __init__(self, base, cache):
        self.base, self.cache_directory = base, cache
        self.protocol = read_json(base / "protocol.json")
        receipt = read_json(base / "snapshot.json")
        cache_protocol = read_json(cache / "protocol.json")
        if (base.name != BASE_RUN or cache.name != SCORE_RUN or cache_protocol["base_run"] != BASE_RUN
                or receipt["protected_inputs_read"] or self.protocol["heldout_C6_S0_S1_used"]
                or cache_protocol["sealed_inputs_used"]):
            raise ValueError("Expected the registered development-only M0-prime/G2-A4 inputs")
        for key in ("snapshot_sha256", "split_plan_sha256"):
            if self.protocol[key] != cache_protocol[key]:
                raise ValueError(f"Cache and snapshot disagree on {key}")
        if (receipt["snapshot_sha256"] != self.protocol["snapshot_sha256"]
                or digest_file(base / "split_plan.json") != self.protocol["split_plan_sha256"]):
            raise ValueError("The original snapshot or split plan was changed")
        self.split_plan = {row["context"]: row for row in read_json(base / "split_plan.json")}
        self.hashes = {}
        source = base / "snapshot"
        files = receipt["files_sha256"]
        tasks = snapshot_rows(source / "task_manifest.jsonl", files["task_manifest.jsonl"])
        flows = snapshot_rows(source / "flow_manifest.jsonl", files["flow_manifest.jsonl"])
        if any(row.get("sealed") for row in tasks):
            raise ValueError("Protected task in development input")
        self.tasks = {row["attempt_uid"]: row for row in tasks}
        if len(self.tasks) != len(tasks):
            raise ValueError("Duplicate attempt UID")
        dev = [row for row in tasks if workload(row) in WORKLOADS]
        for identity in ("attempt_id", "raw_directory"):
            if len({row[identity] for row in dev}) != len(dev):
                raise ValueError(f"Repeated physical visit in frozen W1/W2/W4: {identity}")
        domain_folds = defaultdict(set)
        for row in dev:
            if row["target_stratum"] == "public":
                domain_folds[row["registered_domain"]].add(row["site_fold"])
            if row["permitted_use"] not in {"development", "dev_train"}:
                raise ValueError("Unexpected development data-use role")
        if any(len(folds) != 1 for folds in domain_folds.values()):
            raise ValueError("Domain crosses public site folds")
        self.pairs, self.pair_counts = verified_pairs(dev)
        self.by_attempt = defaultdict(list)
        self.rows = []
        for i, flow in enumerate(flows):
            visit = self.tasks[flow["attempt_uid"]]
            if flow["condition"] != visit["condition"]:
                raise ValueError("Flow label differs from its visit")
            self.rows.append(visit)
            self.by_attempt[flow["attempt_uid"]].append(i)
        self.positive = np.array([row["condition"] == "top" for row in self.rows])
        self.visits = np.array([row["attempt_uid"] for row in self.rows])
        self.clusters = np.array([cluster(row) for row in self.rows])
        self.blocks = ["\x1f".join(support_key(row)) if workload(row) in WORKLOADS else ""
                       for row in self.rows]
        for name in ("features.npy", "lengths.npy"):
            if digest_file(source / name) != files[name]:
                raise ValueError(f"Snapshot hash mismatch: {name}")
        self.lengths = np.load(source / "lengths.npy", mmap_mode="r", allow_pickle=False)
        self.features = np.load(source / "features.npy", mmap_mode="r", allow_pickle=False)
        if self.lengths.shape != (len(flows), 2) or self.features.shape != (len(flows), 2, 256, 5):
            raise ValueError("Frozen feature and length axes disagree")
        self.hashes["snapshot_files"] = {name: files[name] for name in
                                         ("task_manifest.jsonl", "flow_manifest.jsonl", "features.npy", "lengths.npy")}
        self.bundles = {}
        self.fixed_scores = {}

    def bundle(self, name):
        if name not in self.bundles:
            directory = self.cache_directory / "scores" / name
            present, values, cases, thresholds = score_cache(directory, self.protocol, len(self.rows))
            proof = read_json(directory / "provenance.json")
            complete = read_json(directory / "complete.json")
            if (complete["status"] != "complete" or complete["context"] != name
                    or set(complete["outputs_sha256"]) !=
                    {"maxima.npz", "cases.json", "source_thresholds.json", "provenance.json"}):
                raise ValueError(f"Incomplete G2-A4 bundle: {name}")
            split_path = self.base / "contexts" / name / "split.json"
            split = read_json(split_path)
            planned = self.split_plan[name]
            fit = split["training"]["m0_prime_full"]
            fit_ids = [fit[k] for k in ("train", "calibration", "expanded_calibration")]
            if (digest_ids(fit_ids) != planned["arms"]["m0_prime_full"]["fingerprint"]
                    or set(split["evaluations"]) != set(planned["tests"])
                    or any(digest_ids([ids]) != planned["tests"][cohort]["digest"]
                           for cohort, ids in split["evaluations"].items())):
                raise ValueError(f"Unregistered fit or evaluation split: {name}")
            for case in cases:
                if case["source_reference"] != fit["expanded_calibration"]:
                    raise ValueError(f"Wrong source calibration identities: {name}")
            self.hashes[name] = dict(cache=complete["outputs_sha256"], split=digest_file(split_path),
                                     checkpoints={s: row["checkpoint_sha256"]
                                                  for s, row in proof["model_records"].items()})
            self.bundles[name] = Bundle(name, present, values, cases, thresholds, fit)
        return self.bundles[name]

    def indices(self, uids, target=None):
        members = set(uids)
        if len(members) != len(uids):
            raise ValueError("Repeated visit in frozen evaluation set")
        if target is not None:
            members = {uid for uid in members if workload(self.tasks[uid]) == target}
        return np.array(sorted(i for uid in members for i in self.by_attempt[uid]), dtype=np.int64)

    def archived_fixed16(self, bundle, ids, seed):
        if bundle.name not in self.fixed_scores:
            path = self.base / "contexts" / bundle.name / "score_arrays.npz"
            if not path.is_file() or bundle.fit.get("fixed16", {}).get("status") != "complete":
                self.fixed_scores[bundle.name] = None
            else:
                with np.load(path, allow_pickle=False) as archive:
                    keys = [f"m0_prime_full:fixed16:{s}" for s in SEEDS]
                    indices = archive["index"]
                    if (indices.ndim != 1 or len(np.unique(indices)) != len(indices)
                            or np.any((indices < 0) | (indices >= len(self.rows)))):
                        raise ValueError(f"Invalid original fixed16 index: {bundle.name}")
                    arrays = np.full((len(SEEDS), len(self.rows)), np.nan)
                    for i, key in enumerate(keys):
                        arrays[i, indices] = archive[key]
                present = np.zeros(len(self.rows), dtype=bool)
                present[indices] = True
                self.fixed_scores[bundle.name] = present, arrays
                self.hashes[bundle.name]["fixed16_array"] = digest_file(path)
        stored = self.fixed_scores[bundle.name]
        if stored is None or not stored[0][ids].all():
            return None
        return stored[1][SEEDS.index(seed), ids]

    def anchor(self, first, second, target_ids, seed):
        ids = np.intersect1d(first.fit["calibration"], second.fit["calibration"])
        ids = np.array([i for i in ids if not self.positive[i] and workload(self.rows[i]) == WORKLOADS[0]],
                       dtype=np.int64)
        if np.intersect1d(self.visits[ids], self.visits[target_ids]).size:
            raise ValueError("W1 diagnostic anchor overlaps target evaluation visits")
        for bundle in (first, second):
            if np.intersect1d(self.visits[bundle.fit["train"]], self.visits[ids]).size:
                raise ValueError("W1 diagnostic anchor overlaps gradient training visits")
        x, y = first.vector(ids, seed), second.vector(ids, seed)
        valid = np.isfinite(x) & np.isfinite(y)
        return (x[valid], y[valid]), dict(
            candidates=int(valid.sum()), visits=len(np.unique(self.visits[ids][valid])),
            clusters=len(np.unique(self.clusters[ids][valid])),
        )


@dataclass
class Population:
    ids: np.ndarray
    scores: np.ndarray

    def select(self, mask):
        return Population(self.ids[mask], self.scores[mask])


class Comparison:
    def __init__(self, snapshot, populations, direction, fold):
        self.snapshot = snapshot
        self.populations = populations
        self.direction = DIRECTIONS.index(direction)
        self.fold = fold
        self.domains = np.unique(np.concatenate([snapshot.clusters[p.ids] for p in populations]))

    def block(self, i, reach=False):
        tag = self.snapshot.blocks[i]
        if not reach:
            return tag
        n = self.snapshot.lengths[i, self.direction]
        return f"{tag}\x1f{np.searchsorted([1, 16], n, side='right')}"

    def common_support(self, populations, reach=False):
        cells = defaultdict(lambda: [[], [], [], []])
        for env, pop in enumerate(populations):
            for i, value in zip(pop.ids, pop.scores):
                label = int(self.snapshot.positive[i])
                cells[self.block(i, reach)][2 * env + label].append((i, np.isfinite(value)))
        shared = {key for key, parts in cells.items() if all(parts)}
        restricted = tuple(pop.select(np.array([self.block(i, reach) in shared for i in pop.ids], dtype=bool))
                           for pop in populations)
        support = []
        pair_lookup = {row["attempt_uid"]: other["attempt_uid"] for p, t in self.snapshot.pairs
                       for row, other in ((p, t), (t, p))}
        for key, parts in sorted(cells.items()):
            row = dict(stratum=key.split("\x1f"), shared=key in shared, cells=[])
            visits = [{self.snapshot.visits[i] for i, _ in part} for part in parts]
            for part, identities in zip(parts, visits):
                row["cells"].append(dict(candidates=len(part), scorable=sum(int(v) for _, v in part),
                                         visits=len(identities)))
            row["complete_pairs"] = [sum(pair_lookup.get(p) in visits[i + 1] for p in visits[i])
                                     for i in (0, 2)]
            support.append(row)
        return restricted, support

    def samples(self, populations, reach=False):
        keys = sorted({self.block(i, reach) for pop in populations for i in pop.ids})
        lookup = {key: j for j, key in enumerate(keys)}
        env = []
        for pop in populations:
            label = self.snapshot.positive[pop.ids]
            classes = []
            for mask in (~label, label):
                ids = pop.ids[mask]
                classes.append(Sample(
                    pop.scores[mask], np.searchsorted(self.domains, self.snapshot.clusters[ids]),
                    self.snapshot.visits[ids], np.array([lookup[self.block(i, reach)] for i in ids], dtype=int)
                ))
            env.append(tuple(classes))
        return tuple(env)

    def coverage(self, pop):
        counts = {}
        for name, wanted in (("pure", False), ("top", True)):
            label = self.snapshot.positive[pop.ids] == wanted
            ids = pop.ids[label]
            lengths = self.snapshot.lengths[ids, self.direction]
            counts[name] = dict(
                candidates=len(ids), scorable=int(np.isfinite(pop.scores[label]).sum()),
                visits=len(np.unique(self.snapshot.visits[ids])), clusters=len(np.unique(self.snapshot.clusters[ids])),
                **{f"at{n}": int((lengths >= n).sum()) for n in (16, 32, 64, 128, 256)},
                candidate_ids_sha256=digest_ids(ids.tolist()),
            )
        return counts

    def resamples(self):
        n = len(self.domains)
        ones = np.ones((1, n), dtype=int)
        if not n:
            return ones, np.empty((0, 0), dtype=int)
        rng = np.random.default_rng(np.random.SeedSequence([BOOTSTRAP_SEED, self.fold]))
        weights = rng.multinomial(n, np.full(n, 1 / n), size=BOOTSTRAPS)
        leave_one = np.ones((n, n), dtype=int)
        np.fill_diagonal(leave_one, 0)
        return ones, np.vstack((weights, leave_one, ones))


def raw_results(samples, draws, budgets):
    return [recall(neg, pos, neg.weights(draws), pos.weights(draws), budgets, integer_budget=True)
            for neg, pos in samples]


def fixed_threshold_result(pop, data, threshold):
    alerts = np.isfinite(pop.scores) & (pop.scores >= threshold)
    positives = data.positive[pop.ids]
    negative_n, positive_n = int((~positives).sum()), int(positives.sum())
    fp, tp = int((alerts & ~positives).sum()), int((alerts & positives).sum())
    return dict(fp=fp, tp=tp, pure_n=negative_n, top_n=positive_n,
                fpr=fp / negative_n if negative_n else None, tpr=tp / positive_n if positive_n else None)


def environment_effects(samples, full, draws, mix=None, anchors=None):
    budgets = BUDGETS if full else np.array([ALPHA])
    r0, r1 = raw_results(samples, draws, budgets)
    values = dict(reference=r0, target=r1, delta=r1 - r0)
    detail = {}
    if full:
        detail["observed"] = [operating_points(neg, pos, neg.weights(draws)[0], pos.weights(draws)[0],
                                                budgets, integer_budget=True)
                              for neg, pos in samples]
        detail["auc"] = [aucs(*s) for s in samples]
    if mix is not None:
        weighted, cells = mix.evaluate(draws, budgets, details=full)
        if not np.allclose(weighted["delta"], values["delta"], rtol=0, atol=2e-14, equal_nan=True):
            raise ArithmeticError("Raw endpoints and observed weighted endpoints disagree")
        values.update(weighted)
        if full:
            detail["weighted"] = cells
    if anchors is not None:
        for name, anchor in anchors.items():
            effects, points = anchored_effects(samples, draws, budgets, anchor)
            values.update({f"{name}_{k}": v for k, v in effects.items() if k != "delta"})
            if full:
                detail[name] = {f"r{n}": r[0] for n, r in zip(("00", "10", "01", "11"), points)}
    return values, detail


def tail_available(detail, index):
    points = [side[index] for side in detail["observed"]]
    points += [rows[index] for rows in detail.get("weighted", {}).values()]
    return all(point is not None and point["support"] == "supported" for point in points)


def add_dominance(values, prefixes):
    for prefix in prefixes:
        keys = [prefix + name for name in EFFECTS if prefix + name in values]
        for key in keys:
            values[f"{key}_loss_margin"] = -values[key] - np.maximum.reduce(
                [np.abs(values[other]) for other in keys if other != key])
        p, t = prefix + "shapley_pure", prefix + "shapley_top"
        if p in values and t in values:
            values[f"{p}_loss_margin"] = -values[p] - np.abs(values[t])
            values[f"{t}_loss_margin"] = -values[t] - np.abs(values[p])


class Study:
    def __init__(self, snapshot, legacy):
        self.data = snapshot
        self.legacy = {(row["context"], row["target"], row["seed"]): row for row in legacy["stage1"]["scores"]}
        self.regressions = []
        self.measurements = []
        self.support = []
        self.features = []
        self.curves = defaultdict(list)
        self.boots = defaultdict(list)

    def evaluate(self, meta, comparison, populations, *, mix=False, reach=False, anchor_values=None,
                 uncertainty=False):
        samples = comparison.samples(populations, reach)
        can_mix = mix and all(len(sample.scores) for env in samples for sample in env)
        mixture = Mixture(*samples) if can_mix else None
        anchors = ({name: ScoreAnchor(anchor_values, name) for name in ANCHORS}
                   if anchor_values is not None else None)
        ones = np.ones((1, len(comparison.domains)), dtype=int)
        values, workpoints = environment_effects(samples, True, ones, mixture, anchors)
        summaries = {}
        for name, points in workpoints.items():
            if name in {"observed", "weighted"}:
                if name == "observed":
                    summaries[name] = [[side[i] for i in POINT_INDICES] for side in points]
                else:
                    summaries[name] = {key: [rows[i] for i in POINT_INDICES] for key, rows in points.items()}
            else:
                summaries[name] = points
        mandatory = {alpha: tail_available(workpoints, i) for i, alpha in enumerate(BUDGETS)}
        key = tuple(meta[k] for k in ("axis", "comparison", "direction", "view", "scope"))
        self.curves[key].append(dict(fold=meta["fold"], seed=meta["seed"], values={
            name: arr[0] for name, arr in values.items()},
            tail_supported=np.fromiter(mandatory.values(), dtype=bool)))
        row = dict(meta, coverage=[comparison.coverage(pop) for pop in populations],
                   workpoints=summaries, tail_at_1=mandatory[ALPHA],
                   composition_status="computed" if can_mix else "insufficient_common_support" if mix else None,
                   **{name: float(arr[0, PRIMARY_INDEX]) for name, arr in values.items()})
        self.measurements.append(row)
        if uncertainty and len(comparison.domains):
            _, draws = comparison.resamples()
            replicates = defaultdict(list)
            for start in range(0, len(draws), BATCH_SIZE):
                current, _ = environment_effects(samples, False, draws[start:start + BATCH_SIZE], mixture, anchors)
                for name, arr in current.items():
                    replicates[name].append(arr[:, 0])
            draws_by_effect = {name: np.concatenate(parts) for name, parts in replicates.items()}
            self.boots[key].append((meta["fold"], meta["seed"], draws_by_effect))
        return row

    def check_legacy(self, context, target, seed, row, thresholds, populations):
        old = self.legacy.get((context, target, seed))
        if old is None:
            return
        for ix, side in enumerate(("seen", "heldout")):
            before = old[side]
            after = row["workpoints"]["observed"][ix][0]
            fixed = fixed_threshold_result(populations[ix], self.data, thresholds[ix])
            if (any(before["oracle_all"][k] != after[k] for k in ("fp", "tp", "fpr"))
                    or before["oracle_all"]["recall"] != after["tpr"]
                    or any(before[k] != fixed[k] for k in ("fp", "tp", "fpr"))
                    or before["recall"] != fixed["tpr"]
                    or before["pure"] != after["pure_n"] or before["top"] != after["top_n"]
                    or before["pure_scored"] != after["pure_scorable"]
                    or before["top_scored"] != after["top_scorable"]):
                raise ValueError(f"Does not reproduce Stage 1 integer points: {context}/{target}/{seed}/{side}")
        self.regressions.append(dict(context=context, target=target, seed=seed, matches=True))

    def environment(self, meta, populations, thresholds=None):
        direction, fold = meta["direction"], meta["fold"]
        analysis = Comparison(self.data, populations, direction, fold)
        is_base = meta["view"] == "base"
        overall = self.evaluate(dict(meta, scope="full"), analysis, populations, uncertainty=is_base)
        shared, cells = analysis.common_support(populations)
        self.support.append(dict(meta, scope="shared", strata=cells))
        overlap = self.evaluate(dict(meta, scope="shared"), analysis, shared, mix=True, uncertainty=is_base)
        outside = []
        for matched, population in zip(overlap["coverage"], overall["coverage"]):
            outside.append({label: (
                1 - matched[label]["candidates"] / population[label]["candidates"]
                if population[label]["candidates"] else None) for label in ("pure", "top")})
        overlap["outside_common_support"] = outside
        overlap["restriction_delta"] = overall["delta"] - overlap["delta"]
        if not is_base:
            return
        if thresholds is not None:
            for row, selected in ((overall, populations), (overlap, shared)):
                row["source_workpoint"] = [fixed_threshold_result(p, self.data, threshold)
                                           for p, threshold in zip(selected, thresholds)]
                row["score_quantiles"] = [score_shapes(self.data.positive[p.ids], p.scores) for p in selected]
        finite = tuple(p.select(np.isfinite(p.scores)) for p in populations)
        finite, _ = analysis.common_support(finite)
        self.evaluate(dict(meta, scope="shared_scorable"), analysis, finite, mix=True)
        reached = tuple(p.select(self.data.lengths[p.ids, analysis.direction] >= 16) for p in populations)
        reached, _ = analysis.common_support(reached)
        self.evaluate(dict(meta, scope="shared_reached16_base"), analysis, reached, mix=True)
        augmented, cells = analysis.common_support(populations, reach=True)
        self.support.append(dict(meta, scope="shared_reach_strata", strata=cells))
        self.evaluate(dict(meta, scope="shared_reach_same_candidates"), analysis, augmented, mix=True)
        self.evaluate(dict(meta, scope="shared_reach_strata"), analysis, augmented, mix=True, reach=True)
        self.features.append(dict(meta, **feature_association(self.data, analysis, populations, thresholds[0])))

    def models(self, meta, populations, thresholds=None, anchor_values=None, anchor_support=None):
        analysis = Comparison(self.data, populations, meta["direction"], meta["fold"])
        is_base = meta["view"] == "base"
        consistent = np.array_equal(np.isfinite(populations[0].scores), np.isfinite(populations[1].scores))
        m = meta["comparison"]
        use_anchor = is_base and consistent and m in WORKLOADS[1:]
        overall = self.evaluate(dict(meta, scope="full"), analysis, populations,
                                anchor_values=anchor_values if use_anchor else None, uncertainty=is_base)
        if not is_base:
            return
        overall["available_on_both"] = consistent
        overall["anchor"] = anchor_support
        overall["anchored_sensitivity"] = {
            k: sorted([overall[f"{a}_{k}"] for a in ANCHORS])
            if all(np.isfinite(overall.get(f"{a}_{k}", np.nan)) for a in ANCHORS) else None
            for k in ("pure", "top", "interaction", "shapley_pure", "shapley_top")
        }
        overall["anchored_status"] = anchor_status(overall["anchored_sensitivity"])
        for name, p, threshold in zip(("reference", "target"), populations, thresholds):
            overall[f"{name}_source_workpoint"] = fixed_threshold_result(p, self.data, threshold)
            overall[f"{name}_score_quantiles"] = score_shapes(self.data.positive[p.ids], p.scores)
        overall["alert_changes"] = paired_alerts(self.data, populations, overall["workpoints"]["observed"])
        common = np.isfinite(populations[0].scores) & np.isfinite(populations[1].scores)
        scorable = tuple(p.select(common) for p in populations)
        self.evaluate(dict(meta, scope="common_scorable"), analysis, scorable,
                      anchor_values=anchor_values if use_anchor else None)
        enough = self.data.lengths[populations[0].ids, analysis.direction] >= 16
        reached = tuple(p.select(enough) for p in populations)
        self.evaluate(dict(meta, scope="common_reached16_base"), analysis, reached,
                      anchor_values=anchor_values if use_anchor else None)
        self.check_legacy(meta["target_context"], m, meta["seed"], overall, thresholds, populations)

    def summarized(self):
        summaries, curves = [], []
        for key, rows in self.curves.items():
            labels = dict(zip(("axis", "comparison", "direction", "view", "scope"), key))
            for role, folds in (("exploration", (0, 1)), ("review", (2, 3, 4)), ("all", range(5))):
                subset = [row for row in rows if row["fold"] in folds]
                if not subset:
                    continue
                keys = set.intersection(*(set(row["values"]) for row in subset))
                mean = {name: np.mean([row["values"][name] for row in subset], axis=0) for name in sorted(keys)}
                adequate = np.all([row["tail_supported"] for row in subset], axis=0)
                scope = dict(labels, role=role)
                intervals = bootstrap_summary([item for item in self.boots[key] if item[0] in folds])
                record = dict(scope, folds=sorted({row["fold"] for row in subset}),
                              contexts=len(subset), support_at_1=adequate[PRIMARY_INDEX],
                              point={name: v[PRIMARY_INDEX] for name, v in mean.items()}, intervals=intervals)
                record["anchored_sensitivity"] = {k: sorted([record["point"][f"{a}_{k}"] for a in ANCHORS])
                    if all(np.isfinite(record["point"].get(f"{a}_{k}", np.nan)) for a in ANCHORS)
                    else None for k in ("pure", "top", "interaction", "shapley_pure", "shapley_top")}
                record["anchored_status"] = anchor_status(record["anchored_sensitivity"])
                summaries.append(record)
                for i, alpha in enumerate(BUDGETS):
                    if alpha < ALPHA and not adequate[i]:
                        continue
                    curves.append(dict(scope, alpha=alpha, tail_supported=adequate[i],
                                       **{name: v[i] for name, v in mean.items()}))
        return summaries, curves


def anchor_status(ranges):
    return {key: ("outside_support_or_unavailable" if bounds is None else
                  "reference_sensitive" if np.sign(bounds[0]) != np.sign(bounds[1]) else
                  "conditional_on_reference") for key, bounds in ranges.items()}


def bootstrap_summary(rows):
    if not rows:
        return {}
    keys = set.intersection(*(set(row[2]) for row in rows))
    fold_numbers = sorted({fold for fold, _, _ in rows})
    bootstraps = {}
    leave_one = {}
    for key in keys:
        bootstraps[key] = np.mean([metrics[key][:BOOTSTRAPS] for _, _, metrics in rows], axis=0)
        alternatives = []
        for fold in fold_numbers:
            same_fold = [metrics[key][BOOTSTRAPS:-1] for f, _, metrics in rows if f == fold]
            others = [metrics[key][-1] for f, _, metrics in rows if f != fold]
            alternatives.extend(((np.sum(same_fold, axis=0) + sum(others)) / len(rows)).tolist())
        leave_one[key] = np.asarray(alternatives)
    prefixes = ("", *[f"{name}_" for name in ANCHORS])
    add_dominance(bootstraps, prefixes)
    add_dominance(leave_one, prefixes)
    result = {}
    for key, values in sorted(bootstraps.items()):
        available = values[np.isfinite(values)]
        interval = np.quantile(available, [.025, .975]) if len(available) else (None, None)
        excluded = leave_one[key]
        result[key] = dict(
            ci95=interval,
            valid_bootstraps=len(available),
            leave_one_range=[float(excluded.min()), float(excluded.max())]
            if len(excluded) and np.isfinite(excluded).all() else None,
            leave_one_attempts=len(excluded),
        )
    return result


def paired_alerts(data, populations, observed):
    if any(points[0] is None for points in observed):
        return None
    before, after = (np.isfinite(p.scores) & (p.scores >= sides[0]["threshold"])
                     for p, sides in zip(populations, observed))
    label = data.positive[populations[0].ids]
    return {name: dict(gained=int((~before & after & take).sum()), lost=int((before & ~after & take).sum()),
                       both=int((before & after & take).sum())) for name, take in (("pure", ~label), ("top", label))}


def feature_association(data, analysis, populations, threshold):
    by_environment = []
    for pop in populations:
        lengths = data.lengths[pop.ids, analysis.direction]
        ids = pop.ids[(lengths >= 16) & np.isfinite(pop.scores)]
        scores = pop.scores[(lengths >= 16) & np.isfinite(pop.scores)]
        span = np.log1p(np.expm1(data.features[ids, analysis.direction, :16, 2]).sum(axis=1))
        scores_by_visit = defaultdict(list)
        for i, value, score in zip(ids, span, scores):
            scores_by_visit[data.visits[i]].append((float(value), float(score >= threshold)))
        by_environment.append({uid: np.mean(values, axis=0) for uid, values in scores_by_visit.items()})
    by_block = []
    for env in by_environment:
        blocks = defaultdict(list)
        for pure, top in data.pairs:
            a, b = pure["attempt_uid"], top["attempt_uid"]
            if a in env and b in env:
                blocks[support_key(pure)].append(np.stack((env[a], env[b])))
        by_block.append(blocks)
    domains = defaultdict(list)
    for key in sorted(set(by_block[0]) & set(by_block[1])):
        domains[key[0]].append(np.stack([np.mean(b[key], axis=0) for b in by_block]))
    rows = []
    for domain, values in sorted(domains.items()):
        reference, target = np.mean(values, axis=0)
        shift = target - reference
        rows.append(dict(domain=domain, strata=len(values), span_interaction=shift[1, 0] - shift[0, 0],
                         pure_span_change=shift[0, 0], top_span_change=shift[1, 0],
                         pure_alert_change=shift[0, 1], top_alert_change=shift[1, 1]))
    signs = []
    for env in by_environment:
        by_cell = defaultdict(lambda: ([], []))
        for uid, (span, alert) in env.items():
            visit = data.tasks[uid]
            if alert in (0, 1):
                by_cell[(visit["registered_domain"], visit["condition"])][int(alert)].append(span)
        signs.append([dict(domain=site, label=label, n_nonalert=len(a), n_alert=len(b),
                           alert_minus_nonalert=float(np.mean(b) - np.mean(a)))
                      for (site, label), (a, b) in sorted(by_cell.items()) if a and b])
    return dict(fixed_source_cutoff=threshold, shared_domains=rows, per_env_within_domain=signs)


def checked_case(data, bundle, target):
    cases = [case for case in bundle.cases if case["target"] == target]
    if len(cases) > 1:
        raise ValueError(f"Ambiguous assessment roles: {bundle.name}/{target}")
    if not cases:
        if target == WORKLOADS[3]:
            return None, None
        raise ValueError(f"Missing registered assessment: {bundle.name}/{target}")
    case, = cases
    if not all(workload(data.tasks[uid]) == target for uid in case["target_evaluation"]):
        raise ValueError("Target-evaluation workload mismatch")
    if case["fixed"] and (target != WORKLOADS[3]
            or not all(fixed_half(data.tasks[uid]) == 1 for uid in case["target_evaluation"])):
        raise ValueError("Fixed-target assessment is outside the declared G2-A4 half")
    ids = data.indices(case["target_evaluation"])
    if not len(ids) or np.intersect1d(data.visits[ids], data.visits[bundle.fit["train"]]).size:
        raise ValueError("Missing target candidates or assessment overlaps gradient training")
    return case, ids


def population(bundle, ids, seed):
    return Population(ids, bundle.vector(ids, seed))


def fixed16_pair(study, meta, bundles, ids, seed, is_environment):
    length_coord = DIRECTIONS.index(meta["direction"])
    enough = [v[study.data.lengths[v, length_coord] >= 16] for v in ids]
    scores = [study.data.archived_fixed16(bundle, selection, seed)
              for bundle, selection in zip(bundles, enough)]
    if any(s is None or not np.isfinite(s).all() for s in scores):
        study.support.append(dict(meta, scope="archived_fixed16", status="incomplete_archived_candidate_coverage",
                                  reached_candidates=list(map(len, enough))))
        return
    pair = tuple(Population(i, s) for i, s in zip(enough, scores))
    detail = dict(meta, view="archived_fixed16", reference_context=bundles[0].name,
                  target_context=bundles[1].name)
    if is_environment:
        study.environment(detail, pair)
    else:
        study.models(detail, pair)


def run(study):
    data = study.data
    for direction in DIRECTIONS:
        for fold in range(5):
            site = data.bundle(f"site-{direction}-f{fold}")
            for context, target in E3:
                bundle = data.bundle(f"{context}-{direction}-f{fold}")
                case, target_ids = checked_case(data, bundle, target)
                if case is None:
                    continue
                if np.intersect1d(data.visits[target_ids], data.visits[site.fit["train"]]).size:
                    raise ValueError("Seen checkpoint trained on evaluation visits")
                for seed in SEEDS:
                    ref_threshold = site.thresholds[str(seed)]["full_source"]
                    held_threshold = bundle.thresholds[str(seed)]["full_source"]
                    meta = dict(axis="E3", comparison=target, direction=direction, fold=fold, seed=seed,
                                reference_context=site.name, target_context=bundle.name, view="base")
                    pair = (population(site, target_ids, seed), population(bundle, target_ids, seed))
                    anchor_values, support = data.anchor(site, bundle, target_ids, seed)
                    study.models(meta, pair, (ref_threshold, held_threshold), anchor_values, support)
                    fixed16_pair(study, meta, (site, bundle), (target_ids, target_ids), seed, False)
                    if (context, target) in E2:
                        source_ids = data.indices(case["source_evaluation"], WORKLOADS[0])
                        if (not len(source_ids) or np.intersect1d(data.visits[source_ids],
                                                               data.visits[bundle.fit["train"]]).size):
                            raise ValueError("Missing independently held-site source evaluation")
                        info = dict(meta, axis="E2", comparison=f"W1→{target}", reference_context=bundle.name)
                        pair = (population(bundle, source_ids, seed), population(bundle, target_ids, seed))
                        study.environment(info, pair, (held_threshold, held_threshold))
                        fixed16_pair(study, info, (site, site), (source_ids, target_ids), seed, True)
            print(f"completed {direction} fold {fold}", flush=True)


def write_json(path, data):
    if path.suffix == ".gz":
        with path.open("xb") as stream, gzip.GzipFile(fileobj=stream, mode="wb", mtime=0) as output:
            output.write(json.dumps(clean(data), ensure_ascii=False, allow_nan=False).encode())
    else:
        with path.open("x", encoding="utf-8") as output:
            json.dump(clean(data), output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "cache", "legacy", "registration", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False)
    registration = digest_file(args.registration)
    legacy = read_json(args.legacy)
    snapshot = Snapshot(args.base, args.cache)
    if any(snapshot.protocol[key] != legacy[key] for key in ("snapshot_sha256", "split_plan_sha256")):
        raise ValueError("Stage 1 regression reference does not use these frozen inputs")
    study = Study(snapshot, legacy)
    run(study)
    summaries, curves = study.summarized()
    required = {(f"load-W2-{d}-f{f}", WORKLOADS[1], s)
                for d in DIRECTIONS for f in (0, 1) for s in SEEDS}
    passed = {(r["context"], r["target"], r["seed"]) for r in study.regressions}
    if not required <= passed:
        raise ValueError("Missing W2 exploratory regression receipts")
    artifacts = {
        "support.json.gz": dict(strata=study.support, paired_visits=snapshot.pair_counts),
        "workpoints.json.gz": study.measurements,
        "curves.json.gz": curves,
        "feature_association.json.gz": study.features,
        "summary.json": dict(status="development_diagnostic", results=summaries, legacy_matches=study.regressions),
    }
    for name, data in artifacts.items():
        write_json(args.output / name, data)
    files = {name: digest_file(args.output / name) for name in artifacts}
    write_json(args.output / "complete.json", dict(
        status="complete", use="development_diagnostic", generated_at=datetime.now(timezone.utc).isoformat(),
        base_run=BASE_RUN, score_run=SCORE_RUN, snapshots=snapshot.hashes,
        snapshot_sha256=snapshot.protocol["snapshot_sha256"],
        split_plan_sha256=snapshot.protocol["split_plan_sha256"],
        registration_sha256=registration, stage1_summary_sha256=digest_file(args.legacy),
        source_sha256={name: digest_file(Path(__file__).with_name(name)) for name in
            (Path(__file__).name, "paper3_stage3b_statistics.py", "paper3_nuisance_diagnostics.py")},
        seeds=SEEDS, bootstrap_seed=BOOTSTRAP_SEED, bootstrap_repetitions=BOOTSTRAPS,
        budgets=BUDGETS, stage3c_min_abs_effect_pp=5, platform=platform.platform(),
        python=platform.python_version(), numpy=np.__version__, artifacts_sha256=files,
        protected_read=False, pcap_read=False, retrained=False, rescored=False, gpu=False,
    ))


if __name__ == "__main__":
    main()
