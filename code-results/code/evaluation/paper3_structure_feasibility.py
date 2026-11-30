#!/usr/bin/env python3
"""One frozen W4m feasibility round for structure retained across observation cuts."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
from hashlib import sha256
from itertools import combinations, pairwise
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from paper3_carrier_stage1_audit import PSL, SITE_CODE
from paper3_w4m_structure_events import (
    ACCEPTED_COUNTS, CARRIERS, CAPTURE_ROOT, IDLE_GAP, MANIFEST, NS, WINDOWS,
    extract_attempt, file_digest, idle_groups, read_recording_manifest,
    registered_site_lookup, validated_pairs,
)


BOOTSTRAPS = 2000
SHIFT_DRAWS = 20
SEED = 20261130
FIT_SEED = 42
AUROC_MIN = 0.02
RELATIONS = ("within", "cross")


def split_connections(events):
    by_connection = defaultdict(list)
    for event in events:
        by_connection[event.connection].append(event)
    return by_connection


def byte_and_timing_features(events):
    byte_counts = [0, 0]
    sizes = [[], []]
    gaps = [[], []]
    last = {}
    for event in events:
        direction = event.direction
        byte_counts[direction] += event.payload
        sizes[direction].append(math.log1p(event.payload))
        key = event.connection, direction
        if key in last:
            gaps[direction].append(math.log1p((event.time - last[key]) / 1_000_000))
        last[key] = event.time
    byte_features = np.log1p(byte_counts)
    timing_features = [*byte_features, *(math.log1p(len(values)) for values in sizes),
                       math.log1p(len({key[0] for key in last}))]
    for values in (*sizes, *gaps):
        timing_features.extend((float(np.mean(values)), float(np.std(values))) if values else (0., 0.))
    return {"bytes": byte_features, "timing": np.asarray(timing_features)}


def within_relation(connections, membership=None):
    adjacent = switches = retained = 0
    gap_sum = retained_gap_sum = 0.
    for connection in connections.values():
        for left, right in pairwise(connection):
            adjacent += 1
            if left.direction == right.direction:
                continue
            switches += 1
            log_gap = math.log1p((right.time - left.time) / 1_000_000)
            gap_sum += log_gap
            if membership is None or membership[left.frame] == membership[right.frame]:
                retained += 1
                retained_gap_sum += log_gap
    if switches == 0:
        return None

    # The second feature is a timing contribution on the original valid support.
    # An empty retained sum contributes zero without inventing a zero-delay event.
    return {
        "full": (switches / adjacent, gap_sum / switches),
        "cut": (retained / adjacent, retained_gap_sum / switches),
        "support": {
            "adjacent": adjacent, "valid_switch_gaps": switches, "retained_switch_gaps": retained,
            "full_log_gap_sum": gap_sum, "retained_log_gap_sum": retained_gap_sum,
            "retained_conditional_mean_log_gap": retained_gap_sum / retained if retained else None,
        },
    }


def positive_spans(connections):
    return {key: (events[0].time, events[-1].time) for key, events in connections.items()
            if events[0].time < events[-1].time}


def intersection_length(a, b):
    return max(0, min(a[1], b[1]) - max(a[0], b[0]))


def cross_relation(connections, groups=None):
    spans = positive_spans(connections)
    pair_count = len(spans) * (len(spans) - 1) // 2
    if not pair_count:
        return None
    local_overlap = Counter()
    if groups is not None:
        for group in groups:
            for (left, a), (right, b) in combinations(positive_spans(split_connections(group)).items(), 2):
                local_overlap[tuple(sorted((left, right)))] += intersection_length(a, b)

    full = cut = 0.
    overlap_ns = retained_ns = 0
    for (left, a), (right, b) in combinations(spans.items(), 2):
        overlap = intersection_length(a, b)
        retained = overlap if groups is None else local_overlap[tuple(sorted((left, right)))]
        if retained > overlap:
            raise AssertionError("Group-local overlap cannot exceed whole-window overlap")
        union = a[1] - a[0] + b[1] - b[0] - overlap
        full += overlap / union
        cut += retained / union
        overlap_ns += overlap
        retained_ns += retained
    return {
        "full": (full / pair_count,), "cut": (cut / pair_count,),
        "support": {"connection_pairs": pair_count, "overlap_ns": overlap_ns, "retained_overlap_ns": retained_ns},
    }


def translate(events, window, rng):
    start, end = window
    low, high = start - events[0].time, end - events[-1].time
    if not low <= 0 < high:
        raise ValueError("Sequence is outside the input window")
    delta = int(rng.integers(low, high))
    return [event._replace(time=event.time + delta) for event in events], delta, high - low > 1


def translated_relations(connections, relation, window, rng):
    shifted, deltas, possible = {}, [], 0
    if relation == "within":
        for key, events in connections.items():
            up = [event for event in events if event.direction == 0]
            down = [event for event in events if event.direction == 1]
            if up and down:
                moved, delta, movable = translate(down, window, rng)
                shifted[key] = sorted([*up, *moved])
                deltas.append(abs(delta))
                possible += movable
            else:
                shifted[key] = events
        return within_relation(shifted)["full"], deltas, possible

    spans = positive_spans(connections)
    for key, events in connections.items():
        if key in spans:
            shifted[key], delta, movable = translate(events, window, rng)
            deltas.append(abs(delta))
            possible += movable
        else:
            shifted[key] = events
    return cross_relation(shifted)["full"], deltas, possible


def prepare(attempt):
    record = dict(attempt["ledger"])
    record["windows"] = {}
    for name, events in attempt["windows"].items():
        groups = idle_groups(events)
        membership = {event.frame: number for number, group in enumerate(groups) for event in group}
        if [event for group in groups for event in group] != events or len(membership) != len(events):
            raise AssertionError("Grouping changed the event sequence")
        connections = split_connections(events)
        record["windows"][name] = {
            "whole": byte_and_timing_features(events),
            "groups": [byte_and_timing_features(group) for group in groups],
            "weights": [len(group) for group in groups],
            "connections": connections,
            "relations": {"within": within_relation(connections, membership),
                          "cross": cross_relation(connections, groups)},
        }
    return record


def true_labels(rows):
    return np.asarray([row["condition"] == "top" for row in rows])


def fit_readouts(rows, features):
    folds = np.asarray([row["site_fold"] for row in rows])
    labels = true_labels(rows)
    matrix = np.asarray(features)
    fits = {}
    for fold in sorted(set(folds.tolist())):
        training = folds != fold
        if set(labels[training]) != {False, True}:
            raise ValueError(f"Training outside fold {fold} lacks a class")
        fit = make_pipeline(StandardScaler(), LogisticRegression(C=1., max_iter=1000, random_state=FIT_SEED))
        fit.fit(matrix[training], labels[training])
        fits[fold] = fit
    return fits


def experiment_one(rows, bootstrap):
    scores = {window: [{} for _ in rows] for window in WINDOWS}
    for name in ("bytes", "timing"):
        fits = fit_readouts(rows, [row["windows"]["main"]["whole"][name] for row in rows])
        for index, row in enumerate(rows):
            fit = fits[row["site_fold"]]
            for window, data in row["windows"].items():
                parts = fit.decision_function([group[name] for group in data["groups"]])
                scores[window][index].update({
                    f"{name}_whole": float(fit.decision_function(data["whole"][name][None, :])[0]),
                    f"{name}_median": float(np.median(parts)),
                    f"{name}_max": float(np.max(parts)),
                    f"{name}_weighted_mean": float(np.average(parts, weights=data["weights"])),
                })
    summaries = {}
    for window, table in scores.items():
        summary, _ = summarize_scores(rows, table, bootstrap)
        weights = [row["windows"][window]["weights"] for row in rows]
        summary["group_scale"] = {
            "groups_per_session_p05_p50_p95": np.quantile([len(value) for value in weights], (.05, .5, .95)).tolist(),
            "median_session_median_group_event_share": float(np.median([np.median(value) / sum(value) for value in weights])),
        }
        summaries[window] = summary
    return summaries, scores


def paired_relation_support(rows, relation):
    by_pair = defaultdict(list)
    for row in rows:
        by_pair[row["pair_id"]].append(row)
    available = [
        row for pair in by_pair.values()
        if all(data["relations"][relation] is not None for row in pair for data in row["windows"].values())
        for row in pair
    ]
    support = {}
    for carrier in CARRIERS:
        counts = Counter(row["site_fold"] for row in available
                         if row["carrier_id"] == carrier and row["condition"] == "top")
        support[carrier] = {
            "pairs": sum(counts.values()), "pairs_by_fold": dict(sorted(counts.items())),
            "eligible": sum(counts.values()) >= 20 and sum(n >= 5 for n in counts.values()) >= 3,
        }
    return [row for row in available if support[row["carrier_id"]]["eligible"]], support


def rng_for_shift(attempt, relation, window):
    material = f"{SEED}/{attempt}/{relation}/{window}".encode()
    return np.random.default_rng(int.from_bytes(sha256(material).digest()[:8], "big"))


def experiment_two(rows, relation, bootstrap):
    rows, support = paired_relation_support(rows, relation)
    if sum(data["eligible"] for data in support.values()) < 2:
        return {"status": "insufficient_paired_support", "support": support, "passes": False}, []

    def training_features(row):
        data = row["windows"]["main"]
        timing = data["whole"]["timing"]
        return timing, np.r_[timing, data["relations"][relation]["full"]]

    features = [training_features(row) for row in rows]
    baseline_fits = fit_readouts(rows, [base for base, _ in features])
    relation_fits = fit_readouts(rows, [full for _, full in features])
    scores = {name: [] for name in WINDOWS}
    scope = {name: [] for name in WINDOWS}
    for row in rows:
        fold = row["site_fold"]
        base_fit, relation_fit = baseline_fits[fold], relation_fits[fold]
        for window, data in row["windows"].items():
            timing = data["whole"]["timing"]
            values = data["relations"][relation]
            rng = rng_for_shift(row["attempt_id"], relation, window)
            shifted, deltas, possible = [], [], 0
            for _ in range(SHIFT_DRAWS):
                value, steps, movable = translated_relations(data["connections"], relation, WINDOWS[window], rng)
                shifted.append(value)
                deltas.extend(steps)
                possible += movable
            result = relation_fit.decision_function([np.r_[timing, feature]
                                                     for feature in (values["full"], values["cut"], *shifted)])
            score = {"baseline": float(base_fit.decision_function(timing[None, :])[0]),
                     "full": float(result[0]), "cut": float(result[1])}
            score.update({f"shift_{i:02d}": float(s) for i, s in enumerate(result[2:])})
            scores[window].append(score)
            scope[window].append({
                "support": values["support"], "full": values["full"], "cut": values["cut"],
                "shift_sequences": len(deltas), "movable_sequences": possible,
                "changed_draws": sum(not np.allclose(value, values["full"], atol=1e-12, rtol=0) for value in shifted),
                "displacements_ns": deltas,
            })

    metrics = {}
    for window, table in scores.items():
        summary, draws = summarize_scores(rows, table, bootstrap)
        summary["contrasts"] = relation_contrasts(summary, draws)
        summary["shift_diagnostics"] = shift_diagnostics(scope[window])
        metrics[window] = summary
    passed, gate = decide(metrics)
    records = [{"attempt_id": row["attempt_id"], "window": window, "relation": relation,
                "scores": scores[window][i], **scope[window][i]}
               for i, row in enumerate(rows) for window in WINDOWS]
    return {"status": "evaluated", "support": support, "passes": passed, "gate": gate, "windows": metrics}, records


def site_bootstrap(rows):
    """Draw a site's whole set of pairs together, separately inside each fold."""
    sites_by_fold = defaultdict(set)
    for row in rows:
        sites_by_fold[row["site_fold"]].add(row["site"])
    rng = np.random.default_rng(SEED)
    plan = {}
    for fold, site_set in sorted(sites_by_fold.items()):
        sites = sorted(site_set)
        n = len(sites)
        samples = rng.integers(0, n, size=(BOOTSTRAPS, n))
        counts = np.zeros((BOOTSTRAPS, n), dtype=np.float64)
        np.add.at(counts, (np.arange(BOOTSTRAPS)[:, None], samples), 1)
        plan[fold] = ({site: index for index, site in enumerate(sites)}, counts)
    return plan


