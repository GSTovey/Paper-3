"""Evaluate connection-conditioned behavior evidence on the frozen W4m cohort."""

import argparse
import os
from pathlib import Path
import sys

import lightgbm
import numpy as np
import pandas as pd
import scipy
import sklearn
from sklearn.metrics import roc_auc_score, roc_curve

from paper3_budgeted_transfer_data import records, utc_now, write_json, write_records
from paper3_direction_a_readout import CONDITION_L2, SHARED_L2
from paper3_direction_a_refinement_features import Matrix, assemble, blocks
from paper3_evidence_guided_readout import COORDINATES
from paper3_torclue_local_evaluate import describe, design_labels, point_values, stable_identity
from paper3_torclue_scientific_controls import (
    compare, ledger, observation_weights, source_masks, validate_predictions, verified,
)
from paper3_torclue_structure_readout import (
    COUNT_INDEX, DIRECT_SUPPORT, STRUCTURE_SMOOTHING, behavior_columns, joint_artifact, joint_scores,
    residual_scores, split_scores, structure_evidence,
)
from paper3_unified_recognition import LGB_PARAMS, ROUNDS, fit_artifact, predictor, select_matrix, source_workpoint
from paper3_w4m_structure_events import file_digest


STAGE1 = ("C0", "A1", "A2", "A5", "LGBM27-MV", "LGBM-A5-MV")
ARCHIVE = (*STAGE1, "C1", "C2", "LGBM27-1")
TREE = "LGBM27-MV"
ALL_FIT = {
    "D2": ("minus_count", "lightgbm", "V3"),
    "D3": ("behavior", "lightgbm", "V3"),
    "D3-LR": ("behavior", "logistic", "V3"),
    "D1-S5": ("raw", "lightgbm", "S5"),
    "D1-V2": ("raw", "lightgbm", "V2"),
}
EXPERTS = {"D4-LR": "logistic", "D4-tree": "lightgbm"}
JOINT_REFERENCES = ("C0", "A2", "A5", TREE, "LGBM-A5-MV", "D4-tree")
PAIRED = {
    "single_connection": (("A5", TREE), ("A5", "LGBM-A5-MV"), ("C0", TREE)),
    "behavior_controls": ((TREE, "D2"), (TREE, "D3"), ("D2", "D3"), ("D3-LR", "D3"),
                          ("C2", "D3"), ("D1-S5", "D1-V2"), ("D1-V2", TREE)),
    "joint_method": tuple((ref, name) for name in ("J", "R") for ref in JOINT_REFERENCES)
                    + (("J0", "J"), ("D4-LR", "D4-tree")),
}
FPR_LIMITS = (0., .01, .05, .10)
FEATURE_NAMES = ("up_bytes", "down_bytes", "up_events", "down_events", "connections", *COORDINATES[5:],
                 "up_byte_share", "up_event_share", "up_gap_support", "down_gap_support")


def source_support(rows, mask, folds, counts, labels):
    specs = [(r["budget_s"], r["start_s"]) for r in rows]
    groups = {spec: np.asarray([key == spec for key in specs]) for spec in sorted({specs[i] for i in np.flatnonzero(mask)})}
    result = []
    for fold in range(-1, 5):
        cal = (fold + 1) % 5
        roles = {"archive": mask} if fold == -1 else {
            "train": mask & (folds != fold) & (folds != cal), "validation": mask & (folds == cal)}
        for role, keep in roles.items():
            idx = np.flatnonzero(keep)
            weight = observation_weights(rows, idx)
            for (budget, start), selector in {(-1, -1): mask, **groups}.items():
                for layer in ("one", "multiple"):
                    for label in (0, 1):
                        g = selector[idx] & ((counts[idx] == 1) == (layer == "one")) & (labels[idx] == label)
                        take = idx[g]
                        result.append(dict(fold=fold, role=role, budget_s=budget, start_s=start, layer=layer,
                                           label=label, views=len(take), mass=weight[g].sum(),
                                           visits=len({rows[i]["attempt"] for i in take}),
                                           sites=len({rows[i]["site"] for i in take})))
    return pd.DataFrame(result)


