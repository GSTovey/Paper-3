#!/usr/bin/env python3
"""Audit discriminative evidence in the frozen A1 W4m windows."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler


PHASES = ("E", "M", "L")
CONNECTION = "log_connections"
VOLUME = ("log_up_bytes", "log_down_bytes", "log_up_events", "log_down_events")
MIN_SITES_PER_FOLD = 2
BASELINE = "full_13"
REFERENCE = "tcp_macro"
A1_ID = "paper3-a1-stage-dependence-20261130T172902Z"
QUIC = "hysteria2"


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def records(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        yield from map(json.loads, fh)


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def bind_a1(root):
    protocol = read_json(root / "protocol.json")
    receipt = read_json(root / "results/receipt.json")
    if (protocol["run_id"] != A1_ID or receipt["run_id"] != A1_ID
            or protocol["status"] != "frozen_pre_fit" or receipt["status"] != "completed_registered_A1"):
        raise ValueError("The input directory must be the completed, frozen A1 run")
    if (sys.version.split()[0], np.__version__, sklearn.__version__) != (
        receipt["python"], receipt["numpy"], receipt["sklearn"]
    ):
        raise ValueError("Use the recorded A1 Python, NumPy and scikit-learn environment")
    files = {
        "protocol.json": receipt["frozen_protocol_sha256"],
        "results/receipt.json": digest(root / "results/receipt.json"),
        "preflight/window-audit.jsonl.gz": protocol["data_sha256"],
        "results/predictions.jsonl.gz": receipt["artifacts_sha256"]["predictions.jsonl.gz"],
        "results/cross-stage-matrix.csv": receipt["artifacts_sha256"]["cross-stage-matrix.csv"],
    }
    for name, value in protocol["source_sha256"].items():
        files[f"source/{name}"] = value
    for path, value in files.items():
        if digest(root / path) != value:
            raise ValueError(f"Frozen A1 input changed: {path}")
    return protocol, files


def group_indices(features):
    if len(features) != len(set(features)) or len(features) != 13:
        raise ValueError("Expected 13 uniquely named features")
    explicit = (CONNECTION, *VOLUME)
    masks = {
        "connections_1": (CONNECTION,),
        "volume_4": VOLUME,
        "explicit_5": explicit,
        "size_timing_8": tuple(name for name in features if name not in explicit),
    }
    return {name: tuple(features.index(field) for field in cols) for name, cols in masks.items()}


def common_records(root, features):
    rows = [row for row in records(root / "preflight/window-audit.jsonl.gz") if row["common"]]
    sites = {}
    for row in rows:
        if not row["witnessed"] or row["condition"] not in {"top", "pure"}:
            raise ValueError("Unexpected label in the A1 common cohort")
        if not 0 <= row["fold"] < 5 or sites.setdefault(row["site"], row["fold"]) != row["fold"]:
            raise ValueError("A site appears across frozen folds")
        for phase in PHASES:
            w = row["windows"][phase]
            f = w["features"]
            if not w["valid"] or len(f) != len(features) or not all(math.isfinite(x) for x in f):
                raise ValueError("Invalid A1 feature row")
            x = [int(round(math.expm1(f[features.index(n)]))) for n in (*VOLUME, CONNECTION)]
            if (sum(x[:2]), sum(x[2:4]), x[2], x[4]) != (
                w["payload_bytes"], w["event_count"], w["up_events"], w["connection_count"]
            ):
                raise ValueError("Explicit counters disagree with their frozen log1p fields")
    if len(rows) != 1174 or len({row["attempt"] for row in rows}) != len(rows):
        raise ValueError("Unexpected A1 cohort size or duplicate attempts")
    return rows


def cohort_pairs(rows):
    grouped = defaultdict(dict)
    for row in rows:
        mates = grouped[row["pair"]]
        if row["condition"] in mates:
            raise ValueError("An original pair contains a duplicate class")
        mates[row["condition"]] = row
    pairs = []
    for mates in grouped.values():
        if set(mates) != {"pure", "top"}:
            raise ValueError("An original pair is incomplete")
        pure, top = mates["pure"], mates["top"]
        if any(pure[key] != top[key] for key in ("site", "carrier", "region", "fold")):
            raise ValueError("A pair crosses a frozen evaluation condition")
        pairs.append((pure, top))
    return pairs


def distributions(pairs, idx):
    cells = defaultdict(list)
    for pure, top in pairs:
        for phase in PHASES:
            p, t = (row["windows"][phase] for row in (pure, top))
            pure_scale = [int(round(math.expm1(p["features"][i])))+1 for i in idx]
            top_scale = [int(round(math.expm1(t["features"][i])))+1 for i in idx]
            scale_pairs = list(zip(pure_scale, top_scale, strict=True))
            same = p["connection_count"] == t["connection_count"]
            # Compare the inclusive 1/2 and 2 boundaries exactly on integer counts.
            passes = [max(a, b) <= 2*min(a, b) for a, b in scale_pairs]
            observation = dict(
                identity=pure["pair"], site=pure["site"], fold=pure["fold"],
                pure=p["connection_count"], top=t["connection_count"], ratios=[b/a for a, b in scale_pairs],
                connection_pass=same, volume_pass=passes, match=same and all(passes),
            )
            cells[pure["carrier"], phase].append(observation)
            if pure["carrier"] != QUIC:
                cells["tcp_pooled", phase].append(observation)
    raw, support, matched = {}, [], {}
    for (carrier, phase), sample in sorted(cells.items()):
        raw.setdefault(carrier, {})[phase] = dict(
            pairs=len(sample),
            connection_counts={y: dict(sorted(Counter(row[y] for row in sample).items()))
                               for y in ("pure", "top")},
            top_connection_direction=dict(
                greater=sum(row["top"] > row["pure"] for row in sample),
                equal=sum(row["top"] == row["pure"] for row in sample),
                less=sum(row["top"] < row["pure"] for row in sample),
            ),
            ratio_quantiles={name: np.quantile([row["ratios"][i] for row in sample],
                                              [.1, .25, .5, .75, .9]).tolist()
                             for i, name in enumerate(VOLUME)},
        )
        chosen = [row for row in sample if row["match"]]
        matched[carrier, phase] = {row["identity"] for row in chosen}
        conn = sum(row["connection_pass"] for row in sample)
        scale = sum(all(row["volume_pass"]) for row in sample)
        row = dict(
            carrier=carrier, phase=phase, pairs=len(sample), connections_pass=conn,
            **{name.removeprefix("log_") + "_pass":
                   sum(item["volume_pass"][i] for item in sample) for i, name in enumerate(VOLUME)},
            all_volume_pass=scale, all_conditions_pass=len(chosen),
            connections_only_pass=conn - len(chosen), volume_only_pass=scale - len(chosen),
            both_groups_fail=len(sample)-conn-scale+len(chosen),
        )
        row.update({f"matched_sites_fold{f}":len({x["site"] for x in chosen if x["fold"] == f})
                    for f in range(5)})
        support.append(row)
    return raw, support, matched


def archived_scores(root, rows):
    allowed = {row["attempt"]: row for row in rows}
    scores = {}
    for row in records(root / "results/predictions.jsonl.gz"):
        if row["model"] != "logistic" or row["eval_phase"] != row["train_phase"]:
            continue
        original = allowed[row["attempt"]]
        if (any(row[key] != original[key] for key in ("carrier", "fold", "site", "pair", "condition", "region"))
                or not row["witnessed_pair"] or not math.isfinite(row["logit"])):
            raise ValueError("Archived baseline identity or score is invalid")
        index = row["attempt"], row["eval_phase"]
        if index in scores:
            raise ValueError("Duplicate baseline score")
        scores[index] = row["logit"]
    if set(scores) != {(attempt, phase) for attempt in allowed for phase in PHASES}:
        raise ValueError("Archived scores do not cover the exact common cohort")
    return scores


def fit_group(x_train, y_train, x_test, spec):
    settings = spec["logistic"]
    weights = np.ones(len(y_train))
    scaler = StandardScaler().fit(x_train, sample_weight=weights)
    fit = LogisticRegression(
        penalty=settings["penalty"], C=settings["C"], solver=settings["solver"],
        max_iter=settings["max_iter"], random_state=spec["model_seed"],
    )
    fit.fit(scaler.transform(x_train), y_train, sample_weight=weights)
    result = fit.decision_function(scaler.transform(x_test))
    if fit.n_iter_.max() >= settings["max_iter"] or not np.isfinite(result).all():
        raise ValueError("Fixed logistic readout did not finish correctly")
    return result


def verify_fold_scores(a1, scores, testing, weights):
    draws = a1.score_draws(scores, testing, weights)
    labels = [int(row["condition"] == "top") for row in testing]
    reference = roc_auc_score(labels, scores)
    by_class = defaultdict(dict)
    for value, row in zip(scores, testing, strict=True):
        by_class[row["pair"]][row["condition"]] = value
    ranks = [float(x["top"] > x["pure"]) + .5 * float(x["top"] == x["pure"]) for x in by_class.values()]
    if not np.allclose(draws[[0, 2], 0], [reference, np.mean(ranks)], rtol=0, atol=1e-12):
        raise ValueError("Pair order or AUC verification failed")
    return draws


def evaluate(a1, rows, masks, baseline, spec):
    fold_weights = a1.site_resamples(rows)
    scores, draws = {}, {}
    fits, checks = 0, 0
    for carrier in sorted(spec["supported"]["run"]):
        selected = [row for row in rows if row["carrier"] == carrier]
        folds = np.asarray([row["fold"] for row in selected])
        y = np.asarray([int(row["condition"] == "top") for row in selected])
        for phase in PHASES:
            x = a1.feature_rows(selected, (phase,))
            cells = defaultdict(list)
            for fold in range(5):
                train, test = folds != fold, folds == fold
                fitting = [row for row, valid in zip(selected, train, strict=True) if valid]
                testing = [row for row, valid in zip(selected, test, strict=True) if valid]
                if {r["site"] for r in fitting} & {r["site"] for r in testing}:
                    raise ValueError("An evaluation site is present during fitting")
                prediction = {BASELINE: np.asarray([baseline[row["attempt"], phase] for row in testing])}
                for group, idx in masks.items():
                    prediction[group] = fit_group(x[train][:, idx], y[train], x[test][:, idx], spec)
                    fits += 1
                for group, values in prediction.items():
                    cells[group].append(verify_fold_scores(a1, values, testing, fold_weights))
                    scores.update({(row["attempt"], phase, group):value
                                   for row, value in zip(testing, values, strict=True)})
                    checks += 1
            for group, values in cells.items():
                draws[carrier, phase, group] = np.mean(values, axis=0)
    return draws, scores, fits, checks


def verify_baseline(a1, root, draws):
    archived = [x for x in read_csv(root / "results/cross-stage-matrix.csv")
                if x["scope"] == "run" and x["model"] == "logistic" and x["train_phase"] == x["eval_phase"]]
    if len(archived) != 18:
        raise ValueError("Missing 13-dimensional reference cells")
    max_error = 0.
    for row in archived:
        values = draws[row["carrier"], row["eval_phase"], BASELINE]
        for j, metric in enumerate(("auc", "ber", "pair_order")):
            stats = a1.interval(values[j])
            reference = tuple(float(row[metric + suffix]) for suffix in ("", "_low", "_high"))
            error = max(abs(a-b) for a, b in zip(stats[:3], reference, strict=True))
            max_error = max(error, max_error)
            if error > 1e-12 or stats[3] != int(row[metric+"_bootstrap_n"]):
                raise ValueError(f"Baseline reproduction failed: {row['carrier']}, {row['eval_phase']}, {metric}")
    return max_error


def annotate(a1, row, name, values):
    point, low, high, n = a1.interval(values)
    row.update({name: point, name+"_low":low, name+"_high":high, name+"_bootstrap_n":n})


def summaries(a1, draws, rows):
    results = []
    counts = Counter(row["carrier"] for row in rows)
    tcp = sorted(set(counts) - {QUIC})
    for carrier in (*sorted(counts), REFERENCE):
        owners = tcp if carrier == REFERENCE else [carrier]
        for phase in PHASES:
            relevant = {key[2] for key in draws if key[0] in owners and key[1] == phase}
            reference = np.mean([draws[c, phase, BASELINE] for c in owners], axis=0)
            for group in sorted(relevant):
                ar = np.mean([draws[c, phase, group] for c in owners], axis=0)
                row = dict(carrier=carrier, phase=phase, feature_group=group,
                           pairs=sum(counts[c] for c in owners)//2)
                for j, name in ((0, "auc"), (2, "pair_order")):
                    annotate(a1, row, name, ar[j])
                    annotate(a1, row, "delta_"+name+"_vs_full", ar[j]-reference[j])
                results.append(row)
    return results


def conditionally_paired(a1, rows, matching, scores, groups):
    results = []
    for carrier in sorted({row["carrier"] for row in rows}):
        for phase in PHASES:
            subset = [row for row in rows if row["carrier"] == carrier and
                      row["pair"] in matching[carrier, phase]]
            held = [[r for r in subset if r["fold"] == f] for f in range(5)]
            if min(len({r["site"] for r in group}) for group in held) < MIN_SITES_PER_FOLD:
                continue
            weights = a1.site_resamples(subset)
            for group in groups:
                points = []
                for fold in held:
                    values = np.asarray([scores[r["attempt"], phase, group] for r in fold])
                    points.append(verify_fold_scores(a1, values, fold, weights)[2])
                pair_order = np.mean(points, axis=0)
                row = dict(carrier=carrier, phase=phase, feature_group=group, pairs=len(subset)//2)
                annotate(a1, row, "pair_order", pair_order)
                if group == "connections_1" and not np.all(pair_order == .5):
                    raise ValueError("Equal connection counts did not produce exact paired ties")
                results.append(row)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a1", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    started = now()
    spec, inputs = bind_a1(args.a1)
    sys.path.insert(0, str(args.a1 / "source"))
    import paper3_a1_stage_evaluate as a1
    features = spec["features"]
    if list(a1.FEATURES) != features or tuple(a1.PHASE) != PHASES:
        raise ValueError("Frozen helper feature order or phases differ from registration")
    rows = common_records(args.a1, features)
    pairs = cohort_pairs(rows)
    if len(pairs) != 587:
        raise ValueError("Unexpected common pairing count")
    masks = group_indices(features)
    raw, support, matched = distributions(pairs, masks["volume_4"])
    baseline = archived_scores(args.a1, rows)
    draws, scores, fits, checked = evaluate(a1, rows, masks, baseline, spec)
    max_error = verify_baseline(a1, args.a1, draws)
    metrics = summaries(a1, draws, rows)
    conditional = conditionally_paired(a1, rows, matched, scores, (BASELINE, *masks))
    if fits != 360 or checked != 450:
        raise ValueError("Did not complete the registered comparisons")
    out = args.output
    files = ("raw-distributions.json", "matched-support.csv", "feature-group-metrics.csv",
             "conditional-pair-order.csv")
    a1.write_json(out / files[0], dict(
        scale_ratio="(1 + ToP raw)/(1 + Pure raw)", quantiles=[.1, .25, .5, .75, .9], cells=raw))
    for name, table in zip(files[1:], (support, metrics, conditional), strict=True):
        columns = list(table[0]) if table else ["carrier", "phase", "feature_group", "pairs",
                                                 "pair_order", "pair_order_low", "pair_order_high",
                                                 "pair_order_bootstrap_n"]
        a1.csv_out(out / name, table, columns)
    receipt = dict(
        status="completed_A1_evidence_review", run_id=out.name, started_utc=started, finished_utc=now(),
        source_run=A1_ID, source_root=str(args.a1), inputs_sha256=inputs,
        code_sha256=digest(Path(__file__)), pairs=len(pairs), runs=len(rows), fixed_fits=fits,
        fold_cells_checked=checked, baseline_cells_reproduced=18, baseline_max_abs_error=max_error,
        logistic=spec["logistic"], model_seed=spec["model_seed"], bootstrap_draws=a1.BOOT,
        bootstrap_seed=a1.BOOT_SEED, matching={"scale_ratio":[.5, 2], "connection_count":"equal", "inclusive_integer_check":True,
                                             "sites_per_fold_for_interval":MIN_SITES_PER_FOLD},
        versions=dict(python=sys.version.split()[0], numpy=np.__version__, sklearn=sklearn.__version__),
        groups={name:[features[i] for i in idx] for name, idx in masks.items()} | {BASELINE:features},
        results_sha256={name:digest(out / name) for name in files},
    )
    a1.write_json(out / "receipt.json", receipt)
    print(json.dumps(dict(pairs=len(pairs), fits=fits, baseline_max_abs_error=max_error,
                          conditional_cells=len(conditional)), sort_keys=True))


if __name__ == "__main__":
    main()
