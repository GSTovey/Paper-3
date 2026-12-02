"""Close the frozen W4m TorClue evaluation on the original TCP cohort."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_curve

from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json, write_records
from paper3_compare_w4m_evaluate import BOOTSTRAPS, SEED
from paper3_comparison_methods import TORCLUE_SOURCE_GROUP, TORCLUE_VARIANT
from paper3_direction_a_refinement_features import assemble, blocks
from paper3_torclue_local_evaluate import (
    ABLATION_REPRESENTATIONS, choose, cluster_delta, describe, design_labels, evaluation_rows,
    fit_one, frozen_e10_source_masks, local_matrix, score_saved, stable_identity,
)
from paper3_torclue_shift import per_group
from paper3_unified_recognition import select_matrix, source_workpoint
from paper3_w4m_structure_events import file_digest


BUDGETS = (2, 5, 6, 8, 10)
PHASES = ("M", "L")
WINDOWS = 994
ABLATIONS = {
    "A0": ("raw", "T0"),
    "A1": ("raw", "T1"),
    **{f"A{i}": (name, None) for i, name in enumerate(ABLATION_REPRESENTATIONS, 2)},
    "A5": ("gap_rate", TORCLUE_VARIANT),
}


def frozen_models(path):
    models = {(model["method"], model["fold"]): model for model in records(path)
              if model["train_group"] == TORCLUE_SOURCE_GROUP}
    if any(not models[TORCLUE_VARIANT, fold]["selected_on_source_views"] for fold in range(5)):
        raise ValueError("The frozen TorClue artifact must match source-only selection in every fold")
    return models


def core_rows(path):
    rows, _, hashes = evaluation_rows([path])
    return [row for row in rows if row["workload"] == "W4m" and row["transport"] == "tcp"
            and row["frozen_tcp"]], hashes["W4m"]


def verify_prior(prediction, previous, method, legacy_method):
    observed = prediction[prediction["method"] == method].set_index("sample_id").sort_index()
    prior = previous[(previous["method"] == legacy_method) & previous["sample_id"].isin(observed.index)]
    prior = prior.set_index("sample_id").sort_index()
    for key in ("label", "prediction", "fold"):
        if not observed.index.equals(prior.index) or not np.array_equal(observed[key], prior[key]):
            raise ValueError(f"{method} {key} differs from the frozen predictions")
    error = float((observed["score"] - prior["score"]).abs().max())
    if not np.isfinite(error) or error > 1e-9:
        raise ValueError(f"{method} does not reproduce the frozen scores: {error}")
    return error


def ablate(args):
    rows, digest = core_rows(args.data)
    rows = [row for row in rows if row["phase"] == "E" or (row["phase"] in PHASES and
            (row["task"] == "regression" or row["task"] == "fixed" and row["budget_s"] == 5))]
    old_models = {row["fold"]: row for row in read_json(args.original)}
    existing = frozen_models(args.models)
    previous = pd.read_csv(args.predictions, float_precision="round_trip")
    raw = assemble(blocks(rows, 2), "V2+mask")
    matrices = {name: local_matrix(raw, rows, name) for name, _ in ABLATIONS.values()}
    _, source = frozen_e10_source_masks(rows)
    target = np.isin([row["phase"] for row in rows], PHASES)
    folds = np.asarray([row["fold"] for row in rows])
    labels = design_labels(rows)
    frames, new_models, source_checks = [], [], []
    for fold in range(5):
        validation = (fold + 1) % 5
        fit = np.flatnonzero(source & (folds != fold) & (folds != validation))
        valid = np.flatnonzero(source & (folds == validation))
        test = np.flatnonzero(target & (folds == fold))
        if any(rows[i]["start_s"] + rows[i]["duration_s"] > 10 for i in np.r_[fit, valid]):
            raise ValueError("A training view extends outside the source window")
        for variant, (rep, legacy) in ABLATIONS.items():
            if variant == "A0":
                model = dict(old_models[fold], representation=rep, train_group=TORCLUE_SOURCE_GROUP)
            elif legacy is not None:
                model = existing[legacy, fold]
                if (model["train_sha256"] != stable_identity(rows, fit) or
                        model["validation_sha256"] != stable_identity(rows, valid)):
                    raise ValueError(f"{variant} uses different training or validation views")
            else:
                model = fit_one(rows, matrices[rep], labels, fit, valid, variant, fold,
                                TORCLUE_SOURCE_GROUP, rep, augmented=True)
                new_models.append(model)
            if model["representation"] != rep or model["parameters"]["levels"]:
                raise ValueError(f"{variant} changes the representation or the shared linear readout")
            chosen_source_ber = model.get("selector_source_view_ber")
            source_checks.append(dict(variant=variant, fold=fold, threshold=model["threshold"],
                                      validation_ber=model.get("validation_ber"),
                                      selector_source_view_ber=chosen_source_ber,
                                      condition_columns=len(model["parameters"]["levels"])))
            frames.append(score_saved(rows, matrices, model, test, variant, "ablation"))

    predictions = pd.concat(frames, ignore_index=True)
    reproduced = {variant: verify_prior(predictions, previous, variant, legacy)
                  for variant, (_, legacy) in ABLATIONS.items() if legacy is not None}
    metrics, contrasts = [], []
    for (phase, budget), group in predictions.groupby(["phase", "budget_s"]):
        variants = {method: frame for method, frame in group.groupby("method")}
        if len({tuple(frame["sample_id"]) for frame in variants.values()}) != 1:
            raise ValueError("Ablation models were evaluated on different targets")
        metrics.extend(dict(variant=name, phase=phase, budget_s=budget, **describe(frame))
                       for name, frame in variants.items())
        for old, new in (("A0", "A1"), ("A1", "A2"), ("A1", "A3"), ("A2", "A4"),
                         ("A3", "A4"), ("A4", "A5"), ("A0", "A5")):
            before, after = variants[old], variants[new]
            values = {key: describe(after)[key] - describe(before)[key]
                      for key in ("ber", "recall", "macro_f1", "fpr", "auroc")}
            contrasts.append(dict(reference=old, variant=new, phase=phase, budget_s=budget,
                                  **values, **cluster_delta(before, after)))
    pd.DataFrame(metrics).to_csv(args.output / "metrics.csv", index=False)
    pd.DataFrame(contrasts).to_csv(args.output / "contrasts.csv", index=False)
    pd.DataFrame(source_checks).to_csv(args.output / "source-checks.csv", index=False)
    predictions.to_csv(args.output / "predictions.csv.gz", index=False)
    write_records(args.output / "models.jsonl.gz", new_models)
    return dict(base_windows_sha256=digest, retained_scores_max_abs_error=reproduced,
                fitted_models=len(new_models), new_variants=["A2", "A3", "A4"],
                target_scopes="original regression at 10 s and verified fixed windows at 5 s",
                interval_gate_without_shrink="indicator of at least one valid interval")


def budget_rows(base, additional):
    original, digest = core_rows(base)
    extra, extra_digest = core_rows(additional)
    original = [row for row in original if row["phase"] in PHASES and
                (row["task"] == "regression" or row["task"] == "fixed" and row["budget_s"] in (2, 5))]
    rows = original + extra
    identity = [(row["phase"], row["budget_s"], row["attempt"]) for row in rows]
    if len(identity) != len(set(identity)):
        raise ValueError("Duplicate windows across observation budgets")
    for path, budgets in ((base, (2, 5, 10)), (additional, (6, 8))):
        roster = [row for row in records(path / "windows.jsonl.gz") if row["frozen_tcp"]
                  and row["phase"] in PHASES and row["budget_s"] in budgets
                  and row["task"] == ("regression" if row["budget_s"] == 10 else "fixed")]
        for phase in PHASES:
            for budget in budgets:
                keys = {row["attempt"] for row in roster if row["phase"] == phase and row["budget_s"] == budget}
                reference = {row["attempt"] for row in original if row["phase"] == phase and row["budget_s"] == 10}
                if keys != reference or len(reference) != WINDOWS:
                    raise ValueError(f"Different candidate roster for {phase} at {budget} s")
    return rows, digest, extra_digest


def evidence_profiles(rows, prediction, models, matrix):
    details = []
    values_by_sample = {row["sample_id"]: row for row in rows if row["budget_s"] in (5, 10)}
    by_id = {row["sample_id"]: i for i, row in enumerate(rows)}
    for (phase, fold, budget), frame in prediction[prediction["budget_s"].isin([5, 10])].groupby(
            ["phase", "fold", "budget_s"]):
        metadata = [values_by_sample[key] for key in frame["sample_id"]]
        selection = [by_id[key] for key in frame["sample_id"]]
        _, contributions, score = per_group(models[TORCLUE_VARIANT, fold]["parameters"],
                                             select_matrix(matrix, selection), metadata)
        if not np.allclose(score, frame["score"], atol=1e-9, rtol=0):
            raise ValueError("Feature contributions did not reconstruct the frozen scores")
        features = []
        for row in metadata:
            counts = row["counts"]
            up, down = row["representations"]["2"]
            up_gap, down_gap = row["gap_support"]
            features.append(dict(
                events_up=counts[2], events_down=counts[3], connections=counts[4],
                bytes_rate_up=counts[0]/budget, bytes_rate_down=counts[1]/budget,
                events_rate_up=counts[2]/budget, events_rate_down=counts[3]/budget,
                intervals_up=up_gap, intervals_down=down_gap,
                interval_reliability_up=up_gap/(up_gap+2), interval_reliability_down=down_gap/(down_gap+2),
                relative_gap_mean_up=row["relative_gap"][0] if up_gap else np.nan,
                relative_gap_mean_down=row["relative_gap"][2] if down_gap else np.nan,
                early_share_up=up["marginal"][0] if up["events"] else np.nan,
                early_share_down=down["marginal"][0] if down["events"] else np.nan,
                short_share_up=up["marginal"][2] if up["events"] else np.nan,
                short_share_down=down["marginal"][2] if down["events"] else np.nan,
            ))
        details.append(pd.concat([frame[["phase", "attempt", "label", "prediction", "budget_s", "score", "threshold"]]
                                  .reset_index(drop=True), pd.DataFrame(features),
                                  pd.DataFrame({f"logit_{k}": v for k, v in contributions.items()})], axis=1))
    supported = pd.concat(details, ignore_index=True)
    key = ["phase", "attempt", "label"]
    first, last = (supported[supported["budget_s"] == budget].set_index(key).sort_index()
                   for budget in (5, 10))
    shared = first.index.intersection(last.index)
    first, last = first.loc[shared].copy(), last.loc[shared].copy()
    first["score_margin"], last["score_margin"] = first["score"] - first["threshold"], last["score"] - last["threshold"]
    outcomes = np.asarray(["TN", "FP", "FN", "TP"])[2*first.index.get_level_values("label")+first["prediction"]]
    paired = dict(at_5s=first, at_10s=last, change_10s_minus_5s=last-first)
    features = first.columns.drop(["budget_s", "prediction", "threshold"])
    summaries, transitions = [], []
    for phase in PHASES:
        for outcome in ("TP", "FN", "TN", "FP"):
            mask = (first.index.get_level_values("phase") == phase) & (outcomes == outcome)
            transitions.append(dict(phase=phase, outcome_5s=outcome, windows=int(mask.sum()),
                                    predicted_top_10s=int(last.loc[mask, "prediction"].sum())))
            for scope, observations in paired.items():
                for name in features:
                    observed = observations.loc[mask, name].dropna()
                    summaries.append(dict(phase=phase, outcome_5s=outcome, scope=scope, feature=name,
                                          windows=int(mask.sum()), available=len(observed), mean=observed.mean(),
                                          median=observed.median() if len(observed) else np.nan,
                                          q10=observed.quantile(.1), q90=observed.quantile(.9)))
    return pd.DataFrame(summaries), pd.DataFrame(transitions)


def budget_analysis(args):
    rows, digest, extra_digest = budget_rows(args.data, args.additional)
    models = frozen_models(args.models)
    matrix = local_matrix(assemble(blocks(rows, 2), "V2+mask"), rows, "gap_rate")
    folds = np.asarray([row["fold"] for row in rows])
    predictions = pd.concat([score_saved(rows, {"gap_rate": matrix}, models[TORCLUE_VARIANT, fold],
                                          np.flatnonzero(folds == fold), TORCLUE_VARIANT, "frozen_budget")
                             for fold in range(5)], ignore_index=True)
    original = predictions[predictions["budget_s"].isin((2, 5, 10))]
    previous = pd.read_csv(args.predictions, float_precision="round_trip")
    error = verify_prior(original, previous, TORCLUE_VARIANT, TORCLUE_VARIANT)
    metrics, diagnostics, roc_points, contrasts = [], [], [], []
    for phase, phase_rows in predictions.groupby("phase"):
        groups = {budget: group for budget, group in phase_rows.groupby("budget_s")}
        if set(groups) != set(BUDGETS):
            raise ValueError(f"Incomplete observation budgets in {phase}")
        shared = set.intersection(*(set(group["attempt"]) for group in groups.values()))
        common = {budget: group[group["attempt"].isin(shared)] for budget, group in groups.items()}
        for budget in BUDGETS:
            for scope, frame in (("eligible", groups[budget]), ("common_budgets", common[budget])):
                metrics.append(dict(phase=phase, budget_s=budget, scope=scope, candidate_windows=WINDOWS,
                                    coverage=len(frame)/WINDOWS, **describe(frame)))
            if budget != 5:
                before, after = (common[key].assign(sample_id=common[key]["attempt"]) for key in (5, budget))
                contrasts.append(dict(phase=phase, reference_budget_s=5, budget_s=budget, windows=len(shared),
                                      ber=describe(after)["ber"]-describe(before)["ber"],
                                      recall=describe(after)["recall"]-describe(before)["recall"],
                                      **cluster_delta(before, after)))

        diagnostic_shared = set(groups[5]["attempt"]) & set(groups[10]["attempt"])
        for budget in (5, 10):
            fixed = groups[budget][groups[budget]["attempt"].isin(diagnostic_shared)]
            fitted = []
            for fold_id, fold in fixed.groupby("fold"):
                fpr, recall, cutoffs = roc_curve(fold["label"], fold["score"])
                for x, y, cutoff in zip(fpr, recall, cutoffs):
                    roc_points.append(dict(phase=phase, budget_s=budget, fold=fold_id, fpr=x, recall=y,
                                           threshold=cutoff if np.isfinite(cutoff) else None,
                                           above_max_score=not np.isfinite(cutoff)))
                cut, _ = source_workpoint(fold["score"].to_numpy(), fold["label"].to_numpy(), np.ones(len(fold)))
                fitted.append(fold.assign(prediction=(fold["score"] >= cut).astype(int)))
            for mode, frame in (("frozen_source", fixed), ("diagnostic_target", pd.concat(fitted))):
                diagnostics.append(dict(phase=phase, budget_s=budget, workpoint=mode, **describe(frame)))

    summary, transitions = evidence_profiles(rows, predictions, models, matrix)
    for name, table in (("metrics", pd.DataFrame(metrics)), ("contrasts", pd.DataFrame(contrasts)),
                        ("diagnostic-workpoints", pd.DataFrame(diagnostics)),
                        ("diagnostic-roc", pd.DataFrame(roc_points)), ("misses-profile", summary),
                        ("misses-transitions", transitions), ("predictions", predictions)):
        suffix = ".csv.gz" if name == "predictions" else ".csv"
        table.to_csv(args.output / (name + suffix), index=False)
    return dict(base_windows_sha256=digest, additional_windows_sha256=extra_digest,
                retained_scores_max_abs_error=error, common_budgets_s=BUDGETS,
                diagnostic_workpoint_scope="matched 5/10 s, per target fold, diagnostics only")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("ablation", "budgets"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--additional", type=Path)
    args = parser.parse_args()
    if args.mode == "ablation" and args.original is None or args.mode == "budgets" and args.additional is None:
        parser.error("Use --original for the ablation or --additional for the budget analysis")
    started = utc_now()
    args.output.mkdir(parents=True, exist_ok=False)
    result = ablate(args) if args.mode == "ablation" else budget_analysis(args)
    write_json(args.output / "receipt.json", dict(
        mode=args.mode, status="complete", started_utc=started, finished_utc=utc_now(),
        frozen_model_sha256=file_digest(args.models), reference_predictions_sha256=file_digest(args.predictions),
        original_model_sha256=file_digest(args.original) if args.original else None,
        bootstrap_draws=BOOTSTRAPS, bootstrap_seed=SEED, folds=5,
        code_sha256=file_digest(Path(__file__)),
        files_sha256={path.name: file_digest(path) for path in sorted(args.output.iterdir())}, **result,
    ))


if __name__ == "__main__":
    main()
