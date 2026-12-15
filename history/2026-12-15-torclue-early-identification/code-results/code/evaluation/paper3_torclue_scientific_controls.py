"""Run the final W4m E-only controls against the frozen TorClue score archive."""

import argparse
from collections import Counter
import os
from pathlib import Path
import platform
import sys

import lightgbm
import numpy as np
import pandas as pd
import scipy
import sklearn
from sklearn.metrics import roc_auc_score

from paper3_budgeted_transfer_data import FEATURES, read_json, records, utc_now, write_json, write_records
from paper3_comparison_methods import TORCLUE_SOURCE_GROUP, TORCLUE_VARIANT, canonical_method_id
from paper3_direction_a_readout import SHARED_L2
from paper3_direction_a_refinement_features import AVAILABILITY_ORDER, Matrix, assemble, blocks
from paper3_torclue_finalization import ABLATIONS, core_rows, frozen_models
from paper3_torclue_local_checks import clustered_auc_difference
from paper3_torclue_local_evaluate import (
    choose, cluster_delta, describe, design_labels, frozen_e10_source_masks, local_matrix,
    point_values, stable_identity, visit_weights,
)
from paper3_unified_recognition import LGB_PARAMS, ROUNDS, fit_artifact, predictor, select_matrix, source_workpoint
from paper3_w4m_structure_events import file_digest


SINGLE_10 = ((0, 10),)
PREFIX = ((0, 1), (0, 2), (0, 5), (0, 10))
FIVE_STARTS = ((0, 5), (2.5, 5), (5, 5))
RECIPES = {
    "V0": SINGLE_10,
    "V1": PREFIX,
    "V2": FIVE_STARTS,
    "S5": ((0, 5),),
    "V1-shift": ((0, 1), (0, 2), (5, 5), (0, 10)),
    "V2-long": ((0, 10), (2.5, 5), (5, 5)),
}
NEW_MODELS = {
    "LR13-MV": ("V0", "logistic", "V3"),
    "LGBM27-MV": ("raw", "lightgbm", "V3"),
    "LGBM-A5-MV": ("gap_rate", "lightgbm", "V3"),
    **{method: ("gap_rate", "interaction", method) for method in RECIPES},
    **{method: (method, "interaction", "V3") for method in ("C0", "C1", "C2")},
}
CONTRASTS = {
    "representation": (("LR13-1", "LR13-MV"), ("A0", "A1"), ("LGBM27-1", "LGBM27-MV"),
                       ("LR13-MV", "A1"), ("LR13-MV", "A5"), ("A1", "A5"),
                       ("LGBM27-MV", "A1"), ("LGBM27-MV", "LGBM-A5-MV"), ("LGBM-A5-MV", "A5")),
    "views": (("V0", "V1"), ("V0", "V2"), ("V0", "S5"), ("S5", "V2"), ("V1", "A5"), ("V2", "A5"),
              ("V1", "V1-shift"), ("V2", "V2-long")),
    "connections": (("C0", "A5"), ("C1", "A5"), ("C2", "A5"), ("C2", "C1")),
    "ablations": (("A1", "A2"), ("A1", "A3"), ("A2", "A4"), ("A3", "A4"), ("A4", "A5"), ("A2", "A5")),
}
SCORES = ("ber", "macro_f1", "auroc", "recall", "fpr")
WINDOW = ["attempt", "phase", "budget_s"]
IDENTITY = ["pair", "site", "fold", "carrier", "label"]
BASE_COLUMNS = ["sample_id", *WINDOW, *IDENTITY, "start_s", "connections", "events"]
ARCHIVED_STATISTICS = {"lr13": "LR13-1", "lgbm27": "LGBM27-1"}
EMBEDDERS = ("yatc", "netmamba")


def verified(directory, names):
    receipt = read_json(directory / "receipt.json")
    paths = {name: directory / name for name in names}
    for name, path in paths.items():
        if file_digest(path) != receipt["files_sha256"][name]:
            raise ValueError(f"Archived output differs from its receipt: {path}")
    return tuple(paths.values())


def target_view(row):
    return row["task"] == "regression" or (row["task"] == "fixed" and row["budget_s"] == 5)


