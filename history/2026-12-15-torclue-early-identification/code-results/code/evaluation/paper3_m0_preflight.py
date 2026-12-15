#!/usr/bin/env python3
"""Audit the M0 site/carrier split using the frozen WS0 task manifest only."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path


SITE_FOLDS = range(5)
CONDITIONS = ("pure", "top")
DEVELOPMENT_SITE_ROLES = {"train", "cal", "calibration", "dev_v3"}
EXCLUDED_USES = {
    "confirmation", "confirmation_only", "sealed", "frozen", "s0", "s1",
    "confirm_s0", "confirm_s1", "evaluation_only", "pilot_only", "diagnostic_only",
}
EXCLUDED_SITE_ROLES = {"confirmation", "confirm_s0", "confirm_s1", "s0", "s1"}
INTERVENTION_CARRIERS = {
    "anytls-pad-default": "anytls",
    "anytls-pad-off": "anytls",
    "anytls-pad-shift": "anytls",
    "hy2-base": "hysteria2",
    "hy2-salamander": "hysteria2",
    "hy2-cc-alt": "hysteria2",
}


@dataclass(frozen=True)
class Task:
    attempt_id: str
    cohort: str
    carrier_id: str
    carrier: str
    site: str
    site_fold: int
    condition: str


def read_development_tasks(
    path: Path, *, core_campaign: str, development_uses: set[str],
) -> tuple[list[Task], dict[str, int]]:
    if not development_uses or development_uses & (EXCLUDED_USES | {""}):
        raise ValueError("Provide only the verified WS0 development-use value(s)")
    campaign_cohorts = {
        "c1-intervention": "c1", "c2-pure-w1": "c2_dev_v3", "c3-carrier-family": "c3",
    }
    if not core_campaign or core_campaign in campaign_cohorts:
        raise ValueError("Provide the distinct WS0 campaign_id for the controlled core")
    campaign_cohorts[core_campaign] = "core"

    tasks: list[Task] = []
    excluded: Counter = Counter()
    site_folds: dict[str, int] = {}
    sealed_sites: set[str] = set()
    seen_attempts: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get('model_input_eligible') is False:
                excluded['identity_source_audit_only'] += 1
                continue
            campaign = str(row.get("campaign_id", "")).strip()
            site_role = str(row.get("site_partition") or row.get("site_split") or "").strip().lower()
            use = str(row.get("permitted_use") or "").strip().lower()
            site = str(row.get("registered_domain") or "").strip().lower().rstrip(".")
            if site and site_role in EXCLUDED_SITE_ROLES:
                sealed_sites.add(site)
            if use not in development_uses:
                excluded[f"permitted_use={use or '<missing>'}"] += 1
                continue
            if site_role not in DEVELOPMENT_SITE_ROLES:
                excluded[f"site_role={site_role or '<missing>'}"] += 1
                continue
            if campaign == "c2-pure-w1" and site_role != "dev_v3":
                excluded["c2_outside_dev_v3"] += 1
                continue
            if campaign not in campaign_cohorts:
                excluded["outside_m0_campaigns"] += 1
                continue
            if row.get("eligible") is False or row.get("sealed") is True:
                excluded["ineligible_or_sealed"] += 1
                continue
            if campaign != core_campaign and (
                row.get("workload_type") != "W1" or row.get("session_mode") != "fresh"
            ):
                excluded["outside_fresh_w1"] += 1
                continue
            attempt = str(row.get("attempt_id") or "").strip()
            carrier_id = str(row.get("carrier_id") or "").strip().lower()
            condition = str(row.get("condition") or "").strip().lower()
            fold = row.get("site_fold")
            if not (site and attempt and carrier_id and condition in CONDITIONS):
                raise ValueError(f"WS0 task manifest line {line_number}: incomplete M0 metadata")
            if type(fold) is not int or fold not in SITE_FOLDS:
                raise ValueError(f"WS0 task manifest line {line_number}: invalid frozen site fold {fold!r}")
            if campaign == "c1-intervention" and carrier_id not in INTERVENTION_CARRIERS:
                raise ValueError(f"WS0 task manifest line {line_number}: unknown C1 carrier {carrier_id!r}")
            if site_folds.setdefault(site, fold) != fold:
                raise ValueError(f"Registered site {site!r} belongs to multiple WS0 folds")
            if attempt in seen_attempts:
                raise ValueError(f"WS0 task manifest line {line_number}: duplicate attempt ID")
            seen_attempts.add(attempt)
            cohort = campaign_cohorts[campaign]
            if cohort == "c3":
                cohort = "c3_new_dev" if site_role == "dev_v3" else "c3_existing_dev"
            tasks.append(Task(
                attempt, cohort, carrier_id, INTERVENTION_CARRIERS.get(carrier_id, carrier_id),
                site, fold, condition,
            ))

    if sealed_sites & site_folds.keys():
        raise ValueError("A confirmation registered site also appears in the proposed development pool")
    expected = {"core", "c1", "c2_dev_v3", "c3"}
    present = {task.cohort if not task.cohort.startswith("c3_") else "c3" for task in tasks}
    if expected - present:
        raise ValueError(f"Missing M0 sources: {', '.join(sorted(expected - present))}")
    return tasks, dict(sorted(excluded.items()))


def fold_roles(tasks: list[Task], held_carrier: str, held_site_fold: int) -> dict[str, list[Task]]:
    calibration_fold = (held_site_fold + 1) % len(SITE_FOLDS)
    roles: dict[str, list[Task]] = defaultdict(list)
    for task in tasks:
        if task.site_fold == held_site_fold:
            role = "joint_shift" if task.carrier == held_carrier else "site_only"
        elif task.site_fold == calibration_fold:
            if task.carrier == held_carrier:
                continue
            role = "source_calibration"
        else:
            role = "carrier_only" if task.carrier == held_carrier else "source_train"
        roles[role].append(task)
    training_sites = {task.site for task in roles["source_train"]}
    roles["carrier_only"] = [task for task in roles["carrier_only"] if task.site in training_sites]
    return dict(roles)


def count_tasks(tasks: list[Task]) -> dict:
    sites = defaultdict(set)
    task_counts = Counter()
    cohorts = defaultdict(Counter)
    for task in tasks:
        sites[task.condition].add(task.site)
        task_counts[task.condition] += 1
        cohorts[task.cohort][task.condition] += 1
    return {
        "tasks": len(tasks),
        "tasks_by_condition": {condition: task_counts[condition] for condition in CONDITIONS},
        "sites_by_condition": {condition: len(sites[condition]) for condition in CONDITIONS},
        "tasks_by_cohort_and_condition": {
            cohort: {condition: counts[condition] for condition in CONDITIONS}
            for cohort, counts in sorted(cohorts.items())
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_manifest", type=Path)
    parser.add_argument("--core-campaign", default="d1-formal-20261104")
    parser.add_argument("--development-use", action="append", required=True,
                        help="Verified WS0 permitted_use value for development tasks; repeat if needed")
    args = parser.parse_args()
    tasks, exclusions = read_development_tasks(
        args.task_manifest, core_campaign=args.core_campaign,
        development_uses={value.strip().lower() for value in args.development_use},
    )
    splits = []
    for carrier in sorted({task.carrier for task in tasks}):
        for site_fold in SITE_FOLDS:
            roles = fold_roles(tasks, carrier, site_fold)
            counts = {role: count_tasks(roles.get(role, [])) for role in (
                "source_train", "source_calibration", "joint_shift", "site_only", "carrier_only",
            )}
            splits.append({"held_carrier": carrier, "held_site_fold": site_fold,
                           "source_calibration_fold": (site_fold + 1) % len(SITE_FOLDS),
                           "roles": counts})
    print(json.dumps({"task_manifest": str(args.task_manifest),
                      "scope": "task_manifest_preflight",
                      "pool": count_tasks(tasks), "exclusions": exclusions, "splits": splits},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