def train_and_score(rows, target, take, masks, matrices, counts, labels, folds, saved):
    target_by_id = target.set_index("sample_id")
    output, workpoints, bank, tree_contrib = [], [], [], []
    for fold in range(5):
        cal = (fold + 1) % 5
        fit_role = (folds != fold) & (folds != cal)
        fit = np.flatnonzero(masks["V3"] & fit_role)
        valid = np.flatnonzero(masks["V3"] & (folds == cal))
        test = np.flatnonzero(take & (folds == fold))
        fit_single, valid_single = counts[fit] == 1, counts[valid] == 1
        train_weight, valid_weight = (observation_weights(rows, idx) for idx in (fit, valid))
        ids_valid = stable_identity(rows, valid)
        index_data = {name: [rows[i] for i in idx] for name, idx in (("valid", valid), ("test", test))}
        base = target_by_id.loc[[r["sample_id"] for r in index_data["test"]]]
        test_count, val_count, fit_count = counts[test], counts[valid], counts[fit]

        for name in ("C0", TREE):
            archived = saved[name, fold]
            if (archived["train_sha256"] != stable_identity(rows, fit) or archived["validation_sha256"] != ids_valid):
                raise ValueError(f"{name} does not bind to the registered W4m source views in fold {fold}")

        def evaluate(parameters, matrix, index, split):
            return predictor(parameters)(select_matrix(matrix, index), index_data[split])["score"]

        def publish(name, val_score, test_score, artifact, *, cut=None, cal_scope="V3", conditional_cut=None):
            if cut is None:
                cut, _ = source_workpoint(val_score, labels[valid], valid_weight)
            val_class = val_score >= cut
            values = point_values(np.bincount(2 * labels[valid] + val_class, weights=valid_weight, minlength=4))
            workpoints.append(dict(method=name, fold=fold, validation_fold=cal, validation_sha256=ids_valid,
                                   train_views=artifact["train_views"], training=artifact["training"],
                                   conditional_cut=conditional_cut, calibration=cal_scope, threshold=cut,
                                   auroc=roc_auc_score(labels[valid], val_score, sample_weight=valid_weight),
                                   **{key: float(value) for key, value in values.items()}))
            output.append(base.assign(method=name, score=test_score, threshold=cut,
                                      prediction=(test_score >= cut).astype(int)).reset_index())
            bank.append(dict(method=name, fold=fold, threshold=cut, validation_sha256=ids_valid, **artifact))

        for name, (rep, head, recipe) in ALL_FIT.items():
            idx = np.flatnonzero(masks[recipe] & fit_role)
            weights = observation_weights(rows, idx)
            matrix = matrices[rep]
            params = fit_artifact(select_matrix(matrix, idx), [rows[i] for i in idx], labels[idx], weights, head)
            if params["levels"]:
                raise ValueError("An existing readout added an unregistered condition")
            publish(name, evaluate(params, matrix, valid, "valid"), evaluate(params, matrix, test, "test"),
                    dict(parameters=params, representation=rep, training=recipe,
                         train_views=len(idx), train_sha256=stable_identity(rows, idx)))

        for name, interaction in (("J0", False), ("J", True)):
            behavior = matrices["behavior"]
            params = joint_artifact(select_matrix(behavior, fit), fit_count, labels[fit], train_weight,
                                    conditional=interaction)
            publish(name, joint_scores(params, select_matrix(behavior, valid), val_count),
                    joint_scores(params, select_matrix(behavior, test), test_count),
                    dict(parameters=params, representation="behavior", training="V3", interaction=interaction,
                         train_views=len(fit), train_sha256=stable_identity(rows, fit)))

        frozen_count = saved["C0", fold]
        count_scores = (evaluate(frozen_count["parameters"], matrices["count"], valid, "valid"),
                        evaluate(frozen_count["parameters"], matrices["count"], test, "test"))
        evidence = structure_evidence(fit_count, labels[fit], train_weight)
        single_index = fit[fit_single]
        for name, head in EXPERTS.items():
            behavior = matrices["behavior"]
            params = fit_artifact(select_matrix(behavior, single_index), [rows[i] for i in single_index],
                                  labels[single_index], train_weight[fit_single], head)
            if params["levels"]:
                raise ValueError("A single-connection expert must use behavior features only")
            val_score = evaluate(params, behavior, valid, "valid")
            test_score = evaluate(params, behavior, test, "test")
            cut, _ = source_workpoint(val_score[valid_single], labels[valid][valid_single], valid_weight[valid_single])
            fallback = frozen_count["threshold"]
            train = dict(train_views=len(single_index), train_sha256=stable_identity(rows, single_index))
            publish(name, split_scores(val_count, val_score, cut, count_scores[0], fallback),
                    split_scores(test_count, test_score, cut, count_scores[1], fallback),
                    dict(parameters=params, representation="behavior", training="V3 / c=1", expert_threshold=cut,
                         fallback=dict(method="C0", fold=fold, threshold=fallback), **train),
                    cut=0., cal_scope="c=1 V3 / c>=2 archived C0", conditional_cut=cut)
            if name == "D4-tree":
                publish("R", residual_scores(val_count, val_score, evidence), residual_scores(test_count, test_score, evidence),
                        dict(evidence=evidence, expert_method=name, representation="behavior", training="V3 / c=1",
                             structure_train_sha256=stable_identity(rows, fit), **train))

        params = saved[TREE, fold]["parameters"]
        matrix = select_matrix(matrices["raw"], test)
        transformed = ((matrix.x - np.asarray(params["center"])) / np.asarray(params["scale"])) * matrix.available
        booster = lightgbm.Booster(model_str=params["booster"])
        contrib = booster.predict(transformed, pred_contrib=True, num_threads=1)
        tree_contrib.append(pd.DataFrame(contrib, index=base.index, columns=[*COORDINATES, "base"]))
        print(f"Fold {fold} complete", flush=True)
    return pd.concat(output, ignore_index=True), workpoints, bank, pd.concat(tree_contrib)


