#!/usr/bin/env python3
"""Measure matched C1 configuration responses using its historical development roster."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

import numpy as np
import pandas as pd

from paper3_a1_stage_data import endpoint_packets, guarded, read_packets, window_payload
from paper3_budgeted_transfer_data import V3, read_json, records, utc_now
from paper3_direction_a_mechanism_data import CONFIGURATIONS, LEGACY, matched_blocks, role_filtered_outer
from paper3_structure_feasibility import byte_and_timing_features
from paper3_torclue_behavioral_evidence import fit_one, frame_from_rows, matrices, metrics, relative_matrices, score_frame, write_run
from paper3_w4m_structure_events import file_digest


METHODS = ("F1-rule", "F1-tree", "F3", "F7", "P2", "P3")
VARIABLES = ("up_log_size_mean", "down_log_size_mean", "up_log_size_std", "down_log_size_std",
             "up_bytes", "down_bytes", "up_relative_short", "down_relative_short", "up_byte_share", "log_mean_ratio")
EDGES = (1, 64, 128, 256, 384, 512, 640, 768, 896, 1024, 1280, 1461, 2001, 4001, 2**31)


def setup(ledger):
    coverage = read_json(ledger / "coverage.json")
    path = ledger / "features.jsonl.gz"
    if coverage["status"] != "extracted_c1_development" or file_digest(path) != coverage["data_sha256"]:
        raise ValueError("C1 features do not match the authorized historical extraction")
    rows = list(records(path))
    if (len(rows) != coverage["paired_visits"] or len({r["sha256"] for r in rows}) != len(rows)
            or any(r["status"] != "scorable" for r in rows)):
        raise ValueError("C1 roster is no longer the paired scored development roster")
    return path, [dict(r, sample_id=r["task_id"], task="complete_target_lifetime", start_s=0, budget_s=0,
                       frozen_tcp=False, window_state="complete_target_lifetime", target_state="c1_accepted") for r in rows]


def model_run(rows, frame, values):
    folds, labels = frame.fold.to_numpy(), frame.label.to_numpy()
    models, predictions = [], []
    for source, target in CONFIGURATIONS:
        blocks = matched_blocks(rows, source, target)
        joined = {r["task_id"] for block in blocks for r in block}
        matched = frame.sample_id.isin(joined).to_numpy()
        for arm in (source, target):
            source_rows = matched & (frame.carrier.to_numpy() == arm)
            for fold in range(5):
                cal = (fold + 1) % 5
                fit = np.flatnonzero(source_rows & (folds != fold) & (folds != cal))
                valid = np.flatnonzero(source_rows & (folds == cal))
                test = np.flatnonzero(matched & (folds == fold) & (True if arm == source else source_rows))
                sites = [set(frame.iloc[i].site) for i in (fit, valid, test)]
                if sites[0] & sites[1] or sites[0] & sites[2] or sites[1] & sites[2]:
                    raise ValueError("C1 role assignment overlaps sites")
                for name in METHODS:
                    model = fit_one(name, values[name], rows, labels, fit, valid)
                    models.append(dict(model, source_arm=source, target_arm=target, fit_arm=arm, fold=fold))
                    predictions.append(score_frame(frame, rows, values[name], test, name, model, source_arm=source,
                                                   target_arm=target, fit_arm=arm))
    return models, pd.concat(predictions, ignore_index=True)


def point_effects(rows, frame, relative):
    values = np.column_stack((np.array([r["stats"][5:9] for r in rows]), frame[["up_bytes", "down_bytes"]],
                              relative.x[:, 2:4], relative.x[:, 0:2]))
    values = pd.DataFrame(values, columns=VARIABLES).set_axis(frame.sample_id)
    result = []
    for source, target in CONFIGURATIONS:
        blocks = matched_blocks(rows, source, target)
        for region in ("all", *sorted({b[0]["region"] for b in blocks})):
            group = [b for b in blocks if region == "all" or b[0]["region"] == region]
            ids = np.array([[r["task_id"] for r in b] for b in group])
            selected = values.loc[ids.ravel()].to_numpy().reshape(len(group), 4, len(VARIABLES))
            sites, site_index = np.unique([b[0]["site"] for b in group], return_inverse=True)
            rng = np.random.default_rng(13)
            draws = rng.integers(len(sites), size=(2000, len(sites)))
            sizes = np.bincount(site_index)[draws].sum(axis=1)
            for i, feature in enumerate(VARIABLES):
                baseline = np.sign(selected[:, 0, i] - selected[:, 1, i])
                changed = np.sign(selected[:, 2, i] - selected[:, 3, i])
                diff = (changed - baseline) / 2
                totals = np.bincount(site_index, weights=diff)[draws].sum(axis=1)
                low, high = np.quantile(totals / sizes, (.025, .975))
                output = dict(source_arm=source, target_arm=target, region=region, feature=feature, blocks=len(group),
                              sites=len(sites), theta_source=(1 + baseline.mean()) / 2, theta_target=(1 + changed.mean()) / 2,
                              theta_delta=diff.mean(), theta_delta_low=low, theta_delta_high=high,
                              high_to_low=int(((baseline > 0) & (changed < 0)).sum()),
                              low_to_high=int(((baseline < 0) & (changed > 0)).sum()))
                for j, role in enumerate(("source_top", "source_pure", "target_top", "target_pure")):
                    for key, q in zip(("p10", "median", "p90"), (.1, .5, .9), strict=True):
                        output[f"{role}_{key}"] = np.quantile(selected[:, j, i], q)
                result.append(output)
    return result


def exact_hist(root, row):
    relative = (LEGACY if row["adopted"] else V3 / "regions" / row["region"] / "c1-intervention") / "raw"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", row["attempt"]):
        raise ValueError("Invalid accepted C1 visit identity")
    raw = guarded(root / relative / row["attempt"])
    receipt_path, pcap = (guarded(raw / name) for name in ("result.json", "client_outer.pcap"))
    if file_digest(receipt_path) != row["capture_receipt_sha256"] or file_digest(pcap) != row["sha256"]:
        raise ValueError("C1 raw inputs differ from the authorized feature roster")
    receipt = read_json(receipt_path)
    if receipt.get("sealed") or receipt["site_partition"] != "train" or receipt["arm_id"] != row["carrier"]:
        raise ValueError("C1 recording is outside the registered development arm")
    endpoint = re.fullmatch(r"host (\S+) and tcp port (\d+)", receipt["capture_filters"]["client_outer"])
    observed = endpoint_packets(read_packets(pcap, "tcp"), receipt["local_endpoint"], int(endpoint[2]), endpoint[1])
    target, warmup = role_filtered_outer(observed, receipt, "tcp")
    events = window_payload(target, target[0][0].time, target[-1][0].time + 1)
    if warmup != row["warmup_streams"] or not np.allclose(byte_and_timing_features(events)["timing"], row["stats"],
                                                          rtol=0, atol=1e-10):
        raise ValueError("The reconstructed C1 target connection differs from the archived statistics")
    return (row["carrier"], row["condition"]), [Counter(e.payload for e in events if e.direction == d) for d in (0, 1)]


def frequencies(root, rows, workers):
    matched = {r["task_id"] for source, target in CONFIGURATIONS if source.startswith("anytls")
               for block in matched_blocks(rows, source, target) for r in block}
    chosen = [r for r in rows if r["task_id"] in matched]
    histograms, visits = {}, Counter()

    def measure(row):
        return exact_hist(root, row)

    with ThreadPoolExecutor(workers) as pool:
        for i, (key, parts) in enumerate(pool.map(measure, chosen), start=1):
            visits[key] += 1
            for old, new in zip(histograms.setdefault(key, [Counter(), Counter()]), parts, strict=True):
                old.update(new)
            if i % 250 == 0:
                print(f"AnyTLS lengths: {i}/{len(chosen)} visits", flush=True)
    out = []
    for (arm, label), hist in histograms.items():
        for d, counts in enumerate(hist):
            common = dict(arm=arm, condition=label, direction=d, visits=visits[arm, label], events=counts.total())
            for size, count in counts.most_common(12):
                out.append(dict(**common, kind="exact_top", low_bytes=size, high_bytes=size, count=count))
            for left, right in zip(EDGES[:-1], EDGES[1:], strict=True):
                out.append(dict(**common, kind="range", low_bytes=left, high_bytes=right-1,
                                count=sum(n for length, n in counts.items() if left <= length < right)))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--c1", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    start = utc_now()
    path, rows = setup(args.c1)
    frame, values = frame_from_rows(rows), matrices(rows)
    values.update(relative_matrices(rows, values["F3"]))
    models, predictions = model_run(rows, frame, values)
    keys = ["source_arm", "target_arm", "fit_arm", "carrier", "method"]
    points = [dict(zip(keys, ids, strict=True)) | metrics(cell) for ids, cell in predictions.groupby(keys)]
    effects = point_effects(rows, frame, values["P2"])
    frequency = frequencies(args.root, rows, args.workers)
    configurations = []
    for arm, group in pd.DataFrame(rows).groupby("carrier"):
        configurations.append(dict(arm=arm, observations=len(group), sites=group.site.nunique(),
                                   tcp_median_span_s=group.duration_s.median(),
                                   padding_ids=sorted(group.padding_scheme_sha256.dropna().unique()),
                                   hy2_cc=sorted(group.hy2_cc.dropna().unique()),
                                   hy2_obfs=sorted(group.hy2_obfs.dropna().unique())))
    write_run(args.output, start, [path, args.c1 / "coverage.json"], {
        "configuration-metrics.csv": points, "configuration-effects.csv": effects, "configuration-lengths.csv": frequency,
        "predictions.csv.gz": predictions,
    }, models, fitted_models=len(models), configurations=configurations,
        estimand="whole target connection, matched C1 development blocks; base rule fixed on target and source",
        argv={key: str(value) for key, value in vars(args).items()})


if __name__ == "__main__":
    main()
