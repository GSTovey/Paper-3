#!/usr/bin/env python3
"""Read Paper#3 capture metadata and refresh the handoff statistics section."""

import argparse
from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
from zoneinfo import ZoneInfo


VIEWS = ("pre", "client_outer", "vps_ingress", "vps_egress")
FORMAL_JOBS = (
    "c1-intervention", "c2-pure-w1", "c3-carrier-family",
    "c2-workload-stress", "c4-steady-session", "cross-region-reference",
    "anchor-before", "anchor-after",
    "c5-workload-train", "c6-heldout-workload", "c5c6-anchor-before", "c5c6-anchor-after",
    "c3-success-fill",
    "c5c6-anchor-target-before", "c5c6-anchor-target-after",
    "c2-w2-site-coverage",
)
JOB_NAMES = {
    "c1-intervention": "C1 干预", "c2-pure-w1": "C2 W1 网站扩展",
    "c3-carrier-family": "C3 新承载", "c2-workload-stress": "C2 W2–W5",
    "c4-steady-session": "C4 稳态会话", "cross-region-reference": "跨地域参考",
    "anchor-before": "前置锚点", "anchor-after": "后置锚点",
    "c5-workload-train": "C5 训练负载", "c6-heldout-workload": "C6 封存负载",
    "c5c6-anchor-before": "C5/C6 前置锚点", "c5c6-anchor-after": "C5/C6 后置锚点",
    "c3-success-fill": "C3 开发池追加",
    "c5c6-anchor-target-before": "C5/C6 前置锚点替换目标",
    "c5c6-anchor-target-after": "C5/C6 后置锚点替换目标",
    "c2-w2-site-coverage": "C2 W2 共享站点定向补采",
}
BEGIN = "<!-- CAPTURE_STATS_BEGIN -->"
END = "<!-- CAPTURE_STATS_END -->"


