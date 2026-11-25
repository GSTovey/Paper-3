"""Write the completed M0-prime metrics, summary, and measured handoff."""

from collections import Counter, defaultdict
import csv
from datetime import datetime
from itertools import chain
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

from paper3_m0_prime_data import read_json, rows, sha256, write_json


GROUP = ("axis", "heldout", "cohort", "workload", "variant", "carrier_id", "unit", "direction",
         "arm", "method", "view", "threshold_source")
METRICS = ("fpr", "recall", "fpr_scored", "recall_scored", "coverage", "auroc", "pair_win",
           "source_shape_r2_on_target")


def average(records, field):
    values = [row[field] for row in records if row.get(field) is not None]
    return mean(values) if values else None


def csv_dump(path, values, fields):
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        writer.writerows(values)


def group_summary(grouped):
    summary = []
    for key, entries in sorted(grouped.items()):
        record = dict(zip(GROUP, key))
        representative = max((row for row in entries if row.get("fpr") is not None),
                             key=lambda row: (row["fpr"], row["negative"]), default=None)
        record.update({field: average(entries, field) for field in METRICS})
        first, last = min(row["negative"] for row in entries), max(row["negative"] for row in entries)
        summary.append(dict(
            record, model_specifications=len(entries), negative_min=first, negative_max=last,
            worst_single_fp=representative["fp"] if representative else None,
            worst_single_n_pure=representative["negative"] if representative else None,
            worst_single_context=representative["context"] if representative else None,
            worst_single_seed=representative["seed"] if representative else None))
    return summary


def tail_review(grouped):
    signals = []
    for key, entries in grouped.items():
        axis, heldout, cohort, load, variant, carrier, unit, direction, arm, method, view, threshold = key
        if (axis != "load" or carrier == "ALL" or unit != "visit" or method != "bce_gru"
                or arm != "m0_prime_full" or view != "base" or threshold != "common_source"):
            continue
        per_seed = defaultdict(list)
        for row in entries:
            per_seed[row["seed"]].append(row)
        support = [min(sum(row["scored_negative"] for row in values),
                       sum(row["scored_positive"] for row in values)) for values in per_seed.values()]
        if not support or min(support) < 20:
            continue
        per_seed_fpr = [sum(row["fp"] for row in values) / sum(row["scored_negative"] for row in values)
                        for values in per_seed.values()]
        auc = average(entries, "auroc")
        pair = average(entries, "pair_win")
        ablated_key = key[:-2] + ("fixed16_no_iat_or_end_flags", threshold)
        fixed_key = key[:-2] + ("fixed16", threshold)
        fixed_auc = average(grouped[fixed_key], "auroc") if fixed_key in grouped else None
        ablated_auc = average(grouped[ablated_key], "auroc") if ablated_key in grouped else None
        direction_signal = "review"
        if min(per_seed_fpr) > .01 and auc is not None and auc >= .75 and pair is not None and pair >= .65:
            direction_signal = "tail_with_preserved_ranking"
        elif (auc is not None and auc < .65 and fixed_auc is not None and ablated_auc is not None
              and fixed_auc < .65 and ablated_auc < .65):
            direction_signal = "weak_ranking_after_shape_control"
        signals.append(dict(axis=axis, heldout=heldout, cohort=cohort, workload=load,
                            variant=variant, carrier_id=carrier, direction=direction,
                            min_scored_samples_per_class_seed=min(support), worst_seed_fpr_scored=max(per_seed_fpr),
                            min_seed_fpr_scored=min(per_seed_fpr), auroc_macro=auc, pair_win_macro=pair,
                            fixed_prefix_auc=fixed_auc, fixed_prefix_no_timing_auc=ablated_auc,
                            signal=direction_signal))
    return sorted(signals, key=lambda row: (-row["worst_seed_fpr_scored"], row["carrier_id"]))


def percent(value):
    return "N/A" if value is None else f"{value:.2%}"


