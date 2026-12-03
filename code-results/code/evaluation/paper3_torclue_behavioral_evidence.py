#!/usr/bin/env python3
"""Measure how much of the frozen W4m discrimination requires absolute lengths."""

import argparse
from collections import Counter
from pathlib import Path
import platform

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score, roc_curve

from paper3_budgeted_transfer_data import FEATURES, records, utc_now, write_json, write_records
from paper3_direction_a_refinement_features import Matrix, assemble, blocks
from paper3_evidence_guided_readout import COORDINATES
from paper3_torclue_local_evaluate import IDS, describe, design_labels, stable_identity
from paper3_torclue_scientific_controls import column_slice, compare, ledger, observation_weights, source_masks, verified
from paper3_torclue_structure_readout import COUNT_INDEX, DIRECT_SUPPORT, behavior_columns
from paper3_unified_recognition import LGB_PARAMS, ROUNDS, fit_artifact, predictor, select_matrix, source_workpoint
from paper3_w4m_structure_events import file_digest


LENGTHS = tuple(range(5, 9))
BEHAVIOR = tuple(i for i in range(len(COORDINATES)) if i not in {COUNT_INDEX, *DIRECT_SUPPORT})
SINGLE = {name: i for i, name in enumerate(FEATURES) if i in (*range(4), *LENGTHS)}
FEATURE_SETS = {
    "F0": (COUNT_INDEX,),
    "F1-rule": (5,), "F1-LR": (5,), "F1-tree": (5,),
    "F2": (5, 7), "F3": LENGTHS, "F4": (*range(4), *LENGTHS),
    "F5": tuple(i for i in BEHAVIOR if i not in LENGTHS),
    "F6": tuple(i for i in BEHAVIOR if i not in (*LENGTHS, 0, 1)),
    "F7": BEHAVIOR, "F8": tuple(range(len(COORDINATES))),
    **{f"Q:{name}": (i,) for name, i in SINGLE.items() if i != 5},
}
REFERENCES = {"F0": "C0", "F7": "D3", "F8": "LGBM27-MV"}
PRIMARY_CONTRASTS = [("F7", m) for m in ("F1-rule", "F1-LR", "F1-tree", "F2", "F3", "F4", "F5", "F6")]


def matrices(rows):
    raw = assemble(blocks(rows, 2), "V2+mask")
    if raw.x.shape[1] != len(COORDINATES) or not np.array_equal(raw.x[:, BEHAVIOR],
                                                               behavior_columns(raw, omit_support=True).x):
        raise ValueError("Length controls differ from the registered D1/D3 layout")
    return {name: column_slice(raw, list(indices)) for name, indices in FEATURE_SETS.items()}


def relative_matrices(rows, absolute):
    up, down, n_up, n_down, _ = np.asarray([r["counts"] for r in rows], dtype=float).T
    if np.any(up + down <= 0) or np.any((up > 0) != (n_up > 0)) or np.any((down > 0) != (n_down > 0)):
        raise ValueError("Byte volume and event support disagree")
    both = (n_up > 0) & (n_down > 0)
    mean_ratio = np.log(np.maximum(up, 1) / np.maximum(n_up, 1)) - np.log(np.maximum(down, 1) / np.maximum(n_down, 1))
    relative = np.asarray([[direction["marginal"][2] for direction in r["representations"]["2"]] for r in rows])
    values = np.column_stack((up / (up + down), mean_ratio, relative))
    support = np.column_stack((both, both, n_up >= 2, n_down >= 2))
    shape = Matrix(values, support, ("bidirectional", "bidirectional", "within_direction", "within_direction"))
    hybrid = Matrix(np.column_stack((absolute.x, shape.x)), np.column_stack((absolute.available, shape.available)),
                    absolute.groups + shape.groups)
    return {"P2": shape, "P3": hybrid}


