"""Evaluate C4 mid-session alerts with any frozen development checkpoint."""

import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
import gzip
import itertools
import json
from pathlib import Path

import numpy as np
import torch

import paper3_frozen_checkpoint
import run_m0_baselines as m0
from paper3_frozen_checkpoint import COORDINATES, FrozenDevelopment, replay_cpu
from paper3_m0_prime_data import read_json, rows, sha256, write_json
from run_m0_prime import score_metrics
from run_m1_protocol import write_csv


STARTS = (2, 4, 7, 10)
BUDGETS = (16, 32, 64, 128, 256)
HORIZONS = (5, 10, 30, 60, 120)
OFFSET = 32


def prepare_c4(data):
    event_index = {row["path"]: row for row in rows(data.snapshot / "event_index.jsonl")}
    session_tasks = [task for task in data.tasks.values() if task["workload_type"] == "C4"]
    if len({task["session_id_steady"] for task in session_tasks}) != len(session_tasks):
        raise ValueError("C4 session identities are not unique")
    flow_ids = [index for task in session_tasks for index in data.flows_by_attempt[task["attempt_uid"]]]
    positions = {index: position for position, index in enumerate(flow_ids)}
    inputs = {}
    for visit in STARTS:
        shape = (len(flow_ids), 2, 256)
        inputs[visit] = (np.zeros((*shape, 5), np.float32), np.zeros(shape[:2], np.int32),
                         np.zeros(shape, np.float64), np.zeros(shape, np.int64),
                         np.zeros(shape[:2], np.int32), {})
    for task in session_tasks:
        indices = data.flows_by_attempt[task["attempt_uid"]]
        result_path = Path(task["raw_directory"]) / "result.json"
        if result_path.is_symlink():
            raise ValueError("Unexpected C4 metadata link")
        result = read_json(result_path)
        if (result["attempt_id"] != task["attempt_id"]
                or result["session_id_steady"] != task["session_id_steady"]):
            raise ValueError("C4 registration mismatch")
        visit_times = {row.get("visit_index_in_session", row.get("visit_index")): row.get("start_epoch")
                       for row in (result.get("http") or {}).get("visits", [])}
        events = defaultdict(list)
        if indices:
            paths = {data.flows[index]["event_path"] for index in indices}
            path, = paths
            if sha256(Path(path)) != event_index[path]["sha256"]:
                raise ValueError("C4 event hash mismatch")
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                for line in handle:
                    event = json.loads(line)
                    events[(event["candidate_id"], event["direction"])].append(event)
        end = task.get("observer_end_epoch")
        bootstrapped = task["phases"].get("tor_bootstrapped")
        for visit, (features, lengths, times, byte_counts, available, starts) in inputs.items():
            start = visit_times.get(visit - 1)
            if (start is None or end is None or start > end
                    or (task["condition"] == "top" and (bootstrapped is None or start < bootstrapped))):
                start = None
            if visit == 7 and start != task.get("observer_start_epoch"):
                raise ValueError("C4 seventh start differs from the frozen snapshot")
            starts[task["attempt_uid"]] = start
            if start is None:
                continue
            for index in indices:
                candidate = data.flows[index]["candidate_id"]
                position = positions[index]
                for direction, coordinate in COORDINATES.items():
                    seen = [ev for ev in events[(candidate, direction)]
                            if start <= ev["capture_timestamp"] <= end]
                    available[position, coordinate] = len(seen)
                    chosen = seen[OFFSET:OFFSET + 256]
                    length = len(chosen)
                    if not length:
                        continue
                    stamps = np.asarray([ev["capture_timestamp"] for ev in chosen])
                    iat = np.diff(stamps, prepend=stamps[0])
                    if (iat < 0).any():
                        raise ValueError("Nonmonotonic C4 capture")
                    lengths[position, coordinate] = length
                    times[position, coordinate, :length] = stamps - start
                    byte_counts[position, coordinate, :length] = np.cumsum(
                        [ev["frame_length"] for ev in seen[:OFFSET + length]])[OFFSET:]
                    features[position, coordinate, :length, :2] = np.log1p(
                        [(ev["frame_length"], ev["payload_length"]) for ev in chosen])
                    features[position, coordinate, :length, 2] = np.log1p(iat * 1000)
                    features[position, coordinate, :length, 3:] = [
                        (bool(ev.get("fin_seen")), bool(ev.get("rst_seen"))) for ev in chosen]
    return session_tasks, flow_ids, positions, inputs


def source_thresholds(data, bundle, model, indices, coordinate):
    pure = np.asarray([index for index in indices if data.flows[index]["condition"] == "pure"], dtype=np.int64)
    traces = replay_cpu(bundle, model, data.features[pure, coordinate], data.lengths[pure, coordinate])
    return {budget: m0.threshold([float(trace[:budget].max()) for trace in traces.values()]) for budget in BUDGETS}


