#!/usr/bin/env python3
"""Read-only audit of the local NestTor data and manifest resources."""

from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path("/Users/tovey/科研/NestTor_TNSM")
OUT = Path("/Users/tovey/Desktop/Paper#3/code-results/results/diagnostics/paper3-single-flow-data-feasibility-001")
PRIMARY = ROOT / "research/results/formal/confirmation_617_20260716/run/dataset/manifest.csv"
CANDIDATE = ROOT / "research/results/formal/confirmation_selection_20260716/run/candidates/candidate_flows.csv"
OBS = ROOT / "research/results/formal/controlled_617_20260720/observation_dataset_v2/confirmation_manifest.csv"


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def resource_row(name: str, path: Path, fields: list[str] | None = None, rows: int | None = None, status: str = "") -> dict[str, object]:
    exists = path.exists()
    if exists and rows is None and path.suffix == ".csv":
        try:
            _, data = read_csv(path)
            rows = len(data)
        except Exception:
            rows = None
    return {
        "resource": name,
        "path": str(path),
        "exists": exists,
        "rows": rows,
        "fields": ",".join(fields or []),
        "status": status or ("available" if exists else "missing"),
    }


def counts(rows: list[dict[str, str]], field: str, level: str) -> list[dict[str, object]]:
    c = Counter(row.get(field, "") for row in rows)
    return [{"level": level, "field": field, "value": key, "count": value} for key, value in sorted(c.items())]


