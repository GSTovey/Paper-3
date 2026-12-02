"""Reopen frozen W4m scores and attribute the existing TorClue errors."""

import argparse
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_curve

from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_compare_w4m_evaluate import measure
from paper3_comparison_methods import canonical_comparison
from paper3_direction_a_refinement_features import assemble, blocks
from paper3_unified_recognition import (
    context_from_levels, fit_artifact, predictor, select_matrix, source_workpoint,
)
from paper3_w4m_structure_events import file_digest


GROUPS = {
    "volume": np.arange(0, 4), "connections": np.arange(4, 5),
    "length_stats": np.arange(5, 9), "gap_stats": np.arange(9, 13),
    "availability": np.arange(13, 19),
    "relative_time": np.array([19, 20, 23, 24]),
    "relative_length": np.array([21, 22, 25, 26]),
}


def row_indices(obs, fold):
    folds = np.asarray([r["fold"] for r in obs])
    early = np.asarray([r["phase"] == "E" for r in obs])
    valid = (fold + 1) % 5
    return (np.flatnonzero(early & (folds != fold) & (folds != valid)),
            np.flatnonzero(early & (folds == valid)), np.flatnonzero(folds == fold))


def identity(obs, indices):
    return sha256("\n".join(f"{obs[i]['attempt']}/{obs[i]['phase']}" for i in indices).encode()).hexdigest()


def taken(obs, indices):
    return [obs[i] for i in indices]


def per_group(artifact, matrix, obs):
    x = (matrix.x - artifact["center"]) / artifact["scale"] * matrix.available
    context = context_from_levels(obs, artifact["levels"])
    weights = np.asarray(artifact["shared"]) + context @ np.asarray(artifact["deviations"]).reshape(
        len(artifact["levels"]), x.shape[1],
    )
    contributions = {name: (x[:, cols] * weights[:, cols]).sum(axis=1) for name, cols in GROUPS.items()}
    intercept = artifact["intercept"] + context @ np.asarray(artifact["context_bias"])
    score = np.column_stack([intercept, *contributions.values()]).sum(axis=1)
    return intercept, contributions, score


def recover_models(obs, original, workpoints, saved_models=None):
    matrix = assemble(blocks(obs, 2), "V2+mask")
    y = np.asarray([int(r["condition"] == "top") for r in obs])
    models, attributed = [], []
    original = original.set_index("sample_id")
    for fold in range(5):
        fit, valid, test = row_indices(obs, fold)
        recorded = workpoints.loc[fold]
        if (identity(obs, fit) != recorded["train_ids_sha256"]
                or identity(obs, valid) != recorded["calibration_ids_sha256"]):
            raise ValueError(f"Fold {fold}: source roles differ from the frozen run")
        saved = None if saved_models is None else saved_models.get(fold)
        artifact = saved["parameters"] if saved is not None else fit_artifact(
            select_matrix(matrix, fit), taken(obs, fit), y[fit], np.ones(len(fit)), "interaction",
        )
        predict = predictor(artifact)
        val_scores = predict(select_matrix(matrix, valid), taken(obs, valid))["score"]
        cut, ber = source_workpoint(val_scores, y[valid], np.ones(len(valid)))
        if abs(cut - recorded["threshold"]) > 1e-9 or abs(ber - recorded["source_validation_ber"]) > 1e-12:
            raise ValueError(f"Fold {fold}: failed to recover the original threshold")
        models.append(dict(fold=fold, parameters=artifact, threshold=float(recorded["threshold"]),
                           train_ids_sha256=recorded["train_ids_sha256"],
                           calibration_ids_sha256=recorded["calibration_ids_sha256"],
                           restored_from="saved" if saved is not None else "frozen_fit"))
        rows, selection = taken(obs, test), select_matrix(matrix, test)
        sample_ids = [f"{r['attempt']}/{r['phase']}" for r in rows]
        frame = original.loc[sample_ids].reset_index()
        intercept, grouped, score = per_group(artifact, selection, rows)
        error = np.max(np.abs(score - frame["score"]))
        if error > 1e-9 or not np.array_equal(score >= cut, frame["prediction"].astype(bool)):
            raise ValueError(f"Fold {fold}: restored scores do not match archive (max error {error})")
        frame["threshold"] = float(recorded["threshold"])
        frame["margin"] = frame["score"] - frame["threshold"]
        frame["intercept"] = intercept
        for name, values in grouped.items():
            frame[name] = values
        counts = np.asarray([r["counts"] for r in rows])
        frame["bytes"], frame["events"], frame["flows"] = counts[:, :2].sum(axis=1), counts[:, 2:4].sum(axis=1), counts[:, 4]
        frame["directions_present"] = (counts[:, 2:4] > 0).sum(axis=1)
        frame["max_recovery_error"] = error
        attributed.append(frame)
    return models, pd.concat(attributed, ignore_index=True)


def ranking_diagnostics(frame):
    label, margin = frame["label"].to_numpy(), frame["margin"].to_numpy()
    oracle_threshold, oracle = source_workpoint(margin, label, np.ones(len(frame)))
    fpr, tpr, cut = roc_curve(label, margin, drop_intermediate=False)
    metrics = measure(frame)
    return dict(**metrics, n_false_positive=int(((label == 0) & (margin >= 0)).sum()),
                diagnostic_oracle_ber=oracle, diagnostic_margin_threshold=oracle_threshold,
                **{f"tpr_at_fpr_{at}": float(tpr[fpr <= at / 100].max()) for at in (5, 10, 20, 30)}), (fpr, tpr, cut)


