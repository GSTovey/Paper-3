"""Paired metrics, shared site draws, and representation support for Direction A."""

from collections import defaultdict

import numpy as np

from paper3_a1_stage_evaluate import aligned_pairs, interval, score_draws, site_resamples


METRICS = ("auc", "ber", "pair_order")
CORE_COMPARISONS = {
    "A-I_on_statistics": {"M1": 1, "M0": -1},
    "A-I_on_structure": {"M3": 1, "M2": -1},
    "A-II_on_shared": {"M2": 1, "M0": -1},
    "A-II_on_conditional": {"M3": 1, "M1": -1},
    "joint_vs_M0": {"M3": 1, "M0": -1},
    "interaction": {"M3": 1, "M2": -1, "M1": -1, "M0": 1},
    "A-II_vs_flat": {"M2": 1, "FLAT": -1},
    "joint_vs_flat_conditioned": {"M3": 1, "FLAT_COND": -1},
    "A-I_vs_ordinary_interactions": {"M1": 1, "INTERACTION13": -1},
    "joint_vs_ordinary_interactions": {"M3": 1, "INTERACTION_STRUCT": -1},
    "A-II_vs_LightGBM_flat": {"M2": 1, "LGBM_FLAT": -1},
    "joint_vs_LightGBM_flat": {"M3": 1, "LGBM_FLAT": -1},
}
COMPARISONS = dict(CORE_COMPARISONS)
for model in ("M0", "M1", "M2", "M3"):
    COMPARISONS[f"{model}_pair_loss"] = {f"{model}_PAIR": 1, model: -1}
for model in ("M2", "M3"):
    for excluded in ("G2", "G3"):
        COMPARISONS[f"{model}_{excluded}_contribution"] = {model: 1, f"{model}_NO_{excluded}": -1}
    for control in ("BOTH", "TEST"):
        COMPARISONS[f"{model}_shuffle_{control.lower()}"] = {f"{model}_SHUFFLE_{control}": 1, model: -1}


def pair_positions(rows):
    aligned = [{**row, "pair": f'{row["pair"]}/{row["phase"]}'} for row in rows]
    return aligned_pairs(aligned)


def score_cells(rows):
    primary = defaultdict(list)
    for i, row in enumerate(rows):
        primary[(row["workload"], row["phase"], row["carrier"])].append(i)
    for condition, indices in sorted(primary.items()):
        yield ("all", *condition), indices, len(indices)
        selected = [rows[i] for i in indices]
        pos, neg = aligned_pairs(selected)
        top = np.asarray([r["counts"] for r in selected], dtype=np.int64)[pos]
        pure = np.asarray([r["counts"] for r in selected], dtype=np.int64)[neg]
        one_session = (top[:, 4] == 1) & (pure[:, 4] == 1)
        if condition[2] == "hysteria2":
            probes = {"single_visible_session": one_session}
            if condition[1] in {"M", "L"}:
                upper = 1 + np.maximum(top[:, :4], pure[:, :4])
                lower = 1 + np.minimum(top[:, :4], pure[:, :4])
                probes["near_scale_single_session"] = one_session & (upper <= 2 * lower).all(axis=1)
        else:
            composition = np.asarray([
                any(d["composition_available"] for d in row["representations"]["2"]) for row in selected
            ])
            probes = {"visible_multi_connection": composition[pos] | composition[neg]}
        for name, mask in probes.items():
            if mask.any():
                sides = np.concatenate([pos[mask], neg[mask]])
                yield (name, *condition), [indices[i] for i in sorted(sides)], len(indices)


def interval_fields(series, prefix):
    point, lower, upper, valid = interval(series)
    return {prefix: point, f"{prefix}_low": lower, f"{prefix}_high": upper, f"{prefix}_valid_draws": valid}


def cell_identity(key):
    return dict(zip(("cohort", "workload", "phase", "carrier"), key, strict=True))


def paired_mean(values, rows, resamples):
    pos, neg = aligned_pairs(rows)
    weights = np.asarray([resamples[rows[i]["site"]] for i in pos]).T
    with np.errstate(divide="ignore", invalid="ignore"):
        return (weights @ (values[pos] - values[neg])) / weights.sum(axis=1)


