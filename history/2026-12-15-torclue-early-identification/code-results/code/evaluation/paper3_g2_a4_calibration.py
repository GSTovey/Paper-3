"""Label-free grouped calibration, complete-denominator metrics, and ROC diagnostics."""

from collections import defaultdict
from math import ceil

import numpy as np
from sklearn.metrics import roc_auc_score, roc_curve


BETA = .01
PREVALENCES = (.001, .005, .01, .05)
FRACTIONS = (.05, .2, .5)
MINIMUMS = (100, 200)
RULES = ("naive", "robust_actual", "robust_double", "robust_5pct")
GROUPINGS = ("global", "carrier", "shape", "oracle", "endpoint")


def clean(value):
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, np.ndarray):
        return clean(value.tolist())
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def canonical_carrier(row):
    carrier = str(row.get("wrapper") or row["carrier_id"])
    if carrier.startswith("anytls-"):
        return "anytls"
    if carrier.startswith("hy2-") or carrier == "hy2-base":
        return "hysteria2"
    return carrier


def quantile_threshold(values, rule="naive", contamination=0., beta=BETA):
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    if not len(values):
        return float("inf")
    if rule == "naive":
        return float(np.quantile(values, 1 - beta))
    upper = {"robust_actual": contamination, "robust_double": 2 * contamination,
             "robust_5pct": .05}[rule]
    alpha = beta * (1 - min(upper, .99))
    rank = ceil((len(values) + 1) * (1 - alpha))
    return float(np.nextafter(np.partition(values, rank - 1)[rank - 1], np.inf)) if rank <= len(values) else float("inf")


def fit_groups(reference_scores, reference_groups, evaluation_groups, source_threshold,
               n_min=100, rule="naive", contamination=0.,
               reference_parents=None, evaluation_parents=None, global_diagnostic=False):
    """No task condition or workload labels enter this calibration interface."""
    scores = np.asarray(reference_scores, dtype=float)
    ref = np.asarray(reference_groups, dtype=str)
    assess = np.asarray(evaluation_groups, dtype=str)
    if scores.ndim != 1 or len(scores) != len(ref) or n_min < 0:
        raise ValueError("Unaligned reference values/groups or invalid support requirement")
    pools = defaultdict(list)
    parents = defaultdict(list)
    for i in np.flatnonzero(np.isfinite(scores)):
        pools[ref[i]].append(float(scores[i]))
        if reference_parents is not None:
            parents[str(reference_parents[i])].append(float(scores[i]))
    result = {}
    for key in sorted(set(assess)):
        values = pools[key]
        scope, used, count = "source", float(source_threshold), len(values)
        unmapped = key == "unmapped" or key.startswith("unmapped|")
        if not unmapped and len(values) >= max(n_min, 1):
            scope = "global_diagnostic" if global_diagnostic else "group"
            used = quantile_threshold(values, rule, contamination)
        elif not unmapped and evaluation_parents is not None:
            positions = np.flatnonzero(assess == key)
            parent_names = {str(evaluation_parents[i]) for i in positions}
            if len(parent_names) != 1:
                raise ValueError("A shape group has inconsistent carrier parents")
            parent = parent_names.pop()
            if len(parents[parent]) >= n_min:
                scope, count = "carrier_parent", len(parents[parent])
                used = quantile_threshold(parents[parent], rule, contamination)
        result[key] = dict(threshold=used, sample_count=len(values), effective_sample_count=count,
                           scope=scope, calibrated=scope != "source",
                           reason=("unmapped_group" if unmapped else "insufficient_reference") if scope == "source" else None)
    thresholds = np.asarray([result[key]["threshold"] for key in assess])
    active = np.asarray([result[key]["calibrated"] for key in assess], dtype=bool)
    return thresholds, active, result


def grouping_keys(arrays, reference, assessment, grouping):
    carrier, endpoint = arrays["carrier"], arrays["endpoint"]
    if grouping == "global":
        return np.repeat("global", len(reference)), np.repeat("global", len(assessment)), None, None, {}
    if grouping in {"carrier", "endpoint"}:
        keys = carrier if grouping == "carrier" else endpoint
        return keys[reference], keys[assessment], None, None, {}
    if grouping == "oracle":
        keys = np.char.add(np.char.add(carrier, "|"), arrays["workload"])
        return keys[reference], keys[assessment], None, None, {}
    if grouping != "shape":
        raise ValueError(grouping)
    if not len(reference):
        return carrier[reference], carrier[assessment], carrier[reference], carrier[assessment], {}
    boundaries = {}
    for name in ("duration", "length"):
        boundaries[name] = np.quantile(arrays[name][reference], [1 / 3, 2 / 3])
    def keys(ids):
        d = np.searchsorted(boundaries["duration"], arrays["duration"][ids], side="right")
        n = np.searchsorted(boundaries["length"], arrays["length"][ids], side="right")
        return np.asarray([f"{carrier[i]}|{a}|{b}" for i, a, b in zip(ids, d, n)])
    return keys(reference), keys(assessment), carrier[reference], carrier[assessment], clean(boundaries)


