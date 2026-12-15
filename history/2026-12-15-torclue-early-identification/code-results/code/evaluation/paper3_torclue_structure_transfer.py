"""Limited W1/W2 fixed-E5 checks for the registered W4m structure residual."""

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from paper3_budgeted_transfer_data import records, utc_now, write_json, write_records
from paper3_direction_a_refinement_features import assemble, blocks
from paper3_torclue_local_evaluate import (
    W1_CARRIERS, describe, design_labels, evaluation_rows, predict_frame, stable_identity,
)
from paper3_torclue_scientific_controls import column_slice, compare, observation_weights, verified
from paper3_torclue_structure_readout import COUNT_INDEX, behavior_columns, residual_scores, structure_evidence
from paper3_unified_recognition import fit_artifact, predictor, select_matrix, source_workpoint
from paper3_w4m_structure_events import file_digest


METHODS = ("C0", "D1", "R")


def model_banks(controls, w4m):
    control_models, original_predictions = verified(controls, ("models.jsonl.gz", "predictions.csv.gz"))
    w4m_models, = verified(w4m, ("models.jsonl.gz",))
    registered = pd.read_csv(original_predictions, usecols=["site", "fold"]).drop_duplicates()
    if registered.site.duplicated().any() or len(registered) != 100:
        raise ValueError("The original W4m site assignments are ambiguous")
    old = {(r["method"], r["fold"]): r for r in records(control_models) if r["method"] in ("C0", "LGBM27-MV")}
    new = {(r["method"], r["fold"]): r for r in records(w4m_models) if r["method"] in ("R", "D4-tree")}
    bundles = {}
    for fold in range(5):
        r = new["R", fold]
        expert = new[r["expert_method"], fold]
        if expert["train_sha256"] != r["train_sha256"]:
            raise ValueError("The W4m residual and its expert disagree on the source views")
        bundles[fold] = {"C0": old["C0", fold], "D1": old["LGBM27-MV", fold],
                         "R": dict(r, parameters=expert["parameters"])}
    return bundles, registered.set_index("site").fold.to_dict(), [control_models, w4m_models, original_predictions]


def learner(rows, matrices, labels, counts, fit, valid):
    weight = observation_weights(rows, fit)
    weights_valid = observation_weights(rows, valid)
    evidence = structure_evidence(counts[fit], labels[fit], weight)
    models = {}
    for name, readout in (("C0", "interaction"), ("D1", "lightgbm"), ("R", "lightgbm")):
        matrix = matrices[name]
        use = counts[fit] == 1 if name == "R" else np.ones(len(fit), dtype=bool)
        train = fit[use]
        artifact = fit_artifact(select_matrix(matrix, train), [rows[i] for i in train], labels[train], weight[use], readout)
        score = predictor(artifact)(select_matrix(matrix, valid), [rows[i] for i in valid])["score"]
        if name == "R":
            score = residual_scores(counts[valid], score, evidence)
        threshold, ber = source_workpoint(score, labels[valid], weights_valid)
        models[name] = dict(parameters=artifact, threshold=threshold, validation_ber=ber, train_views=len(train),
                            validation_views=len(valid), train_sha256=stable_identity(rows, train),
                            validation_sha256=stable_identity(rows, valid))
        if name == "R":
            models[name].update(evidence=evidence, structure_train_sha256=stable_identity(rows, fit))
    return models