def ledger(data):
    rows, digest = core_rows(data)
    rows = [row for row in rows if row["phase"] == "E" or (
        row["phase"] in ("M", "L") and target_view(row))]
    roster = pd.DataFrame([row for row in records(data / "windows.jsonl.gz") if row["frozen_tcp"]
                           and row["phase"] in ("E", "M", "L") and target_view(row)])
    if roster.duplicated(WINDOW).any():
        raise ValueError("The frozen target roster contains duplicate observations")
    visits = roster.loc[(roster.phase == "E") & (roster.budget_s == 10)]
    if (len(visits) != 994 or visits.pair.nunique() != 497 or visits.site.nunique() != 100
            or visits.carrier.nunique() != 5 or not (visits.groupby("pair").condition.nunique() == 2).all()
            or any(set(group.attempt) != set(visits.attempt) for _, group in roster.groupby(["phase", "budget_s"]))
            or len(roster) != 6 * len(visits)):
        raise ValueError("The ledger no longer matches the frozen five-carrier W4m cohort")
    take = np.asarray([target_view(row) for row in rows])
    target = pd.DataFrame([{**rows[i], "connections": rows[i]["counts"][4]}
                           for i in np.flatnonzero(take)])
    if set(target.sample_id) != set(roster.loc[roster.scorable, "sample_id"]):
        raise ValueError("A scorable target was lost or added")
    target["label"] = design_labels(target.to_dict("records"))
    missing = (roster.loc[~roster.scorable]
               .groupby(["phase", "budget_s", "target_state", "window_state", "condition", "events"])
               .size().rename("observations").reset_index().to_dict("records"))
    return rows, target[BASE_COLUMNS], take, digest, missing


def column_slice(matrix, indices):
    return Matrix(matrix.x[:, indices], matrix.available[:, indices], tuple(matrix.groups[i] for i in indices))


def feature_matrices(rows):
    parts = blocks(rows, 2)
    raw = assemble(parts, "V2+mask")
    full = local_matrix(raw, rows, "gap_rate")
    count = FEATURES.index("log_connections")
    direct_bits = {len(FEATURES) + AVAILABILITY_ORDER.index(name) for name in ("G3_up", "G3_down")}
    if (full.x.shape[1] != 27 or not np.allclose(full.x[:, count], np.log1p([r["counts"][4] for r in rows]))
            or not np.array_equal(full.x[:, sorted(direct_bits)], np.asarray([
                [direction["composition_available"] for direction in row["representations"]["2"]] for row in rows]))):
        raise ValueError("The registered connection count or two G3 support bits moved")
    return {"V0": assemble(parts, "V0"), "raw": raw, "gap_rate": full,
            **{ABLATIONS[name][0]: local_matrix(raw, rows, ABLATIONS[name][0]) for name in ("A2", "A3", "A4")},
            "C0": column_slice(full, [count]),
            "C1": column_slice(full, [i for i in range(27) if i != count]),
            "C2": column_slice(full, [i for i in range(27) if i not in {count, *direct_bits}])}


def source_masks(rows):
    original, full = frozen_e10_source_masks(rows)
    masks = {name: full & np.asarray([(row["start_s"], row["budget_s"]) in views for row in rows])
             for name, views in RECIPES.items()}
    if not np.array_equal(original, masks["V0"]) or any(
        rows[i]["start_s"] + rows[i]["duration_s"] > 10 for i in np.flatnonzero(full)
    ):
        raise ValueError("A source view differs from its registered E window")
    visits = {name: Counter(rows[i]["attempt"] for i in np.flatnonzero(mask))
              for name, mask in {**masks, "V3": full}.items()}
    if any(visit.keys() != visits["V0"].keys() for visit in visits.values()):
        raise ValueError("A view scheme changes the source visit roster")
    if visits["V1"] != visits["V1-shift"] or visits["V2"] != visits["V2-long"]:
        raise ValueError("A matched-view control changes the number of views for a visit")
    return {**masks, "V3": full}, {
        name: dict(sorted(Counter(counts.values()).items())) for name, counts in visits.items()}


