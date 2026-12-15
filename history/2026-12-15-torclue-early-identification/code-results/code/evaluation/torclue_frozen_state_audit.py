"""Read-only checks for frozen TorClue evidence. No training or candidate metrics."""
import csv
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = ROOT / "docs/ideas/torclue-method-registry.json"
BUDGETS = (1000, 1500, 2000, 3000, 4000, 5000, 10000)


def verify_registry():
    reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
    old, new = reg["frozen_reference"], reg["active_design"]
    if old["method_id"] == new["method_id"] or old["status"] != "frozen_reference":
        raise ValueError("Ambiguous method identities")
    if new["status"] == "design_only" and not new["result_runs"]:
        pass
    elif new["status"] == "complete_development" and new["result_runs"]:
        for run in new["result_runs"]:
            path = ROOT / run["receipt"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != run["receipt_sha256"]:
                raise ValueError("Development receipt changed")
            receipt = json.loads(path.read_text(encoding="utf-8"))
            if (receipt["method_id"], receipt["run_id"], receipt["status"]) != (
                    new["method_id"], run["run_id"], run["status"]):
                raise ValueError("Mismatched development run")
            for name, digest in run["local_sha256"].items():
                if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
                    raise ValueError(f"Development artifact changed: {name}")
    else:
        raise ValueError("Inconsistent method status and results")
    for name, expected in reg["sha256"].items():
        actual = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Content changed. Check method ownership before reuse: {name}")
    print("FROZEN DIAGNOSTIC ONLY", old["method_id"], "candidate:", new["status"])
    return ROOT / old["joint_decisions"]


def visit_rows(path):
    rows = defaultdict(dict)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if (row["study"], row["source"], row["target"], row["overall"]) != (
                    "site", "W4m-E", "W4m", "R1b-frozen"):
                continue
            visit, budget = row["visit_key"], int(row["budget_ms"])
            if budget in rows[visit]:
                raise ValueError("Duplicate visit and deadline")
            rows[visit][budget] = row
    if len(rows) != 994:
        raise ValueError("Unexpected population")
    pairs = defaultdict(list)
    for group in rows.values():
        identities = {(r["pair_key"], r["label"], r["site_group"], r["fold"], r["carrier"])
                      for r in group.values()}
        if set(group) != set(BUDGETS) or len(identities) != 1:
            raise ValueError("Mismatched trajectory")
        pair, label, site, fold, carrier = identities.pop()
        pairs[pair, site, fold, carrier].append(label)
    if len(pairs) != 497 or any(sorted(v) != ["0", "1"] for v in pairs.values()):
        raise ValueError("Incomplete pairs")
    return rows


def snapshot(row):
    return row["local_state"], row["overall_at_local_code"], row["overall_prediction"]


def optimistic_counts(rows, ms):
    # Each state receives one decision across the entire cohort. No fold,
    # timestamp, history, finer codes or randomization. This uses test labels.
    cells = defaultdict(lambda: [0, 0])
    for group in rows.values():
        row = group[ms]
        cells[snapshot(row)][int(row["label"])] += 1
    frontier = [0] * 498
    for negatives, positives in cells.values():
        previous = frontier
        frontier = [max(tp, previous[limit-negatives] + positives)
                    if limit >= negatives else tp for limit, tp in enumerate(previous)]
    return [frontier[i] for i in (0, 4, 24)]


def main():
    rows = visit_rows(verify_registry())
    cluster = [g for g in rows.values() if snapshot(g[2000]) == ("positive", "2.0", "0.0")]
    print("Mixed snapshot at 2 s, by true label and deadline prefix decision")
    for ms in (2000, 3000, 4000, 5000, 10000):
        counts = Counter((g[ms]["label"], g[ms]["overall_prediction"]) for g in cluster)
        print(ms, sorted(counts.items()))
    print("In-sample upper bounds on TP counts for a deterministic snapshot map, FP <= 0/4/24")
    for ms in BUDGETS:
        print(ms, optimistic_counts(rows, ms))


if __name__ == "__main__":
    main()
