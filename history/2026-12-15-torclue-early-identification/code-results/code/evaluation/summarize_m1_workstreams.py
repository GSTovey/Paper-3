"""Summarize the frozen matrix without dropping failed source selections."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path

import numpy as np

from paper3_frozen_checkpoint import FrozenDevelopment
from paper3_m0_prime_data import read_json, rows, sha256, write_json, write_rows
from paper3_m1_threshold_audit import evaluation_layer
from run_m0_prime import arrange_tests
from run_m1_protocol import write_csv


REPETITIONS = 300
SEED = 42


def cluster(record, tasks):
    task = tasks.get(record.get("attempt_uid"), record)
    if task["workload_type"] == "C4":
        return "session", task.get("session_id_steady") or task["task_uid"]
    if task["target_stratum"] == "fixed":
        return "task", task.get("pair_key") or task["task_uid"]
    return "site", task["registered_domain"]


class PairedBootstrap:
    def __init__(self, data):
        groups = defaultdict(set)
        for task in data.tasks.values():
            kind, key = cluster(task, data.tasks)
            groups[kind].add(key)
        rng = np.random.default_rng(SEED)
        self.index, blocks, offset = {}, [], 0
        for kind, keys in sorted(groups.items()):
            keys = sorted(keys)
            self.index.update({(kind, key): offset + i for i, key in enumerate(keys)})
            blocks.append(rng.multinomial(len(keys), np.full(len(keys), 1 / len(keys)),
                                         size=REPETITIONS).astype(np.int16))
            offset += len(keys)
        self.weights = np.concatenate(blocks, axis=1)
        self.tasks = data.tasks

    def statistics(self, records, scores, threshold):
        top = np.asarray([r["condition"] == "top" for r in records])
        alert = np.isfinite(scores) & (scores >= threshold)
        identifiers = np.asarray([self.index[cluster(r, self.tasks)] for r in records])
        unique, inverse = np.unique(identifiers, return_inverse=True)
        counts = np.stack([np.bincount(inverse, weights=values, minlength=len(unique))
                           for values in (alert & ~top, ~top, alert & top, top)], axis=1)
        totals = counts.sum(axis=0)
        samples = self.weights[:, unique] @ counts
        point = np.divide(totals[[0, 2]], totals[[1, 3]],
                          out=np.full(2, np.nan), where=totals[[1, 3]] > 0)
        boot = np.divide(samples[:, [0, 2]], samples[:, [1, 3]],
                         out=np.full((REPETITIONS, 2), np.nan), where=samples[:, [1, 3]] > 0)
        return point, boot


def equal_fpr_cutoff(records, baseline, candidate, candidate_threshold):
    pure = np.asarray([r["condition"] == "pure" for r in records])
    allowed = int((pure & np.isfinite(candidate) & (candidate >= candidate_threshold)).sum())
    values = np.sort(baseline[pure & np.isfinite(baseline)])[::-1]
    if not len(values) or allowed >= len(values):
        return -np.inf
    return float(np.nextafter(values[allowed], np.inf))


def mean(values, axis=None):
    values = np.asarray(values, dtype=float)
    count = np.isfinite(values).sum(axis=axis)
    return np.divide(np.nansum(values, axis=axis), count,
                     out=np.full(np.shape(count), np.nan), where=count > 0)


def interval(values):
    values = np.asarray(values)
    finite = values[np.isfinite(values)]
    return np.quantile(finite, [.025, .975]).tolist() if len(finite) else [None, None]


def json_ready(value):
    if isinstance(value, dict):
        return {key: json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_ready(item) for item in value]
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def tail_never_decreased(values):
    return len(values) == 12 and all(right >= left for left, right in zip(values, values[1:]))


def comparisons(data, run, phases):
    bootstrap = PairedBootstrap(data)
    accum = defaultdict(list)
    pairs = [("M1", "C0"), ("M1", "C1"), ("C1", "C0")]
    if "relative" in phases:
        pairs += [("M1-rel", "C0"), ("M1-rel", "C1"), ("M1-rel", "M1")]
    for number, (context, plan) in enumerate(data.plan.items(), 1):
        _, _, _, tests = data.split(context)
        saved = {}
        for phase in phases:
            path = run / phase / context
            if read_json(path / "complete.json")["status"] != "complete":
                raise ValueError(f"Unfinished context: {phase}/{context}")
            with np.load(path / "scores.npz") as arrays:
                for field in arrays.files:
                    if field not in saved:
                        saved[field] = arrays[field].copy()
        indices = saved["index"].tolist()
        position = {index: i for i, index in enumerate(indices)}
        for stratum, tasks, groups in arrange_tests(tests, data.tasks, data.flows_by_attempt):
            if stratum["carrier_id"] == "ALL":
                continue
            layer = evaluation_layer(plan["axis"], stratum["cohort"])
            for unit in ("flow", "visit"):
                if unit == "flow":
                    ids = [i for group in groups for i in group]
                    records = [data.flows[i] for i in ids]
                    positions = [position[i] for i in ids]
                else:
                    records = tasks
                if not records:
                    continue
                for seed in data.protocol["training_seeds"]:
                    scores, thresholds = {}, {}
                    for method in ("C0", "C1", "M1", "M1-rel"):
                        field = f"{method}:{seed}"
                        if field not in saved:
                            continue
                        values = saved[field].astype(float)
                        if unit == "flow":
                            values = values[positions]
                        else:
                            per_task = [values[[position[i] for i in group]] for group in groups]
                            values = np.asarray([v[np.isfinite(v)].max() if np.isfinite(v).any()
                                                 else np.nan for v in per_task])
                        scores[method] = values
                        thresholds[method] = float(saved[f"{method}:{seed}:full_source"])
                    stats = {m: bootstrap.statistics(records, v, thresholds[m]) for m, v in scores.items()}
                    environment = (plan["axis"], plan["heldout"], stratum["cohort"],
                                   stratum["workload"], stratum["variant"], stratum["carrier_id"])
                    for left, right in pairs:
                        if left not in stats or right not in stats:
                            continue
                        left_point, left_boot = stats[left]
                        right_point, right_boot = stats[right]
                        matched_point, matched_boot = np.full(2, np.nan), np.full((REPETITIONS, 2), np.nan)
                        if right == "C0":
                            cutoff = equal_fpr_cutoff(records, scores[right], scores[left], thresholds[left])
                            matched_point, matched_boot = bootstrap.statistics(records, scores[right], cutoff)
                        key = (left, right, layer, unit, plan["direction"], environment)
                        accum[key].append((left_point, right_point, left_boot, right_boot,
                                           matched_point, matched_boot))
        print("G1_SUMMARY_CONTEXT", number, len(data.plan), context, flush=True)
    environment_rows, grouped = [], defaultdict(list)
    for key, specs in sorted(accum.items()):
        left, right, layer, unit, direction, environment = key
        lp, rp = mean([s[0] for s in specs], 0), mean([s[1] for s in specs], 0)
        lb, rb = mean([s[2] for s in specs], 0), mean([s[3] for s in specs], 0)
        mp, mb = mean([s[4] for s in specs], 0), mean([s[5] for s in specs], 0)
        grouped[key[:5]].append((lp, rp, lb, rb, mp, mb))
        environment_rows.append(dict(method=left, comparator=right, layer=layer, unit=unit,
                                     direction=direction, axis=environment[0], heldout=environment[1],
                                     cohort=environment[2], workload=environment[3], variant=environment[4],
                                     carrier_id=environment[5], paired_specifications=len(specs),
                                     method_fpr=lp[0], comparator_fpr=rp[0], method_recall=lp[1],
                                     comparator_recall=rp[1], fpr_delta=lp[0] - rp[0],
                                     recall_delta=lp[1] - rp[1], side_effect_over_one_pp=bool(
                                         layer == "side_effect" and lp[0] - rp[0] > .01)))
    results = []
    for key, cells in sorted(grouped.items()):
        left, right, layer, unit, direction = key
        lp, rp = np.asarray([c[0] for c in cells]), np.asarray([c[1] for c in cells])
        lb, rb = np.asarray([c[2] for c in cells]), np.asarray([c[3] for c in cells])
        mp, mb = np.asarray([c[4] for c in cells]), np.asarray([c[5] for c in cells])
        fpr = float(mean(lp[:, 0] - rp[:, 0]))
        recall = float(mean(lp[:, 1] - rp[:, 1]))
        worst = float(np.nanmax(lp[:, 0]) - np.nanmax(rp[:, 0]))
        fci = interval(mean(lb[:, :, 0] - rb[:, :, 0], 0))
        rci = interval(mean(lb[:, :, 1] - rb[:, :, 1], 0))
        wci = interval(np.nanmax(lb[:, :, 0], axis=0) - np.nanmax(rb[:, :, 0], axis=0))
        equal_delta = float(mean(lp[:, 1] - mp[:, 1])) if right == "C0" else None
        required = [c for c, p in data.plan.items() if
                    (layer == "A" and p["axis"] in {"site", "carrier"}) or
                    (layer == "B" and p["axis"] == "load") or
                    (layer == "target_transfer" and p["axis"] == "w4_transfer") or
                    (layer in {"side_effect", "additional"} and p["axis"] in {"site", "carrier"})]
        required = [c for c in required if data.plan[c]["direction"] == direction]
        phase = "relative" if left == "M1-rel" else "primary"
        missing = [c for c in required if left != "C0" and not
                   (run / phase / c / left / "selected.json").is_file()]
        criteria = dict(worst_environment_improves=wci[1] is not None and wci[1] < 0,
                        macro_fpr_noninferior=fci[1] is not None and fci[1] <= .005,
                        macro_recall_noninferior=rci[0] is not None and rci[0] >= -.02,
                        equal_fpr_recall_noninferior=equal_delta is not None and equal_delta >= 0)
        record = dict(method=left, comparator=right, layer=layer, unit=unit, direction=direction,
                      paired_environment_strata=len(cells), macro_fpr=float(mean(lp[:, 0])),
                      comparator_macro_fpr=float(mean(rp[:, 0])), worst_fpr=float(np.nanmax(lp[:, 0])),
                      comparator_worst_fpr=float(np.nanmax(rp[:, 0])), macro_recall=float(mean(lp[:, 1])),
                      comparator_macro_recall=float(mean(rp[:, 1])), fpr_delta=fpr,
                      fpr_delta_low=fci[0], fpr_delta_high=fci[1], recall_delta=recall,
                      recall_delta_low=rci[0], recall_delta_high=rci[1], worst_fpr_delta=worst,
                      worst_fpr_delta_low=wci[0], worst_fpr_delta_high=wci[1],
                      equal_fpr_recall_delta=equal_delta,
                      equal_fpr_recall_delta_interval=interval(mean(lb[:, :, 1] - mb[:, :, 1], 0))
                          if right == "C0" else None,
                      required_contexts=len(required), missing_eligible_contexts=missing,
                      paired_subset_four_criteria=criteria,
                      layer_success=bool(right == "C0" and not missing and all(criteria.values())))
        if layer == "A":
            worst_fpr = record["worst_fpr"]
            record["deployment_label"] = ("deployment_candidate" if worst_fpr <= .02 else
                                           "m1_intermediate" if worst_fpr <= .05 else "m1_high_risk")
        results.append(record)
    return results, environment_rows


def summarize(data, run, phases, final):
    for context, digest in read_json(run / "recovery_protocol.json")["completed_context_sha256"].items():
        if sha256(run / "primary" / context / "complete.json") != digest:
            raise ValueError("A previously completed context was modified")
    results, environments = comparisons(data, run, phases)
    results, environments = json_ready(results), json_ready(environments)
    tag = "" if final else "-primary"
    write_csv(run / f"comparison{tag}.csv", [dict(r, missing_eligible_contexts=json.dumps(r["missing_eligible_contexts"]),
                                                paired_subset_four_criteria=json.dumps(r["paired_subset_four_criteria"]))
                                           for r in results])
    write_csv(run / f"environment_comparison{tag}.csv", environments)
    selections, trace, counts = [], [], defaultdict(lambda: defaultdict(int))
    non_decreasing_tail_trials = []
    metrics = []
    for phase in phases:
        for context in data.plan:
            path = run / phase / context
            methods = ("M1-rel",) if phase == "relative" else ("M1", "C1")
            for method in methods:
                record = read_json(path / method / "selection.json")
                counts[method][record["status"]] += 1
                selections.append(dict(phase=phase, context=context, method=method, **record))
                for fit_path in (path / method).glob("lambda-*/seed-*/fit.json"):
                    fit = read_json(fit_path)
                    history = fit["history"]
                    tails = [h["mean_maximum_tail"] for h in history if h["mean_maximum_tail"] is not None]
                    never_decreased = tail_never_decreased(tails)
                    if never_decreased:
                        non_decreasing_tail_trials.append(dict(phase=phase, context=context, method=method,
                                                              seed=fit["seed"], weight=fit["weight"]))
                    for epoch in history:
                        trace.append(dict(phase=phase, context=context, method=method,
                                          seed=fit["seed"], weight=fit["weight"],
                                          tail_did_not_decline=never_decreased, **epoch))
            if final:
                metrics.extend(r for r in rows(path / "metrics.jsonl")
                               if phase == "primary" or r["method"] != "C0")
    if final:
        write_csv(run / "metrics.csv", metrics)
        write_rows(run / "selection_log.jsonl", selections)
        write_rows(run / "tail_trace.jsonl", trace)
    summary = dict(status="complete", completed_at=datetime.now(timezone.utc).isoformat(),
                   run_id=run.name, remote_root=str(run), phases=phases, contexts_per_phase=144,
                   snapshot_sha256=data.protocol["snapshot_sha256"], split_plan_sha256=data.protocol["split_plan_sha256"],
                   seeds=[42, 43, 44], bootstrap_repetitions=REPETITIONS, bootstrap_seed=SEED,
                   clustering="Shared site/task/session cluster draws across methods, folds and seeds; model specifications are not independent samples.",
                   aggregation="Mean model specifications within environment strata, then equal-weight mean strata; worst is maximum stratum FPR.",
                   equal_fpr="Evaluation-only conservative C0 cutoff with FP no greater than candidate FP in each paired stratum; fixed cutoffs during cluster resampling.",
                   no_eligible_policy="Retain every stopped/failed selection. Subset comparisons are explicit; an incomplete required layer cannot pass.",
                   non_decreasing_tail_trials=non_decreasing_tail_trials,
                   tail_monitored_quantity="Epoch mean of sampled max-environment raw-logit tail. The M1-rel relative contrast was not logged separately.",
                   selections={m: dict(v) for m, v in counts.items()}, comparisons=results,
                   source_sha256=sha256(Path(__file__)), sealed_inputs_used=False)
    write_json(run / f"summary{tag}.json", summary)
    if final:
        lines = ["# G1 M1 与 C1、M1-rel 实测交接", "",
                 f"运行 `{run.name}`；两个阶段各处理 144 个上下文。", "",
                 "未选出候选的上下文保留在选择记录中；配对子集结果不能代表完整矩阵。", ""]
        for method, values in counts.items():
            lines.append(f"- {method}: {dict(values)}")
        lines.append(f"- 12 轮内原始 max-T 轨迹始终未下降：{len(non_decreasing_tail_trials)} 项，逐项见 summary.json。")
        for r in results:
            if r["comparator"] == "C0" and r["unit"] == "flow" and r["layer"] in {"A", "B"}:
                lines.append(f"- {r['method']} {r['layer']}/{r['direction']}: success={r['layer_success']}; "
                             f"macro FPR={r['macro_fpr']:.4%}; recall={r['macro_recall']:.4%}; "
                             f"missing={len(r['missing_eligible_contexts'])}")
        (run / "handoff.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        products = ("metrics.csv", "comparison.csv", "environment_comparison.csv", "selection_log.jsonl",
                    "tail_trace.jsonl", "summary.json", "handoff.md")
        write_json(run / "complete.json", dict(status="complete", completed_at=summary["completed_at"],
                   contexts_per_phase=144, phases=phases,
                   outputs_sha256={name: sha256(run / name) for name in products}, sealed_inputs_used=False))
    print("G1_SUMMARY_COMPLETE", phases, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--final", action="store_true")
    args = parser.parse_args()
    summarize(FrozenDevelopment(args.base), args.run,
              ["primary", "relative"] if args.final else ["primary"], args.final)
