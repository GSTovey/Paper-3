"""Run source-budget threshold checks and profile the local inference path."""

import argparse
from collections import Counter
import json
from pathlib import Path
from time import perf_counter_ns
import tracemalloc

import numpy as np
import pandas as pd

from paper3_a1_stage_data import NS, cohort, endpoint_packets, guarded, read_packets, window_payload
from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_comparison_methods import canonical_comparison
from paper3_direction_a_refinement_features import assemble, blocks
from paper3_torclue_local_evaluate import (
    cluster_delta, describe, evaluation_rows, local_matrix, predict_frame, tables, visit_weights,
)
from paper3_torclue_local_inference import local_features
from paper3_unified_recognition import predictor, source_workpoint
from paper3_w4m_structure_events import file_digest


def chosen_models(path):
    selected = {r["fold"]: r for r in records(path) if r["method"] == "T4_rate"}
    if sorted(selected) != list(range(5)) or any(not r.get("selected_on_source_views") for r in selected.values()):
        raise ValueError("The efficiency and threshold checks need the source-selected model in each fold")
    return selected


def check_workpoints(args):
    models = chosen_models(args.models)
    rows, coverage, hashes = evaluation_rows(args.data)
    rows = [r for r in rows if r["transport"] == "tcp" and r["task"] in {"fixed", "augment", "natural"}]
    matrix = local_matrix(assemble(blocks(rows, 2), "V2+mask"), rows, "gap_rate")
    folds = np.asarray([r["fold"] for r in rows])
    labels = np.asarray([int(r["condition"] == "top") for r in rows])
    scores, workpoints = [], []
    for fold, model in models.items():
        val = (fold + 1) % 5
        estimate = predictor(model["parameters"])
        all_score = estimate(matrix, rows)["score"]
        for budget in (1, 2, 5):
            source = np.asarray([r["workload"] == "W4m" and r["phase"] == "E" and r["frozen_tcp"]
                                 and r["budget_s"] == budget for r in rows]) & (folds == val)
            ids = np.flatnonzero(source)
            threshold, source_ber = source_workpoint(all_score[ids], labels[ids], visit_weights(rows, ids))
            workpoints.append(dict(fold=fold, budget_s=budget, threshold=threshold,
                                   original_threshold=model["threshold"], source_ber=source_ber,
                                   source_windows=len(ids)))
            target = (folds == fold) & np.asarray([r["task"] == "fixed" and r["budget_s"] == budget
                                                  for r in rows])
            take = np.flatnonzero(target)
            scores.append(predict_frame(rows, take, all_score[take], threshold, "source_budget_cut",
                                        "budget_workpoint", "W4m_E10"))
            scores.append(predict_frame(rows, take, all_score[take], model["threshold"], "original_cut",
                                        "budget_workpoint", "W4m_E10"))
        take = np.flatnonzero((folds == fold) & np.asarray([r["task"] == "natural" for r in rows]))
        if len(take):
            scores.append(predict_frame(rows, take, all_score[take], model["threshold"],
                                        "original_cut", "natural_transfer", "W4m_E10"))
    pred = pd.concat(scores, ignore_index=True)
    summary, carriers = tables(pred, coverage, {"budget_workpoint": "original_cut"})
    summary.to_csv(args.output / "metrics.csv", index=False)
    carriers.to_csv(args.output / "by-carrier.csv", index=False)
    pd.DataFrame(workpoints).to_csv(args.output / "workpoints.csv", index=False)
    pred.to_csv(args.output / "predictions.csv.gz", index=False)
    return dict(input_windows_sha256=hashes, model_sha256=file_digest(args.models))