def score_wins(positive, negative):
    return (positive > negative).astype(np.float64) + 0.5 * (positive == negative)


def summarize_scores(rows, scores, bootstrap):
    arms = tuple(scores[0])
    matrix = np.asarray([[values[arm] for arm in arms] for values in scores])
    if not np.isfinite(matrix).all():
        raise ValueError("Non-finite session score")
    cells = defaultdict(list)
    for index, row in enumerate(rows):
        cells[row["carrier_id"], row["site_fold"]].append(index)

    auc_by_carrier, pairs_by_carrier, draws_by_carrier = defaultdict(list), defaultdict(list), defaultdict(list)
    details, undefined = [], []
    for (carrier, fold), ids in sorted(cells.items()):
        positive = [index for index in ids if rows[index]["condition"] == "top"]
        negative = [index for index in ids if rows[index]["condition"] == "pure"]
        if not positive or not negative:
            undefined.append({"carrier": carrier, "fold": fold, "positive": len(positive), "negative": len(negative)})
            continue
        neg_for_pair = {rows[index]["pair_id"]: index for index in negative}
        if len(positive) != len(negative) or any(rows[index]["pair_id"] not in neg_for_pair for index in positive):
            raise ValueError("A held fold lost completeness of its category pairs")
        matched = [neg_for_pair[rows[index]["pair_id"]] for index in positive]
        pair_wins = score_wins(matrix[positive], matrix[matched]).mean(axis=0)
        by_site, weights = bootstrap[fold]
        pweights = weights[:, [by_site[rows[index]["site"]] for index in positive]]
        nweights = weights[:, [by_site[rows[index]["site"]] for index in negative]]
        denominators = pweights.sum(axis=1) * nweights.sum(axis=1)
        valid = denominators > 0
        draws = np.full((BOOTSTRAPS, len(arms)), np.nan)
        aurocs = []
        for column in range(len(arms)):
            wins = score_wins(matrix[positive, column, None], matrix[negative, column])
            aurocs.append(float(wins.mean()))
            numerator = np.sum((pweights @ wins) * nweights, axis=1)
            draws[valid, column] = numerator[valid] / denominators[valid]
        details.append({
            "carrier": carrier, "fold": fold, "pairs": len(positive), "sites": len({rows[i]["site"] for i in ids}),
            "auroc": dict(zip(arms, aurocs)), "paired_order": dict(zip(arms, pair_wins.tolist())),
            "undefined_bootstrap_draws": int((~valid).sum()),
        })
        auc_by_carrier[carrier].append(aurocs)
        pairs_by_carrier[carrier].append(pair_wins)
        draws_by_carrier[carrier].append(draws)

    per_carrier = {}
    for carrier, fold_scores in auc_by_carrier.items():
        per_carrier[carrier] = {
            "auroc": dict(zip(arms, np.mean(fold_scores, axis=0).tolist())),
            "paired_order": dict(zip(arms, np.mean(pairs_by_carrier[carrier], axis=0).tolist())),
        }
    # A draw with an undefined included fold stays undefined in the macro estimate.
    macro_draws = np.mean([np.mean(value, axis=0) for value in draws_by_carrier.values()], axis=0)
    return {
        "auroc": {name: float(np.mean([value["auroc"][name] for value in per_carrier.values()])) for name in arms},
        "paired_order": {name: float(np.mean([value["paired_order"][name] for value in per_carrier.values()]))
                         for name in arms},
        "by_carrier": per_carrier, "folds": details, "undefined_point_folds": undefined,
        "bootstraps_attempted": BOOTSTRAPS, "valid_bootstraps": int(np.isfinite(macro_draws).all(axis=1).sum()),
    }, {name: macro_draws[:, i] for i, name in enumerate(arms)}