def scopes(cell):
    ref = cell[cell.method == "C0"].set_index("sample_id")
    counts = ref.pivot(index="pair", columns="label", values="connections").dropna()
    equal = counts.index[counts[0] == counts[1]]
    both_one = counts.index[(counts[0] == 1) & (counts[1] == 1)]
    a5 = cell[cell.method == "A5"].set_index("sample_id").loc[ref.index]
    tree = cell[cell.method == TREE].set_index("sample_id").loc[ref.index]
    return {
        "S0": ref.index,
        "S1": ref.index[ref.pair.isin(equal)],
        "S2": ref.index[ref.pair.isin(both_one)],
        "S3": ref.index[ref.connections == 1],
        "S4": ref.index[ref.connections >= 2],
        "S5": ref.index[(ref.label == 1) & (a5.prediction == 0) & (tree.prediction == 1)],
    }


def point_metrics(frame):
    if frame.empty:
        return dict(observations=0, sites=0, top=0, pure=0, tp=0, fp=0, tn=0, fn=0, paired=0)
    return describe(frame)


def metrics_and_curves(predictions):
    metrics, carriers, deltas, curves, roc_summary = [], [], [], [], []
    for (phase, budget), cell in predictions.groupby(["phase", "budget_s"]):
        by_name = {name: frame.set_index("sample_id") for name, frame in cell.groupby("method")}
        for scope, ids in scopes(cell).items():
            if scope == "S5":
                selected = {name: by_name[name] for name in STAGE1}
            else:
                selected = by_name
            groups = {name: frame.loc[ids].reset_index() for name, frame in selected.items()}
            key = dict(phase=phase, budget_s=budget, scope=scope)
            for name, frame in groups.items():
                metrics.append(dict(**key, method=name, **point_metrics(frame)))
                if phase in ("M", "L") and budget == 5 and scope in ("S0", "S2", "S3") and name in STAGE1:
                    carriers.extend(dict(**key, method=name, carrier=carrier, **describe(part))
                                    for carrier, part in frame.groupby("carrier"))
                if phase in ("M", "L") and scope in ("S0", "S1", "S2", "S3", "S4") and name in (*STAGE1, "D3", "J", "R", "D4-tree"):
                    operating, positive_mass = [], []
                    for fold, part in frame.groupby("fold"):
                        if part.label.nunique() < 2:
                            continue
                        fpr, recall, _ = roc_curve(part.label, part.score, drop_intermediate=False)
                        curves.extend(dict(**key, method=name, fold=fold, fpr=f, recall=t) for f, t in zip(fpr, recall))
                        operating.append([float(recall[fpr <= cap + 1e-12].max()) for cap in FPR_LIMITS])
                        positive_mass.append(int(part.label.sum()))
                    if operating:
                        common = np.average(operating, weights=positive_mass, axis=0)
                        roc_summary.extend(dict(**key, method=name, fpr_limit=cap, recall=recall,
                                                folds=len(positive_mass), top=sum(positive_mass))
                                           for cap, recall in zip(FPR_LIMITS, common))
            if scope == "S5" or not len(ids) or not np.isfinite(describe(groups["C0"])["auroc"]):
                continue
            for study, contrasts in PAIRED.items():
                for before, after in contrasts:
                    deltas.append(compare(groups[before], groups[after], study, scope, phase, budget))
    return {name: pd.DataFrame(data) for name, data in (
        ("metrics", metrics), ("by-carrier", carriers), ("contrasts", deltas),
        ("roc", curves), ("roc-summary", roc_summary))}