def frame_from_rows(rows):
    frame = pd.DataFrame([{key: row[key] for key in IDS} for row in rows])
    frame[["up_bytes", "down_bytes", "up_events", "down_events", "connections"]] = [r["counts"] for r in rows]
    frame["label"] = design_labels(rows)
    frame["task_origin"] = [r.get("source_campaign", "") for r in rows]
    return frame


def fit_one(name, matrix, rows, labels, train, valid):
    training, validation = ([rows[i] for i in role] for role in (train, valid))
    w_fit, w_valid = (observation_weights(rows, role) for role in (train, valid))
    if set(labels[train]) != {0, 1} or set(labels[valid]) != {0, 1}:
        raise ValueError(f"{name} lacks source classes")
    if name == "F1-rule" or name.startswith("Q:"):
        train_auc = roc_auc_score(labels[train], matrix.x[train, 0], sample_weight=w_fit)
        direction = -1 if train_auc < .5 else 1
        params = dict(readout="threshold", direction=direction, train_raw_auroc=train_auc)
    else:
        params = fit_artifact(select_matrix(matrix, train), training, labels[train], w_fit,
                              "logistic" if name == "F1-LR" else "lightgbm")
    validation_scores = score_model(params, matrix, rows, valid)
    threshold, validation_ber = source_workpoint(validation_scores, labels[valid], w_valid)
    return dict(method=name, parameters=params, threshold=threshold, validation_ber=validation_ber,
                train_views=len(train), validation_views=len(valid), train_visits=len({r["attempt"] for r in training}),
                validation_visits=len({r["attempt"] for r in validation}), train_sha256=stable_identity(rows, train),
                validation_sha256=stable_identity(rows, valid))


def score_model(params, matrix, rows, indices):
    if params["readout"] == "threshold":
        return params["direction"] * matrix.x[indices, 0]
    return predictor(params)(select_matrix(matrix, indices), [rows[i] for i in indices])["score"]


def score_frame(frame, rows, matrix, indices, name, model, **meta):
    values = score_model(model["parameters"], matrix, rows, indices)
    if not np.isfinite(values).all():
        raise ValueError(f"Nonfinite held-out scores for {name}")
    threshold = model["threshold"]
    return frame.iloc[indices].assign(method=name, score=values, threshold=threshold,
                                      prediction=(values >= threshold).astype(int), **meta)


def complete(frame):
    return frame[frame.groupby(["pair", "start_s"], dropna=False).label.transform("nunique") == 2]


def scopes(frame, sparse=False):
    one = frame[frame.connections == 1]
    both_one = complete(one)
    pairs = complete(frame)
    same_count = pairs[pairs.groupby(["pair", "start_s"]).connections.transform("nunique") == 1]
    cells = {"all": frame, "paired": pairs, "equal_count": same_count, "single": one, "both_one": both_one}
    if sparse:
        up, down = both_one.up_events, both_one.down_events
        cells.update(both_up1=complete(both_one[up == 1]), both_up2plus=complete(both_one[up >= 2]),
                     both_up0=complete(both_one[up == 0]), both_bidir=complete(both_one[(up > 0) & (down > 0)]),
                     both_unidir=complete(both_one[(up == 0) | (down == 0)]),
                     both_relative_shape=complete(both_one[(up >= 2) & (down >= 2)]))
    return cells


def diagnostic_ber(frame):
    """Average target-side diagnostic optima by class within the eligible target folds."""
    optima, weights = [], []
    for _, fold in frame.groupby("fold"):
        if fold.label.nunique() == 2:
            fpr, tpr, _ = roc_curve(fold.label, fold.score)
            optima.append(float(np.min(.5 * (1 + fpr - tpr))))
            weights.append(2 * fold.label.sum() * (len(fold) - fold.label.sum()) / len(fold))
    return np.average(optima, weights=weights) if optima else np.nan