def evaluate_c4(data, model, bundle, metadata, prepared, thresholds):
    session_tasks, flow_ids, positions, inputs = prepared
    coordinate = COORDINATES[metadata["direction"]]
    for visit, (features, lengths, times, byte_counts, available, starts) in inputs.items():
        traces = replay_cpu(bundle, model, features[:, coordinate], lengths[:, coordinate])
        for budget, cutoff in thresholds.items():
            maxima = np.full(len(flow_ids), np.nan)
            hits = {}
            for position, trace in traces.items():
                active = trace[:budget]
                maxima[position] = active.max()
                crossed = np.flatnonzero(active >= cutoff)
                if len(crossed):
                    event = int(crossed[0])
                    hits[position] = (float(times[position, coordinate, event]), event + 1 + OFFSET,
                                      int(byte_counts[position, coordinate, event]), event + 1)
            sessions = []
            for task in session_tasks:
                uid = task["attempt_uid"]
                selected = [positions[index] for index in data.flows_by_attempt[uid]]
                values = maxima[selected]
                scored = values[np.isfinite(values)]
                after_start = starts[uid]
                alerts = [hits[position] for position in selected if position in hits]
                delay = min(alerts) if alerts else (None, None, None, None)
                sessions.append(dict(task=task, values=float(scored.max()) if len(scored) else np.nan,
                                     available=after_start is not None, alerts=len(alerts), delay=delay,
                                     exposure=(task["observer_end_epoch"] - after_start if after_start is not None
                                               else 0)))
            for policy in ("start_reset", "continuous_accumulation"):
                # Resetting at the same start and taking the first B events yields
                # the same causal trajectory as a single running state up to B.
                config = dict(metadata, visit_start=visit, budget=budget, policy=policy, threshold=cutoff)
                for session in sessions:
                    task = session["task"]
                    delay, events, byte_count, input_events = session["delay"]
                    yield "delay", dict(config, session_id=task["session_id_steady"],
                                        carrier_id=task["carrier_id"], condition=task["condition"],
                                        observer_resolved=session["available"], alert_flows=session["alerts"],
                                        scored=bool(np.isfinite(session["values"])), delay_seconds=delay,
                                        observed_events=events, input_events=input_events, observed_bytes=byte_count,
                                        exposure_seconds=session["exposure"])
                carriers = sorted({task["carrier_id"] for task in session_tasks})
                for carrier in ["ALL", *carriers]:
                    selected = [s for s in sessions if carrier == "ALL" or s["task"]["carrier_id"] == carrier]
                    tasks = [s["task"] for s in selected]
                    session_values = np.asarray([s["values"] for s in selected])
                    metrics = score_metrics(tasks, session_values, cutoff)
                    pure = [s for s in selected if s["task"]["condition"] == "pure"]
                    hours = sum(s["exposure"] for s in pure) / 3600
                    alarms = sum(s["alerts"] for s in pure)
                    yield "metric", dict(config, workload="C4", carrier_id=carrier, unit="session", **metrics,
                                         unresolved_starts=sum(not s["available"] for s in selected),
                                         pure_observation_hours=hours, false_flow_alerts=alarms,
                                         false_alerts_per_hour=alarms / hours if hours else None)
                    for limit in HORIZONS:
                        hits_in_time = sum(s["task"]["condition"] == "top" and s["delay"][0] is not None
                                           and s["delay"][0] <= limit for s in selected)
                        positive = metrics["positive"]
                        yield "curve", dict(config, carrier_id=carrier, seconds=limit, tp=hits_in_time,
                                            positive=positive, recall=hits_in_time / positive if positive else None)
                    ids = [i for i, index in enumerate(flow_ids)
                           if carrier == "ALL" or data.flows[index]["carrier_id"] == carrier]
                    flows = [data.flows[flow_ids[i]] for i in ids]
                    ended = sum(starts[flow["attempt_uid"]] is not None
                                and flow["last_epoch"] < starts[flow["attempt_uid"]] for flow in flows)
                    too_short = sum(starts[data.flows[flow_ids[i]]["attempt_uid"]] is not None
                                    and data.flows[flow_ids[i]]["last_epoch"] >=
                                    starts[data.flows[flow_ids[i]]["attempt_uid"]]
                                    and available[i, coordinate] <= OFFSET for i in ids)
                    yield "metric", dict(config, workload="C4", carrier_id=carrier, unit="flow",
                                         **score_metrics(flows, maxima[ids], cutoff),
                                         flow_ended_before_start=ended, flow_events_at_most_offset=too_short)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--g1", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    data = FrozenDevelopment(args.base)
    args.out.mkdir()
    model_source = "M1" if args.g1 else "M0-prime"
    write_json(args.out / "protocol.json", dict(
        status="frozen", frozen_at=datetime.now(timezone.utc).isoformat(), method=model_source,
        run_id=args.out.name, base_run=args.base.name, model_run=str(args.g1 or args.base),
        snapshot_sha256=data.protocol["snapshot_sha256"], split_plan_sha256=data.protocol["split_plan_sha256"],
        source_sha256={Path(__file__).name: sha256(Path(__file__)),
                       "paper3_frozen_checkpoint.py": sha256(Path(paper3_frozen_checkpoint.__file__))},
        evaluation_pool=212, collection_session_count=473, excluded_protected=261,
        starts=list(STARTS), budgets=list(BUDGETS), source_threshold="full_source" if args.g1 else "w1_common",
        offset=32, state_policy_equivalence="same anchored causal prefix; no later reset registered",
        bootstrap_repetitions=300, bootstrap_seed=42, sealed_inputs_used=False))
    prepared = prepare_c4(data)
    if len(prepared[0]) != 212:
        raise ValueError("C4 evaluation cohort must match the frozen 212-session set")
    contexts, skipped, metrics, curves = [], [], [], []
    with gzip.open(args.out / "session_delays.csv.gz", "xt", encoding="utf-8", newline="") as delay_file:
        delayed = None
        for context, plan in data.plan.items():
            if plan["axis"] != "site":
                continue
            _, _, fit, tests = data.split(context)
            path = args.g1 / "primary" / context / "M1" / "selected.json" if args.g1 else None
            if path is not None and not path.is_file():
                skipped.append(context)
                continue
            bundle, models = data.selected(context, path)
            coordinate = COORDINATES[plan["direction"]]
            for seed, model in models.items():
                source = fit["expanded_calibration" if args.g1 else "calibration"]
                cutoffs = source_thresholds(data, bundle, model, source, coordinate)
                metadata = dict(model=model_source, context=context, seed=seed,
                                fold=plan["fold"], direction=plan["direction"])
                for kind, row in evaluate_c4(data, model, bundle, metadata, prepared, cutoffs):
                    if kind == "delay":
                        if delayed is None:
                            delayed = csv.DictWriter(delay_file, fieldnames=list(row))
                            delayed.writeheader()
                        delayed.writerow(row)
                    elif kind == "metric":
                        metrics.append(row)
                    else:
                        curves.append(row)
                for workload in ("multi_site", "ny_fixed"):
                    visits = itertools.chain(tests.get("heldout_site", []), tests.get("fixed_target", []))
                    ids = [i for uid in visits if data.tasks[uid]["workload_type"] == "W4"
                           and data.tasks[uid]["workload_variant"] == workload for i in data.flows_by_attempt[uid]]
                    if not ids:
                        continue
                    traces = replay_cpu(bundle, model, data.features[ids, coordinate], data.lengths[ids, coordinate])
                    records = [data.flows[i] for i in ids]
                    for budget, cutoff in cutoffs.items():
                        maxima = np.asarray([traces[i][:budget].max() if i in traces else np.nan
                                             for i in range(len(ids))])
                        metrics.append(dict(metadata, workload="W4", variant=workload, unit="flow",
                                            carrier_id="ALL", budget=budget, threshold=cutoff,
                                            **score_metrics(records, maxima, cutoff)))
            contexts.append(context)
            print("G3_CONTEXT_COMPLETE", context, flush=True)
    write_csv(args.out / "rq2_metrics.csv", metrics)
    write_csv(args.out / "limited_recall.csv", curves)
    main_rows = [row for row in metrics if row["workload"] == "C4" and row["unit"] == "session"
                 and row["carrier_id"] == "ALL" and row["visit_start"] == 7 and row["budget"] == 256
                 and row["policy"] == "start_reset"]
    summary = {direction: {metric: float(np.mean([row[metric] for row in main_rows
                                                  if row["direction"] == direction]))
                           for metric in ("fpr", "recall", "coverage", "false_alerts_per_hour")}
               for direction in COORDINATES if any(row["direction"] == direction for row in main_rows)}
    (args.out / "handoff.md").write_text(
        f"# G3 RQ2 {model_source}\n\n"
        "第七次访问开始、256 个事件的会话工作点按方向汇总。\n\n"
        + "\n".join(f"- {direction}: {values}" for direction, values in summary.items())
        + "\n\nC4 结项 473 个会话，冻结开发集可评估 212 个。状态都从观察起点初始化，"
        "两种策略在首 B 个输入事件上共用同一因果前缀。\n", encoding="utf-8")
    write_json(args.out / "complete.json", dict(status="complete", contexts=contexts, skipped=skipped,
                                                metrics=len(metrics), main=summary, sealed_inputs_used=False))


if __name__ == "__main__":
    main()