def make_handoff(run, receipt, qa, summary):
    selected = [
        row for row in summary["main_comparison"] if row["axis"] == "site"
        and row["workload"] in {"W2", "W4"} and row["unit"] == "visit"
    ]
    keys = {(row["direction"], row["workload"], row["variant"]) for row in selected}
    signals = summary["direction_review_counts"]
    if signals.get("tail_with_preserved_ranking") and not signals.get("weak_ranking_after_shape_control"):
        branch = "优先做 M1 的最差环境 Pure 尾部目标；在这些负载与承载上同数据同主干检验召回。"
    elif signals.get("weak_ranking_after_shape_control") and not signals.get("tail_with_preserved_ranking"):
        branch = "优先检查局部事件表示；最差环境惩罚不直接解决已下降的排序。"
    elif signals.get("weak_ranking_after_shape_control") and signals.get("tail_with_preserved_ranking"):
        branch = "两类失效并存。分别定位排名失稳与仅源阈值失稳的环境，不统一归因。"
    else:
        branch = "未形成可自动分支的证据；先核对共同评价集上的覆盖、召回和最差环境。"
    content = [
        "# Paper#3 M0′ 实测交接", "",
        f"完成时间：{summary['completed_at']}。运行：`{run.name}`。数据快照 SHA-256：`{receipt['snapshot_sha256']}`。",
        f"完成 {summary['contexts']} 个方向×划分上下文；原始指标 {summary['metric_rows']:,} 行。M1 未训练；C6 与 S0/S1 未开封。", "",
        f"**M1 判断：** {branch}", "",
        "## 共同站点留出工作点", "",
        "下表是源 W1 阈值下访问级 FPR / Recall，在方向内按可用折和种子模型规格宏平均；整数分母见 `metrics.csv`。固定纽约目标分开。", "",
        "| 方向 | 测试负载 | W1-only | M0′ full | M0′ matched |",
        "|---|---|---|---|---|",
    ]
    for key in sorted(keys):
        records = {row["arm"]: row for row in selected
                   if (row["direction"], row["workload"], row["variant"]) == key}
        cells = []
        for arm in ("w1_only", "m0_prime_full", "m0_prime_matched"):
            row = records.get(arm, {})
            cells.append(f"{percent(row.get('fpr'))} / {percent(row.get('recall'))}")
        content.append(f"| {key[0]} | {key[1]} / {key[2]} | " + " | ".join(cells) + " |")
    content.extend(["", "## 证据入口", "",
                    "- `metrics.csv`：每个模型规格、环境、单位的 FP/N、TP/N、AUROC、配对胜率、覆盖、区间和形态控制。",
                    "- `comparison.csv`：模型规格宏平均，附最差单规格的 FP/N；折或种子重复不算独立流。",
                    "- `summary.json`：共同目标对照、最差环境、分支筛查及全部产物哈希。",
                    "- `capture_qa.json`：同地区／同站点／同承载的锚点匹配，以及 C5/C6 失败结构。RSS 只用采集质检元数据。",
                    f"- 锚点同监听匹配 {qa['anchors']['anchor_listener_match']} 个，"
                    f"同服务器配置哈希匹配 {qa['anchors']['exact_hash_anchor_matches']} 个；"
                    "未匹配部分不作为同配置证据。",
                    "- W3/W5 是 Pure 压力集，因此召回和 AUROC 为 N/A。C4 以会话聚类，缺观察起点或不可评分会话保留分母。",
                    ""])
    with (run / "handoff.md").open("x", encoding="utf-8") as handle:
        handle.write("\n".join(content))


def summarize(run):
    protocol = read_json(run / "protocol.json")
    receipt = read_json(run / "snapshot.json")
    qa = read_json(run / "capture_qa.json")
    contexts = read_json(run / "split_plan.json")
    paths = [run / "contexts" / context["context"] for context in contexts]
    if len(paths) != protocol["context_count"] or not all(
            read_json(path / "complete.json")["status"] == "complete" for path in paths):
        raise ValueError("Missing M0-prime context completion")
    raw = list(chain.from_iterable(rows(path / "metrics.jsonl") for path in paths))
    if len(raw) != sum(read_json(path / "complete.json")["metrics"] for path in paths):
        raise ValueError("Raw metric completeness check failed")
    columns = sorted({field for row in raw for field in row})
    csv_dump(run / "metrics.csv", raw, columns)
    grouped = defaultdict(list)
    for row in raw:
        grouped[tuple(row[field] for field in GROUP)].append(row)
    comparison = group_summary(grouped)
    csv_dump(run / "comparison.csv", comparison, list(comparison[0]))
    main = [row for row in comparison if row["carrier_id"] == "ALL" and row["method"] == "bce_gru"
            and row["view"] == "base" and row["threshold_source"] == "common_source"]
    env_candidates = [row for row in comparison if row["carrier_id"] != "ALL" and row["method"] == "bce_gru"
                      and row["view"] == "base" and row["threshold_source"] == "common_source"
                      and row["fpr"] is not None]
    worst = {}
    for row in env_candidates:
        key = "/".join(row[field] for field in ("axis", "heldout", "cohort", "arm", "direction", "unit"))
        if key not in worst or row["fpr"] > worst[key]["fpr"]:
            worst[key] = row
    steer = tail_review(grouped)
    summary = dict(
        status="complete", completed_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        run_id=run.name, remote_path=str(run), contexts=len(contexts), metric_rows=len(raw),
        snapshot_sha256=receipt["snapshot_sha256"], protocol_sha256=sha256(run / "protocol.json"),
        result_hashes={name: sha256(run / name) for name in ("metrics.csv", "comparison.csv", "capture_qa.json")},
        main_comparison=main, worst_environments=worst, direction_review=steer,
        direction_review_counts=dict(Counter(row["signal"] for row in steer)),
        direction_review_rule=("Exploratory steering only: frozen thresholds; >=20 scored visits per class per seed "
                               "across held-out folds; tail signal FPR >1% in each seed, AUROC >=.75 and paired "
                               "win >=.65; weak ranking AUROC <.65 also under matched 16-event views."),
        c6_s0_s1_used=False, m1_trained=False)
    write_json(run / "summary.json", summary)
    make_handoff(run, receipt, qa, summary)
    write_json(run / "complete.json", dict(status="complete", contexts=len(contexts),
                                          completed_at=summary["completed_at"],
                                          summary_sha256=sha256(run / "summary.json"),
                                          handoff_sha256=sha256(run / "handoff.md")))
    print("M0PRIME_COMPLETE", len(contexts), len(raw), flush=True)