def metrics(frame):
    if frame.empty:
        return {"observations": 0, "sites": 0, "top": 0, "pure": 0, "paired": 0}
    result = describe(frame)
    result["diagnostic_target_ber"] = diagnostic_ber(frame)
    for label in (0, 1):
        subset = frame[frame.label == label]
        margins = subset.score - subset.threshold
        if len(margins):
            for key, q in zip(("q25", "median", "q75"), (.25, .5, .75), strict=True):
                result[f"margin_{label}_{key}"] = margins.quantile(q)
    return result


def feature_profiles(frame, rows, columns, **meta):
    """Report raw direction and source-directed score on the same observations."""
    out = []
    for name, index in columns.items():
        method = "F1-rule" if index == 5 else f"Q:{name}"
        feature = frame[frame.method == method]
        if feature.empty:
            continue
        raw = np.array([rows[i]["stats"][index] for i in feature.index])
        use_bytes = index < 4
        if use_bytes:
            raw = np.rint(np.expm1(raw))
        original = feature.assign(raw=raw)
        for scope, subset in scopes(original).items():
            if subset.empty:
                out.append(dict(**meta, scope=scope, feature=name, **metrics(subset)))
                continue
            pairs = complete(subset).pivot(index=["pair", "start_s"], columns="label", values="raw")
            theta = ((pairs[1] > pairs[0]) + .5 * (pairs[1] == pairs[0])).mean() if len(pairs) else np.nan
            summary = dict(theta_raw=theta, signed_effect=2 * theta - 1,
                           **{f"{label}_{key}": group.raw.quantile(q)
                              for label, group in subset.groupby("label")
                              for key, q in zip(("p10", "p25", "median", "p75", "p90"), (.1, .25, .5, .75, .9), strict=True)})
            for direction in (0, 1):
                mask = subset[(subset.up_events if direction == 0 else subset.down_events) > 0]
                if index in ((0, 2, 5, 6) if direction == 0 else (1, 3, 7, 8)):
                    correct = complete(mask).pivot(index=["pair", "start_s"], columns="label", values="raw")
                    summary["positive_direction_pairs"] = len(correct)
                    summary["theta_positive_direction"] = (((correct[1] > correct[0]) + .5 * (correct[1] == correct[0])).mean()
                                                             if len(correct) else np.nan)
            out.append(dict(**meta, scope=scope, feature=name, **metrics(subset), **summary))
    return out


def split_nodes(bank, indices, tag):
    result = []
    for model in bank:
        params = model["parameters"]
        if params["readout"] != "lightgbm" or model["method"] not in indices:
            continue
        columns = indices[model["method"]]
        tree = lgb.Booster(model_str=params["booster"])
        pending = [item["tree_structure"] for item in tree.dump_model()["tree_info"]]
        for node in pending:
            if "split_index" not in node:
                continue
            pending.extend([node["left_child"], node["right_child"]])
            j = node["split_feature"]
            if j >= len(columns) or columns[j] not in LENGTHS:
                continue
            val = float(node["threshold"]) * params["scale"][j] + params["center"][j]
            result.append(dict(tag=tag, fold=model["fold"], method=model["method"], feature=COORDINATES[columns[j]],
                               cutoff_log=val, byte_equivalent=np.expm1(val) if columns[j] in {5, 7} else np.nan,
                               gain=node["split_gain"], training_node_mass=node["internal_weight"]))
    return result


def reference_bank(controls, structure):
    control_path, = verified(controls, ("models.jsonl.gz",))
    structure_path, = verified(structure, ("models.jsonl.gz",))
    previous, = verified(structure, ("predictions.csv.gz",))
    saved = list(records(control_path)) + list(records(structure_path))
    return ({(name, r["fold"]): r for name, original in REFERENCES.items() for r in saved if r["method"] == original},
            previous, (control_path, structure_path))