def summarize_trial(rows, predicted, trial):
    resamples = site_resamples(rows)
    metrics, contrasts, responses, support = [], [], [], []
    macro = defaultdict(list)
    for key, indices, candidate_n in score_cells(rows):
        selected = [rows[i] for i in indices]
        info = trial | cell_identity(key)
        folds = sorted({row["fold"] for row in selected})
        by_fold = [[i for i in indices if rows[i]["fold"] == fold] for fold in folds]
        totals = dict(pairs=len(selected) // 2, sites=len({r["site"] for r in selected}),
                      folds=len(folds), coverage=len(selected) / candidate_n)
        cell_support = info | totals
        for label in ("pure", "top"):
            condition = [r for r in selected if r["condition"] == label]
            for d in (0, 1):
                reprs = [r["representations"][str(trial["bins"])][d] for r in condition]
                cell_support[f"{label}_d{d}_median_events"] = float(np.median([s["events"] for s in reprs]))
                for group, field in (("G2", "association_available"), ("G3", "composition_available")):
                    cell_support[f"{label}_d{d}_{group}_coverage"] = float(np.mean([s[field] for s in reprs]))
        support.append(cell_support)
        inputs = [[rows[i] for i in group] for group in by_fold]
        arrays = {
            name: np.mean([score_draws(output["score"][ids], records, resamples)
                           for ids, records in zip(by_fold, inputs, strict=True)], axis=0)
            for name, output in predicted.items()
        }
        metrics.extend(metric_rows(info, totals, arrays))
        contrasts.extend(contrast_rows(info, totals, arrays))
        if key[0] == "all":
            macro[key[1:3]].append((totals["pairs"], arrays))
            macro["all", "all"].append((totals["pairs"], arrays))
        if trial["bins"] != 2 or trial["training"] == "E":
            continue

        count = np.asarray([row["counts"][4] for row in rows])
        pos, neg = aligned_pairs(selected)
        difference = count[np.asarray(indices)[pos]] - count[np.asarray(indices)[neg]]
        raw_count_order = float(np.mean((difference > 0) + .5 * (difference == 0)))
        for name in ("M0", "M1", "M2", "M3"):
            output = predicted[name]
            slope = output["count_coefficient"][indices]
            for group in output["contributions"]:
                entry = info | totals | dict(
                    method=name, component=group, raw_count_pair_order=raw_count_order,
                    count_coefficient_mean=float(slope.mean()), count_coefficient_min=float(slope.min()),
                    count_coefficient_max=float(slope.max()),
                )
                for term in ("contributions", "shared", "conditional"):
                    values = output[term][group]
                    draws = np.mean([paired_mean(values[ids], records, resamples)
                                     for ids, records in zip(by_fold, inputs, strict=True)], axis=0)
                    entry.update(interval_fields(draws, f"{term}_top_minus_pure"))
                responses.append(entry)

    for (workload, phase), parts in macro.items():
        info = trial | cell_identity(("all", workload, phase, "macro"))
        totals = dict(pairs=sum(n for n, _ in parts), sites=None, folds=5, coverage=1.)
        arrays = {name: np.mean([values[name] for _, values in parts], axis=0) for name in predicted}
        metrics.extend(metric_rows(info, totals, arrays))
        contrasts.extend(contrast_rows(info, totals, arrays))
    return metrics, contrasts, responses, support


def metric_rows(info, totals, arrays):
    for name, values in arrays.items():
        result = info | totals | {"method": name}
        for metric, draws in zip(METRICS, values, strict=True):
            result.update(interval_fields(draws, metric))
        yield result


def contrast_rows(info, totals, arrays):
    for name, weights in COMPARISONS.items():
        if not weights.keys() <= arrays.keys():
            continue
        values = sum(weight * arrays[method] for method, weight in weights.items())
        result = info | totals | {"contrast": name}
        for metric, draws in zip(METRICS, values, strict=True):
            result.update(interval_fields(draws, f"{metric}_delta"))
        yield result