def zero_fp_sample_size(alpha: float, confidence: float = 0.95) -> int:
    return math.ceil(math.log(1.0 - confidence) / math.log(1.0 - alpha))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    primary_fields, primary = read_csv(PRIMARY)
    candidate_fields, candidate = read_csv(CANDIDATE)
    obs_fields, obs = read_csv(OBS)

    resources = [
        resource_row("primary_manifest", PRIMARY, primary_fields, len(primary), "primary NestTor confirmatory manifest"),
        resource_row("candidate_manifest", CANDIDATE, candidate_fields, len(candidate), "selection-stage candidate manifest"),
        resource_row("observation_confirmation_manifest", OBS, obs_fields, len(obs), "same-flow prefix observation manifest"),
        resource_row("build_confirmatory_dataset", ROOT / "research/code/data_processing/build_confirmatory_dataset.py", status="packet extraction and manifest construction code"),
        resource_row("build_observation_length_dataset", ROOT / "research/code/data_processing/build_observation_length_dataset.py", status="offline prefix extraction code"),
        resource_row("run_observation_length", ROOT / "research/code/main_model/run_observation_length.py", status="offline prefix evaluation code"),
        resource_row("shared_feature_code", ROOT / "research/code/shared/common.py", status="feature construction code"),
        resource_row("primary_provenance", ROOT / "research/results/formal/confirmation_617_20260716/provenance.json", status="remote provenance"),
    ]
    with (OUT / "data_availability.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(resources[0]))
        writer.writeheader()
        writer.writerows(resources)

    count_rows: list[dict[str, object]] = []
    for field in ["binary_label", "background_group", "kind", "carrier", "source_dataset", "split", "confirmation_block"]:
        if field in primary_fields:
            count_rows.extend(counts(primary, field, "primary_manifest"))
    for field in ["carrier", "background_group"]:
        if field in candidate_fields:
            count_rows.extend(counts(candidate, field, "candidate_manifest"))
    for field in ["binary_label", "background_group"]:
        if field in obs_fields:
            count_rows.extend(counts(obs, field, "observation_confirmation_manifest"))
    with (OUT / "class_group_counts.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["level", "field", "value", "count"])
        writer.writeheader()
        writer.writerows(count_rows)

    flow_counts = Counter(row["flow_id"] for row in primary)
    duplicated = {
        flow_id: [
            {key: row.get(key, "") for key in ["sample_id", "binary_label", "background_group", "carrier", "capture_id", "domain_group", "pcap_path"]}
            for row in primary
            if row["flow_id"] == flow_id
        ]
        for flow_id, count in flow_counts.items()
        if count > 1
    }
    (OUT / "duplicate_flow_id_audit.json").write_text(json.dumps(duplicated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    pcap_paths = sorted({row["pcap_path"] for row in primary})
    (OUT / "nesttor_pcap_paths.txt").write_text("\n".join(pcap_paths) + "\n", encoding="utf-8")

    alphas = [0.1, 0.05, 0.01, 0.005, 0.001, 0.0005, 0.0001]
    available_negative = sum(row["background_group"] == "pure_proxy" for row in primary)
    fpr = {
        "confidence": 0.95,
        "zero_false_alarm_upper_bound_formula": "1 - confidence^(1/n)",
        "available_primary_pure_proxy_rows": available_negative,
        "available_primary_positive_rows": sum(row["background_group"] == "positive" for row in primary),
        "zero_false_alarm_upper_bound_at_available_negative_n": 1.0 - (1.0 - 0.95) ** (1.0 / available_negative),
        "required_independent_negative_samples_for_zero_false_alarm": {
            str(alpha): zero_fp_sample_size(alpha) for alpha in alphas
        },
        "note": "Counts are available manifest rows. Independent session/capture correlation must be checked before using them as effective sample size.",
    }
    (OUT / "fpr_sample_size.json").write_text(json.dumps(fpr, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    decision = """# 下一步决策建议

## NestTor

路线 A 目前具备继续核验的基础。主 manifest 有每条记录的 `flow_id`、`pcap_path`、`binary_label`、`background_group`、`carrier`、`capture_id`、`domain_group`、`pcap_sha256` 和划分字段。NestTor 的观测长度 manifest 复用相同的流级记录，说明离线前缀数据由单流样本生成。

当前仍需在记录的远程服务器上核对全部唯一 PCAP 路径、包级时间戳、四元组/五元组过滤和流边界。manifest 没有显式 session 或 campaign 字段，`capture_id` 与 `domain_group` 可以作为现有分组字段，但不能直接等价为 session/campaign。

## TorVerse

路线 B 暂不作为主路线。此前 SS 全量 240 对的 PCAP 审计证明窗口通常包含多个 TCP tuple，标签绑定到 bag/window，当前记录没有可审计的 bag-to-target-flow 唯一映射。不能从这些记录恢复流级标签。

## 统计门槛

主 NestTor 确认 manifest 有 256 条 Pure Proxy。零误报时，按单侧 95% Clopper–Pearson 上界估计，其 FPR 上界仍约为 1.16%，不能支撑 0.1% 独立流级验证。0.1% 目标在零误报情况下需要约 2,995 条独立负样本，实际还需考虑 session/capture 相关性。

## 结论

当前最小动作是：在 NestTor 记录的远程服务器上完成 PCAP 路径和包级流过滤核验，再用可确认的单流数据做机制验证。严格低 FPR 统计验证需要后续补充独立 Pure Proxy 流。TorVerse 不进入流级算法验证。
"""
    (OUT / "next_step_decision.md").write_text(decision, encoding="utf-8")

    summary = {
        "primary_rows": len(primary),
        "primary_unique_flow_ids": len(flow_counts),
        "primary_unique_pcap_paths": len(pcap_paths),
        "primary_unique_capture_ids": len({row["capture_id"] for row in primary}),
        "primary_unique_domain_groups": len({row["domain_group"] for row in primary}),
        "duplicate_flow_id_count": len(duplicated),
        "candidate_rows": len(candidate),
        "observation_confirmation_rows": len(obs),
        "primary_pure_proxy_rows": available_negative,
        "primary_positive_rows": sum(row["background_group"] == "positive" for row in primary),
        "remote_pcap_check_pending": True,
        "torverse_flow_mapping": "not_recoverable_from_current_bag_window_metadata",
    }
    (OUT / "local_audit_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