def profile(args):
    baseline = {r["fold"]: dict(r, representation="raw") for r in read_json(args.original)}
    variants = {"T0": baseline, "T4_rate": chosen_models(args.models)}
    approved = {r["attempt_id"]: r for r in cohort(args.root)}
    case_files = [p / "windows.jsonl.gz" for p in args.data]
    observed = [r for r in records(case_files[0]) if r["scorable"] and r["transport"] == "tcp"
                and r["workload"] == "W4m"
                and ((r["task"] == "regression" and r["budget_s"] == 10)
                     or (r["task"] == "fixed" and r["budget_s"] in {1, 2, 5}))]
    scores = pd.read_csv(args.predictions, float_precision="round_trip")
    known = scores[scores["method"].isin(variants)].set_index(["method", "sample_id"])["score"]
    rng = np.random.default_rng(13)
    captured, result = {}, []
    for budget in (1, 2, 5, 10):
        pool = [r for r in observed if r["budget_s"] == budget]
        selected = [pool[i] for i in rng.choice(len(pool), size=args.windows, replace=False)]
        inputs = []
        for row in selected:
            attempt = row["attempt"]
            if attempt not in captured:
                raw = guarded(Path(approved[attempt]["raw_directory"]))
                receipt, pcap = guarded(raw / "result.json"), guarded(raw / "client_outer.pcap")
                if file_digest(receipt) != row["capture_receipt_sha256"] or file_digest(pcap) != row["sha256"]:
                    raise ValueError("Profiling inputs differ from the registered capture")
                meta = read_json(receipt)
                port = int(meta["capture_filters"]["client_outer"].rsplit(" ", 1)[1])
                captured[attempt] = endpoint_packets(read_packets(pcap, "tcp"), meta["local_endpoint"],
                                                     port, meta["proxy_ip"])
            outer = captured[attempt]
            start = outer[0][0].time + round(row["start_s"] * NS)
            end = outer[0][0].time + round(row["usable_end_s"] * NS)
            events = window_payload(outer, start, end)
            if len(events) != row["events"]:
                raise ValueError("The profiling window differs from its registered event view")
            inputs.append((row, events))
        for method, by_fold in variants.items():
            predicts = {fold: predictor(model["parameters"]) for fold, model in by_fold.items()}
            for row, events in inputs[:3]:
                model = by_fold[row["fold"]]
                local_features(events, budget * NS, "tcp", model["representation"])
            pair, largest_error = [], 0.
            for _ in range(3):
                for row, events in inputs:
                    model = by_fold[row["fold"]]
                    a = perf_counter_ns()
                    matrix, context = local_features(events, budget * NS, "tcp", model["representation"])
                    b = perf_counter_ns()
                    score = float(predicts[row["fold"]](matrix, context)["score"][0])
                    c = perf_counter_ns()
                    pair.append((b - a, c - b, c - a))
                    largest_error = max(largest_error, abs(score - known.loc[(method, row["sample_id"])]))
            if largest_error > 1e-9:
                raise ValueError("The inference entry point does not recover its experiment scores")
            tracemalloc.start()
            for row, events in inputs:
                model = by_fold[row["fold"]]
                matrix, context = local_features(events, budget * NS, "tcp", model["representation"])
                predicts[row["fold"]](matrix, context)
            _, allocated = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            p50, p95 = np.quantile(np.asarray(pair) / 1e6, [.5, .95], axis=0)
            size = [len(json.dumps({"parameters": model["parameters"], "threshold": model["threshold"]},
                                   separators=(",", ":")).encode()) for model in by_fold.values()]
            entry = dict(method=method, budget_s=budget, windows=len(inputs), repeats=3, model_bytes=int(np.median(size)),
                         peak_python_trace_bytes=allocated, max_logit_difference=largest_error)
            for i, name in enumerate(("features", "inference", "cpu_total")):
                entry[name + "_p50_ms"], entry[name + "_p95_ms"] = p50[i], p95[i]
            result.append(entry)
    pd.DataFrame(result).to_csv(args.output / "efficiency.csv", index=False)
    return dict(sample_seed=13, event_windows_per_budget=args.windows, profiles=len(result),
                timing_scope="single-window features and prediction from decoded events; PCAP load and wait excluded",
                model_sha256=file_digest(args.models), original_model_sha256=file_digest(args.original))