def behavior_panel(rows, raw):
    counts = np.asarray([row["counts"] for row in rows])
    shares = [np.divide(counts[:, up], counts[:, up] + counts[:, up+1]) for up in (0, 2)]
    values = np.column_stack((counts, raw.x[:, 5:], *shares, [row["gap_support"] for row in rows]))
    panel = pd.DataFrame(values, columns=FEATURE_NAMES)
    for name in ("sample_id", "pair", "site", "carrier", "phase", "budget_s", "start_s"):
        panel[name] = [r[name] for r in rows]
    return panel.assign(label=design_labels(rows))


def behavior_analysis(predictions, rows, raw, source, target, contrib):
    raw_panel = behavior_panel(rows, raw)
    p = raw_panel.set_index("sample_id")
    predictions = predictions.set_index("sample_id")
    d1 = predictions[predictions.method == TREE]
    if not np.allclose(contrib.sum(axis=1).reindex(d1.index), d1.score, rtol=0., atol=1e-8):
        raise ValueError("Tree contribution rows do not reproduce the archived logits")
    by_group = {
        "bytes": (0, 1), "event_counts": (2, 3), "connections": (COUNT_INDEX,),
        "length": tuple(range(5, 9)), "gap": tuple(range(9, 13)),
        "direction_support": tuple(i for i in range(13, 19) if i not in DIRECT_SUPPORT),
        "multi_support": DIRECT_SUPPORT, "time_marginal": (19, 20, 23, 24),
        "length_marginal": (21, 22, 25, 26),
    }
    grouped = pd.DataFrame({name: contrib.iloc[:, list(indices)].sum(axis=1) for name, indices in by_group.items()})
    grouped["base"] = contrib.base
    paired, profiles, contributions = [], [], []
    cases = pd.concat([raw_panel.loc[source].assign(panel="source_views"), raw_panel.loc[target].assign(panel="target")])
    for (panel, phase, budget, start), frame in cases.groupby(["panel", "phase", "budget_s", "start_s"]):
        by_pair = frame.pivot(index="pair", columns="label", values=list(FEATURE_NAMES)).dropna()
        if not len(by_pair):
            continue
        pure, top = (by_pair.xs(label, axis=1, level="label") for label in (0, 1))
        for scope, mask in (("equal_count", top.connections == pure.connections),
                            ("both_one", (top.connections == 1) & (pure.connections == 1))):
            if not mask.any():
                continue
            delta = top.loc[mask] - pure.loc[mask]
            wins = ((delta > 0) + .5 * (delta == 0)).mean()
            paired.extend(dict(panel=panel, phase=phase, budget_s=budget, start_s=start, scope=scope, feature=name,
                               pairs=int(mask.sum()), top_larger_rate=wins[name],
                               top_median=top.loc[mask, name].median(), pure_median=pure.loc[mask, name].median())
                          for name in FEATURE_NAMES)

    for (phase, budget), cell in predictions.reset_index().groupby(["phase", "budget_s"]):
        if phase not in ("M", "L"):
            continue
        a5 = cell[(cell.method == "A5") & (cell.label == 1)].set_index("sample_id")
        tree = cell[cell.method == TREE].set_index("sample_id").loc[a5.index]
        rescued = (a5.prediction == 0) & (tree.prediction == 1)
        missed = (a5.prediction == 0) & (tree.prediction == 0)
        for outcome, keep in (("rescued", rescued), ("both_missed", missed), ("a5_detected", a5.prediction == 1)):
            for layer in ("all", "one", "multiple"):
                ids = a5.index[keep if layer == "all" else keep & ((a5.connections == 1) == (layer == "one"))]
                if not len(ids):
                    continue
                sample = p.loc[ids]
                strata = sample.groupby("site").size()
                key = dict(phase=phase, budget_s=budget, outcome=outcome, layer=layer,
                           observations=len(ids), sites=len(strata), largest_site=int(strata.max()))
                quartiles = sample[list(FEATURE_NAMES)].quantile([.25, .50, .75])
                profiles.extend(dict(**key, feature=name, q25=lo, median=mid, q75=hi)
                                for name, (lo, mid, hi) in quartiles.items())
                contributions.extend(dict(**key, feature_group=name, mean_contribution=value)
                                     for name, value in grouped.loc[ids].mean().items())
        same_ids = scopes(cell)["S2"]
        same = p.loc[same_ids, ["pair", "label"]].join(grouped)
        if same.empty:
            continue
        wide = same.pivot(index="pair", columns="label", values=list(grouped)).dropna()
        gap = wide.xs(1, axis=1, level="label") - wide.xs(0, axis=1, level="label")
        contributions.extend(dict(phase=phase, budget_s=budget, outcome="S2_top_minus_pure", layer="one",
                                  observations=len(same), pairs=len(gap), feature_group=name, mean_contribution=value)
                             for name, value in gap.mean().items())
    return {name: pd.DataFrame(data) for name, data in (
        ("paired-behavior", paired), ("miss-profiles", profiles), ("tree-contributions", contributions))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--controls", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output directory")
    started = utc_now()
    rows, target, take, ledger_sha, missing = ledger(args.data)
    masks, view_counts = source_masks(rows)
    old_predictions, old_models = verified(args.controls, ("predictions.csv.gz", "models.jsonl.gz"))
    old = pd.read_csv(old_predictions, float_precision="round_trip").query("method in @ARCHIVE")
    validate_predictions(target, old)
    saved = {(r["method"], r["fold"]): r for r in records(old_models) if r["method"] in ("C0", TREE)}
    counts = np.asarray([r["counts"][4] for r in rows])
    folds, labels = np.asarray([r["fold"] for r in rows]), design_labels(rows)
    support = source_support(rows, masks["V3"], folds, counts, labels)
    raw = assemble(blocks(rows, 2), "V2+mask")
    count_only = Matrix(raw.x[:, [COUNT_INDEX]], raw.available[:, [COUNT_INDEX]], (raw.groups[COUNT_INDEX],))
    matrices = {"raw": raw, "count": count_only, "minus_count": behavior_columns(raw, omit_support=False),
                "behavior": behavior_columns(raw, omit_support=True)}
    if len(raw.groups) != len(COORDINATES) or not np.allclose(raw.x[:, COUNT_INDEX], np.log1p(counts)):
        raise ValueError("The registered feature coordinates moved")
    fitted, workpoints, bank, contrib = train_and_score(rows, target, take, masks, matrices, counts, labels, folds, saved)
    predictions = pd.concat([old, fitted], ignore_index=True)
    validate_predictions(target, predictions)
    tables = metrics_and_curves(predictions)
    tables.update(behavior_analysis(predictions, rows, raw, masks["V3"], take, contrib))

    args.output.mkdir(parents=True, exist_ok=False)
    for name, table in tables.items():
        table.to_csv(args.output / (name + (".csv.gz" if name == "roc" else ".csv")), index=False)
    support.to_csv(args.output / "source-support.csv", index=False)
    pd.DataFrame(workpoints).to_csv(args.output / "source-workpoints.csv", index=False)
    predictions.to_csv(args.output / "predictions.csv.gz", index=False)
    write_records(args.output / "models.jsonl.gz", bank)
    module_paths = {name: Path(sys.modules[name].__file__).resolve() for name in (
        "paper3_torclue_structure_readout", "paper3_torclue_scientific_controls", "paper3_torclue_local_evaluate",
        "paper3_direction_a_features", "paper3_direction_a_readout", "paper3_direction_a_refinement_features",
        "paper3_unified_recognition", "paper3_evidence_guided_readout", "paper3_torclue_local_checks")}
    inputs = {str(path.resolve()): file_digest(path) for path in (old_models, old_predictions)}
    inputs[str((args.data / "windows.jsonl.gz").resolve())] = ledger_sha
    write_json(args.output / "receipt.json", dict(
        status="complete", run_id=args.output.parent.name, argv=sys.argv, started_utc=started, finished_utc=utc_now(),
        code_sha256=file_digest(Path(__file__)), python=sys.version, executable=sys.executable,
        modules={name: dict(path=str(path), sha256=file_digest(path)) for name, path in module_paths.items()},
        env={name: os.environ.get(name) for name in ("PYTHONPATH", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")},
        library_versions=dict(lightgbm=lightgbm.__version__, scipy=scipy.__version__, sklearn=sklearn.__version__,
                              numpy=np.__version__, pandas=pd.__version__),
        inputs_sha256=inputs, parameter_fit_count=sum("parameters" in m for m in bank), bank_records=len(bank),
        predictions=len(predictions), source=dict(views="frozen V3", per_visit_total=1., layer_weights="retain V3 view weights",
                         folds="test k; validate (k+1)%5; remaining are fit", view_counts=view_counts),
        configuration=dict(controls=ALL_FIT, local_experts=EXPERTS, linear_l2=SHARED_L2,
                           interaction_l2=CONDITION_L2, lightgbm_params=LGB_PARAMS, lightgbm_rounds=ROUNDS,
                           structure_smoothing=STRUCTURE_SMOOTHING, residual_alpha=1., roc_fpr_limits=FPR_LIMITS),
        cohort=dict(windows_per_cell=994, pairs=497, sites=100, unscorable=missing),
        bootstrap=dict(cluster="site", paired=True, seed=13, replicates=2000),
        files_sha256={path.name: file_digest(path) for path in sorted(args.output.iterdir())},
    ))


if __name__ == "__main__":
    main()
