"""Compare methods on the same fixed W4m TCP windows and source-site roles."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import lightgbm
import numpy as np
import pandas as pd
import sklearn
from scipy.special import logit
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, roc_auc_score

from paper3_budgeted_transfer_data import records, utc_now, write_json
from paper3_direction_a_refinement_features import assemble, blocks
from paper3_unified_recognition import fit_artifact, predictor, select_matrix, source_workpoint
from paper3_w4m_structure_events import file_digest


EMBEDDERS = ("etbert", "trafficformer", "yatc", "netmamba")
PHASES = ("E", "M", "L")
SEED = 13
BOOTSTRAPS = 2000


def get_scores(method, fit, valid, target, observations, labels, matrices, embeddings, run, fold):
    if method in {"tfegnn", "nesttor"}:
        with np.load(run / method / f"fold-{fold}.npz", allow_pickle=False) as source:
            if (not np.array_equal(valid, source["validation_ids"])
                    or not np.array_equal(target, source["target_ids"])):
                raise ValueError(f"{method} fold {fold} uses different rows")
            return source["validation_scores"], source["target_scores"]

    if method in EMBEDDERS:
        learner = LogisticRegression(class_weight="balanced", max_iter=1000, random_state=SEED)
        matrix = embeddings[method]
        learner.fit(matrix[fit], labels[fit])
        return learner.decision_function(matrix[valid]), learner.decision_function(matrix[target])

    if method == "rf13":
        matrix = matrices["V0"].x
        learner = RandomForestClassifier(
            n_estimators=300, max_depth=16, min_samples_leaf=2, class_weight="balanced_subsample",
            n_jobs=4, random_state=SEED,
        )
        learner.fit(matrix[fit], labels[fit])

        def score(index):
            return logit(np.clip(learner.predict_proba(matrix[index])[:, 1], 1e-7, 1 - 1e-7))

        return score(valid), score(target)

    design, head = {
        "torfacet": ("V2+mask", "interaction"), "lr13": ("V0", "logistic"),
        "lgbm13": ("V0", "lightgbm"), "lgbm27": ("V2+mask", "lightgbm"),
    }[method]
    matrix = matrices[design]
    model = predictor(fit_artifact(
        select_matrix(matrix, fit), [observations[i] for i in fit], labels[fit],
        np.ones(len(fit)), head,
    ))

    def score(index):
        return model(select_matrix(matrix, index), [observations[i] for i in index])["score"]

    return score(valid), score(target)


def weighted_fold_auc(frame):
    auc_sum, mass = 0.0, 0
    for _, group in frame.groupby("fold"):
        pos = int(group["label"].sum())
        pairs = pos * (len(group) - pos)
        if pairs:
            auc_sum += pairs * roc_auc_score(group["label"], group["score"])
            mass += pairs
    return auc_sum / mass


def site_ber_draws(frame, codes, draws, sites):
    confusion = np.zeros((sites, 4), dtype=np.int64)
    label = frame["label"].to_numpy()
    predicted = frame["prediction"].to_numpy()
    np.add.at(confusion, (codes, 2 * label + predicted), 1)
    tn, fp, fn, tp = confusion[draws].sum(axis=1).T
    return 0.5 * (fp / (fp + tn) + fn / (fn + tp))


def measure(frame):
    y, predicted = frame["label"].to_numpy(), frame["prediction"].to_numpy()
    fpr = float(predicted[y == 0].mean())
    recall = float(predicted[y == 1].mean())
    pair = frame.pivot(index="pair", columns="label", values="score")
    if pair.isna().any().any():
        raise ValueError("A common matched pair is incomplete")
    difference = pair[1] - pair[0]
    return dict(
        windows=len(frame), pairs=len(pair), sites=frame["site"].nunique(),
        auroc=weighted_fold_auc(frame), ber=0.5 * (fpr + 1 - recall), fpr=fpr, tpr=recall,
        macro_f1=f1_score(y, predicted, average="macro", labels=[0, 1]),
        paired_ordering=float(((difference > 0) + (difference == 0) * 0.5).mean()),
    )


def metrics(predictions, methods):
    summary, detail = [], []
    for phase, rows in predictions.groupby("phase"):
        observed_sites = sorted(rows["site"].unique())
        sites = len(observed_sites)
        draw_rng = np.random.default_rng(SEED)
        draws = draw_rng.integers(0, sites, (BOOTSTRAPS, sites))
        method_bootstrap = {}
        local = []
        for method in methods:
            frame = rows[rows["method"] == method]
            values = measure(frame)
            site_codes = pd.Index(observed_sites).get_indexer(frame["site"])
            boot = site_ber_draws(frame, site_codes, draws, sites)
            lo, hi = np.quantile(boot, [0.025, 0.975])
            result = dict(method=method, target=phase, **values, ber_ci_low=lo, ber_ci_high=hi)
            local.append(result)
            method_bootstrap[method] = boot
            detail.extend(dict(method=method, target=phase, carrier=carrier, **measure(group))
                          for carrier, group in frame.groupby("carrier"))
        for row in local:
            delta = method_bootstrap[row["method"]] - method_bootstrap["torfacet"]
            row["ber_minus_torfacet_ci_low"], row["ber_minus_torfacet_ci_high"] = np.quantile(
                delta, [0.025, 0.975],
            )
        summary.extend(local)
    return pd.DataFrame(summary), pd.DataFrame(detail)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--embeddings", type=Path)
    parser.add_argument("--omit-tfegnn", action="store_true")
    parser.add_argument("--include-nesttor", action="store_true")
    args = parser.parse_args()
    run = args.run
    prep = json.loads((run / "input/coverage.json").read_text())
    roster_path = run / "input/windows.jsonl.gz"
    if file_digest(roster_path) != prep["window_sha256"]:
        raise ValueError("Window roster differs from the extraction receipt")
    observations = list(records(roster_path))
    prepared = blocks(observations, 2)
    matrices = {name: assemble(prepared, name) for name in ("V0", "V2+mask")}
    directory = args.embeddings or run / "embeddings"
    embeddings = {}
    for method in EMBEDDERS:
        path = directory / f"{method}.npy"
        receipt = json.loads(path.with_suffix(".json").read_text())
        if (receipt["input_sha256"] != prep["view_sha256"]
                or receipt["embedding_sha256"] != file_digest(path)):
            raise ValueError(f"Mismatched input binding for {method}")
        embeddings[method] = np.load(path, allow_pickle=False)
        if embeddings[method].shape[0] != len(observations):
            raise ValueError(f"Mismatched window count for {method}")

    methods = ["torfacet", "lr13", "rf13", "lgbm13", "lgbm27", *EMBEDDERS]
    if not args.omit_tfegnn:
        methods.append("tfegnn")
    if args.include_nesttor:
        nesttor = json.loads((run / "nesttor/receipt.json").read_text())
        if nesttor["window_sha256"] != prep["window_sha256"]:
            raise ValueError("NestTor uses a different window roster")
        methods.append("nesttor")
    base = pd.DataFrame(observations)[["attempt", "pair", "site", "carrier", "fold", "phase", "condition"]]
    base["label"] = base["condition"].map({"pure": 0, "top": 1})
    base["sample_id"] = base["attempt"] + "/" + base["phase"]
    if base["sample_id"].duplicated().any() or base["label"].isna().any():
        raise ValueError("Unexpected common window identity")
    labels = base["label"].to_numpy()
    phases, folds = base["phase"].to_numpy(), base["fold"].to_numpy()
    chunks, threshold_rows = [], []
    for fold in range(5):
        valid_fold = (fold + 1) % 5
        fit = np.flatnonzero((phases == "E") & (folds != fold) & (folds != valid_fold))
        valid = np.flatnonzero((phases == "E") & (folds == valid_fold))
        target = np.flatnonzero(folds == fold)
        site_sets = [set(base.iloc[indices]["site"]) for indices in (fit, valid, target)]
        train_site, valid_site, target_site = site_sets
        if train_site & valid_site or train_site & target_site or valid_site & target_site:
            raise ValueError("Cross-role site overlap")

        for method in methods:
            val_score, test_score = get_scores(
                method, fit, valid, target, observations, labels, matrices, embeddings, run, fold,
            )
            if len(val_score) != len(valid) or len(test_score) != len(target):
                raise ValueError("Prediction lengths differ from the registered roster")
            if not np.isfinite(test_score).all():
                raise ValueError(f"{method} has nonfinite scores")
            cut, valid_ber = source_workpoint(val_score, labels[valid], np.ones(len(valid)))
            threshold_rows.append(dict(
                method=method, fold=fold, source_valid_fold=valid_fold, threshold=cut,
                source_validation_ber=valid_ber, train_windows=len(fit),
                validation_windows=len(valid), target_windows=len(target),
                train_sites=len(train_site), validation_sites=len(valid_site), target_sites=len(target_site),
                train_ids_sha256=sha256("\n".join(base.iloc[fit]["sample_id"]).encode()).hexdigest(),
                calibration_ids_sha256=sha256("\n".join(base.iloc[valid]["sample_id"]).encode()).hexdigest(),
            ))
            chunk = base.iloc[target].copy()
            chunk["method"], chunk["score"] = method, test_score
            chunk["prediction"] = (test_score >= cut).astype(int)
            chunks.append(chunk)
        print(f"Fold {fold} scored all {len(methods)} methods on {len(target)} windows", flush=True)

    predictions = pd.concat(chunks, ignore_index=True)
    if any(len(group) != len(base) or set(group["sample_id"]) != set(base["sample_id"])
           for _, group in predictions.groupby("method")):
        raise ValueError("The methods have different evaluation support")
    summary, carriers = metrics(predictions, methods)
    args.output.mkdir(parents=True, exist_ok=False)
    summary.to_csv(args.output / "metrics.csv", index=False)
    carriers.to_csv(args.output / "by-carrier.csv", index=False)
    pd.DataFrame(threshold_rows).to_csv(args.output / "workpoints.csv", index=False)
    predictions.to_csv(args.output / "predictions.csv.gz", index=False)
    write_json(args.output / "receipt.json", dict(
        finished_utc=utc_now(), run_id=run.name, observations=len(base), prediction_rows=len(predictions),
        methods=methods, input=prep, sklearn=sklearn.__version__, lightgbm=lightgbm.__version__,
        bootstrap_draws=BOOTSTRAPS, bootstrap_seed=SEED, protocol_sha256=file_digest(run / "protocol.json"),
        files_sha256={p.name: file_digest(p) for p in sorted(args.output.glob("*.csv*"))},
    ))


if __name__ == "__main__":
    main()