def read_json(path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def file_identity(path):
    stat = path.stat()
    return (stat.st_dev, stat.st_ino), stat.st_size


def pcap_tree(root, identities, issues):
    """Follow capture-directory aliases while detecting ancestor cycles."""
    counts = Counter()
    byte_counts = Counter()
    facets = Counter()
    pair_sides = {}
    unique = {}
    stack = [(root, frozenset())]
    while stack:
        directory, ancestors = stack.pop()
        try:
            identity, _ = file_identity(directory)
            if identity in ancestors:
                issues.append({"path": str(directory), "issue": "directory_alias_cycle"})
                continue
            with os.scandir(directory) as iterator:
                entries = list(iterator)
        except OSError as error:
            issues.append({"path": str(directory), "issue": str(error)})
            continue
        children_ancestors = ancestors | {identity}
        for entry in entries:
            path = Path(entry.path)
            try:
                if entry.is_dir(follow_symlinks=True):
                    stack.append((path, children_ancestors))
                    continue
                if path.suffix.lower() not in {".pcap", ".pcapng"}:
                    continue
                key, size = file_identity(path)
            except OSError as error:
                issues.append({"path": str(path), "issue": str(error)})
                continue
            parts = path.relative_to(root).parts
            category = parts[0] if len(parts) > 1 else "."
            facet = "/".join(parts[:2]) if len(parts) > 2 else category
            counts[category] += 1
            byte_counts[category] += size
            facets[facet] += 1
            if category == "Traffic_Pairs" and path.stem.endswith(("_pre", "_post")):
                stem, side = path.stem.rsplit("_", 1)
                pair = "/".join(parts[:-1] + (stem,))
                pair_sides.setdefault(pair, set()).add(side)
            unique[key] = size
            identities[key] = size
    return {
        "path": str(root), "exists": root.exists(), "pcap_paths": sum(counts.values()),
        "physical_unique_pcaps": len(unique), "physical_unique_bytes": sum(unique.values()),
        "by_category": dict(sorted(counts.items())),
        "category_bytes": dict(sorted(byte_counts.items())),
        "by_category_wrapper": dict(sorted(facets.items())),
        "observation_pairs": {
            "complete": sum(sides == {"pre", "post"} for sides in pair_sides.values()),
            "pre_only": sum(sides == {"pre"} for sides in pair_sides.values()),
            "post_only": sum(sides == {"post"} for sides in pair_sides.values()),
        },
    }


def read_journal(path, issues):
    records = {}
    with path.open("rb") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                issues.append({"path": str(path), "line": number,
                               "issue": "incomplete_tail" if not line.endswith(b"\n") else "invalid_json"})
                continue
            attempt = row.get("attempt_id")
            key = attempt if attempt else ("metadata_line", number)
            records[key] = row
    return list(records.values())


def role_for(group, capture_root):
    if group == capture_root / "data/recapture-v2/d1-formal-20261104":
        return "formal_core"
    relative = group.relative_to(capture_root / "data").parts
    if len(relative) >= 4 and relative[:2] == ("recapture-v3", "regions") and relative[3] == "w2-development-fill":
        return "development_site_qualification"
    if len(relative) >= 4 and relative[:2] == ("recapture-v3", "regions") and relative[3] in FORMAL_JOBS:
        return "formal_supplement"
    if relative[:2] == ("recapture-v3", "anchors"):
        return "early_supplement_anchor"
    if group == capture_root / "data/recapture-v3/c1-intervention/formal":
        return "early_c1_source"
    return "technical_or_historical_validation"


def journal_group(group, capture_root, buckets, issues):
    rows = read_journal(group / "metadata/attempts.jsonl", issues)
    eligible = {}
    for row in rows:
        if row.get("attempt_id") and row.get("eligible") and row.get("pcap_retained", True):
            eligible[row.get("task_id") or row["attempt_id"]] = row
    role = role_for(group, capture_root)
    status = read_json(group / "metadata/status.json", {})
    schedule = read_json(group / "metadata/schedule.json", [])
    superseded_w2 = []
    if group.name in {"c5-workload-train", "c2-w2-site-coverage"}:
        import paper3_w2_supplement as shared_w2
        if shared_w2.enabled():
            current = shared_w2.apply_targets(schedule)
            active = shared_w2.active_records(current, rows)
            active_ids = {row.get('attempt_id') for row in active if row.get('eligible')}
            superseded_w2 = [row for row in rows if row.get('eligible') and row.get('pcap_retained', True)
                             and row.get('attempt_id') not in active_ids]
            eligible = {row.get('task_id') or row['attempt_id']: row for row in active
                        if row.get('eligible') and row.get('pcap_retained', True)}
    retired = set()
    if group.name in {"c5c6-anchor-before", "c5c6-anchor-after"}:
        policy = read_json(capture_root / "data/recapture-v3/c5-workload-train/registry/anchor_target_replacements.json", {})
        phase = group.name.rsplit("-", 1)[-1]
        retired = set(policy.get("regions", {}).get(group.parent.name, {}).get("original_task_ids", {}).get(phase, []))
    planned_pairs = {}
    schedule_by_task = {row["task_id"]: row for row in schedule if row.get("task_id")}
    for row in schedule:
        if row.get("task_id") in retired:
            continue
        if row.get("pair_id"):
            key = (row["pair_id"], row.get("carrier_id") or row.get("wrapper"))
            planned_pairs.setdefault(key, set()).add(row.get("condition"))
    observed_pairs = {}
    facets = {key: Counter() for key in ["condition", "wrapper_condition", "carrier_condition", "workload", "partition", "observable_family"]}
    valid = 0
    missing = []
    group_files = {}
    result_keys = {key for row in rows for key in row}
    legacy_adopted = 0
    failed_files = 0
    superseded_successes = 0
    for row in superseded_w2:
        directory = Path(row['raw_directory'])
        try:
            stats = [file_identity(directory/(view+'.pcap')) for view in VIEWS]
        except OSError:
            continue
        for key, size in stats:
            buckets['journal_valid'][key] = size
            buckets['v3_all_valid'][key] = size
    for row in eligible.values():
        directory = Path(row.get("raw_directory") or group / "raw" / row["attempt_id"])
        try:
            stats = [file_identity(directory / (view + ".pcap")) for view in VIEWS]
        except OSError:
            missing.append(row["attempt_id"])
            continue
        if any(size <= 24 for _, size in stats):
            missing.append(row["attempt_id"])
            continue
        if row.get("task_id") in retired:
            superseded_successes += 1
            for key, size in stats:
                buckets["journal_valid"][key] = size
                buckets["v3_all_valid"][key] = size
            continue
        valid += 1
        result_keys.update(row)
        legacy_adopted += bool(row.get("legacy_adopted"))
        for key, size in stats:
            group_files[key] = size
            buckets["journal_valid"][key] = size
            if "recapture-v3" in group.parts:
                buckets["v3_all_valid"][key] = size
            if role == "formal_supplement":
                buckets["v3_formal"][key] = size
            if role == "formal_core":
                buckets["core"][key] = size
        condition = row.get("condition", "unknown")
        facets["condition"][condition] += 1
        facets["wrapper_condition"][str(row.get("wrapper")) + "|" + condition] += 1
        facets["carrier_condition"][str(row.get("carrier_id") or row.get("wrapper")) + "|" + condition] += 1
        facets["workload"][row.get("workload_type", "W1")] += 1
        facets["partition"][str(row.get("site_partition", "source_registry"))] += 1
        family = "sealed_QA_only" if row.get("permitted_use") == "sealed_heldout_workload" else str(row.get("observable_family", "unrecorded"))
        facets["observable_family"][family] += 1
        planned = schedule_by_task.get(row.get("task_id"), row)
        pair = planned.get("pair_id")
        if pair:
            key = (pair, planned.get("carrier_id") or planned.get("wrapper"))
            observed_pairs.setdefault(key, set()).add(condition)
    for row in rows:
        if row.get("eligible") and row.get("pcap_retained", True):
            continue
        if not row.get("attempt_id"):
            continue
        directory = Path(row.get("raw_directory") or group / "raw" / row["attempt_id"])
        failed_files += sum((directory / (view + ".pcap")).exists() for view in VIEWS)
    intended_pairs = {pair for pair, labels in planned_pairs.items() if {"pure", "top"} <= labels}
    complete_pairs = sum({"pure", "top"} <= observed_pairs.get(pair, set()) for pair in intended_pairs)
    goal = (status.get("planned_success_slots") or len(schedule)) - len(retired)
    if status.get("completion_basis") in {"user_accepted_existing_data", "existing_batch_accepted_after_research_review"}:
        goal = status["accepted_success_slots"]
    if "planned_fresh_success_slots" in status:
        goal = status['planned_fresh_success_slots']
    if role == "formal_core":
        policy = read_json(group / "metadata/target_policy.json", {})
        if policy.get("target_pcap_files"):
            goal = policy["target_pcap_files"] // len(VIEWS)
    output = {
        "path": str(group), "role": role, "region": group.parent.name if role == "formal_supplement" else None,
        "campaign": group.name, "state": status.get("state"), "reason": status.get("reason"),
        "attempts": len(rows), "valid_four_view_tasks": valid,
        "planned_success_slots": goal,
        "original_schedule_slots": len(schedule),
        "completion_basis": status.get("completion_basis"),
        "research_status": status.get("research_status"),
        "original_uncollected_slots": status.get("original_uncollected_slots", 0),
        "retired_anchor_task_slots": len(retired), "superseded_anchor_successes": superseded_successes,
        "superseded_W2_successful_attempts": len(superseded_w2),
        "eligibility_basis": "collector_marked_eligible_and_retained_plus_four_present_nonempty_views",
        "physical_unique_valid_pcaps": len(group_files), "physical_unique_valid_bytes": sum(group_files.values()),
        "missing_success_sets": missing, "ended_failed_pcap_files_present": failed_files,
        "legacy_adopted_tasks": legacy_adopted,
        "planned_class_pairs": len(intended_pairs), "successful_class_pairs": complete_pairs,
        "result_field_names": sorted(result_keys),
        "facets": {name: dict(sorted(value.items())) for name, value in facets.items()},
    }
    if role not in {"formal_core", "formal_supplement"}:
        output["raw_capture_files"] = pcap_tree(group / "raw", {}, issues) if (group / "raw").exists() else None
    return output


def collect(root):
    capture_root = root / "Tor_crawl"
    buckets = {name: {} for name in ["journal_valid", "core", "v3_all_valid", "v3_formal"]}
    issues = []
    archives = []
    for path in [root / "Vast_World_Traffic_Dataset/Raw_Pcap/Tor-over-Proxy",
                 root / "Vast_World_Traffic_Dataset/Raw_Pcap/Tor_proxy_family",
                 root / "dataset_2610/pcap"]:
        archives.append(pcap_tree(path, {}, issues))
    groups = [journal_group(path.parent.parent, capture_root, buckets, issues)
              for path in sorted((capture_root / "data").rglob("metadata/attempts.jsonl"))]
    unindexed_validation = [pcap_tree(capture_root / "data/recapture-v2" / name, {}, issues)
                            for name in ["pilot", "d1-aligned"]]
    totals = {job: {"successful_tasks": 0, "goal": 0} for job in FORMAL_JOBS}
    for group in groups:
        if group["role"] == "formal_supplement":
            item = totals[group["campaign"]]
            item["successful_tasks"] += group["valid_four_view_tasks"]
            item["goal"] += group["planned_success_slots"]
    anchor_policy = read_json(capture_root / "data/recapture-v3/c5-workload-train/registry/anchor_target_replacements.json", {})
    for region in ["chicago", "tokyo", "singapore"]:
        for job in FORMAL_JOBS:
            group = capture_root / "data/recapture-v3/regions" / region / job
            if (group / "metadata/attempts.jsonl").exists():
                continue
            status = read_json(group / "metadata/status.json", {})
            schedule = read_json(group / "metadata/schedule.json", [])
            planned = status.get("planned_success_slots") or len(schedule)
            phase = job.rsplit("-", 1)[-1]
            anchor_region = anchor_policy.get("regions", {}).get(region, {})
            if not planned and job in {"c5c6-anchor-before", "c5c6-anchor-after"}:
                original = group.parent / ("anchor-" + phase) / "metadata/schedule.json"
                planned = len(read_json(original, [])) - len(anchor_region.get("original_task_ids", {}).get(phase, []))
            if not planned and job in {"c5c6-anchor-target-before", "c5c6-anchor-target-after"}:
                planned = len(anchor_region.get("replacement_tasks", {}).get(phase, []))
            totals[job]["goal"] += planned
    for value in totals.values():
        value["remaining_tasks"] = value["goal"] - value["successful_tasks"]
    sums = {key: {"pcaps": len(value), "bytes": sum(value.values())} for key, value in buckets.items()}
    sums["v3_additional_valid"] = {
        "pcaps": len(buckets["v3_all_valid"].keys() - buckets["v3_formal"].keys()),
        "bytes": sum(size for key, size in buckets["v3_all_valid"].items() if key not in buckets["v3_formal"]),
    }
    controlled_formal = dict(buckets["core"])
    controlled_formal.update(buckets["v3_formal"])
    sums["controlled_formal"] = {"pcaps": len(controlled_formal), "bytes": sum(controlled_formal.values())}
    registry = capture_root / "data/recapture-v3/registry"
    partitions = read_json(registry / "existing_site_partition.json", {})
    new_sites = read_json(registry / "site_partition_v3.json", {})
    accepted = read_json(capture_root / "data/recapture-v3/reports/site_prescreen_v3.json", {}).get("accepted_sites", [])
    service = subprocess.run(["systemctl", "is-active", "--quiet", "paper3-v3-regional-collection.service"],
                             capture_output=True, check=False)
    return {
        "generated_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "root": str(root), "capture_running": service.returncode == 0,
        "count_basis": "eligible retained records, four nonempty view files, device-and-inode alias deduplication",
        "archives": archives, "unindexed_validation": unindexed_validation,
        "groups": groups, "totals": totals, "aggregate": sums,
        "old_archive_declared_counts": read_json(root / "dataset_2610/metadata/COUNTS.json", {}),
        "partitions": {
            "existing_registry_counts": dict(Counter(partitions.get("sites", {}).values())),
            "new_candidate_counts": dict(Counter(row["partition"] for row in new_sites.get("sites", []))),
            "accepted_500_counts": dict(Counter(row["partition"] for row in accepted)),
            "accepted_s1_top_all_regions": sum(row["partition"] == "confirm_S1" and all(row["prescreen_top_success"].values()) for row in accepted),
        },
        "storage": read_json(capture_root / "data/recapture-v3/regions/metadata/storage_status.json", {}),
        "campaign": read_json(capture_root / "data/recapture-v3/regions/metadata/status.json", {}),
        "issues": issues,
    }


def render_statistics(data):
    lines = [f"统计核验时间为 {data['generated_at']}。",
             "", "| 原始数据目录 | PCAP 路径数 | 物理唯一 PCAP | 文件字节 GB |", "|---|---:|---:|---:|"]
    for item in data["archives"]:
        lines.append(f"| `{item['path']}` | {item['pcap_paths']:,} | {item['physical_unique_pcaps']:,} | {item['physical_unique_bytes']/1e9:.3f} |")
    lines += ["", "| 历史 Traffic_Pairs 来源 | 已存文件形态 | 数量 |", "|---|---|---:|"]
    for item in data["archives"]:
        pairs = item.get("observation_pairs", {})
        for key, label in [("complete", "完整 pre/post 对"), ("pre_only", "仅 pre 文件"), ("post_only", "仅 post 文件")]:
            if pairs.get(key):
                lines.append(f"| `{item['path']}` | {label} | {pairs[key]:,} |")
    core = data["aggregate"]["core"]
    v3 = data["aggregate"]["v3_formal"]
    extra = data["aggregate"]["v3_additional_valid"]
    combined = data["aggregate"]["controlled_formal"]
    lines += ["", "| 受控采集资产 | 已保留 PCAP | 文件字节 GB |", "|---|---:|---:|"]
    for name, item in [("已完成正式核心库", core), ("多地区补采正式库", v3), ("补采早期记录与技术验证", extra), ("受控正式库合计", combined)]:
        lines.append(f"| {name} | {item['pcaps']:,} | {item['bytes']/1e9:.3f} |")
    fill=[group for group in data['groups'] if group['role']=='development_site_qualification']
    qualification_visits = sum(group['valid_four_view_tasks'] for group in fill)
    if qualification_visits:
        lines += ["", f"W2 开发站点验证保留 {qualification_visits:,} 个合格访问，按 `dev_train` 单列。"]
    superseded=sum(group.get('superseded_anchor_successes',0) for group in data['groups'])
    if superseded:
        lines += ["", f"另有 {superseded:,} 个早期锚点访问归入追溯资料。"]
    w2 = data.get('c2_w2', {}).get('workloads', {}).get('W2')
    if w2:
        lines += ["", f"C2 W2 共享站点清单包含 {w2['visits']:,} 个访问，其中 {w2['reused']:,} 个引用既有 PCAP；物理文件计数只新增新采访问对应的文件。"]
    lines += ["", "| 初始试采目录 | 目录内原始 PCAP 路径数 |", "|---|---:|"]
    for item in data["unindexed_validation"]:
        lines.append(f"| `{item['path']}` | {item['pcap_paths']:,} |")
    lines += ["", "| 补采活动 | 实采合格单元 | 已保留四视角 PCAP |", "|---|---:|---:|"]
    for job in FORMAL_JOBS:
        count = data["totals"].get(job, {}).get("successful_tasks", 0)
        if count:
            lines.append(f"| {JOB_NAMES[job]} | {count:,} | {count*4:,} |")
    success = sum(value["successful_tasks"] for value in data["totals"].values())
    if success:
        lines.append(f"| 补采合计 | {success:,} | {v3['pcaps']:,} |")
    allocated = data.get('storage', {}).get('allocated_GB')
    if allocated is not None:
        lines += ["", f"`Tor_crawl` 目录实测存储占用为 {allocated:.3f} GB。"]
    lines += ["", "C4 的采集单元为十二站会话，其他正式活动以一次访问或负载运行计。合计的物理 PCAP 按设备和 inode 去重。"]
    return "\n".join(lines)


def atomic_write(path, text):
    temporary = path.with_name(path.name + f".writing-{os.getpid()}")
    with temporary.open("x", encoding="utf-8") as handle:
        handle.write(text)
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/mnt/data/zcx"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--from-snapshot", type=Path,
                        help="refresh document statistics from an existing small JSON snapshot")
    args = parser.parse_args()
    data = read_json(args.from_snapshot) if args.from_snapshot else collect(args.root)
    updated_markdown = None
    if args.markdown:
        text = args.markdown.read_text(encoding="utf-8")
        if text.count(BEGIN) != 1 or text.count(END) != 1:
            raise ValueError("handoff document requires one statistics marker pair")
        start = text.index(BEGIN) + len(BEGIN)
        end = text.index(END, start)
        updated_markdown = text[:start] + "\n\n" + render_statistics(data) + "\n\n" + text[end:]
    atomic_write(args.output, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    if updated_markdown is not None:
        atomic_write(args.markdown, updated_markdown)
    print(json.dumps({"generated_at": data["generated_at"], "aggregate": data["aggregate"], "issues": len(data["issues"]), "output": str(args.output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