def policy(arrays, reference, assessment, grouping, n_min, rule, source_threshold, contamination):
    keys, target, parents, target_parents, bins = grouping_keys(arrays, reference, assessment, grouping)
    thresholds, active, groups = fit_groups(
        arrays["score"][reference], keys, target, source_threshold, n_min, rule, contamination,
        parents, target_parents, grouping == "global")
    values = arrays["score"][assessment]
    alerts = np.isfinite(values) & (values >= thresholds)
    return alerts, active, groups, bins


def metrics(labels, scores, alerts, active=None):
    top = np.asarray(labels, dtype=bool)
    scores, alerts = np.asarray(scores), np.asarray(alerts, dtype=bool)
    active = np.ones(len(top), dtype=bool) if active is None else np.asarray(active, dtype=bool)
    scored = np.isfinite(scores)
    fp, tp = int((alerts & ~top).sum()), int((alerts & top).sum())
    n, p = int((~top).sum()), int(top.sum())
    calibrated_n, calibrated_p = int((active & ~top).sum()), int((active & top).sum())
    return dict(fp=fp, tp=tp, negative=n, positive=p,
                scored_negative=int((scored & ~top).sum()), scored_positive=int((scored & top).sum()),
                fpr=fp / n if n else None, recall=tp / p if p else None,
                coverage=float(scored.mean()) if len(top) else None,
                alert_fraction=float(alerts.mean()) if len(top) else None,
                calibration_coverage=float(active.mean()) if len(top) else None,
                calibrated_negative=calibrated_n, calibrated_positive=calibrated_p,
                calibrated_fp=int((alerts & active & ~top).sum()),
                calibrated_tp=int((alerts & active & top).sum()),
                source_fallback_negative=n - calibrated_n, source_fallback_positive=p - calibrated_p,
                source_fallback_fp=int((alerts & ~active & ~top).sum()),
                source_fallback_tp=int((alerts & ~active & top).sum()))


def oracle_point(labels, scores, beta=BETA):
    top = np.asarray(labels, dtype=bool)
    scores = np.asarray(scores, dtype=float)
    negative, positive = int((~top).sum()), int(top.sum())
    if not negative or not positive:
        return dict(threshold=None, fp=None, tp=None, fpr=None, recall=None, partial_auroc=None)
    finite = np.isfinite(scores)
    ids = np.flatnonzero(finite)
    ids = ids[np.argsort(-scores[ids], kind="stable")]
    allowed = int(np.floor(beta * negative + 1e-12))
    fp = tp = best_fp = best_tp = 0
    best_threshold = float("inf")
    start = 0
    while start < len(ids):
        stop = start + 1
        while stop < len(ids) and scores[ids[stop]] == scores[ids[start]]:
            stop += 1
        batch = top[ids[start:stop]]
        fp += int((~batch).sum()); tp += int(batch.sum())
        if fp > allowed:
            break
        if tp > best_tp or (tp == best_tp and fp < best_fp):
            best_fp, best_tp, best_threshold = fp, tp, float(scores[ids[start]])
        start = stop
    auc = None
    if len(set(top[finite])) == 2:
        auc = float(roc_auc_score(top[finite], scores[finite], max_fpr=beta))
    return dict(threshold=best_threshold, fp=best_fp, tp=best_tp, negative=negative, positive=positive,
                fpr=best_fp / negative, recall=best_tp / positive, partial_auroc=auc)


def bootstrap_layout(clusters, labels, repetitions=300, seed=42):
    names, inverse = np.unique(np.asarray(clusters, dtype=str), return_inverse=True)
    rng = np.random.default_rng(seed)
    weights = rng.multinomial(len(names), np.repeat(1 / len(names), len(names)), size=repetitions)
    top = np.asarray(labels, dtype=bool)
    denominators = np.stack([np.bincount(inverse, weights=(~top), minlength=len(names)),
                             np.bincount(inverse, weights=top, minlength=len(names))], axis=1)
    return inverse, weights, weights @ denominators


def bootstrap_rates(layout, labels, alerts):
    inverse, weights, denominators = layout
    top = np.asarray(labels, dtype=bool)
    counts = np.stack([np.bincount(inverse, weights=np.asarray(alerts) & ~top, minlength=weights.shape[1]),
                       np.bincount(inverse, weights=np.asarray(alerts) & top, minlength=weights.shape[1])], axis=1)
    numerators = weights @ counts
    return np.divide(numerators, denominators, out=np.full_like(numerators, np.nan, dtype=float),
                     where=denominators > 0)


def interval(values):
    values = np.asarray(values, dtype=float)
    finite = values[np.isfinite(values)]
    return [float(v) for v in np.quantile(finite, [.025, .975])] if len(finite) else [None, None]