def archived_frame(target, saved, name):
    saved = saved.set_index(WINDOW)
    base = target.set_index(WINDOW).loc[saved.index]
    if not saved.index.is_unique or not base[IDENTITY].equals(saved[IDENTITY]):
        raise ValueError(f"Archived labels, pairs, sites or folds differ for {name}")
    if "start_s" in saved and not np.array_equal(base.start_s, saved.start_s):
        raise ValueError(f"Archived start times differ for {name}")
    frame = base.assign(method=name, score=saved.score, threshold=saved.threshold, prediction=saved.prediction)
    return frame.reset_index()


def archived_results(args, target):
    ref = args.horizontal / "results-final"
    short = args.short / "W4m-5s/results-E10"
    refinement = args.short / "refinement"
    ablation = args.finalization / "ablation"
    ref_scores, ref_cuts = verified(ref, ("predictions.csv.gz", "workpoints.csv"))
    short_scores, = verified(short, ("predictions.csv.gz",))
    refine_scores, refine_models = verified(refinement, ("predictions.csv.gz", "models.jsonl.gz"))
    abl_scores, abl_models = verified(ablation, ("predictions.csv.gz", "models.jsonl.gz"))
    if read_json(short / "receipt.json")["reference_workpoint_sha256"] != file_digest(ref_cuts):
        raise ValueError("The archived 5 s predictions use a different source workpoint file")

    def load(path):
        return pd.read_csv(path, float_precision="round_trip")

    cuts = load(ref_cuts).set_index(["method", "fold"])
    protocol = args.horizontal / "protocol.json"
    if not cuts.index.is_unique or file_digest(protocol) != read_json(ref / "receipt.json")["protocol_sha256"]:
        raise ValueError("The original comparison protocol or source workpoints changed")
    layout = read_json(protocol)["windows_start_and_duration_seconds"]
    names = [*ARCHIVED_STATISTICS, *EMBEDDERS]
    ten = load(ref_scores).query("method in @names").assign(budget_s=10)
    ten["start_s"] = ten.phase.map({phase: value[0] for phase, value in layout.items()})
    for method, unfold in ten.groupby("method"):
        ten.loc[unfold.index, "threshold"] = unfold.fold.map(cuts.loc[method].threshold)
    five = load(short_scores).query("method in @ARCHIVED_STATISTICS and phase in ['E','M','L']")
    for method, unfold in five.groupby("method"):
        if not np.array_equal(unfold.threshold, unfold.fold.map(cuts.loc[method].threshold)):
            raise ValueError(f"The archived 5 s {method} cut differs from the 10 s E workpoint")
    old = pd.concat([ten, five], ignore_index=True)
    frames = [archived_frame(target, frame, ARCHIVED_STATISTICS.get(method, method))
              for method, frame in old.groupby("method")]

    ablated = load(abl_scores)
    legacy_names = {"T0": "A0", "T1": "A1", TORCLUE_VARIANT: "A5"}
    early = load(refine_scores).query("phase == 'E' and frozen_tcp and method in @legacy_names")
    early = early.loc[(early.task == "regression") | ((early.task == "fixed") & (early.budget_s == 5))]
    early = early.assign(method=early.method.map(legacy_names))
    frames.extend(archived_frame(target, frame, name) for name, frame in
                  pd.concat([ablated, early], ignore_index=True).groupby("method"))
    frozen = frozen_models(refine_models)
    saved = {(name, fold): frozen[legacy, fold] for name, legacy in (("A1", "T1"), ("A5", TORCLUE_VARIANT))
             for fold in range(5)}
    saved.update({(model["method"], model["fold"]): model for model in records(abl_models)})
    inputs = {str(path.resolve()): file_digest(path) for path in (
        ref_scores, ref_cuts, protocol, short_scores, refine_scores, refine_models, abl_scores, abl_models)}
    old_names = {**ARCHIVED_STATISTICS, "torclue": "A0"}
    source = [{"method": old_names[canonical_method_id(method)], "fold": fold, "validation_recipe": "V0",
               "threshold": cut.threshold, "ber": cut.source_validation_ber, "validation_views": cut.validation_windows,
               "validation_visits": cut.validation_windows, "train_views": cut.train_windows}
              for (method, fold), cut in cuts.iterrows() if canonical_method_id(method) in old_names]
    return frames, saved, source, inputs


