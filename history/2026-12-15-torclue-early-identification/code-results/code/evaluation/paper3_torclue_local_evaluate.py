"""Train and score local TorClue variants using source labels and fixed site roles."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json, write_records
from paper3_compare_w4m_evaluate import BOOTSTRAPS, SEED, weighted_fold_auc
from paper3_comparison_methods import TORCLUE_VARIANT
from paper3_direction_a_refinement_features import Matrix, assemble, blocks
from paper3_unified_recognition import fit_artifact, predictor, select_matrix, source_workpoint
from paper3_w4m_structure_events import file_digest


BUDGETS = (1, 2, 5, 10)
W1_CARRIERS = {"ss", "trojan", "vmess", "vless"}
REPRESENTATIONS = ("raw", "gap_relative", "gap_rate", "gap_supported")
ABLATION_REPRESENTATIONS = ("rate_only", "gap_relative_no_shrink", "gap_rate_no_shrink")
CORE_VARIANTS = {
    "T1": ("raw", True),
    "T2": ("gap_relative", False),
    "T4": ("gap_relative", True),
    TORCLUE_VARIANT: ("gap_rate", True),
    "T4_gap_support": ("gap_supported", True),
}
IDS = ("sample_id", "attempt", "pair", "site", "fold", "region", "carrier", "workload",
       "transport", "task", "phase", "start_s", "budget_s", "duration_s", "frozen_tcp", "window_state", "target_state")


def local_matrix(raw, rows, representation):
    if representation == "raw":
        return raw
    if representation not in REPRESENTATIONS + ABLATION_REPRESENTATIONS:
        raise ValueError(f"Unknown TorClue representation: {representation}")
    x, available = raw.x.copy(), raw.available.astype(float)
    if representation in {"gap_relative", "gap_rate", "gap_relative_no_shrink", "gap_rate_no_shrink"}:
        x[:, 9:13] = np.asarray([r["relative_gap"] for r in rows])
    if representation in {"gap_rate", "rate_only", "gap_rate_no_shrink"}:
        counts = np.asarray([r["counts"][:4] for r in rows])
        durations = np.asarray([r["duration_s"] for r in rows])
        x[:, :4] = np.log1p(counts / durations[:, None])
    if representation != "rate_only":
        support = np.asarray([r["gap_support"] for r in rows])
        reliability = (support > 0 if representation.endswith("_no_shrink") else support / (support + 2.))
        available[:, 9:13] = np.repeat(reliability, 2, axis=1)
    return Matrix(x, available, raw.groups)


def choose(rows, **condition):
    return np.asarray([all(r[key] == value for key, value in condition.items()) for r in rows])


def visit_weights(rows, indices):
    """Each visit has weight one, split evenly over budgets and views within a budget."""
    counts = Counter((rows[i]["attempt"], rows[i]["budget_s"]) for i in indices)
    budgets = Counter(attempt for attempt, _ in counts)
    return np.asarray([1. / (budgets[rows[i]["attempt"]] * counts[rows[i]["attempt"], rows[i]["budget_s"]])
                       for i in indices])


def stable_identity(rows, indices):
    return sha256("\n".join(rows[i]["sample_id"] for i in indices).encode()).hexdigest()


def primary_identity(rows, indices):
    ids = sorted(rows[i]["sample_id"] for i in indices if rows[i]["task"] != "augment")
    return sha256("\n".join(ids).encode()).hexdigest()


def design_labels(rows):
    return np.asarray([int(r["condition"] == "top") for r in rows])


def point_values(confusion):
    tn, fp, fn, tp = np.moveaxis(np.asarray(confusion, dtype=float), -1, 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        fpr = fp / (fp + tn)
        recall = tp / (tp + fn)
        ber = (1 + fpr - recall) / 2
        precision = np.divide(tp, tp + fp, out=np.zeros_like(tp), where=(tp + fp) > 0)
        f1 = tp / (2 * tp + fp + fn) + tn / (2 * tn + fn + fp)
        f1 = np.where(((tn + fp) > 0) & ((tp + fn) > 0), f1, np.nan)
    return dict(ber=ber, macro_f1=f1, fpr=fpr, recall=recall, precision=precision)


def complete_pair_mask(frame):
    return (frame.groupby(["pair", "start_s"])["label"].transform("nunique") == 2).to_numpy()


def describe(frame):
    y, p = frame["label"].to_numpy(), frame["prediction"].to_numpy()
    count = np.bincount(2 * y + p, minlength=4)
    values = {k: float(v) for k, v in point_values(count).items()}
    both_by_fold = frame.groupby("fold")["label"].nunique()
    auc = weighted_fold_auc(frame) if (both_by_fold == 2).any() else np.nan
    pivot = frame.pivot(index=["pair", "start_s"], columns="label", values="score").dropna()
    gaps = pivot[1] - pivot[0] if len(pivot) and 0 in pivot and 1 in pivot else np.empty(0)
    return dict(**values, auroc=auc, observations=len(frame), sites=frame["site"].nunique(),
                pure=int(count[:2].sum()), top=int(count[2:].sum()),
                tn=count[0], fp=count[1], fn=count[2], tp=count[3], paired=len(gaps),
                paired_ordering=((gaps > 0) + .5 * (gaps == 0)).mean() if len(gaps) else np.nan)


def cluster_delta(reference, candidate):
    reference = reference.sort_values("sample_id")
    candidate = candidate.sort_values("sample_id")
    if not np.array_equal(reference["sample_id"], candidate["sample_id"]):
        return {}
    sites = sorted(reference["site"].unique())
    codes = pd.Index(sites).get_indexer(reference["site"])
    rng = np.random.default_rng(SEED)
    draws = rng.integers(len(sites), size=(BOOTSTRAPS, len(sites)))

    def confusion(frame):
        indicator = 2 * frame["label"].to_numpy() + frame["prediction"].to_numpy()
        by_site = np.zeros((len(sites), 4), dtype=int)
        np.add.at(by_site, (codes, indicator), 1)
        return by_site[draws].sum(axis=1)

    left, right = point_values(confusion(reference)), point_values(confusion(candidate))
    result = {}
    for metric in ("ber", "macro_f1", "fpr", "recall", "precision"):
        contrast = right[metric] - left[metric]
        contrast = contrast[np.isfinite(contrast)]
        if len(contrast):
            low, high = np.quantile(contrast, [0.025, 0.975])
            result[f"{metric}_delta_low"], result[f"{metric}_delta_high"] = low, high
    return result


def tables(predictions, coverage=None, cluster_bases=None):
    summary, by_carrier = [], []
    group_keys = ["experiment", "train_group", "workload", "transport", "task", "phase", "budget_s"]
    for values, frame in predictions.groupby(group_keys, sort=True):
        info = dict(zip(group_keys, values, strict=True))
        for scope in ("eligible", "paired", "common_budgets"):
            if scope == "paired":
                table = pd.concat([rows.loc[complete_pair_mask(rows)] for _, rows in frame.groupby("method")])
            elif scope == "common_budgets":
                if "common_budgets" not in frame or frame["task"].iat[0] != "fixed":
                    continue
                table = frame[frame["common_budgets"]]
            else:
                table = frame
            compare_to = (cluster_bases or {}).get(info["experiment"])
            control = table[table["method"] == compare_to] if compare_to else None
            for method, rows in table.groupby("method"):
                n_candidates = (coverage or {}).get(values[2:])
                eligible = dict(coverage=len(rows) / n_candidates if n_candidates else np.nan,
                                candidate_windows=n_candidates)
                result = dict(info, scope=scope, method=method, **describe(rows), **eligible)
                if control is not None and len(control) and method != compare_to and scope == "eligible":
                    result.update(cluster_delta(control, rows))
                summary.append(result)
                if scope == "common_budgets":
                    continue
                by_carrier.extend(dict(info, scope=scope, method=method, carrier=carrier, **describe(group))
                                  for carrier, group in rows.groupby("carrier"))
    return pd.DataFrame(summary), pd.DataFrame(by_carrier)


def predict_frame(rows, index, scores, threshold, method, experiment, train_group):
    frame = pd.DataFrame([{k: rows[i][k] for k in IDS} for i in index])
    frame["label"] = design_labels([rows[i] for i in index])
    frame["score"] = scores
    frame["prediction"] = (scores >= threshold).astype(int)
    frame["threshold"] = threshold
    frame["method"], frame["experiment"], frame["train_group"] = method, experiment, train_group
    frame["common_budgets"] = [rows[i].get("common_budgets", False) for i in index]
    return frame


def fit_one(rows, mat, labels, fit_index, val_index, method, fold, train_group, representation, augmented):
    if len(np.unique(labels[fit_index])) != 2 or len(np.unique(labels[val_index])) != 2:
        return None
    weights = visit_weights(rows, fit_index) if augmented else np.ones(len(fit_index))
    val_weights = visit_weights(rows, val_index) if augmented else np.ones(len(val_index))
    fit_rows = [rows[i] for i in fit_index]
    started = perf_counter()
    artifact = fit_artifact(select_matrix(mat, fit_index), fit_rows, labels[fit_index], weights, "interaction")
    elapsed = perf_counter() - started
    score = predictor(artifact)(select_matrix(mat, val_index), [rows[i] for i in val_index])["score"]
    threshold, source_ber = source_workpoint(score, labels[val_index], val_weights)
    return dict(method=method, fold=fold, train_group=train_group, representation=representation,
                parameters=artifact, threshold=threshold, validation_ber=source_ber,
                train_windows=len(fit_index), train_visits=len({r["attempt"] for r in fit_rows}),
                validation_windows=len(val_index), fit_seconds=elapsed,
                train_primary_sha256=primary_identity(rows, fit_index),
                validation_primary_sha256=primary_identity(rows, val_index),
                train_sha256=stable_identity(rows, fit_index), validation_sha256=stable_identity(rows, val_index))


def score_saved(rows, matrices, model, idx, method, experiment):
    mat = matrices[model["representation"]]
    scores = predictor(model["parameters"])(select_matrix(mat, idx), [rows[i] for i in idx])["score"]
    return predict_frame(rows, idx, scores, model["threshold"], method, experiment, model["train_group"])


def local_source(rows, workload, budget, scope):
    return (choose(rows, workload=workload, transport=scope, phase="E", task="fixed", budget_s=budget))


def frozen_e10_source_masks(rows):
    early = choose(rows, workload="W4m", phase="E", frozen_tcp=True)
    original = early & choose(rows, task="regression")
    local = early & np.asarray([r["budget_s"] < 10 for r in rows])
    return original, original | local


def evaluation_rows(paths, carriers=None):
    rows, coverage, hashes = [], Counter(), {}
    sites, pairs, physical = {}, {}, {}
    common = defaultdict(set)
    for path in paths:
        receipt = read_json(path / "coverage.json")
        ledger = path / "windows.jsonl.gz"
        if receipt["status"] != "extracted" or file_digest(ledger) != receipt["files"][ledger.name]:
            raise ValueError(f"{path}: data is not the registered full extraction")
        hashes[receipt["workload"]] = file_digest(ledger)
        for row in records(ledger):
            if carriers is not None and row["carrier"] not in carriers:
                continue
            for store, key, value in ((sites, row["site"], row["fold"]),
                                      (pairs, row["pair"], row["fold"]),
                                      (physical, row["sha256"], row["attempt"])):
                if store.setdefault(key, value) != value:
                    raise ValueError("A site, pair, or captured visit crosses analysis identities")
            if row["task"] != "augment":
                coverage[row["workload"], row["transport"], row["task"], row["phase"], row["budget_s"]] += 1
            if not row["scorable"]:
                continue
            if row["task"] == "fixed":
                common[row["attempt"], row["phase"]].add(row["budget_s"])
            rows.append(row)
    for row in rows:
        row["common_budgets"] = common[row["attempt"], row["phase"]] == set(BUDGETS)
    return rows, dict(coverage), hashes


class LocalEvaluation:
    def __init__(self, rows, reference_models, mode):
        self.rows = rows
        self.labels = design_labels(rows)
        self.folds = np.asarray([r["fold"] for r in rows])
        self.workloads = sorted({r["workload"] for r in rows})
        self.regression = choose(rows, task="regression")
        self.visible = ~choose(rows, task="augment")
        self.tcp = choose(rows, transport="tcp")
        self.short = choose(rows, task="fixed")
        raw = assemble(blocks(rows, 2), "V2+mask")
        variants = ("raw",) if mode == "baseline" else REPRESENTATIONS
        self.matrices = {name: local_matrix(raw, rows, name) for name in variants}
        self.old = {r["fold"]: dict(r, representation="raw", train_group="W4m_E10")
                    for r in reference_models}
        self.frames, self.models = [], []

    def roles(self, fold):
        cal = (fold + 1) % 5
        return (self.folds != fold) & (self.folds != cal), self.folds == cal, self.folds == fold

    def assign(self, model, target, method, experiment):
        index = np.flatnonzero(target)
        if len(index):
            self.frames.append(score_saved(self.rows, self.matrices, model, index, method, experiment))

    def fit(self, method, group, fold, source, representation="raw", augmented=False):
        train, validation, _ = self.roles(fold)
        if isinstance(source, tuple):
            fit_source, val_source = source
        else:
            fit_source = val_source = source
        model = fit_one(self.rows, self.matrices[representation], self.labels, np.flatnonzero(train & fit_source),
                        np.flatnonzero(validation & val_source), method, fold, group, representation, augmented)
        if model:
            self.models.append(model)
        return model

    def baseline(self):
        for fold in range(5):
            _, _, test = self.roles(fold)
            self.assign(self.old[fold], test & self.visible & self.tcp, "T0", "fixed_E10")
            for workload in self.workloads:
                local = choose(self.rows, workload=workload)
                for budget in BUDGETS:
                    source = local_source(self.rows, workload, budget, "tcp")
                    model = self.fit("T0", f"{workload}_E{budget}", fold, source)
                    if not model:
                        continue
                    same = choose(self.rows, budget_s=budget)
                    self.assign(model, test & self.tcp & self.short & local & same, "T0", "same_budget")
                    if workload == "W4m" and budget in (2, 5):
                        self.assign(model, test & self.tcp & self.short & local & ~same, "T0", "cross_budget")
                if workload != "W4m":
                    natural = local & choose(self.rows, task="natural")
                    model = self.fit("T0", f"{workload}_natural", fold, natural)
                    if model:
                        self.assign(model, test & natural, "T0", "natural_same_load")

    def discovery(self):
        ea, source_with_views = frozen_e10_source_masks(self.rows)
        for fold in range(5):
            _, valid, test = self.roles(fold)
            self.assign(self.old[fold], test & self.regression, "T0", "original_regression")
            self.assign(self.old[fold], test & self.tcp & self.visible & ~self.regression, "T0", "fixed_E10")
            possible = []
            for method, (rep, augmented) in CORE_VARIANTS.items():
                model = self.fit(method, "W4m_E10", fold, source_with_views if augmented else ea, rep, augmented)
                self.assign(model, test & self.regression, method, "original_regression")
                self.assign(model, test & self.tcp & self.visible & ~self.regression, method, "fixed_E10")
                possible.append(model)
            candidates = [dict(self.old[fold], method="T0"), *possible]
            idx = np.flatnonzero(valid & source_with_views)
            ranked = []
            for model in candidates:
                frame = score_saved(self.rows, self.matrices, model, idx, model["method"], "source_only")
                y, p, score = (frame[field].to_numpy() for field in ("label", "prediction", "score"))
                w = visit_weights(self.rows, idx)
                ber = sum(np.average(y[y == label] != p[y == label], weights=w[y == label])
                          for label in (0, 1)) / 2
                auc = roc_auc_score(y, score, sample_weight=w)
                model["selector_source_view_ber"] = ber
                model["selector_source_view_auroc"] = auc
                ranked.append((ber, -auc, len(ranked), model))
            selected = min(ranked, key=lambda x: x[:3])[3]
            selected["selected_on_source_views"] = True
            self.assign(selected, test & self.regression, "source_selected", "original_regression")
            self.assign(selected, test & self.tcp & self.visible & ~self.regression, "source_selected", "fixed_E10")

    def expanded(self, candidate):
        if candidate not in CORE_VARIANTS:
            raise ValueError("Specify a registered TorClue variant for the scope extension")
        rep, augmented = CORE_VARIANTS[candidate]
        augmented_views = choose(self.rows, task="augment")
        for fold in range(5):
            _, _, test = self.roles(fold)
            for transport in ("tcp", "udp"):
                uses_transport = choose(self.rows, transport=transport)
                for workload in self.workloads:
                    natural = choose(self.rows, workload=workload, task="natural") & uses_transport
                    cases = [(budget, local_source(self.rows, workload, budget, transport)) for budget in (2, 5)]
                    cases.append((0, natural))
                    for budget, source in cases:
                        if not source.any():
                            continue
                        if budget:
                            group = f"{workload}_E{budget}_{transport}"
                            duration_fit = np.asarray([r["duration_s"] + r["start_s"] <= budget for r in self.rows])
                            fit_attempts = {self.rows[i]["attempt"] for i in np.flatnonzero(source)}
                            extras = augmented_views & duration_fit & np.asarray(
                                [r["attempt"] in fit_attempts for r in self.rows],
                            )
                            within = self.short & uses_transport & choose(self.rows, budget_s=budget, workload=workload)
                            cases_by_target = [("same_budget", within)]
                            if workload in {"W2", "W4m"} and {"W2", "W4m"} <= set(self.workloads):
                                other = "W4m" if workload == "W2" else "W2"
                                eligible_carriers = {r["carrier"] for r in self.rows if r["workload"] == other
                                                     and r["transport"] == transport}
                                overlap = {r["carrier"] for i, r in enumerate(self.rows)
                                           if source[i] and r["carrier"] in eligible_carriers}
                                carriers = np.asarray([r["carrier"] in overlap for r in self.rows])
                                cases_by_target.append(("cross_load", self.short & uses_transport & carriers
                                                        & choose(self.rows, budget_s=budget, workload=other)))
                                cross_source = source & carriers
                                cross_group = group + "_shared_carriers"
                                for method, name, source_views in (("T0", "raw", cross_source),
                                                                    (candidate, rep, cross_source | (extras & carriers)
                                                                     if augmented else cross_source)):
                                    model = self.fit(method, cross_group, fold, source_views, name,
                                                     augmented and method != "T0")
                                    if model:
                                        self.assign(model, test & cases_by_target[-1][1], method, "cross_load")
                                cases_by_target = cases_by_target[:1]
                        else:
                            group = f"{workload}_natural_{transport}"
                            extras = np.zeros(len(self.rows), dtype=bool)
                            cases_by_target = [("natural_same_load", natural)]
                        for method, name, source_views in (("T0", "raw", source),
                                                            (candidate, rep, source | extras if augmented else source)):
                            model = self.fit(method, group, fold, source_views, name, augmented and method != "T0")
                            if model:
                                for experiment, target in cases_by_target:
                                    self.assign(model, test & target, method, experiment)


    def mixed_starts(self, candidate):
        rep, _ = CORE_VARIANTS[candidate]
        for fold in range(5):
            _, _, test = self.roles(fold)
            for budget in (2, 5):
                all_starts = self.tcp & self.short & choose(self.rows, workload="W4m", budget_s=budget)
                source = all_starts & np.asarray([r["phase"] in {"E", "M", "L"} for r in self.rows])
                for method, representation in (("T0", "raw"), (candidate, rep)):
                    model = self.fit(method, f"W4m_EML{budget}_tcp", fold, source, representation, True)
                    if model:
                        self.assign(model, test & all_starts, method, "mixed_start_source")

    def w1_transfer(self, candidate):
        rep, augmented = CORE_VARIANTS[candidate]
        views = choose(self.rows, task="augment")
        for fold in range(5):
            _, _, test = self.roles(fold)
            for workload in ("W1", "W2", "W4m"):
                target_workloads = ("W2", "W4m") if workload == "W1" else ("W1",)
                for budget in (2, 5):
                    source = local_source(self.rows, workload, budget, "tcp")
                    attempts = {self.rows[i]["attempt"] for i in np.flatnonzero(source)}
                    extras = views & np.asarray([r["attempt"] in attempts
                                                and r["start_s"] + r["duration_s"] <= budget for r in self.rows])
                    group = f"{workload}_E{budget}_tcp_four_shared_carriers"
                    for method, representation in (("T0", "raw"), (candidate, rep)):
                        use_extra = augmented and method == candidate
                        model = self.fit(method, group, fold, source | extras if use_extra else source,
                                         representation, use_extra)
                        if model:
                            for target in target_workloads:
                                local = choose(self.rows, workload=target, budget_s=budget)
                                self.assign(model, test & self.short & self.tcp & local, method, "cross_load_w1")

    def udp_baselines(self):
        from paper3_compare_w4m_evaluate import get_scores

        parts = blocks(self.rows, 2)
        matrices = {k: assemble(parts, k) for k in ("V0", "V2+mask")}
        for fold in range(5):
            fit_roles, valid_roles, test_roles = self.roles(fold)
            for workload in ("W2", "W4m"):
                for budget in (2, 5):
                    source = local_source(self.rows, workload, budget, "udp")
                    target = self.short & choose(self.rows, workload=workload, budget_s=budget, transport="udp")
                    fit, valid, test = (np.flatnonzero(mask) for mask in
                                        (source & fit_roles, source & valid_roles, target & test_roles))
                    group = f"{workload}_E{budget}_udp"
                    for method in ("lr13", "lgbm13", "lgbm27"):
                        val_score, test_score = get_scores(method, fit, valid, test, self.rows, self.labels,
                                                           matrices, {}, None, fold)
                        cut, _ = source_workpoint(val_score, self.labels[valid], np.ones(len(valid)))
                        self.frames.append(predict_frame(self.rows, test, test_score, cut, method, "udp_baselines", group))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["baseline", "discovery", "expanded", "mixed_starts", "w1_transfer",
                                         "udp_baselines"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--reference-models", required=True, type=Path)
    parser.add_argument("--data", required=True, nargs="+", type=Path)
    parser.add_argument("--candidate", choices=tuple(CORE_VARIANTS), default=TORCLUE_VARIANT)
    args = parser.parse_args()
    started = utc_now()
    rows, coverage, hashes = evaluation_rows(args.data, W1_CARRIERS if args.mode == "w1_transfer" else None)
    evaluator = LocalEvaluation(rows, read_json(args.reference_models), args.mode)
    methods_with_candidate = {"expanded", "mixed_starts", "w1_transfer"}
    if args.mode in methods_with_candidate:
        getattr(evaluator, args.mode)(args.candidate)
    else:
        getattr(evaluator, args.mode)()
    predictions = pd.concat(evaluator.frames, ignore_index=True)
    if predictions.duplicated(["experiment", "train_group", "method", "sample_id"]).any():
        raise ValueError("Duplicate predictions for the same window and model")
    summary, detail = tables(predictions, coverage, {"original_regression": "T0", "same_budget": "T0",
                                                     "cross_load": "T0", "natural_same_load": "T0",
                                                     "mixed_start_source": "T0", "cross_load_w1": "T0"})
    args.output.mkdir(parents=True, exist_ok=False)
    predictions.to_csv(args.output / "predictions.csv.gz", index=False)
    summary.to_csv(args.output / "metrics.csv", index=False)
    detail.to_csv(args.output / "by-carrier.csv", index=False)
    write_records(args.output / "models.jsonl.gz", evaluator.models)
    write_json(args.output / "receipt.json", dict(
        mode=args.mode, started_utc=started, finished_utc=utc_now(), input_windows_sha256=hashes,
        reference_models_sha256=file_digest(args.reference_models), prediction_rows=len(predictions),
        fitted_models=len(evaluator.models), source_sha256=file_digest(Path(__file__)),
        bootstrap_draws=BOOTSTRAPS, bootstrap_seed=SEED,
        source_roles=("test fold k; validation E/M/L fold (k+1)%5; training E/M/L remaining folds"
                      if args.mode == "mixed_starts" else "test fold k; validation source fold (k+1)%5; training remaining"),
        target_labels_used_for="scoring only",
        candidate=args.candidate if args.mode in methods_with_candidate else None,
        files_sha256={p.name: file_digest(p) for p in sorted(args.output.iterdir())},
    ))
    print(f"{len(predictions)} predictions, {len(evaluator.models)} fits, {len(summary)} summary rows", flush=True)


if __name__ == "__main__":
    main()