def cohort_counts(args):
    table, durations, hashes = [], [], {}
    for folder in args.data:
        receipt = read_json(folder / "coverage.json")
        for name, expected in receipt["files"].items():
            if file_digest(folder / name) != expected:
                raise ValueError("The observation or visit roster differs from its extraction")
        workload = receipt["workload"]
        hashes[workload] = receipt["files"]
        visits = pd.DataFrame(records(folder / "visits.jsonl.gz"))
        rows = pd.DataFrame({k: row[k] for k in ("task", "phase", "budget_s", "condition", "transport",
                                                "carrier", "scorable", "events", "target_state", "window_state")}
                            for row in records(folder / "windows.jsonl.gz") if row["task"] in {"fixed", "natural"})
        for (transport, carrier, condition), group in visits.groupby(["transport", "carrier", "condition"]):
            if workload != "W4m":
                time = group["natural_duration_s"].dropna()
                within = time[time <= 10.]
                term = group["termination"].value_counts().to_dict()
                entry = dict(workload=workload, transport=transport, carrier=carrier, condition=condition,
                             visits=len(group), verified_start=(group["preflight"] == "measured").sum(),
                             verified_natural=len(time), natural_le_1=(time <= 1).sum(),
                             natural_le_2=(time <= 2).sum(), natural_le_5=(time <= 5).sum(),
                             natural_le_10=len(within), open_at_teardown=term.get("unclosed_before_teardown", 0),
                             reset_or_later_payload=term.get("reset_or_later_payload", 0))
                for q in (0.1, 0.5, 0.9):
                    entry[f"natural_le_10_p{int(q * 100)}_s"] = within.quantile(q)
                durations.append(entry)
        roster = Counter(zip(visits["transport"], visits["carrier"], visits["condition"]))
        keys = ("task", "phase", "budget_s", "transport", "carrier", "condition")
        for cell, group in rows.groupby(list(keys)):
            task, phase, budget, transport, carrier, condition = cell
            n = roster[transport, carrier, condition] if task == "fixed" else len(group)
            reference = group[group["scorable"]]["events"]
            states = group["window_state"]
            table.append(dict(zip(keys, cell, strict=True), workload=workload, total_candidates=n,
                              with_verified_start=len(group), scored=len(reference), coverage=len(reference) / n,
                              no_payload=(group["events"] == 0).sum(),
                              capture_truncated=(states == "capture_truncated").sum(),
                              natural_complete=(states == "natural_complete").sum(),
                              activity_unresolved=((group["target_state"] == "unresolved")
                                                   & (group["events"] > 0) & (states != "capture_truncated")).sum(),
                              activity_absent=(group["target_state"] == "top_inactive").sum(),
                              events_p10=reference.quantile(.1), events_p50=reference.quantile(.5),
                              events_p90=reference.quantile(.9)))
    pd.DataFrame(table).to_csv(args.output / "coverage-by-cohort.csv", index=False)
    pd.DataFrame(durations).to_csv(args.output / "natural-duration-by-carrier.csv", index=False)
    return dict(input_windows_sha256=hashes)


def clustered_auc_difference(left, right):
    left, right = (frame.sort_values("sample_id") for frame in (left, right))
    sites = sorted(left["site"].unique())
    site_index = {site: k for k, site in enumerate(sites)}
    rng = np.random.default_rng(13)
    draws = rng.integers(len(sites), size=(2000, len(sites)))
    counts = np.zeros_like(draws)
    np.add.at(counts, (np.arange(len(draws))[:, None], draws), 1)
    delta = np.zeros((len(sites), len(sites)))
    mass = delta.copy()
    for fold in sorted(left["fold"].unique()):
        a, b = (frame[frame["fold"] == fold] for frame in (left, right))
        pos, neg = a["label"].to_numpy() == 1, a["label"].to_numpy() == 0
        site = a["site"].map(site_index).to_numpy()
        k = site[pos, None], site[None, neg]

        def wins(frame):
            x = frame["score"].to_numpy()
            gap = x[pos, None] - x[None, neg]
            return (gap > 0) + .5 * (gap == 0)

        np.add.at(delta, k, wins(b) - wins(a))
        np.add.at(mass, k, 1.)
    denom = np.sum((counts @ mass) * counts, axis=1)
    numer = np.sum((counts @ delta) * counts, axis=1)
    interval = np.quantile(numer[denom > 0] / denom[denom > 0], [.025, .975])
    return {"auroc_delta_low": float(interval[0]), "auroc_delta_high": float(interval[1])}