def write_run(output, started, inputs, tables, models, **details):
    output.mkdir(parents=True, exist_ok=False)
    for name, table in tables.items():
        pd.DataFrame(table).to_csv(output / name, index=False)
    if models:
        write_records(output / "models.jsonl.gz", models)
    write_json(output / "receipt.json", dict(
        status="complete", started_utc=started, finished_utc=utc_now(), python=platform.python_version(),
        lightgbm=lgb.__version__, numpy=np.__version__, source_sha256=file_digest(Path(__file__)),
        inputs_sha256={str(path): file_digest(path) for path in inputs},
        files_sha256={p.name: file_digest(p) for p in output.iterdir()},
        lightgbm_parameters=LGB_PARAMS, boosting_rounds=ROUNDS, bootstrap=dict(replicates=2000, seed=13, unit="site"),
        **details))


def single_length_trees(args, started, rows, source, target, frame, matrix):
    references, = verified(args.single_tree_reference, ("predictions.csv.gz",))
    stats = pd.read_csv(references, float_precision="round_trip")
    stats = stats[(stats.method.isin({"F1-tree", "F7"})) & (stats.budget_s == 5) & stats.phase.isin({"M", "L"})]
    ids = frame.fold.to_numpy()
    labels = frame.label.to_numpy()
    additional = {f"T:{FEATURES[i]}": matrix[f"Q:{FEATURES[i]}"] for i in LENGTHS if i != 5}
    scored, bank = [], []
    take = target & (frame.budget_s.to_numpy() == 5) & frame.phase.isin({"M", "L"}).to_numpy()
    for fold in range(5):
        calibration = (fold + 1) % 5
        fit = np.flatnonzero(source["V3"] & (ids != fold) & (ids != calibration))
        valid = np.flatnonzero(source["V3"] & (ids == calibration))
        test = np.flatnonzero(take & (ids == fold))
        for name, values in additional.items():
            model = fit_one(name, values, rows, labels, fit, valid)
            bank.append(dict(model, fold=fold))
            scored.append(score_frame(frame, rows, values, test, name, model))
    predictions = pd.concat([stats, *scored], ignore_index=True)
    summary, contrasts = [], []
    for phase, cell in predictions.groupby("phase"):
        ref = scopes(cell[cell.method == "F7"], sparse=True)
        for method, group in cell.groupby("method"):
            by_scope = scopes(group, sparse=True)
            for scope in ("all", "both_one", "both_up1"):
                piece = by_scope[scope]
                summary.append(dict(phase=phase, budget_s=5, method=method, scope=scope, **metrics(piece)))
                if method.startswith("T:") and scope == "both_one":
                    contrasts.append(compare(ref[scope], piece, "single_length_coordinate", scope, phase, 5))
    write_run(args.output, started, [args.data / "windows.jsonl.gz", references], {
        "single-tree-metrics.csv": summary, "single-tree-contrasts.csv": contrasts, "predictions.csv.gz": predictions,
    }, bank, fitted_models=len(bank), source_roles="same frozen site-isolated W4m V3; additional single-coordinate trees",
              argv={key: str(value) for key, value in vars(args).items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for key in ("data", "controls", "structure"):
        parser.add_argument(f"--{key}", type=Path, required=True)
    parser.add_argument("--single-tree-reference", type=Path, help="Run remaining single-coordinate trees against this minimal run.")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    started = utc_now()
    rows, roster, target, _, missing = ledger(args.data)
    source, view_counts = source_masks(rows)
    matrix = matrices(rows)
    frame = frame_from_rows(rows)
    if args.single_tree_reference:
        single_length_trees(args, started, rows, source, target, frame, matrix)
        return
    labels, folds = frame.label.to_numpy(), frame.fold.to_numpy()
    archived, previous, inputs = reference_bank(args.controls, args.structure)
    panels, bank = [], []
    for fold in range(5):
        calibration = (fold + 1) % 5
        fit = np.flatnonzero(source["V3"] & (folds != fold) & (folds != calibration))
        valid = np.flatnonzero(source["V3"] & (folds == calibration))
        test = np.flatnonzero(target & (folds == fold))
        sites = [set(frame.iloc[i].site) for i in (fit, valid, test)]
        if list(map(len, sites)) != [60, 20, 20] or len(set.union(*sites)) != 100:
            raise ValueError("Site roles differ from the frozen protocol")
        for name, values in matrix.items():
            if name in REFERENCES:
                model = archived[name, fold]
                if any(model[key] != stable_identity(rows, role)
                       for key, role in (("train_sha256", fit), ("validation_sha256", valid))):
                    raise ValueError(f"Archived model and views disagree for {name}/{fold}")
                model = dict(model, method=name, reused=REFERENCES[name])
            else:
                model = fit_one(name, values, rows, labels, fit, valid)
            bank.append(dict(model, fold=fold))
            panels.append(score_frame(frame, rows, values, test, name, model))
    predictions = pd.concat(panels)
    historical = pd.read_csv(previous, float_precision="round_trip")
    errors = {}
    for name, prior in REFERENCES.items():
        current = predictions[predictions.method == name].set_index("sample_id").sort_index()
        old = historical[historical.method == prior].set_index("sample_id").sort_index()
        if not current.index.equals(old.index) or not current[["label", "fold", "prediction"]].equals(
                old[["label", "fold", "prediction"]]):
            raise ValueError(f"Historical windows or predictions differ for {name}")
        errors[name] = float(np.max(np.abs(current.score - old.score)))
        if errors[name] > 1e-9:
            raise ValueError(f"Archived scores do not replay for {name}: {errors[name]}")
    summaries, profiles, contrasts = [], [], []
    for (phase, budget), cell in predictions.groupby(["phase", "budget_s"]):
        out = dict(phase=phase, budget_s=budget)
        if cell.sample_id.nunique() != len(roster[(roster.phase == phase) & (roster.budget_s == budget)]):
            raise ValueError("Main target denominator changed")
        for name, group in cell.groupby("method"):
            if name.startswith("Q:"):
                continue
            for scope, sub in scopes(group, sparse=budget == 5).items():
                summaries.append(dict(**out, scope=scope, method=name, **metrics(sub)))
        profiles.extend(feature_profiles(cell, rows, SINGLE, **out, carrier="all"))
        if budget == 5:
            for carrier, group in cell.groupby("carrier"):
                profiles.extend(feature_profiles(group, rows, {name: SINGLE[name] for name in
                                                 ("up_log_size_mean", "down_log_size_mean")}, **out, carrier=carrier))
        if phase in {"M", "L"} and budget == 5:
            scope_ids = scopes(cell[cell.method == "F7"], sparse=True)
            for scope in ("all", "both_one", "both_up1"):
                selected = cell[cell.sample_id.isin(scope_ids[scope].sample_id)]
                if selected.empty:
                    continue
                for before, after in PRIMARY_CONTRASTS if scope != "both_up1" else [("F7", "F1-rule"), ("F7", "F3")]:
                    contrasts.append(compare(selected[selected.method == before], selected[selected.method == after],
                                             "minimum_information", scope, phase, budget))
    model_overview = [{k: v for k, v in r.items() if k != "parameters"} |
                      {k: v for k, v in r["parameters"].items() if k in {"direction", "train_raw_auroc", "readout"}}
                      for r in bank]
    write_run(args.output, started, [args.data / "windows.jsonl.gz", *inputs, previous], dict(
        **{"metrics.csv": summaries, "feature-profiles.csv": profiles, "contrasts.csv": contrasts,
           "length-splits.csv": split_nodes(bank, FEATURE_SETS, "W4m"), "source-workpoints.csv": model_overview,
           "predictions.csv.gz": predictions}), bank, feature_sets={name: [COORDINATES[i] for i in columns]
              for name, columns in FEATURE_SETS.items()}, source_view_support=view_counts, reference_errors=errors,
              missing=missing, source_roles="test k; validation (k+1)%5; remaining fit; V3 visit equality",
              fitted_models=sum(r["method"] not in REFERENCES for r in bank), argv=vars(args) | {
                  key: str(value) for key, value in vars(args).items()})


if __name__ == "__main__":
    main()