def observation_weights(rows, indices, *, per_view=False):
    attempts = pd.Series([rows[i]["attempt"] for i in indices])
    weights = (1. / attempts.map(attempts.value_counts()).to_numpy() if per_view
               else visit_weights(rows, indices))
    if not np.allclose(pd.Series(weights).groupby(attempts).sum(), 1., rtol=0., atol=1e-12):
        raise ValueError("A source visit does not have unit total weight")
    return weights


def fit_and_evaluate(rows, matrices, masks, target, take, saved):
    labels, folds = design_labels(rows), np.asarray([row["fold"] for row in rows])
    frames, models, validation = [], [], []
    for fold in range(5):
        cal = (fold + 1) % 5
        fit_role = (folds != fold) & (folds != cal)
        valid, = np.nonzero(masks["V3"] & (folds == cal))
        test, = np.nonzero(take & (folds == fold))
        all_fit, = np.nonzero(masks["V3"] & fit_role)
        sites = [{rows[i]["site"] for i in index} for index in (all_fit, valid, test)]
        if [len(group) for group in sites] != [60, 20, 20] or len(set.union(*sites)) != 100:
            raise ValueError(f"Fold {fold} differs from the registered site roles")
        val_rows = [rows[i] for i in valid]
        val_weights = observation_weights(rows, valid)
        val_hash = stable_identity(rows, valid)
        for name in (*NEW_MODELS, "A1", "A2", "A3", "A4", "A5"):
            archived = saved.get((name, fold))
            if name in NEW_MODELS:
                rep, readout, recipe = NEW_MODELS[name]
                fit, = np.nonzero(masks[recipe] & fit_role)
                fit_rows = [rows[i] for i in fit]
                weights = observation_weights(rows, fit, per_view=name == "V2-long")
                parameters = fit_artifact(select_matrix(matrices[rep], fit), fit_rows, labels[fit], weights, readout)
                if name == "LGBM-A5-MV":
                    original = saved["A5", fold]["parameters"]
                    for key in ("center", "scale", "levels", "groups"):
                        if not np.array_equal(parameters[key], original[key]):
                            raise ValueError(f"The A5 tree control changes the input transform: {key}")
            else:
                rep, recipe, fit = ABLATIONS[name][0], "V3", all_fit
                parameters = archived["parameters"]
            fit_hash = stable_identity(rows, fit)
            if archived and (archived["representation"] != rep or archived["train_sha256"] != fit_hash
                             or archived["validation_sha256"] != val_hash):
                raise ValueError(f"Frozen model {name} has different source views")
            if parameters["levels"]:
                raise ValueError(f"{name} unexpectedly uses condition columns")
            predict = predictor(parameters)
            scores = predict(select_matrix(matrices[rep], valid), val_rows)["score"]
            cut, ber = source_workpoint(scores, labels[valid], val_weights)
            if archived:
                if not np.allclose([cut, ber], [archived["threshold"], archived["validation_ber"]], rtol=0., atol=1e-10):
                    raise ValueError(f"{name} failed to reproduce its archived source workpoint")
                cut = archived["threshold"]
            counts = np.bincount(2 * labels[valid] + (scores >= cut), weights=val_weights, minlength=4)
            values = {key: float(value) for key, value in point_values(counts).items()}
            validation.append(dict(method=name, fold=fold, source_valid_fold=cal, threshold=cut,
                                   train_recipe=recipe, validation_recipe="V3", train_views=len(fit),
                                   train_visits=len({rows[i]["attempt"] for i in fit}), validation_views=len(valid),
                                   validation_visits=len({row["attempt"] for row in val_rows}),
                                   train_sha256=fit_hash, validation_sha256=val_hash, **values,
                                   auroc=roc_auc_score(labels[valid], scores, sample_weight=val_weights)))
            if not archived:
                models.append(dict(method=name, fold=fold, train_group=TORCLUE_SOURCE_GROUP, representation=rep,
                                   train_recipe=recipe, train_sha256=fit_hash, validation_sha256=val_hash,
                                   threshold=cut, validation_ber=ber, parameters=parameters))
            # A2–A4 already have M/L outputs. The E supplement uses those same saved readouts.
            if name in ("A1", "A5"):
                continue
            idx = test if not archived else np.asarray([i for i in test if rows[i]["phase"] == "E"])
            score = predict(select_matrix(matrices[rep], idx), [rows[i] for i in idx])["score"]
            base = target.set_index("sample_id").loc[[rows[i]["sample_id"] for i in idx]]
            frames.append(base.assign(method=name, score=score, threshold=cut,
                                      prediction=(score >= cut).astype(int)).reset_index())
        print(f"Fold {fold} completed", flush=True)
    return frames, models, validation