def contrast(point, draws):
    finite = draws[np.isfinite(draws)]
    return {"delta": point, "ci95": np.quantile(finite, (0.025, 0.975)).tolist() if len(finite) else None,
            "valid_bootstraps": len(finite)}


def relation_contrasts(summary, draws):
    auroc = summary["auroc"]
    shift_arms = [name for name in auroc if name.startswith("shift_")]
    return {
        "gain_over_timing": contrast(auroc["full"] - auroc["baseline"], draws["full"] - draws["baseline"]),
        "loss_from_cut": contrast(auroc["full"] - auroc["cut"], draws["full"] - draws["cut"]),
        "loss_from_shift": contrast(auroc["full"] - float(np.mean([auroc[name] for name in shift_arms])),
                                    draws["full"] - np.mean([draws[name] for name in shift_arms], axis=0)),
    }


def shift_diagnostics(rows):
    moved = [displacement for row in rows for displacement in row["displacements_ns"] if displacement]
    sequences = sum(row["shift_sequences"] for row in rows)
    possible = sum(row["movable_sequences"] for row in rows)
    changes = sum(row["changed_draws"] for row in rows)
    score_draws = len(rows) * SHIFT_DRAWS
    return {
        "sequence_draws": sequences, "movable": possible, "nonzero": len(moved),
        "movable_fraction": possible / sequences if sequences else None,
        "nonzero_fraction": len(moved) / sequences if sequences else None,
        "abs_nonzero_shift_quantiles_seconds": np.quantile(np.asarray(moved) / NS, (.05, .5, .95)).tolist()
        if moved else None,
        "relation_changed": changes, "session_draws": score_draws, "changed_fraction": changes / score_draws,
    }