def stratify_pairs(frame):
    sides = frame.pivot(index="pair", columns="label", values=["bytes", "events", "flows"])
    ratio = {field: (sides[field][1] + 1) / (sides[field][0] + 1) for field in ("bytes", "events")}
    tested = {field: (r >= .5) & (r <= 2) for field, r in ratio.items()}
    tested["flows"] = sides["flows"][1] == sides["flows"][0]
    tested["all_three"] = tested["bytes"] & tested["events"] & tested["flows"]
    for field, flags in tested.items():
        for is_close in (True, False):
            chosen = frame[frame["pair"].isin(flags.index[flags == is_close])]
            if len(chosen):
                yield dict(match=field, close=is_close, **measure(chosen))


def diagnostics(frame, output):
    overall, roc, by_label, matched, substitutions = [], [], [], [], []
    group_fields = [*GROUPS, "bytes", "events", "flows", "directions_present", "margin", "score"]
    early = frame[frame["phase"] == "E"].set_index("attempt")
    for phase, rows in frame.groupby("phase"):
        for carrier, selection in [("all", rows), *rows.groupby("carrier")]:
            values, coordinates = ranking_diagnostics(selection)
            overall.append(dict(phase=phase, carrier=carrier, **values))
            roc.extend(dict(phase=phase, carrier=carrier, fpr=fpr, recall=tpr, margin_cut=cut)
                       for fpr, tpr, cut in zip(*coordinates, strict=True))
            matched.extend(dict(phase=phase, carrier=carrier, **entry) for entry in stratify_pairs(selection))
            for (label, prediction), group in selection.groupby(["label", "prediction"]):
                for field in group_fields:
                    v = group[field]
                    change = v.to_numpy() - early.loc[group["attempt"], field].to_numpy()
                    by_label.append(dict(phase=phase, carrier=carrier, label=label, prediction=prediction,
                                         field=field, n=len(group), mean=v.mean(), p10=v.quantile(.1),
                                         median=v.median(), p90=v.quantile(.9), mean_change_from_e=change.mean()))
            if phase == "E":
                continue
            for field, columns in [*((name, [name]) for name in GROUPS),
                                   ("all_scale", ["volume", "connections"]),
                                   ("scale_and_timing", ["volume", "connections", "gap_stats"])]:
                e_contribution = early.loc[selection["attempt"], columns].sum(axis=1).to_numpy()
                swapped = selection["margin"].to_numpy() + e_contribution - selection[columns].sum(axis=1).to_numpy()
                for label, name in [(0, "pure"), (1, "top")]:
                    use = selection["label"].to_numpy() == label
                    was = selection["margin"].to_numpy()[use] >= 0
                    becomes = swapped[use] >= 0
                    substitutions.append(dict(phase=phase, carrier=carrier, label=name, group=field,
                                              positive_before=was.mean(), positive_after=becomes.mean(),
                                              flipped_down=int((was & ~becomes).sum()),
                                              flipped_up=int((~was & becomes).sum())))
    for filename, table in (("diagnostics", overall), ("roc", roc), ("by-outcome", by_label),
                            ("scale-matched", matched), ("substitutions", substitutions)):
        pd.DataFrame(table).to_csv(output / f"{filename}.csv", index=False)
    frame.to_csv(output / "attributed-scores.csv.gz", index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--saved-models", type=Path)
    args = parser.parse_args()
    roster_path = args.reference / "input/windows.jsonl.gz"
    scores_path = args.reference / "results-final/predictions.csv.gz"
    work_path = args.reference / "results-final/workpoints.csv"
    receipt = read_json(args.reference / "results-final/receipt.json")
    if file_digest(roster_path) != receipt["input"]["window_sha256"] or any(
        file_digest(p) != receipt["files_sha256"][p.name] for p in (scores_path, work_path)
    ):
        raise ValueError("Reference files do not match the original W4m receipt")
    scores = canonical_comparison(pd.read_csv(scores_path, float_precision="round_trip"))
    cuts = canonical_comparison(pd.read_csv(work_path, float_precision="round_trip"))
    original = scores.query("method == 'torclue'")
    workpoints = cuts.query("method == 'torclue'").set_index("fold")
    saved = None if args.saved_models is None else {r["fold"]: r for r in records(args.saved_models)}
    models, frame = recover_models(list(records(roster_path)), original, workpoints, saved)
    args.output.mkdir(parents=True, exist_ok=False)
    diagnostics(frame, args.output)
    write_json(args.output / "torclue-models.json", models)
    write_json(args.output / "receipt.json", dict(
        reference=receipt["run_id"], observations=len(frame), pairs=frame["pair"].nunique(),
        status="diagnostic_only", target_threshold_use="in-sample descriptive envelope only",
        recovered_score_max_error=float(frame["max_recovery_error"].max()),
        source_thresholds=list(workpoints["threshold"]), finished_utc=utc_now(),
        output_digests={p.name: file_digest(p) for p in sorted(args.output.iterdir())},
    ))


if __name__ == "__main__":
    main()