def compare(before, after, study, scope, phase, budget):
    a, b = (frame.sort_values("sample_id").reset_index(drop=True) for frame in (before, after))
    if not a[["sample_id", *IDENTITY]].equals(b[["sample_id", *IDENTITY]]):
        raise ValueError("A comparison lost the common site and observation identities")
    lhs, rhs = describe(a), describe(b)
    return dict(study=study, scope=scope, phase=phase, budget_s=budget,
                reference=a.method.iat[0], method=b.method.iat[0], observations=len(a), sites=lhs["sites"],
                **{f"{key}_delta": rhs[key] - lhs[key] for key in SCORES},
                **cluster_delta(a, b), **clustered_auc_difference(a, b))


def summary(frame, method, scope, phase, budget, candidates):
    pure, top = (frame[frame.label == label] for label in (0, 1))
    return dict(method=method, scope=scope, phase=phase, budget_s=budget, candidate_windows=candidates,
                **describe(frame),
                pure_one=int((pure.connections == 1).sum()), top_one=int((top.connections == 1).sum()),
                pure_median_events=pure.events.median(), top_median_events=top.events.median())


def result_tables(predictions):
    metrics, deltas = [], []
    connection_models = {"C0", "C1", "C2", "A5"}
    for (phase, budget), cell in predictions.groupby(["phase", "budget_s"]):
        groups = dict(tuple(cell.groupby("method")))
        for name, frame in groups.items():
            metrics.append(summary(frame, name, "eligible", phase, budget, 994))
        for study, comparisons in CONTRASTS.items():
            for before, after in comparisons:
                deltas.append(compare(groups[before], groups[after], study, "eligible", phase, budget))

        counts = groups["A5"].pivot(index="pair", columns="label", values="connections").dropna()
        counts.columns = ["pure", "top"]
        same = counts[counts.pure == counts.top]
        scopes = {"equal_count": same.index, "both_one": same[same.pure == 1].index,
                  "both_multiple": same[same.pure > 1].index}
        for scope in (*scopes, "single_connection"):
            parts = {name: (groups[name][groups[name].pair.isin(scopes[scope])] if scope in scopes
                            else groups[name][groups[name].connections == 1]) for name in sorted(connection_models)}
            for name, frame in parts.items():
                if len(frame):
                    metrics.append(summary(frame, name, scope, phase, budget, len(frame)))
                else:
                    metrics.append(dict(method=name, scope=scope, phase=phase, budget_s=budget,
                                        observations=0, sites=0, paired=0, top=0, pure=0))
            if scope == "equal_count" and len(same):
                for before in ("C0", "C2"):
                    deltas.append(compare(parts[before], parts["A5"], "connections", scope, phase, budget))

    for method in EMBEDDERS:
        original = predictions[predictions.method == method]
        counts = original.pivot(index="attempt", columns="phase", values="connections")
        same = counts.index[counts.E == counts.M]
        for scope, frame in (("eligible", original), ("count_unchanged_E_M", original[original.attempt.isin(same)])):
            early, middle = (frame[frame.phase == phase] for phase in ("E", "M"))
            if scope != "eligible":
                for part in (early, middle):
                    metrics.append(summary(part, method, scope, part.phase.iat[0], 10, len(same)))
            deltas.append(compare(early.assign(sample_id=early.attempt), middle.assign(sample_id=middle.attempt),
                                  "embedding_phase", scope, "M-E", 10))
    return pd.DataFrame(metrics), pd.DataFrame(deltas)


