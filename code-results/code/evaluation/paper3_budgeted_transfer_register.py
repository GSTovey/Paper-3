#!/usr/bin/env python3
"""Freeze the Chicago RQ1 matrix from eligible full-capture pairs before fitting."""

import argparse
from collections import defaultdict
from pathlib import Path

from paper3_budgeted_transfer_baselines import BUDGETS, configuration, group_pairs
from paper3_budgeted_transfer_data import (
    CARRIERS, CORE_JOB, W1_JOB, W2_JOB, W4M_JOB, file_digest, fold_counts,
    records, read_json, utc_now, write_json,
)
from paper3_budgeted_transfer_evaluate import CRITERIA


REGION = "chicago"


def cell(carrier, workload, job):
    return "/".join((REGION, carrier, workload, job))


def contrasts():
    for workload, job in (("W4m", W4M_JOB), ("W2", W2_JOB)):
        for carrier in CARRIERS:
            yield (f"{workload}-{carrier}", "workload", cell(carrier, "W1", W1_JOB), cell(carrier, workload, job))
    for source, target in (("ss", "trojan"), ("ss", "vmess"), ("ss", "vless"), ("trojan", "ss")):
        yield (f"W1-{source}-to-{target}", "carrier", cell(source, "W1", CORE_JOB), cell(target, "W1", CORE_JOB))
    for source, target in (("ss", "trojan"), ("trojan", "ss")):
        yield (f"joint-{source}-to-{target}", "joint", cell(source, "W1", W1_JOB), cell(target, "W4m", W4M_JOB))


def describe(source, target):
    source_pairs, target_pairs = (fold_counts(rows, "pair") for rows in (source, target))
    source_sites, target_sites = (fold_counts(rows, "site") for rows in (source, target))
    target_train_pairs = [sum(target_pairs) - count for count in target_pairs]
    budgets = [budget for budget in BUDGETS if budget <= min(target_train_pairs)]
    return dict(source_pairs_by_fold=source_pairs, target_pairs_by_fold=target_pairs,
                source_sites_by_fold=source_sites, target_sites_by_fold=target_sites,
                target_train_pairs_by_fold=target_train_pairs, budgets=budgets)


def make_scenarios(by_cell):
    included, skipped = [], []
    for name, axis, source_cell, target_cell in contrasts():
        source, target = by_cell[source_cell], by_cell[target_cell]
        shared = {row["site"] for row in source} & {row["site"] for row in target}
        in_common = [[row for row in side if row["site"] in shared] for side in (source, target)]
        common = describe(*in_common)
        match = (sum(common["target_sites_by_fold"]) >= CRITERIA["minimum_target_sites"]
                 and min(common["target_sites_by_fold"]) >= CRITERIA["minimum_target_sites_per_fold"]
                 and 8 in common["budgets"])
        support = common if match else describe(source, target)
        scenario = dict(id=name, axis=axis, source_cell=source_cell, target_cell=target_cell,
                        match_sites=match, shared_sites_by_fold=common["target_sites_by_fold"], **support)
        if min(support["source_pairs_by_fold"] + support["target_pairs_by_fold"]) < 2 or 8 not in support["budgets"]:
            skipped.append(dict(scenario, reason="insufficient_fold_or_budget_support"))
        else:
            included.append(scenario)
    return included, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("features", "feature-summary", "scope-summary", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--git-parent", required=True)
    args = parser.parse_args()
    scopes, extraction = read_json(args.scope_summary), read_json(args.feature_summary)
    actual_sha = file_digest(args.features)
    if actual_sha != extraction["features_sha256"] or extraction["scope_sha256"] != scopes["allowed_pairs_sha256"]:
        raise ValueError("Scope and feature files are not bound to the same evidence")
    code = Path(__file__).parent
    digests = {p.name: file_digest(p) for p in sorted(code.glob("paper3_*.py"))}
    if scopes["source_sha256"] != digests["paper3_budgeted_transfer_data.py"] or extraction["extractor_sha256"] != scopes["source_sha256"]:
        raise ValueError("The recorded scope and extraction code differ")
    observations = list(records(args.features))
    group_pairs(observations)
    by_cell = defaultdict(list)
    for row in observations:
        by_cell[row["cell"]].append(row)
    scenarios, skipped = make_scenarios(by_cell)
    if not scenarios:
        raise ValueError("No eligible scenario")
    write_json(args.output, dict(
        run_id=args.run_id, git_parent=args.git_parent, frozen_utc=utc_now(), region=REGION,
        status="registered_before_fitting", view="client_outer", observation="full paired fresh run, bidirectional",
        code_sha256=digests, features_sha256=actual_sha, scope_summary_sha256=file_digest(args.scope_summary),
        feature_summary_sha256=file_digest(args.feature_summary), input_sha256=scopes["input_sha256"],
        scenarios=scenarios, skipped_scenarios=skipped, settings=configuration(), criteria=CRITERIA,
    ))


if __name__ == "__main__":
    main()