def decide(metrics):
    main, offset = metrics["main"], metrics["offset"]
    contrasts = main["contrasts"]
    primary = ("gain_over_timing", "loss_from_cut")
    supporting = [carrier for carrier, value in main["by_carrier"].items()
                  if value["auroc"]["full"] > max(value["auroc"]["baseline"], value["auroc"]["cut"])]
    gate = {
        "main_gain_and_loss_at_least_0_02": all(contrasts[key]["delta"] >= AUROC_MIN for key in primary),
        "main_ci_lower_bounds_above_zero": all(contrasts[key]["ci95"] is not None
                                              and contrasts[key]["ci95"][0] > 0 for key in primary),
        "carriers_with_positive_gain_and_loss": supporting,
        "at_least_two_supporting_carriers": len(supporting) >= 2,
        "shift_direction_positive": contrasts["loss_from_shift"]["delta"] > 0,
        "offset_directions_positive": all(offset["contrasts"][key]["delta"] > 0 for key in primary),
    }
    passed = all(value for name, value in gate.items() if name != "carriers_with_positive_gain_and_loss")
    gate["main_timing_baseline_headroom"] = 1. - main["auroc"]["baseline"]
    return passed, gate


def coverage_counts(attempts):
    result = {}
    for carrier, condition in ACCEPTED_COUNTS:
        rows = [attempt["ledger"] for attempt in attempts
                if (attempt["ledger"]["carrier_id"], attempt["ledger"]["condition"]) == (carrier, condition)]
        coverage = [row.get("coverage", {}) for row in rows]
        result[f"{carrier}/{condition}"] = {
            "candidates": len(rows), "record_statuses": dict(Counter(row["status"] for row in rows)),
            "pair_statuses": dict(Counter(row["pair_status"] for row in rows)),
            "by_window": {
                name: {
                    "observed_through_window_end": sum(bool(row.get(name, {}).get("covered")) for row in coverage),
                    "covered_and_nonempty": sum(bool(row.get(name, {}).get("covered") and row[name]["events"])
                                                for row in coverage),
                }
                for name in WINDOWS
            },
        }
    return result