def validate_predictions(target, predictions):
    expected = target.set_index("sample_id")
    for method, frame in predictions.groupby("method"):
        roster = expected if method not in EMBEDDERS else expected[expected.budget_s == 10]
        scored = frame.set_index("sample_id")
        if (not scored.index.is_unique or not roster[IDENTITY].sort_index().equals(scored[IDENTITY].sort_index())
                or not np.isfinite(frame[["score", "threshold"]]).to_numpy().all()
                or not np.array_equal(frame.prediction, frame.score >= frame.threshold)):
            raise ValueError(f"{method} has inconsistent target identities, scores or decisions")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for name in ("data", "horizontal", "short", "finalization"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh output directory")
    started = utc_now()
    rows, target, take, data_hash, missing = ledger(args.data)
    masks, view_counts = source_masks(rows)
    frames, saved, old_source, inputs = archived_results(args, target)
    new_frames, models, source = fit_and_evaluate(rows, feature_matrices(rows), masks, target, take, saved)
    predictions = pd.concat([*frames, *new_frames], ignore_index=True)
    validate_predictions(target, predictions)
    metrics, deltas = result_tables(predictions)

    args.output.mkdir(parents=True, exist_ok=False)
    metrics.to_csv(args.output / "metrics.csv", index=False)
    deltas.to_csv(args.output / "contrasts.csv", index=False)
    pd.DataFrame([*source, *old_source]).to_csv(args.output / "source-validation.csv", index=False)
    predictions.to_csv(args.output / "predictions.csv.gz", index=False)
    write_records(args.output / "models.jsonl.gz", models)
    dependency_paths = {name: Path(sys.modules[name].__file__).resolve() for name in (
        "paper3_a1_stage_evaluate", "paper3_direction_a_readout", "paper3_direction_a_features",
        "paper3_direction_a_refinement_features", "paper3_torclue_local_evaluate", "paper3_torclue_finalization",
        "paper3_torclue_local_checks", "paper3_unified_recognition", "paper3_compare_w4m_evaluate")}
    write_json(args.output / "receipt.json", dict(
        status="complete", run_id=args.output.parent.name, argv=sys.argv, started_utc=started, finished_utc=utc_now(),
        code_sha256=file_digest(Path(__file__)), python=platform.python_version(), python_executable=sys.executable,
        dependencies={name: dict(path=str(path), sha256=file_digest(path)) for name, path in dependency_paths.items()},
        environment={key: os.environ.get(key) for key in ("PYTHONPATH", "PYTHONNOUSERSITE", "PYTHONDONTWRITEBYTECODE",
                     "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")},
        sklearn=sklearn.__version__, numpy=np.__version__, scipy=scipy.__version__, pandas=pd.__version__,
        lightgbm=lightgbm.__version__, lightgbm_params=LGB_PARAMS, lightgbm_rounds=ROUNDS, linear_l2=SHARED_L2,
        inputs_sha256={**inputs, str((args.data / "windows.jsonl.gz").resolve()): data_hash},
        source_settings=dict(recipes_start_duration_s=RECIPES, frozen_view_count_by_visit=view_counts,
                             frozen_view_specs_start_duration_s=sorted({(row["start_s"], row["budget_s"])
                                 for i, row in enumerate(rows) if masks["V3"][i]}),
                             weighting="unit visit mass, equally across budgets then starts; equal views for V2-long",
                             validation="new models and A1–A5 use V3; single-window baselines retain archived E10 cuts",
                             folds="test k, validate (k+1)%5, train on remaining three site folds"),
        fitted_methods=NEW_MODELS, fitted_models=len(models), scored_rows=len(predictions),
        cohort=dict(pairs=497, visits=994, sites=100, tcp_carriers=sorted(target.carrier.unique()), unscorable=missing),
        bootstrap=dict(seed=13, replicates=2000, cluster="site", paired=True, intervals="percentile 95%"),
        files_sha256={path.name: file_digest(path) for path in sorted(args.output.iterdir())},
    ))


if __name__ == "__main__":
    main()
