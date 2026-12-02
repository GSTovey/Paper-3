"""Consolidate the ten registered methods without refitting their classifiers."""

import argparse
from pathlib import Path

import pandas as pd

from paper3_budgeted_transfer_data import utc_now, write_json
from paper3_comparison_methods import METHODS, TORCLUE_VARIANT, canonical_comparison
from paper3_torclue_local_evaluate import cluster_delta, describe
from paper3_w4m_structure_events import file_digest


def read_scores(path):
    return canonical_comparison(pd.read_csv(path, float_precision="round_trip"))


def check_shared(rows):
    keys = ["attempt", "phase", "label", "site", "fold", "carrier"]
    by_method = {method: group[keys].sort_values(["attempt", "phase"]).reset_index(drop=True)
                 for method, group in rows.groupby("method")}
    if set(by_method) != set(METHODS):
        raise ValueError("A target budget does not contain the ten registered methods")
    reference = by_method["torclue"]
    if reference.duplicated(["attempt", "phase"]).any() or any(
            not reference.equals(group) for group in by_method.values()):
        raise ValueError("Methods have different target identities or duplicate windows")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("short", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    started = utc_now()
    main_path = args.reference / "results-final/predictions.csv.gz"
    refinement = args.short / "refinement/predictions.csv.gz"
    paths = {budget: args.short / f"W4m-{budget}s/results-E10/predictions.csv.gz" for budget in (2, 5)}
    original = read_scores(main_path)
    new = read_scores(refinement)
    old_methods = original[original["method"].isin(set(METHODS) - {"torclue"})]
    torclue = new[(new["method"] == TORCLUE_VARIANT) & (new["experiment"] == "original_regression")]
    scores = {budget: read_scores(path) for budget, path in paths.items()}
    scores[10] = pd.concat([old_methods, torclue.assign(method="torclue")], ignore_index=True)
    for frame in scores.values():
        check_shared(frame)
    common = {}
    for phase in ("M", "L"):
        cohorts = [set(table.loc[(table["phase"] == phase) & (table["method"] == "torclue"), "attempt"])
                   for table in scores.values()]
        common[phase] = set.intersection(*cohorts)

    metrics, detail, contrasts = [], [], []
    for budget, frame in scores.items():
        for phase, cell in frame.groupby("phase"):
            groups = {name: part for name, part in cell.groupby("method")}
            for method in METHODS:
                part = groups[method]
                key = dict(budget_s=budget, phase=phase, method=method, candidate_windows=994)
                metrics.append(dict(**key, scope="eligible", **describe(part)))
                if phase in common:
                    same = part[part["attempt"].isin(common[phase])]
                    metrics.append(dict(**key, scope="common_2_5_10", **describe(same)))
                for carrier, subset in part.groupby("carrier"):
                    detail.append(dict(budget_s=budget, phase=phase, method=method, carrier=carrier,
                                       **describe(subset)))
            if phase in {"M", "L"}:
                best = min((name for name in METHODS if name != "torclue"), key=lambda n: describe(groups[n])["ber"])
                left, right = (groups[name].assign(sample_id=groups[name]["attempt"]) for name in (best, "torclue"))
                contrasts.append(dict(budget_s=budget, phase=phase, reference=best, method="torclue",
                                      ber_delta=describe(right)["ber"]-describe(left)["ber"],
                                      **cluster_delta(left, right)))

    args.output.mkdir(parents=True, exist_ok=False)
    for name, data in (("metrics", metrics), ("by-carrier", detail), ("contrasts", contrasts)):
        pd.DataFrame(data).to_csv(args.output / (name + ".csv"), index=False)
    write_json(args.output / "receipt.json", dict(
        status="complete", started_utc=started, finished_utc=utc_now(), method_ids=METHODS,
        input_sha256={"reference_10s": file_digest(main_path), "torclue_10s": file_digest(refinement),
                      **{f"fixed_E10_target_{budget}s": file_digest(path) for budget, path in paths.items()}},
        common_windows={phase: len(ids) for phase, ids in common.items()},
        source_scope="original 10 s E, unchanged saved predictions, TorClue frozen T4_rate",
        bootstrap_draws=2000, bootstrap_seed=13, code_sha256=file_digest(Path(__file__)),
        files_sha256={path.name: file_digest(path) for path in sorted(args.output.iterdir())},
    ))


if __name__ == "__main__":
    main()