def score_load(path, frozen, reference_sites):
    source, _, hashes = evaluation_rows([path], W1_CARRIERS)
    rows = [r for r in source if r["phase"] == "E" and r["transport"] == "tcp"
            and r["task"] in ("fixed", "augment") and r["start_s"] + r["duration_s"] <= 10]
    workload, = hashes
    if workload not in ("W1", "W2") or any(reference_sites.get(r["site"], r["fold"]) != r["fold"] for r in rows):
        raise ValueError("An extension workload is out of scope or a shared site crosses fold roles")
    raw = assemble(blocks(rows, 2), "V2+mask")
    matrices = {"C0": column_slice(raw, [COUNT_INDEX]), "D1": raw, "R": behavior_columns(raw, omit_support=True)}
    labels = design_labels(rows)
    counts = np.asarray([r["counts"][4] for r in rows])
    folds = np.asarray([r["fold"] for r in rows])
    evaluate = np.asarray([r["task"] == "fixed" and r["budget_s"] == 5 for r in rows])
    frames, models = [], []
    for fold in range(5):
        cal = (fold + 1) % 5
        fit = np.flatnonzero((folds != fold) & (folds != cal))
        valid = np.flatnonzero(folds == cal)
        test = np.flatnonzero(evaluate & (folds == fold))
        sites = [{rows[i]["site"] for i in index} for index in (fit, valid, test)]
        if any(sites[i] & sites[j] for i, j in ((0, 1), (0, 2), (1, 2))):
            raise ValueError("Same-workload source and target sites overlap")
        local = learner(rows, matrices, labels, counts, fit, valid)
        models.extend(dict(method=name, fold=fold, workload=workload, **artifact) for name, artifact in local.items())
        for source_name, bank in (("W4m", frozen[fold]), (workload, local)):
            for name in METHODS:
                model = bank[name]
                score = predictor(model["parameters"])(select_matrix(matrices[name], test), [rows[i] for i in test])["score"]
                if name == "R":
                    score = residual_scores(counts[test], score, model["evidence"])
                if not np.isfinite(score).all():
                    raise ValueError("The extension produced nonfinite target scores")
                frame = predict_frame(rows, test, score, model["threshold"], name, "limited_transfer", source_name)
                frames.append(frame.assign(connections=counts[test]))
    return pd.concat(frames, ignore_index=True), models, hashes[workload]


def subsets(frame):
    full = frame[frame.window_state == "full_budget"]

    def both_one(rows):
        one = rows[rows.connections == 1]
        return one[one.groupby("pair").label.transform("nunique") == 2]

    return {"eligible": frame, "single": frame[frame.connections == 1], "both_one": both_one(frame),
            "full_budget": full, "full_budget_both_one": both_one(full)}


def summarize(predictions):
    metrics, contrasts = [], []
    for (source, workload), cell in predictions.groupby(["train_group", "workload"]):
        by_method = {name: subsets(frame) for name, frame in cell.groupby("method")}
        for scope in by_method["R"]:
            groups = {name: subsets_by_method[scope] for name, subsets_by_method in by_method.items()}
            if any(set(group.sample_id) != set(groups["R"].sample_id) for group in groups.values()):
                raise ValueError("The transfer methods do not share target identities")
            if groups["R"].empty:
                continue
            key = dict(train_workload=source, workload=workload, scope=scope)
            for name, frame in groups.items():
                metrics.append(dict(**key, method=name, **describe(frame),
                                    pure_one=int(((frame.label == 0) & (frame.connections == 1)).sum()),
                                    top_one=int(((frame.label == 1) & (frame.connections == 1)).sum())))
            if np.isfinite(describe(groups["R"])["auroc"]) and scope in ("eligible", "both_one", "full_budget"):
                for reference in ("C0", "D1"):
                    row = compare(groups[reference], groups["R"], "limited_transfer", scope, "E", 5)
                    contrasts.append(dict(train_workload=source, workload=workload, **row))
    return pd.DataFrame(metrics), pd.DataFrame(contrasts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for name in ("controls", "w4m", "w1", "w2"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    started = utc_now()
    frozen, sites, consumed = model_banks(args.controls, args.w4m)
    first, first_models, first_sha = score_load(args.w1, frozen, sites)
    second, second_models, second_sha = score_load(args.w2, frozen, sites)
    predictions = pd.concat([first, second], ignore_index=True)
    metrics, contrasts = summarize(predictions)
    args.output.mkdir(parents=True, exist_ok=False)
    metrics.to_csv(args.output / "metrics.csv", index=False)
    contrasts.to_csv(args.output / "contrasts.csv", index=False)
    predictions.to_csv(args.output / "predictions.csv.gz", index=False)
    write_records(args.output / "models.jsonl.gz", [*first_models, *second_models])
    write_json(args.output / "receipt.json", dict(
        status="complete", argv=sys.argv, started_utc=started, finished_utc=utc_now(), code_sha256=file_digest(Path(__file__)),
        inputs_sha256={**{str(path.resolve()): file_digest(path) for path in consumed},
                       str((args.w1 / "windows.jsonl.gz").resolve()): first_sha,
                       str((args.w2 / "windows.jsonl.gz").resolve()): second_sha},
        same_load_fitted_models=len(first_models) + len(second_models), predictions=len(predictions),
        carriers=sorted(W1_CARRIERS), phase="E", budget_s=5,
        source="frozen five-carrier W4m bundles; same-workload models use available E-local views within 10 s",
        files_sha256={path.name: file_digest(path) for path in sorted(args.output.iterdir())},
    ))


if __name__ == "__main__":
    main()
