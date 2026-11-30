#!/usr/bin/env python3
"""Run the fixed Stage 2 conditional models and three-model transfer comparison."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

import numpy as np


CARRIERS = ("ss", "trojan", "vmess", "vless")
DIRECTIONS = ("up", "down")
STAGES = ("before", "during", "after")
FULL = ("full",)
ALL_PHASES = (*STAGES, *FULL)
CONFIG_FACTORS = ("carrier", "condition", "phase")
SHARED_FACTORS = ("condition", "phase")
SEED = 20261130
RIDGE_ALPHA = 1.0
BOOTSTRAPS = 2000
PERMUTATIONS = 199
BLOCK_MAX_SECONDS = 86400
SUPPORT_NEIGHBORS = 3
SUPPORT_QUANTILE = 0.95
MIN_HELDOUT_SITES = 10
MIN_PASSING_CARRIERS = 2
CORE = Path("Tor_crawl/data/recapture-v2/d1-formal-20261104")
INITIAL_COLLECTOR = "f985f39bb7aa42e47a9adf1a618dc48cb657787d140208748c8239699933cd8b"
EXPECTED_UPDATE_REASON = (
    "future failed-attempt PCAPs are discarded after validation; existing records are untouched"
)


@dataclass(frozen=True)
class Samples:
    x: np.ndarray
    z: np.ndarray
    site: np.ndarray
    carrier: np.ndarray
    condition: np.ndarray
    phase: np.ndarray

    def take(self, selection):
        return Samples(self.x[selection], self.z[selection], self.site[selection],
                       self.carrier[selection], self.condition[selection], self.phase[selection])

    def __len__(self):
        return len(self.x)


def read_records(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_records(path, records):
    with path.open("x", encoding="utf-8") as stream:
        for row in records:
            stream.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")


def file_sha(path):
    return sha256(path.read_bytes()).hexdigest()


def id_sha(rows):
    ids = sorted(r["attempt_id"] for r in rows)
    return sha256("\n".join(ids).encode()).hexdigest()


def observations(visits, phases):
    x, z, site, carrier, condition, window = [], [], [], [], [], []
    for visit in visits:
        for phase in phases:
            x.append([visit["views"]["pre"]["bytes"][phase][d] for d in DIRECTIONS])
            z.append([visit["views"]["client_outer"]["bytes"][phase][d] for d in DIRECTIONS])
            site.append(visit["effective_site"])
            carrier.append(visit["carrier"])
            condition.append(visit["condition"])
            window.append(phase)
    return Samples(np.log1p(np.asarray(x, dtype=float).reshape(-1, 2)),
                   np.log1p(np.asarray(z, dtype=float).reshape(-1, 2)),
                   np.asarray(site), np.asarray(carrier), np.asarray(condition), np.asarray(window))


def group_indices(samples, factors):
    grouped = defaultdict(list)
    fields = [getattr(samples, key) for key in factors]
    for i in range(len(samples)):
        grouped[tuple(values[i] for values in fields)].append(i)
    return {key: np.asarray(indices, dtype=int) for key, indices in grouped.items()}


def site_distance(query, query_sites, ref, ref_sites, scale):
    levels, starts = np.unique(ref_sites, return_index=True)
    if len(levels) <= SUPPORT_NEIGHBORS:
        return np.full(len(query), np.inf)
    point_distances = np.sum(((query[:, None, :] - ref[None, :, :]) / scale) ** 2, axis=2)
    closest_at_each_site = np.minimum.reduceat(point_distances, starts, axis=1)
    closest_at_each_site[query_sites[:, None] == levels[None, :]] = np.inf
    return np.sqrt(np.partition(closest_at_each_site, SUPPORT_NEIGHBORS - 1, axis=1)[:, SUPPORT_NEIGHBORS - 1])


def supported(training, queries, by_carrier):
    """Return same-class and two-class joint support using training references only."""
    context = ("carrier", "phase") if by_carrier else ("phase",)
    train_groups = group_indices(training, context)
    test_groups = group_indices(queries, context)
    ref_zero = (training.x[:, 0] == 0).astype(int) + 2 * (training.x[:, 1] == 0)
    query_zero = (queries.x[:, 0] == 0).astype(int) + 2 * (queries.x[:, 1] == 0)
    mask = np.zeros((len(queries), 2), dtype=bool)
    for key, test_idx in test_groups.items():
        if key not in train_groups:
            continue
        train_idx = train_groups[key]
        iqr = np.subtract(*np.quantile(training.x[train_idx], [0.75, 0.25], axis=0))
        scale = np.where(iqr > 0, iqr, 1.0)
        for pattern in np.unique(query_zero[test_idx]):
            chosen_test = test_idx[query_zero[test_idx] == pattern]
            for column, y in enumerate(("pure", "top")):
                chosen_train = train_idx[(ref_zero[train_idx] == pattern)
                                         & (training.condition[train_idx] == y)]
                idx = chosen_train[np.argsort(training.site[chosen_train], kind="stable")]
                x, sites = training.x[idx], training.site[idx]
                if len(np.unique(sites)) <= SUPPORT_NEIGHBORS:
                    continue
                cutoff = np.quantile(site_distance(x, sites, x, sites, scale), SUPPORT_QUANTILE)
                distances = site_distance(queries.x[chosen_test], queries.site[chosen_test], x, sites, scale)
                mask[chosen_test, column] = distances <= cutoff + 1e-12
    same_class = np.where(queries.condition == "pure", mask[:, 0], mask[:, 1])
    return same_class, mask.all(axis=1)


def context_matrix(training, test, factors):
    groups = group_indices(training, factors)
    source = np.zeros((len(training), len(groups)))
    target = np.zeros((len(test), len(groups)))
    columns = {key: col for col, key in enumerate(groups)}
    for key, idx in groups.items():
        source[idx, columns[key]] = 1.0
    for key, idx in group_indices(test, factors).items():
        if key not in columns:
            raise ValueError(f"Target context {key} is absent from training")
        target[idx, columns[key]] = 1.0
    return source, target


def predictor(training, test, factors, use_bytes=True):
    """Fit class/condition intercepts and ridge-regularized common and factor slopes."""
    source_context, target_context = context_matrix(training, test, factors)
    if not use_bytes:
        intercept = (source_context.T @ training.z) / source_context.sum(axis=0)[:, None]
        return target_context @ intercept

    source_slopes, target_slopes = [np.ones((len(training), 1))], [np.ones((len(test), 1))]
    for factor in factors:
        src, dst = context_matrix(training, test, (factor,))
        source_slopes.append(src)
        target_slopes.append(dst)
    source_slopes = np.column_stack(source_slopes)
    target_slopes = np.column_stack(target_slopes)
    center = training.x.mean(axis=0)
    deviation = training.x.std(axis=0)
    scale = np.where(deviation > 0, deviation, 1.0)
    sx, tx = (training.x - center) / scale, (test.x - center) / scale
    source_terms = (source_slopes[:, :, None] * sx[:, None, :]).reshape(len(training), -1)
    target_terms = (target_slopes[:, :, None] * tx[:, None, :]).reshape(len(test), -1)
    design = np.column_stack([source_context, source_terms])
    test_design = np.column_stack([target_context, target_terms])
    regularization = np.zeros(design.shape[1])
    regularization[source_context.shape[1]:] = RIDGE_ALPHA
    linear = np.linalg.solve(design.T @ design + np.diag(regularization), design.T @ training.z)
    return test_design @ linear


def phase_pair_effects(rows):
    pairs = defaultdict(list)
    for row in rows:
        if row["pair_status"] == "verified":
            pairs[row["pair_id"]].append(row)
    effects = []
    for pair_id, pair in pairs.items():
        if len(pair) != 2:
            continue
        pure, top = sorted(pair, key=lambda r: r["condition"])
        if pure["condition"] != "pure" or top["condition"] != "top" or any(
            pure[key] != top[key] for key in ("carrier", "effective_site", "scheduled_site")
        ):
            raise ValueError(f"Pair identity check failed for {pair_id}")
        deltas = {}
        for phase in ALL_PHASES:
            deltas[phase] = {}
            for d in DIRECTIONS:
                gap = []
                for v in ("pre", "client_outer"):
                    gap.append(top["views"][v]["bytes"][phase][d] - pure["views"][v]["bytes"][phase][d])
                deltas[phase][d] = gap[1] - gap[0]
            deltas[phase]["total"] = sum(deltas[phase].values())
        for d in (*DIRECTIONS, "total"):
            if deltas["full"][d] != sum(deltas[stage][d] for stage in STAGES):
                raise ValueError(f"Disjoint pair effects did not add up for {pair_id}")
        deltas["outside"] = {d: deltas["before"][d] + deltas["after"][d]
                            for d in (*DIRECTIONS, "total")}
        effects.append({"pair_id": pair_id, "carrier": pure["carrier"], "site": pure["effective_site"],
                        "heldout": all(r["analysis_split"] == "heldout_site" for r in pair),
                        "delta": deltas})
    return effects


def interval(values):
    return np.quantile(values, [0.025, 0.975]).tolist()


def summarize_h1(effects):
    result = {}
    for subset in ("all", "heldout"):
        result[subset] = {}
        for c in CARRIERS:
            rows = [r for r in effects if r["carrier"] == c and (subset == "all" or r["heldout"])]
            sites = sorted({r["site"] for r in rows})
            out = {"pairs": len(rows), "sites": len(sites), "effects": {}}
            result[subset][c] = out
            if not sites:
                continue
            rng = np.random.default_rng(SEED)
            draws = rng.integers(0, len(sites), size=(BOOTSTRAPS, len(sites)))
            for stage in (*ALL_PHASES, "outside"):
                out["effects"][stage] = {}
                for direction in (*DIRECTIONS, "total"):
                    grouped = defaultdict(list)
                    for row in rows:
                        grouped[row["site"]].append(row["delta"][stage][direction])
                    site_medians = np.asarray([np.median(grouped[s]) for s in sites])
                    out["effects"][stage][direction] = {
                        "site_median": float(np.median(site_medians)),
                        "pair_median": float(np.median([x for v in grouped.values() for x in v])),
                        "site_bootstrap_ci95": interval(np.median(site_medians[draws], axis=1)),
                        "sites_with_positive_median": int(np.count_nonzero(site_medians > 0)),
                        "sites_with_negative_median": int(np.count_nonzero(site_medians < 0)),
                    }
    return result


def boundary_summary(rows):
    timing = {
        "capture_ready_to_request": ("captures_ready", "request_started"),
        "request_duration": ("request_started", "request_finished"),
        "request_end_to_teardown": ("request_finished", "teardown_started"),
        "request_end_to_capture_stop": ("request_finished", "captures_stopped"),
        "tor_start_to_bootstrap": ("tor_started", "tor_bootstrapped"),
    }
    out = {}
    for y in ("pure", "top"):
        by_label = [r for r in rows if r["condition"] == y]
        measures = {"visits": len(by_label), "timing_seconds": {}, "outside_payload_share": {}}
        for k, (start, end) in timing.items():
            samples = [r["phases"][end] - r["phases"][start] for r in by_label
                       if r["phases"][start] is not None and r["phases"][end] is not None]
            measures["timing_seconds"][k] = {
                "visits": len(samples), "negative_intervals": sum(x < 0 for x in samples),
                "q10_median_q90": np.quantile(samples, [0.1, 0.5, 0.9]).tolist() if samples else None,
            }
        for view in ("pre", "client_outer"):
            window = [r["views"][view]["bytes"] for r in by_label]
            shares = [1 - sum(v["during"].values()) / sum(v["full"].values()) for v in window]
            measures["outside_payload_share"][view] = np.quantile(shares, [0.1, 0.5, 0.9]).tolist()
        out[y] = measures
    return out


def coverage(data, mask):
    return {
        "rows": len(data), "sites": int(len(np.unique(data.site))),
        "covered_rows": int(mask.sum()), "covered_sites": int(len(np.unique(data.site[mask]))),
        "by_carrier_phase_condition": {
            "|".join(k): {"rows": len(idx), "sites": int(len(np.unique(data.site[idx]))),
                         "covered_rows": int(mask[idx].sum()),
                         "covered_sites": int(len(np.unique(data.site[idx][mask[idx]])))}
            for k, idx in group_indices(data, ("carrier", "phase", "condition")).items()
        },
    }


def site_mean_values(values, sites):
    values = np.asarray(values)
    return np.stack([values[..., sites == site].mean(axis=-1) for site in np.unique(sites)], axis=-1)


def error_details(prediction, test):
    residual = prediction - test.z
    site_errors = [site_mean_values(np.abs(residual[:, i]), test.site).mean() for i in range(2)]
    return {"site_macro_mae": float(np.mean(site_errors)),
            "site_macro_mae_by_direction": dict(zip(DIRECTIONS, map(float, site_errors))),
            "residual_q10_median_q90": {
                direction: np.quantile(residual[:, i], [0.1, 0.5, 0.9]).tolist()
                for i, direction in enumerate(DIRECTIONS)}}


def conditional_models(source, heldout):
    report = {}
    for phases in (STAGES, FULL):
        src = observations(source, phases)
        test = observations(heldout, phases)
        same_source, joint_source = supported(src, src, by_carrier=True)
        same_test, joint_test = supported(src, test, by_carrier=True)
        study = {"same_class_support": {"train": coverage(src, same_source), "heldout": coverage(test, same_test)},
                 "class_overlap": {"train": coverage(src, joint_source), "heldout": coverage(test, joint_test)},
                 "comparisons": {}}
        report["full" if phases == FULL else "disjoint"] = study
        factors = CONFIG_FACTORS if phases == STAGES else ("carrier", "condition")
        for excluded in ("all", *factors):
            s_mask, t_mask = (joint_source, joint_test) if excluded == "condition" else (same_source, same_test)
            if not s_mask.any() or not t_mask.any():
                study["comparisons"][excluded] = {"status": "insufficient_support"}
                continue
            s, t = src.take(s_mask), test.take(t_mask)
            available = group_indices(s, factors)
            keep = np.asarray([tuple(getattr(t, name)[i] for name in factors) in available
                               for i in range(len(t))], dtype=bool)
            if not keep.any():
                study["comparisons"][excluded] = {"status": "insufficient_common_model_context"}
                continue
            t = t.take(keep)
            baseline = () if excluded == "all" else tuple(f for f in factors if f != excluded)
            first, second = predictor(s, t, factors), predictor(s, t, baseline)
            cells = {}
            for key, idx in group_indices(t, ("carrier", "phase")).items():
                target_cell = t.take(idx)
                cells["|".join(key)] = {
                    "rows": len(idx), "sites": int(len(np.unique(target_cell.site))),
                    "with_factors": error_details(first[idx], target_cell),
                    "baseline": error_details(second[idx], target_cell),
                }
            study["comparisons"][excluded] = {
                "status": "scored", "train_rows": len(s), "heldout_rows": len(t),
                "heldout_sites": int(len(np.unique(t.site))), "with_factors": error_details(first, t),
                "baseline": error_details(second, t), "cells": cells,
            }
    return report


def exchangeable_blocks(visits):
    strata = defaultdict(list)
    missing_config = 0
    for row in visits:
        config = row["capture_configuration"]
        if not config["server_sha256"] or not config["client_sha256"]:
            missing_config += 1
            continue
        key = (row["scheduled_site"], row["effective_host"], row["condition"], row["carrier"],
               json.dumps(config, separators=(",", ":"), sort_keys=True))
        strata[key].append(row)
    blocks = []
    for _, rows in sorted(strata.items()):
        ordered = sorted(rows, key=lambda r: (r["phases"]["request_started"], r["attempt_id"]))
        block = []
        for row in ordered:
            if block and row["phases"]["request_started"] - block[0]["phases"]["request_started"] > BLOCK_MAX_SECONDS:
                blocks.append(block)
                block = []
            block.append(row)
        blocks.append(block)
    repeated = [group for group in blocks if len(group) >= 2]
    stats = {
        "source_visits": len(visits), "strata": len(strata), "time_blocks": len(blocks),
        "block_sizes": dict(Counter(len(block) for block in blocks)),
        "missing_capture_configuration": missing_config,
        "permutable_visits": sum(map(len, repeated)),
        "largest_permutable_block_seconds": max(
            (g[-1]["phases"]["request_started"] - g[0]["phases"]["request_started"] for g in repeated), default=0),
        "sha256_ordered_blocks": sha256(json.dumps(
            [[r["attempt_id"] for r in g] for g in repeated], separators=(",", ":")).encode()).hexdigest(),
        "by_carrier": {},
    }
    for c in sorted({r["carrier"] for r in visits}):
        n = sum(r["carrier"] == c for r in visits)
        all_blocks = [block for block in blocks if block[0]["carrier"] == c]
        effective = [block for block in repeated if block[0]["carrier"] == c]
        m = sum(map(len, effective))
        stats["by_carrier"][c] = {
            "source_visits": n, "strata": sum(key[3] == c for key in strata),
            "time_blocks": len(all_blocks), "singleton_blocks": sum(len(g) == 1 for g in all_blocks),
            "permutable_blocks": len(effective), "permutable_visits": m,
            "permutable_visit_share": m / n,
        }
    stats["permutable_visit_share"] = stats["permutable_visits"] / len(visits) if visits else None
    return repeated, stats


def permutation_assignments(blocks, rng):
    stops = np.cumsum([0, *map(len, blocks)])
    n = int(stops[-1])
    for _ in range(PERMUTATIONS):
        assignment = np.arange(n)
        for a, b in zip(stops[:-1], stops[1:]):
            assignment[a:b] = rng.permutation(np.arange(a, b))
        yield assignment


def permute_pre(samples, assignment, width):
    selected = (assignment[:, None] * width + np.arange(width)).ravel()
    return Samples(samples.x[selected], samples.z, samples.site, samples.carrier,
                   samples.condition, samples.phase)


def effect_scores(test, m0, m1, shuffled=None):
    site0 = site_mean_values(np.abs(m0 - test.z).mean(axis=1), test.site)
    site1 = site_mean_values(np.abs(m1 - test.z).mean(axis=1), test.site)
    rng = np.random.default_rng(SEED)
    sites = len(site0)
    samples = rng.integers(0, sites, size=(BOOTSTRAPS, sites))
    bootstrap_m1 = site1[samples].mean(axis=1)
    result = {
        "sites": sites, "visits": len(test), "M0": error_details(m0, test), "M1": error_details(m1, test),
        "gain_structure": float((site0 - site1).mean()),
        "gain_structure_ci95": interval(site0[samples].mean(axis=1) - bootstrap_m1),
    }
    if shuffled is not None:
        errors = np.abs(shuffled - test.z[None, :, :]).mean(axis=2)
        site_perm = site_mean_values(errors, test.site)
        loss_draws = site_perm.mean(axis=1)
        # Keep the same permutation draws for each resample and preserve the joint site weights.
        bootstrap_perm = np.median(site_perm[:, samples].mean(axis=2), axis=0)
        median_loss = float(np.median(loss_draws))
        result.update(M2_site_macro_mae=median_loss, M2_draw_mae_q10_median_q90=
                      np.quantile(loss_draws, [0.1, 0.5, 0.9]).tolist(),
                      gain_pair=median_loss - float(site1.mean()),
                      gain_pair_ci95=interval(bootstrap_perm - bootstrap_m1))
    return result


def phase_comparison(source, target, phases, assignments):
    training = observations(source, phases)
    test = observations(target, phases)
    same, _ = supported(training, test, by_carrier=False)
    summary = {"support": coverage(test, same), "phases": {}}
    draw_scores = [dict() for _ in assignments] if assignments is not None else []
    if not same.any():
        return summary, draw_scores
    selected = test.take(same)
    factors = SHARED_FACTORS if phases == STAGES else ("condition",)
    m0 = predictor(training, selected, factors, use_bytes=False)
    m1 = predictor(training, selected, factors)
    shuffled = None
    if assignments is not None:
        shuffled = np.asarray([predictor(permute_pre(training, perm, len(phases)), selected, factors)
                               for perm in assignments])
    for phase in phases:
        mask = selected.phase == phase
        if not mask.any():
            continue
        evidence = selected.take(mask)
        control = shuffled[:, mask, :] if shuffled is not None else None
        score = effect_scores(evidence, m0[mask], m1[mask], control)
        # The mask indexes visits in visit-major, phase-minor order before selecting the test stage.
        evaluated = [target[i // len(phases)] for i in np.flatnonzero(same & (test.phase == phase))]
        score["sha256_evaluated_attempts"] = id_sha(evaluated)
        summary["phases"][phase] = score
        if control is not None:
            errors = np.abs(control - evidence.z[None, :, :]).mean(axis=2)
            for item, loss in zip(draw_scores, site_mean_values(errors, evidence.site).mean(axis=1)):
                item[phase] = float(loss)
    return summary, draw_scores


def value_vectors(rows):
    return np.asarray([
        [[r["views"]["pre"]["bytes"][phase][d] for d in DIRECTIONS] for phase in ALL_PHASES]
        for r in rows
    ], dtype=np.int64)


def permutation_receipt(permutation, vectors, labels, block_stats):
    identity = permutation != np.arange(len(permutation))
    value_changed = np.any(vectors[permutation] != vectors, axis=2)
    result = {}
    for c in sorted(set(labels)):
        chosen = labels == c
        available = block_stats["by_carrier"][c]["source_visits"]
        count = int(identity[chosen].sum())
        measure = {phase: int(value_changed[chosen, i].sum()) for i, phase in enumerate(ALL_PHASES)}
        result[c] = {"donor_id_changes": count, "donor_id_change_share_of_source": count / available,
                     "donor_id_change_share_of_permutable": count / int(chosen.sum()),
                     "byte_vector_changes": measure}
    count = int(identity.sum())
    return {
        "donor_id_changes": count,
        "donor_id_change_share_of_source": count / block_stats["source_visits"],
        "donor_id_change_share_of_permutable": float(identity.mean()),
        "byte_vector_changes": {phase: int(value_changed[:, i].sum()) for i, phase in enumerate(ALL_PHASES)},
        "by_source_carrier": result,
    }


def transfer_checks(training, heldout):
    output, receipts = {}, []
    for idx, c in enumerate(CARRIERS):
        src = [r for r in training if r["carrier"] != c]
        dst = [r for r in heldout if r["carrier"] == c]
        if not src or not dst:
            raise ValueError(f"No source or target scope for {c}")
        repeated, block_stats = exchangeable_blocks(src)
        strict = [r for group in repeated for r in group]
        metrics = {
            "source_full": {"visits": len(src), "sha256_attempts": id_sha(src)},
            "source_strict": {"visits": len(strict), "sha256_attempts": id_sha(strict)},
            "heldout_available": {"visits": len(dst), "sites": len({r["effective_site"] for r in dst}),
                                  "sha256_attempts": id_sha(dst)},
            "permutation_coverage": block_stats, "H2_all_sources": {}, "strict_common_cohort": {},
        }
        output[c] = metrics
        for name, phases in (("full", FULL), ("disjoint", STAGES)):
            evidence, _ = phase_comparison(src, dst, phases, assignments=None)
            metrics["H2_all_sources"][name] = evidence
        target_draws = []
        if strict:
            assignments = list(permutation_assignments(repeated, np.random.default_rng(SEED + idx)))
            vectors = value_vectors(strict)
            labels = np.asarray([r["carrier"] for r in strict])
            for number, perm in enumerate(assignments, start=1):
                receipt = permutation_receipt(perm, vectors, labels, block_stats)
                receipt.update(target_carrier=c, permutation=number, site_macro_mae={})
                target_draws.append(receipt)
            for name, phases in (("full", FULL), ("disjoint", STAGES)):
                evidence, draw_scores = phase_comparison(strict, dst, phases, assignments)
                for j, score in enumerate(draw_scores):
                    target_draws[j]["site_macro_mae"].update(score)
                metrics["strict_common_cohort"][name] = evidence
            receipts.extend(target_draws)
            metrics["effective_draws"] = {
                phase: sum(d["byte_vector_changes"][phase] > 0 for d in target_draws) for phase in ALL_PHASES
            }
            metrics["draw_q10_median_q90"] = {
                "donor_id_change_share_of_source": np.quantile(
                    [d["donor_id_change_share_of_source"] for d in target_draws], [0.1, 0.5, 0.9]).tolist(),
                "donor_id_change_share_of_permutable": np.quantile(
                    [d["donor_id_change_share_of_permutable"] for d in target_draws], [0.1, 0.5, 0.9]).tolist(),
                "full_byte_vector_changes": np.quantile(
                    [d["byte_vector_changes"]["full"] for d in target_draws], [0.1, 0.5, 0.9]).tolist(),
            }
        full = metrics["strict_common_cohort"].get("full", {}).get("phases", {}).get("full")
        enough = full and full["sites"] >= MIN_HELDOUT_SITES and metrics["effective_draws"]["full"] > 0
        if not enough:
            status = "insufficient_support"
        elif full["gain_structure_ci95"][0] > 0 and full["gain_pair_ci95"][0] > 0:
            status = "pass"
        elif full["gain_structure_ci95"][1] <= 0 or full["gain_pair_ci95"][1] <= 0:
            status = "negative_comparison"
        else:
            status = "no_stable_positive_advantage"
        metrics["gate"] = status
        print(f"{c}: {len(src)} source visits, {len(strict)} shared by M0/M1/M2, gate={status}", flush=True)
    return output, receipts


def capture_lineage(root, rows):
    folder = root / CORE / "metadata"
    updates_path = folder / "collector-updates.jsonl"
    exclusion_path = folder / "pcap_exclusion.jsonl"
    updates = read_records(updates_path)
    approved = {INITIAL_COLLECTOR}
    for update in updates:
        if (update["old_collector_sha256"] != INITIAL_COLLECTOR
                or update["reason"] != EXPECTED_UPDATE_REASON):
            raise ValueError("Collector updates do not establish a common successful-capture protocol")
        approved.add(update["new_collector_sha256"])
    present = {r["collector_reported_sha256"] for r in rows if r["collector_reported_sha256"]}
    if not present <= approved:
        raise ValueError("Unverified collection revision present in the analysis cohort")
    exclusions = {r["attempt_id"] for r in read_records(exclusion_path)}
    if any(r["attempt_id"] in exclusions for r in rows):
        raise ValueError("A failed-attempt capture is present in the analysis cohort")
    return {
        "collector_updates_sha256": file_sha(updates_path),
        "formal_exclusion_ledger_sha256": file_sha(exclusion_path),
        "update_reason": EXPECTED_UPDATE_REASON,
        "known_collector_revisions": sorted(approved),
        "reported_revision_counts": dict(Counter(r["collector_reported_sha256"] or "not_recorded" for r in rows)),
        "campaign_configurations_by_carrier": {
            c: len({json.dumps(r["capture_configuration"], sort_keys=True) for r in rows if r["carrier"] == c})
            for c in CARRIERS},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--run", required=True, type=Path)
    args = parser.parse_args()
    started = datetime.now(timezone.utc).isoformat()
    extracted_path = args.run / "measurements.jsonl"
    receipt_path = args.run / "measurement-summary.json"
    extract = json.loads(receipt_path.read_text(encoding="utf-8"))
    if extract["status"] != "completed" or file_sha(extracted_path) != extract["input_sha256"]["measurements"]:
        raise ValueError("Measurement result failed parity or provenance checks")
    records = read_records(extracted_path)
    rows = [r for r in records if r["usable"]]
    if len(rows) != extract["usable_visits"] or len({r["attempt_id"] for r in records}) != len(records):
        raise ValueError("Measurement rows do not agree with the run receipt")
    train = [r for r in rows if r["analysis_split"] == "source_train"]
    heldout = [r for r in rows if r["analysis_split"] == "heldout_site"]
    for key in ("effective_site", "scheduled_site", "pair_id"):
        if {r[key] for r in train if r[key]} & {r[key] for r in heldout if r[key]}:
            raise ValueError(f"Training and held-out split overlap in {key}")
    for row in rows:
        for view in ("pre", "client_outer"):
            by_phase = row["views"][view]["bytes"]
            for d in DIRECTIONS:
                if by_phase["full"][d] != sum(by_phase[p][d] for p in STAGES):
                    raise ValueError("Disjoint byte stages do not sum to the full capture")
    lineage = capture_lineage(args.root, rows)
    effects = phase_pair_effects(rows)
    h1 = summarize_h1(effects)
    models = conditional_models(train, heldout)
    transfer, draws = transfer_checks(train, heldout)
    passed = [c for c in CARRIERS if transfer[c]["gate"] == "pass"]
    output = {
        "status": "completed_exploratory_development", "run_id": args.run.name,
        "started_utc": started, "finished_utc": datetime.now(timezone.utc).isoformat(),
        "numpy_version": np.__version__, "analysis_code_sha256": file_sha(Path(__file__)),
        "measurement_summary_sha256": file_sha(receipt_path),
        "measurements_sha256": extract["input_sha256"]["measurements"],
        "protocol": {
            "seed": SEED, "ridge_alpha": RIDGE_ALPHA, "bootstraps": BOOTSTRAPS, "permutations": PERMUTATIONS,
            "max_block_seconds": BLOCK_MAX_SECONDS, "support_neighbors": SUPPORT_NEIGHBORS,
            "support_quantile": SUPPORT_QUANTILE, "min_heldout_sites": MIN_HELDOUT_SITES,
            "min_passing_carriers": MIN_PASSING_CARRIERS, "gating_phase": "full",
            "m2_aggregation": "median_site_macro_mae_over_permutations",
        },
        "counts": {"usable_visits": len(rows), "verified_class_pairs": len(effects), "source_visits": len(train),
                   "heldout_visits": len(heldout), "heldout_class_pairs": sum(r["heldout"] for r in effects),
                   "source_sites": len({r["effective_site"] for r in train}),
                   "heldout_sites": len({r["effective_site"] for r in heldout})},
        "capture_lineage": lineage, "capture_boundaries": boundary_summary(rows), "H1": h1,
        "conditional_models": models, "transfer": transfer,
        "decision": {"passing_carriers": passed, "advance_to_prototype": len(passed) >= MIN_PASSING_CARRIERS,
                     "carrier_status": {c: transfer[c]["gate"] for c in CARRIERS}},
    }
    write_records(args.run / "stage-pair-effects.jsonl", effects)
    write_records(args.run / "permutation-draws.jsonl", draws)
    with (args.run / "analysis-summary.json").open("x", encoding="utf-8") as stream:
        json.dump(output, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    print(f"Decision {output['decision']}", flush=True)


if __name__ == "__main__":
    main()
