"""Full-denominator outcomes and paired site-cluster summaries for the early policies."""

from itertools import chain

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score


CONTEXT = ["study", "source", "target", "budget_ms"]
SEED = 13
REPLICATES = 2000
NS = 1_000_000_000
BASE = ("R1b-frozen", "R1b-source", "confidence-cascade", "two-units-minimum")
EXTERNAL = ("NestTor-PAST-HGB", "ET-BERT-pooled")
CANDIDATES = ("TorClue-basic", "TorClue-confirmed")


def metrics(frame):
    label, pred, time, score = (frame[k].to_numpy() for k in ("label", "prediction", "tau_ns", "score"))
    decided = np.isfinite(pred)
    if not np.array_equal(decided, np.isfinite(time)) or np.any(time[decided] > frame.budget_ms.iat[0] * 1e6):
        raise ValueError("Decision and time violate the common budget")
    pure, top = label == 0, label == 1
    result = {"n": len(label), "n_pure": int(pure.sum()), "n_top": int(top.sum()), "sites": frame.site.nunique(),
              "folds": frame.fold.nunique(), "feasible_folds": frame.loc[frame.feasible, "fold"].nunique()}
    complete = bool(frame.feasible.all())
    result["feasible"] = complete
    if not complete:
        return result
    tn, fp, fn, tp = (int(mask.sum()) for mask in (
        pure & (pred == 0), pure & (pred == 1), top & (pred == 0), top & (pred == 1),
    ))
    result.update(tn=tn, fp=fp, fn=fn, tp=tp, pending_pure=int(pure.sum()) - tn - fp,
                  pending_top=int(top.sum()) - tp - fn)
    result.update(
        fpr_full=fp / pure.sum(), tpr_full=tp / top.sum(), pure_correct=tn / pure.sum(),
        top_wrong=fn / top.sum(), pure_pending=1 - (tn + fp) / pure.sum(), top_pending=1 - (tp + fn) / top.sum(),
    )
    result.update(
        balanced_correct=(result["tpr_full"] + result["pure_correct"]) / 2,
        balanced_pending=(result["pure_pending"] + result["top_pending"]) / 2,
        ber_lower=(result["fpr_full"] + result["top_wrong"]) / 2,
    )
    result["ber_upper"] = 1 - result["balanced_correct"]
    if (tn + fp) and (tp + fn):
        result["ber_decided"] = (fp / (tn + fp) + fn / (tp + fn)) / 2
        result["macro_f1_decided"] = tn / (2 * tn + fp + fn) + tp / (2 * tp + fp + fn)
    if np.isfinite(score[decided]).all() and np.unique(label[decided]).size == 2 and np.unique(score[decided]).size > 2:
        result["auroc_decided"] = roc_auc_score(label[decided], score[decided])
    for name, mask in (("correct_top", top & (pred == 1)), ("correct_pure", pure & (pred == 0)), ("decided", decided)):
        result[f"{name}_n"] = int(mask.sum())
        if mask.any():
            result.update({f"{name}_p{pct}_s": q for pct, q in
                           zip((50, 90, 95), np.quantile(time[mask] / NS, [.5, .9, .95]), strict=True)})
    return result


def site_bootstrap(rows):
    sites, indices = np.unique(rows.site, return_inverse=True)
    n = len(sites)
    if n < 3:
        return None
    weights = np.random.default_rng(SEED).multinomial(n, np.full(n, 1 / n), size=REPLICATES)
    return weights, indices


def comparison(reference, method, bootstrap):
    if not reference[["sample_id", "site", "label", "fold", "carrier"]].equals(
            method[["sample_id", "site", "label", "fold", "carrier"]]):
        raise ValueError("A paired contrast does not share a verified denominator")
    if not reference.feasible.all() or not method.feasible.all():
        return {"feasible": False}
    y, left, right, left_time, right_time = (
        value.to_numpy() for value in (reference.label, reference.prediction, method.prediction,
                                      reference.tau_ns, method.tau_ns))
    pure, top = y == 0, y == 1
    with_bootstrap = bootstrap is not None
    if with_bootstrap:
        weights, idx = bootstrap

        def counts(values):
            return weights @ np.bincount(idx, weights=values, minlength=weights.shape[1])

        pure_draw, top_draw = counts(pure), counts(top)
    delta_fp = pure * ((right == 1).astype(int) - (left == 1))
    delta_top = top * ((right == 1).astype(int) - (left == 1))
    delta_pure = pure * ((right == 0).astype(int) - (left == 0))
    delta_pending = np.isnan(right).astype(int) - np.isnan(left)
    right_metrics, left_metrics = metrics(method), metrics(reference)
    result = {"feasible": True, "reference_fpr_full": left_metrics["fpr_full"],
              "method_fpr_full": right_metrics["fpr_full"],
              "reference_tpr_full": left_metrics["tpr_full"], "method_tpr_full": right_metrics["tpr_full"],
              "comparable_fpr_1pp": abs(delta_fp.sum() / pure.sum()) <= .010000000001}
    both = top & (left == 1) & (right == 1)
    saved = (left_time[both] - right_time[both]) / NS
    result.update(both_correct_top=int(both.sum()), earlier_correct_top=int(np.sum(saved > 0)),
                  later_correct_top=int(np.sum(saved < 0)), newly_correct_top=int(np.sum(top & (left != 1) & (right == 1))),
                  newly_lost_top=int(np.sum(top & (left == 1) & (right != 1))),
                  added_false_top=int(np.sum(pure & (left != 1) & (right == 1))),
                  removed_false_top=int(np.sum(pure & (left == 1) & (right != 1))))
    if len(saved):
        result["paired_top_saving_p50_s"] = np.median(saved)
        result["paired_top_saving_mean_s"] = saved.mean()
        if with_bootstrap:
            design = np.zeros(len(y))
            design[both] = saved
            with np.errstate(divide="ignore", invalid="ignore"):
                values = counts(design) / counts(both)
            result["paired_top_saving_mean_lo"], result["paired_top_saving_mean_hi"] = np.nanquantile(values, [.025, .975])
    delta = {
        "fpr_full": (delta_fp, None), "tpr_full": (None, delta_top), "pure_correct": (delta_pure, None),
        "balanced_correct": (delta_pure / 2, delta_top / 2),
        "balanced_pending": (pure * delta_pending / 2, top * delta_pending / 2),
    }
    for name, (a, b) in delta.items():
        result[f"delta_{name}"] = (0 if a is None else a.sum() / pure.sum()) + (0 if b is None else b.sum() / top.sum())
        if with_bootstrap:
            with np.errstate(divide="ignore", invalid="ignore"):
                values = (0 if a is None else counts(a) / pure_draw) + (0 if b is None else counts(b) / top_draw)
            result[f"delta_{name}_lo"], result[f"delta_{name}_hi"] = np.nanquantile(values, [.025, .975])
    return result


