#!/usr/bin/env python3
"""Evaluate Stage 3 direction-based augmentation on frozen Stage 2 visits."""

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import PolynomialFeatures, StandardScaler

from paper3_carrier_stage2_analysis import (
    BOOTSTRAPS, CARRIERS, DIRECTIONS, SEED, exchangeable_blocks, file_sha, id_sha, observations,
    predictor, read_records,
)

INPUT_SHA = "9d081e10d47be60a7d23840a22b83a76263dd53d4b342dae9ef074e01ce86964"
ARM_NAMES = ("A", "B", "C", "D")
PHASES = ("full", "during")
N_FOLDS = 5
BER_MIN = 0.03
AUC_TOL = 0.02
MIN_PASS = 2
SOURCE_FP_BUDGET = 0.05


def write_json(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")


def write_jsonl_gz(path, rows):
    with gzip.open(path, "xt", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n")


def stable_seed(*parts):
    key = ":".join(map(str, (SEED, *parts))).encode()
    return int.from_bytes(sha256(key).digest()[:8], "big")


def read_stage2(path):
    measurement = path / "measurements.jsonl"
    receipt = json.loads((path / "measurement-summary.json").read_text(encoding="utf-8"))
    if (receipt["status"] != "completed" or receipt["input_sha256"]["measurements"] != INPUT_SHA
            or file_sha(measurement) != INPUT_SHA):
        raise ValueError("Stage 2 measurements changed")
    rows = read_records(measurement)
    train = [r for r in rows if r["usable"] and r["analysis_split"] == "source_train"]
    test = [r for r in rows if r["usable"] and r["analysis_split"] == "heldout_site"]
    expected = {"ss": 72, "trojan": 75, "vmess": 74, "vless": 68}
    if len(train) != 1145 or Counter(r["carrier"] for r in test) != expected:
        raise ValueError("Unexpected Stage 2 development scope")
    for key in ("effective_site", "scheduled_site", "pair_id", "attempt_id"):
        if {r[key] for r in train if r[key]} & {r[key] for r in test if r[key]}:
            raise ValueError(f"Stage 2 source and target overlap on {key}")
    return train, test


def fold_by_site(rows):
    parents = {r["effective_site"]: r["effective_site"] for r in rows}

    def root(site):
        while site != parents[site]:
            site = parents[site]
        return site

    by_scheduled = defaultdict(set)
    for r in rows:
        by_scheduled[r["scheduled_site"]].add(r["effective_site"])
    for sites in by_scheduled.values():
        heads = sorted({root(site) for site in sites})
        for node in heads[1:]:
            parents[node] = heads[0]
    roots = sorted({root(site) for site in parents}, key=lambda site: stable_seed("fold", site))
    assignment = {site: k % N_FOLDS for k, site in enumerate(roots)}
    return {site: assignment[root(site)] for site in parents}


def zero_patterns(x):
    return (x[:, 0] == 0).astype(int) + 2 * (x[:, 1] == 0)


def match_limits(x, site, carrier):
    spread = np.quantile(x, 0.75, axis=0) - np.quantile(x, 0.25, axis=0)
    scale = np.where(spread > 0, spread, 1.0)
    patterns = zero_patterns(x)
    limits = {}
    for pattern in np.unique(patterns):
        selected = patterns == pattern
        xx, ss, cc = x[selected], site[selected], carrier[selected]
        different_sites = sorted(set(ss))
        if len(different_sites) < 4:
            continue
        d = (((xx[:, None] - xx[None, :]) / scale) ** 2).sum(axis=2)
        d[(ss[:, None] == ss[None, :]) | (cc[:, None] == cc[None, :])] = np.inf
        at_site = np.column_stack([d[:, ss == key].min(axis=1) for key in different_sites])
        third = np.sqrt(np.partition(at_site, 2, axis=1)[:, 2])
        usable = third[np.isfinite(third)]
        if len(usable):
            limits[int(pattern)] = float(np.quantile(usable, 0.95))
    return scale, limits


def feasible_pairs(xc, xd, z, fitted_c, fitted_d, carrier, scale, limits):
    """Apply both alignments' scale and feature bounds to one common pair pool."""
    pc, pd = zero_patterns(xc), zero_patterns(xd)
    pairs = carrier[:, None] != carrier[None, :]
    for x, pattern in ((xc, pc), (xd, pd)):
        radius = np.asarray([limits.get(int(p), -1.0) for p in pattern])
        distances = np.sqrt((((x[:, None] - x[None, :]) / scale) ** 2).sum(axis=2))
        pairs &= (pattern[:, None] == pattern[None, :]) & (distances <= radius[:, None] + 1e-12)
    out_c = z[None, :, :] + fitted_c[:, None, :] - fitted_c[None, :, :]
    out_d = z[None, :, :] + fitted_d[:, None, :] - fitted_d[None, :, :]
    for augmented in (out_c, out_d):
        pairs &= np.isfinite(augmented).all(axis=2) & (augmented >= 0).all(axis=2)
    return pairs, out_c, out_d


def augment(source, phase, target):
    blocks, coverage = exchangeable_blocks(source)
    strict = [r for block in blocks for r in block]
    statistics = {"strict_source_visits": len(strict), "repeated_blocks": len(blocks),
                  "strict_source_sha256": id_sha(strict), "eligible_anchors": {},
                  "eligible_pairs": {}, "folds": []}
    if not strict:
        return None, [], statistics

    folds_map = fold_by_site(source)
    fold = np.asarray([folds_map[r["effective_site"]] for r in strict])
    samples = observations(strict, (phase,))
    assignment = np.arange(len(strict))
    start = 0
    for block in blocks:
        stop = start + len(block)
        if len(set(fold[start:stop])) != 1:
            raise ValueError("A permutation block crosses cross-fitting folds")
        assignment[start:stop] = np.roll(np.arange(start, stop), -1)
        start = stop
    if np.any(fold != fold[assignment]) or np.any(samples.condition != samples.condition[assignment]):
        raise ValueError("The permutation changes a fold or class")
    shuffled = replace(samples, x=samples.x[assignment])
    statistics["moved_donor_ids"] = int(np.count_nonzero(assignment != np.arange(len(strict))))
    statistics["changed_pre_vectors"] = int(np.count_nonzero(np.any(samples.x != shuffled.x, axis=1)))
    statistics["block_max_seconds"] = coverage["largest_permutable_block_seconds"]

    # Each dictionary has exactly the same anchor/donor keys for C and D.
    by_label = {"pure": {}, "top": {}}
    for k in range(N_FOLDS):
        idx = np.flatnonzero(fold == k)
        fit = np.flatnonzero(fold != k)
        stage = {"fold": k, "held_visits": len(idx), "fit_visits": len(fit),
                 "fit_attempts_sha256": id_sha([strict[i] for i in fit])}
        statistics["folds"].append(stage)
        if not len(idx):
            continue
        if set(samples.site[idx]) & set(samples.site[fit]):
            raise ValueError("A site crosses cross-fitting folds")
        f_c = predictor(samples.take(fit), samples.take(idx), ("condition",))
        f_d = predictor(shuffled.take(fit), shuffled.take(idx), ("condition",))
        for y in ("pure", "top"):
            fit_y = fit[samples.condition[fit] == y]
            subset = np.flatnonzero(samples.condition[idx] == y)
            if not len(fit_y) or not len(subset):
                continue
            scale, limits = match_limits(samples.x[fit_y], samples.site[fit_y], samples.carrier[fit_y])
            held = idx[subset]
            allowed, c, d = feasible_pairs(samples.x[held], shuffled.x[held], samples.z[held],
                                           f_c[subset], f_d[subset], samples.carrier[held], scale, limits)
            for i in np.flatnonzero(allowed.any(axis=1)):
                by_label[y][held[i]] = [(held[j], c[i, j], d[i, j]) for j in np.flatnonzero(allowed[i])]

    statistics["eligible_anchors"] = {y: len(anchors) for y, anchors in by_label.items()}
    statistics["eligible_pairs"] = {y: sum(map(len, anchors.values())) for y, anchors in by_label.items()}
    if not all(by_label.values()):
        return None, [], statistics
    rng = np.random.default_rng(stable_seed("augmentation", target, phase))
    quantities = Counter(r["condition"] for r in source)
    generated = {name: [] for name in ARM_NAMES[1:]}
    labels, ledger = [], []
    for y, anchors in by_label.items():
        keys = sorted(anchors)
        for _ in range(quantities[y]):
            i = keys[int(rng.integers(len(keys)))]
            donor_options = anchors[i]
            j, c, d = donor_options[int(rng.integers(len(donor_options)))]
            lam = float(rng.uniform())
            b = lam * samples.z[i] + (1.0 - lam) * samples.z[j]
            values = {"B": b, "C": c, "D": d}
            for name, z in values.items():
                generated[name].append(z)
            labels.append(int(y == "top"))
            ledger.append({"target_carrier": target, "phase": phase, "condition": y,
                           "fold": int(fold[i]), "anchor_id": strict[i]["attempt_id"],
                           "donor_id": strict[j]["attempt_id"],
                           "anchor_carrier": strict[i]["carrier"], "donor_carrier": strict[j]["carrier"],
                           "D_anchor_pre_id": strict[assignment[i]]["attempt_id"],
                           "D_donor_pre_id": strict[assignment[j]]["attempt_id"],
                           "lambda_B": lam, "z": {name: value.tolist() for name, value in values.items()}})
    statistics["synthetic_visits_per_arm"] = len(labels)
    statistics["unique_drawn_pairs"] = len({(r["anchor_id"], r["donor_id"]) for r in ledger})
    return (generated, np.asarray(labels)), ledger, statistics


def outer_bytes(rows, phase):
    return np.asarray([[r["views"]["client_outer"]["bytes"][phase][d] for d in DIRECTIONS] for r in rows])


def feature_matrix(log_bytes, readout):
    if log_bytes.ndim != 2 or log_bytes.shape[1] != 2 or not np.isfinite(log_bytes).all():
        raise ValueError("Expected two finite outer log byte features")
    if readout == "quadratic":
        u, d = log_bytes.T
        return np.column_stack([u, d, u*u, u*d, d*d])
    if readout != "linear":
        raise ValueError(f"Unknown readout {readout}")
    return log_bytes


def score_bytes(model, byte_counts):
    """Score only two direction-specific outer byte counts."""
    data = np.asarray(byte_counts)
    if np.any(data < 0):
        raise ValueError("Byte counts must be nonnegative")
    features = feature_matrix(np.log1p(data), model["readout"])
    return ((features - model["mean"]) / model["scale"]) @ model["coef"] + model["intercept"]


def classifier_arms(raw, y, augmented, readout):
    n = len(y)
    scaler = StandardScaler().fit(feature_matrix(raw, readout))
    real = scaler.transform(feature_matrix(raw, readout))
    balances = n / (2.0 * np.bincount(y, minlength=2))
    all_models = {}
    for arm in (ARM_NAMES if augmented is not None else ("A",)):
        if arm == "A":
            x, label, weight = real, y, balances[y]
        else:
            probes, syn_y = augmented
            x = np.vstack([real, scaler.transform(feature_matrix(np.asarray(probes[arm]), readout))])
            label = np.concatenate([y, syn_y])
            weight = balances[label] / 2.0
            if len(syn_y) != n or not np.array_equal(np.bincount(syn_y), np.bincount(y)):
                raise ValueError("The augmentation changes the prescribed class counts")
        mass = [float(weight[label == cls].sum()) for cls in (0, 1)]
        if not np.allclose(mass, [n/2, n/2], rtol=0, atol=1e-10):
            raise ValueError("Absolute logistic sample weights have changed across arms")
        estimator = LogisticRegression(C=1., solver="lbfgs", max_iter=1000, random_state=SEED)
        estimator.fit(x, label, sample_weight=weight)
        src_pure = np.sort(estimator.decision_function(real[y == 0]))
        budget = int(np.floor(SOURCE_FP_BUDGET * len(src_pure)))
        source_threshold = float(src_pure[-budget-1])
        all_models[arm] = {
            "readout": readout, "mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
            "coef": estimator.coef_[0].tolist(), "intercept": float(estimator.intercept_[0]),
            "threshold_logit": 0., "threshold_src5_logit_strict": source_threshold,
            "source_pure": len(src_pure), "source_fp_budget": budget,
            "source_fp_at_src5": int((src_pure > source_threshold).sum()),
            "weight_sum": float(weight.sum()), "weight_by_class": mass,
        }
    return all_models


def outcome_counts(y, positive):
    pos, neg = y == 1, y == 0
    tp, fp = int(positive[pos].sum()), int(positive[neg].sum())
    fn, tn = int(pos.sum()) - tp, int(neg.sum()) - fp
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "positive": tp + fn, "negative": tn + fp,
            "tpr": tp / (tp + fn) if tp + fn else None,
            "fpr": fp / (tn + fp) if tn + fp else None}


def pair_ranks(positive, negative):
    diff = positive[:, None] - negative[None, :]
    return (diff > 0).astype(float) + 0.5 * (diff == 0)


def metric_row(y, scores, model):
    point = outcome_counts(y, scores >= model["threshold_logit"])
    five = outcome_counts(y, scores > model["threshold_src5_logit_strict"])
    result = {"balanced_threshold": point, "source5_threshold": five}
    if not min(point["positive"], point["negative"]):
        result.update(ber=None, auroc=None, macro_f1=None, balanced_log_loss=None)
        return result
    pos, neg = scores[y == 1], scores[y == 0]
    tp, tn, fp, fn = (point[k] for k in ("tp", "tn", "fp", "fn"))
    result.update(
        ber=0.5 * (fp / len(neg) + fn / len(pos)),
        auroc=float(pair_ranks(pos, neg).mean()),
        macro_f1=tp / (2*tp + fp + fn) + tn / (2*tn + fn + fp),
        balanced_log_loss=float(0.5 * (np.logaddexp(0, -pos).mean() + np.logaddexp(0, neg).mean())),
    )
    return result


def boot_metrics(y, z_scores, sample_groups, models):
    rng = np.random.default_rng(SEED)
    sites, inv = np.unique(sample_groups, return_inverse=True)
    n = len(sites)
    selected = rng.integers(0, n, size=(BOOTSTRAPS, n))
    site_weights = np.asarray([np.bincount(draw, minlength=n) for draw in selected])
    weights = site_weights[:, inv]
    pos, neg = y == 1, y == 0
    both = (weights[:, pos].sum(axis=1) > 0) & (weights[:, neg].sum(axis=1) > 0)
    counts = {"requested": BOOTSTRAPS, "valid": int(both.sum()), "dropped_single_class": int((~both).sum())}
    if not both.any():
        return counts, {}
    wp, wn = weights[both][:, pos], weights[both][:, neg]
    np_, nn = wp.sum(axis=1), wn.sum(axis=1)
    result = {}
    for arm, scores in z_scores.items():
        threshold = models[arm]["threshold_logit"]
        ber = ((wp @ (scores[pos] < threshold)) / np_ + (wn @ (scores[neg] >= threshold)) / nn) / 2.
        rank = pair_ranks(scores[pos], scores[neg])
        auc = np.einsum("ij,ij->i", wp @ rank, wn) / (np_ * nn)
        result[arm] = (ber, auc)
    return counts, result


def comparisons(y, z_scores, groups, models, points):
    counts, boot = boot_metrics(y, z_scores, groups, models)
    contrasts = {}
    if all(name in boot for name in ARM_NAMES):
        for q in ("A", "B", "D"):
            d_ber = boot[q][0] - boot["C"][0]
            d_auc = boot["C"][1] - boot[q][1]
            contrasts[q] = {
                "ber_gain": points[q]["ber"] - points["C"]["ber"],
                "ber_ci95": np.quantile(d_ber, [0.025, 0.975]).tolist(),
                "auroc_gain": points["C"]["auroc"] - points[q]["auroc"],
                "auroc_ci95": np.quantile(d_auc, [0.025, 0.975]).tolist(),
            }
    return counts, contrasts


def gate(points, contrasts):
    if not contrasts:
        return {"status": "insufficient_support", "clear_deterioration": False, "comparators_passed": []}
    passed = [q for q, d in contrasts.items()
              if d["ber_gain"] + 1e-12 >= BER_MIN and d["ber_ci95"][0] > 0
              and d["auroc_gain"] + 1e-12 >= -AUC_TOL]
    deterioration = [q for q, d in contrasts.items()
                     if (d["ber_gain"] <= -BER_MIN + 1e-12 and d["ber_ci95"][1] < 0)
                     or (d["auroc_gain"] < -AUC_TOL - 1e-12 and d["auroc_ci95"][1] < 0)]
    ceilings = [q for q in contrasts if points[q]["ber"] < BER_MIN - 1e-12]
    if len(passed) == 3:
        status = "pass"
    elif "A" in ceilings:
        status = "baseline_ceiling"
    elif {"A", "B"} <= set(passed) and "D" not in passed:
        status = "real_pair_advantage_not_established"
    else:
        status = "no_robust_technical_advantage"
    return {"status": status, "clear_deterioration": bool(deterioration),
            "comparators_passed": passed, "deteriorated_vs": deterioration,
            "comparators_below_ber_min": ceilings}


def run_trial(source, target, phase, readout, augmented, name):
    source_y = np.asarray([r["condition"] == "top" for r in source], dtype=int)
    models = classifier_arms(np.log1p(outer_bytes(source, phase)), source_y, augmented, readout)
    z = outer_bytes(target, phase)
    z_scores = {arm: score_bytes(model, z) for arm, model in models.items()}
    # Target labels are introduced only after scoring all arms on the fixed cohort.
    y = np.asarray([r["condition"] == "top" for r in target], dtype=int)
    sites = np.asarray([r["effective_site"] for r in target])
    points = {arm: metric_row(y, z_scores[arm], models[arm]) for arm in z_scores}
    counts, contrast = comparisons(y, z_scores, sites, models, points)
    details = [{"target_carrier": name, "phase": phase, "readout": readout, "attempt_id": r["attempt_id"],
                "site": r["effective_site"], "condition": r["condition"],
                "logits": {arm: float(score[i]) for arm, score in z_scores.items()}}
               for i, r in enumerate(target)]
    return {"tabulation": points, "site_bootstrap": counts, "C_contrasts": contrast,
            "models": models, "evaluation_sha256": id_sha(target)}, details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage2", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    started = datetime.now(timezone.utc).isoformat()
    train, test = read_stage2(args.stage2)
    trials, ledgers, scores = {}, [], []
    for carrier in CARRIERS:
        source = [r for r in train if r["carrier"] != carrier]
        target = [r for r in test if r["carrier"] == carrier]
        out = {"source_visits": len(source), "target_visits": len(target),
               "source_sha256": id_sha(source), "target_sites": len({r["effective_site"] for r in target}),
               "tracks": {}, "augmentation": {}}
        for phase in PHASES:
            augmented, receipt, coverage = augment(source, phase, carrier)
            ledgers.extend(receipt)
            out["augmentation"][phase] = coverage
            for readout in (("linear", "quadratic") if phase == "full" else ("linear",)):
                spec, prediction = run_trial(source, target, phase, readout, augmented, carrier)
                scores.extend(prediction)
                out["tracks"][f"{phase}|{readout}"] = spec
        main_track = out["tracks"]["full|linear"]
        out["gate"] = gate(main_track["tabulation"], main_track["C_contrasts"])
        trials[carrier] = out
        print(f"{carrier}: {len(target)} fixed target visits, {out['gate']['status']}", flush=True)
    supported = [c for c in CARRIERS if trials[c]["gate"]["status"] == "pass"]
    deteriorated = [c for c in CARRIERS if trials[c]["gate"]["clear_deterioration"]]
    report = {
        "run_id": args.output.name, "stage2_run": args.stage2.name, "input_sha256": INPUT_SHA,
        "code_sha256": file_sha(Path(__file__)), "stage2_analysis_sha256": file_sha(
            Path(__file__).with_name("paper3_carrier_stage2_analysis.py")),
        "started_utc": started, "finished_utc": datetime.now(timezone.utc).isoformat(),
        "status": "completed_development_screen", "numpy_version": np.__version__, "sklearn_version": sklearn_version,
        "protocol": {"seed": SEED, "folds": N_FOLDS, "C": 1, "ratio": 1, "main_readout": "linear",
                     "main_phase": "full", "site_bootstraps": BOOTSTRAPS, "min_ber_gain": BER_MIN,
                     "max_auc_drop": AUC_TOL, "min_pass": MIN_PASS, "source_fpr_budget": SOURCE_FP_BUDGET},
        "trials": trials, "decision": {"passing_carriers": supported, "clear_deterioration": deteriorated,
                                      "advance": len(supported) >= MIN_PASS and not deteriorated},
    }
    write_jsonl_gz(args.output / "augmentation-pairs.jsonl.gz", ledgers)
    write_jsonl_gz(args.output / "visit-scores.jsonl.gz", scores)
    write_json(args.output / "prototype-summary.json", report)
    print(report["decision"], flush=True)


if __name__ == "__main__":
    main()