def state_availability(manifest_rows, measured):
    # C5's registry records fresh runs, once per label for a registered task.
    # Even this coarser grouping bounds the number of distinct class-by-state quadruplets.
    task_labels = defaultdict(Counter)
    for row in manifest_rows:
        task = row["carrier_id"], row["region"], row["registered_domain"]
        task_labels[task][row["condition"]] += 1
    upper_bound = Counter()
    for (carrier, _, _), labels in task_labels.items():
        upper_bound[carrier] += min(labels["pure"], labels["top"]) // 2
    modes = Counter(str(row.get("session_mode")) for row in manifest_rows)
    if modes != {"fresh": len(manifest_rows)} and sum(upper_bound[carrier] >= 20 for carrier in CARRIERS) >= 2:
        raise ValueError("The accepted C5 metadata unexpectedly contains possible state controls")
    return {
        "status": "skipped_insufficient_matched_states",
        "manifest_session_modes": dict(modes),
        "result_session_modes": dict(Counter(str(case["ledger"]["session_mode"]) for case in measured
                                             if "session_mode" in case["ledger"])),
        "top_with_logged_tor_start": sum(case["ledger"]["condition"] == "top" and case["ledger"].get("tor_started", False)
                                         for case in measured),
        "upper_bound_on_distinct_four_way_matches": {carrier: upper_bound[carrier] for carrier in CARRIERS},
        "required": {"carriers": 2, "four_way_matches_per_carrier": 20},
    }


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def write_jsonl_gz(path, records):
    with gzip.open(path, "xt", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n")


def input_protocol(args, manifest_hash):
    source = Path(__file__).resolve().parent
    return {
        "run_id": args.output.name, "frozen_utc": utc_now(), "git_parent": args.git_parent,
        "recording_manifest": str(args.root / CAPTURE_ROOT / MANIFEST), "recording_manifest_sha256": manifest_hash,
        "source_sha256": {path.name: file_digest(path) for path in sorted(source.glob("*.py"))},
        "site_resolution_sha256": {str(path): file_digest(args.root / path) for path in (PSL, SITE_CODE)},
        "view": "client_outer", "campaign": "C5 W4/multi_site dev_train", "carriers": CARRIERS,
        "candidate_sessions": sum(ACCEPTED_COUNTS.values()),
        "windows_ns": WINDOWS, "time_zero": "first attributable outer endpoint TCP frame",
        "coverage_end": "last attributable outer endpoint TCP frame",
        "events": "new TCP sequence bytes; order by capture epoch, then frame number; deduplicate before windowing",
        "idle_gap_ns": IDLE_GAP, "aggregations": ["median", "max", "event-count-weighted mean"],
        "readout": {"C": 1, "max_iter": 1000, "seed": FIT_SEED, "fit_on": "other frozen site folds, main whole window"},
        "relation_cut": {
            "switch_rate": "group-local direction changes / original adjacent pairs",
            "switch_timing": "sum of retained log1p(gap_ms) / original valid direction changes; retained mean null if empty",
            "cross": "sum of within-group overlap durations / original pair union; fixed whole-window connection pairs",
        },
        "perturbation": {"seed": SEED, "session_draws": SHIFT_DRAWS, "bounds": "start - first <= delta < end - last"},
        "bootstrap": {"seed": SEED, "draws": BOOTSTRAPS, "unit": "site within fold", "all_arms_share_draws": True},
        "candidate_support": {"carriers": 2, "pairs_per_carrier": 20, "folds_per_carrier": 3, "pairs_per_fold": 5},
        "decision": {"primary_auroc_deltas": AUROC_MIN, "ci95_lower_positive": True, "same_direction_carriers": 2,
                     "shift_and_offset": "positive direction only"},
        "runtime": {"python": sys.version.split()[0], "numpy": np.__version__, "sklearn": sklearn.__version__,
                    "tshark": subprocess.check_output(["tshark", "-v"], text=True).splitlines()[0],
                    "workers": args.workers},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--git-parent", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    args.root = args.root.resolve()
    args.output = args.output.resolve()
    rows, folds, manifest_hash = read_recording_manifest(args.root)
    if manifest_hash != args.manifest_sha256:
        raise ValueError("The C5 manifest changed after the authorized scope was checked")
    args.output.mkdir(exist_ok=True)
    protocol = input_protocol(args, manifest_hash)
    write_json(args.output / "protocol.json", protocol)
    print("FROZEN", protocol["run_id"], len(rows), manifest_hash, flush=True)

    site_lookup = registered_site_lookup(args.root)
    measured = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for index, attempt in enumerate(pool.map(lambda row: extract_attempt(row, site_lookup, folds), rows), 1):
            measured.append(attempt)
            if index % 100 == 0 or index == len(rows):
                print("PCAP", index, "/", len(rows), flush=True)
    selected = validated_pairs(measured)
    write_jsonl_gz(args.output / "scope.jsonl.gz", (attempt["ledger"] for attempt in measured))
    state = state_availability(rows, measured)
    summary = {
        "run_id": protocol["run_id"], "started_utc": protocol["frozen_utc"],
        "manifest_sha256": manifest_hash, "candidate_sessions": len(rows), "included_sessions": len(selected),
        "included_pairs": len(selected) // 2, "coverage": coverage_counts(measured), "experiment_three": state,
    }
    print("PAIRED", len(selected) // 2, "STATE", state["status"], flush=True)
    if len({attempt["ledger"]["site_fold"] for attempt in selected}) < 2:
        summary.update(status="insufficient_paired_data", finished_utc=utc_now())
        write_json(args.output / "summary.json", summary)
        raise SystemExit(2)

    cases = [prepare(attempt) for attempt in selected]
    bootstrap = site_bootstrap(cases)
    one, one_scores = experiment_one(cases, bootstrap)
    summary["experiment_one"] = one
    predictions = [{"attempt_id": row["attempt_id"], "window": window, "experiment": 1, "scores": scores[index]}
                   for window, scores in one_scores.items() for index, row in enumerate(cases)]
    summary["experiment_two"] = {}
    for relation in RELATIONS:
        results, records = experiment_two(cases, relation, bootstrap)
        summary["experiment_two"][relation] = results
        predictions.extend(dict(record, experiment=2) for record in records)
        print("RELATION", relation, results["status"], results["passes"], flush=True)
    passing = [relation for relation in RELATIONS if summary["experiment_two"][relation]["passes"]]
    summary.update(status="completed_development_feasibility", passing_relations=passing, finished_utc=utc_now())
    write_jsonl_gz(args.output / "scores.jsonl.gz", predictions)
    write_json(args.output / "summary.json", summary)
    write_json(args.output / "complete.json", {
        "run_id": protocol["run_id"], "status": summary["status"], "finished_utc": summary["finished_utc"],
        "files_sha256": {name: file_digest(args.output / name)
                         for name in ("protocol.json", "scope.jsonl.gz", "scores.jsonl.gz", "summary.json")},
    })
    print("COMPLETE", passing, flush=True)


if __name__ == "__main__":
    main()