def decision_cdf(df, base):
    for step in range(0, base["budget_ms"] + 1, 50):
        by_clock = df.tau_ns <= step * 1e6
        pure, top = df.label == 0, df.label == 1
        yield base | dict(
            through_ms=step, tpr_full=(top & df.prediction.eq(1) & by_clock).sum() / top.sum(),
            fpr_full=(pure & df.prediction.eq(1) & by_clock).sum() / pure.sum(),
            pure_correct=(pure & df.prediction.eq(0) & by_clock).sum() / pure.sum(),
            decided=by_clock.mean(),
        )


def mark_frontier(points):
    rows = []
    columns = ["study", "source", "target", "method", "profile", "budget_ms", "n",
               "fpr_full", "tpr_full", "pure_correct", "balanced_correct", "correct_top_p50_s", "correct_top_p90_s"]
    for _, group in points.loc[points.feasible, columns].groupby(["study", "source", "target"]):
        frame = group.copy()
        for keys, outcomes in (
            (["budget_ms"], ["fpr_full", "tpr_full", "pure_correct"]),
            (["profile"], ["fpr_full", "tpr_full", "pure_correct", "budget_ms"]),
        ):
            tag = "pareto_at_budget" if len(outcomes) == 3 else "pareto_over_budgets"
            for _, comparable in frame.groupby(keys[0]):
                costs = comparable[outcomes].to_numpy() * np.array([1, -1, -1, 1][:len(outcomes)])
                dominates = ((costs[:, None] <= costs[None, :]).all(axis=-1)
                             & (costs[:, None] < costs[None, :]).any(axis=-1))
                frame.loc[comparable.index, tag] = ~dominates.any(axis=0)
        rows.append(frame)
    return pd.concat(rows, ignore_index=True)


def policy_tables(frame, output, *, native_only=False, external_methods=EXTERNAL):
    rows, contrasts, cdf = [], [], []
    duplicate = [*CONTEXT, "method", "profile", "sample_id"]
    if frame.duplicated(duplicate).any():
        raise ValueError("A method decided the same visit more than once in a given comparison")
    for key, block in frame.groupby(CONTEXT, sort=False):
        base = dict(zip(CONTEXT, key, strict=True))
        groups = {pair: df.sort_values("sample_id").reset_index(drop=True) for pair, df in
                  block.groupby(["method", "profile"], sort=False)}
        first = next(iter(groups.values()))
        if any(not df.sample_id.equals(first.sample_id) for df in groups.values()):
            raise ValueError("Policies were not evaluated on the same complete roster")
        boot = site_bootstrap(first)
        for (method, profile), df in groups.items():
            if native_only and method not in external_methods:
                continue
            row = base | dict(method=method, profile=profile)
            result = metrics(df)
            rows.append(row | result)
            if result["feasible"] and base["study"] == "site" and base["budget_ms"] in (2000, 5000, 10000):
                cdf.extend(decision_cdf(df, row))
        for (method, profile), decision in groups.items():
            if method not in CANDIDATES and not (native_only and method == "R1b-source"):
                continue
            baselines = external_methods if native_only else tuple(chain(BASE, CANDIDATES[:1] if method == CANDIDATES[1] else ()))
            for ref in baselines:
                candidate_key = (ref, "as-frozen" if profile == "source-BER-end" else profile)
                if candidate_key not in groups:
                    continue
                contrasts.append(base | dict(profile=profile, method=method, reference=ref)
                                 | comparison(groups[candidate_key], decision, boot))
    output_metrics = pd.DataFrame(rows)
    output_metrics.to_csv(output / "metrics.csv", index=False)
    pd.DataFrame(contrasts).to_csv(output / "contrasts.csv", index=False)
    pd.DataFrame(cdf).to_csv(output / "decision-cdf.csv", index=False)
    if not native_only:
        mark_frontier(output_metrics).to_csv(output / "frontier.csv", index=False)