def primary_contrasts(args):
    new = pd.read_csv(args.predictions, float_precision="round_trip").query("experiment == 'original_regression'")
    base = pd.read_csv(args.original, float_precision="round_trip").query("method in ['yatc', 'netmamba']")
    new = new.assign(sample_id=new.attempt + "/" + new.phase, comparison="same_w4m_10s")
    base = base.assign(start_s=base.phase.map({"E": 0, "M": 30, "L": 50}), comparison="same_w4m_10s")
    records_out, hashes = [], {}

    def compare(a, b, case):
        keys = ["sample_id", "site", "fold", "label"]
        if not a[keys].sort_values("sample_id").reset_index(drop=True).equals(
            b[keys].sort_values("sample_id").reset_index(drop=True)
        ):
            raise ValueError("A key contrast has different evaluated observation identities")
        measures = {k: v for k, v in describe(b).items() if k in {"ber", "macro_f1", "auroc", "fpr", "recall"}}
        reference = describe(a)
        values = {f"{k}_delta": v - reference[k] for k, v in measures.items()}
        return dict(case=case, candidate=b["method"].iat[0], baseline=a["method"].iat[0],
                    windows=len(a), sites=a["site"].nunique(), **values,
                    **cluster_delta(a, b), **clustered_auc_difference(a, b))

    for phase in ("M", "L"):
        candidate = new[(new["phase"] == phase) & (new["method"] == "T4_rate")]
        for baseline in ("T0", "yatc", "netmamba"):
            select = new if baseline == "T0" else base
            records_out.append(compare(select[(select["phase"] == phase) & (select["method"] == baseline)],
                                       candidate, f"10s_{phase}"))
    records_out.append(compare(new.query("phase == 'L' and carrier == 'ss' and method == 'T0'"),
                               new.query("phase == 'L' and carrier == 'ss' and method == 'T4_rate'"), "10s_SS_L"))
    for source in args.data:
        path = source / "predictions.csv.gz"
        frame = canonical_comparison(pd.read_csv(path, float_precision="round_trip"))
        hashes[source.parent.name] = file_digest(path)
        for phase in ("M", "L", "A13", "A24", "A43"):
            target = frame[frame["phase"] == phase]
            records_out.append(compare(target[target["method"] == "lr13"], target[target["method"] == "torclue"],
                                       f"{source.parent.name}_{phase}"))
    pd.DataFrame(records_out).to_csv(args.output / "paired-key-deltas.csv", index=False)
    new.to_csv(args.output / "regression-predictions.csv.gz", index=False)
    return dict(original_predictions_sha256=file_digest(args.original),
                refinement_predictions_sha256=file_digest(args.predictions),
                short_predictions_sha256=hashes, bootstrap_draws=2000, bootstrap_seed=13)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("workpoints", "profile", "coverage", "contrasts"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--models", type=Path)
    parser.add_argument("--data", required=True, type=Path, nargs="+")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--windows", type=int, default=64)
    args = parser.parse_args()
    args.output.mkdir()
    start = utc_now()
    details = {"workpoints": check_workpoints, "profile": profile, "coverage": cohort_counts,
               "contrasts": primary_contrasts}[args.mode](args)
    write_json(args.output / "receipt.json", dict(
        mode=args.mode, started_utc=start, finished_utc=utc_now(), **details,
        files_sha256={p.name: file_digest(p) for p in sorted(args.output.iterdir())},
    ))


if __name__ == "__main__":
    main()
