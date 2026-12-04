#!/usr/bin/env python3
"""Trace the frozen R1b rule through observation layers, anchors, and adjacent windows."""

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from paper3_a1_stage_data import VIEWS
from paper3_budgeted_transfer_data import records, utc_now, write_json
from paper3_torclue_local_evaluate import W1_CARRIERS
from paper3_torclue_r1b_replay import visit_set
from paper3_torclue_restricted_data import window_records
from paper3_torclue_scientific_controls import verified
from paper3_w4m_structure_events import file_digest


COUNTS = ("up_bytes", "down_bytes", "up_events", "down_events", "connections")
TERMS = ("log_up_bytes", "minus_log_down_bytes", "minus_log_up_events", "log_down_events")
IDENTITY = ["attempt", "pair", "site", "fold", "condition", "carrier", "region"]
BASE_PAIRS = ("outer_E5", "application_5", "outer_M5", "outer_L5")
SEED = 13
DRAWS = 2000


def score(counts):
    b_up, b_down, n_up, n_down, _ = counts
    if min(b_up, b_down, n_up, n_down) <= 0:
        return np.nan, np.nan
    p = 5 * int(b_up) * int(n_down) >= 3 * int(b_down) * int(n_up)
    return float(np.log(b_up / n_up) - np.log(b_down / n_down)), int(p)


def get_counts(row):
    values = row.get("counts")
    return dict(zip(COUNTS, values or (0,) * len(COUNTS), strict=True))


def score_rows(frame):
    raw = frame[list(COUNTS)].fillna(0).to_numpy(dtype=np.int64)
    eligible = frame["eligible"].to_numpy(dtype=bool)
    positions = np.flatnonzero(eligible & (raw[:, :4] > 0).all(axis=1))
    numeric, decision = np.full(len(frame), np.nan), np.full(len(frame), np.nan)
    for i in positions:
        numeric[i], decision[i] = score(raw[i])
    return frame.assign(label=frame.condition.eq("top").astype(int), score=numeric, prediction=decision)


def pair_ids(frame):
    return set(frame.groupby("pair").label.nunique().loc[lambda s: s == 2].index)


def support_pairs(frame):
    return pair_ids(frame[frame.prediction.notna()])


def fold_auc(frame):
    num, den = 0., 0
    for _, part in frame.groupby("fold"):
        positives = part.label.sum()
        w = positives * (len(part) - positives)
        if w:
            num += w * roc_auc_score(part.label, part.score)
            den += w
    return num / den if den else np.nan


def paired(frame, value="score"):
    if frame.duplicated(["pair", "label"]).any() or frame.groupby("pair").site.nunique().gt(1).any():
        raise ValueError("A pair cell has multiple observations for one class or inconsistent site membership")
    return frame.pivot(index=["site", "pair"], columns="label", values=value).reindex(columns=[0, 1]).dropna()


def overview(frame):
    valid = frame[frame.prediction.notna()]
    pure, top = (frame[frame.label == k] for k in (0, 1))
    p0, p1 = (valid[valid.label == k] for k in (0, 1))
    fp, tp = int(p0.prediction.sum()), int(p1.prediction.sum())
    tn, fn = len(p0) - fp, len(p1) - tp
    fpr, recall = fp / len(p0) if len(p0) else np.nan, tp / len(p1) if len(p1) else np.nan
    pairs = paired(valid)
    d = (pairs[1] - pairs[0]).to_numpy()
    return dict(candidates=len(frame), old_eligible=int(frame.eligible.sum()), pure=len(pure), top=len(top), scored=len(valid),
                scored_pure=len(p0), scored_top=len(p1), abstentions=len(frame)-len(valid), pairs=len(d), sites=valid.site.nunique(),
                recall=recall, fpr=fpr, ber=.5 * (1 + fpr - recall), auroc=fold_auc(valid), fp=fp, fn=fn, tn=tn, tp=tp,
                ratio_pure_median=float(np.exp(p0.score.median())) if len(p0) else np.nan,
                ratio_top_median=float(np.exp(p1.score.median())) if len(p1) else np.nan,
                theta=(1+np.mean(np.sign(d)))/2 if len(d) else np.nan, mean_pair_log_gap=d.mean() if len(d) else np.nan)


def site_ci(sites, values):
    v = np.asarray(values, dtype=float)
    s, indices = np.unique(sites, return_inverse=True)
    if len(s) < 2:
        return np.full((2, v.shape[1]), np.nan)
    random = np.random.default_rng(SEED).integers(len(s), size=(DRAWS, len(s)))
    sizes = np.bincount(indices)[random].sum(axis=1)
    sums = np.column_stack([np.bincount(indices, weights=coordinate) for coordinate in v.T])
    return np.quantile(sums[random].sum(axis=1) / sizes[:, None], [.025, .975], axis=0)


def effects(sites, names, values):
    columns = np.column_stack(values)
    lower, upper = site_ci(sites, columns)
    estimates = columns.mean(axis=0)
    return {key: value for name, estimate, a, b in zip(names, estimates, lower, upper, strict=True)
            for key, value in ((name, estimate), (name + "_low", a), (name + "_high", b))}


def view_contrast(a, b, required=None):
    good = support_pairs(a) & support_pairs(b)
    if required is not None:
        good &= required
    if not good:
        return {}, []
    x, y = (f[f.pair.isin(good)].sort_values(["pair", "label"]).reset_index(drop=True) for f in (a, b))
    if not x[IDENTITY].equals(y[IDENTITY]) or x.prediction.isna().any() or y.prediction.isna().any():
        raise ValueError("A mechanistic contrast changed the original visit or scored pair identities")
    d = (np.log(y[list(COUNTS[:4])]) - np.log(x[list(COUNTS[:4])])).to_numpy() * np.array([1., -1., -1., 1.])
    g1, g2 = paired(x), paired(y)
    u, v = g1[1] - g1[0], g2[1] - g2[0]
    if not (g1.index.equals(g2.index) and np.allclose(d.sum(axis=1), y.score-x.score, rtol=0, atol=1e-12)):
        raise ValueError("Four-term ratio identity or paired alignment failed")
    errors = ((y.prediction != y.label).astype(int) - (x.prediction != x.label).astype(int))
    ber = x.assign(error_delta=errors).groupby(["site", "pair"]).error_delta.mean().reindex(g1.index)
    n = len(g1)
    names = ("gap_delta", "theta_delta", "ber_delta")
    quantity = (v-u, (np.sign(v)-np.sign(u))/2, ber)
    ex = effects(g1.index.get_level_values("site"), names, quantity)
    out = dict(pairs=n, sites=x.site.nunique(), ber_before=overview(x)["ber"], ber_after=overview(y)["ber"],
               auroc_before=fold_auc(x), auroc_after=fold_auc(y), theta_before=(1+np.sign(u).mean())/2,
               theta_after=(1+np.sign(v).mean())/2, gap_before=u.mean(), gap_after=v.mean(), **ex)
    shift = []
    for label in (0, 1):
        k = x.label == label
        vals = d[k.to_numpy()]
        shift.append(dict(quantity="Pure" if label == 0 else "ToP", pairs=n,
            **effects(x.loc[k, "site"], (*TERMS, "delta_log_ratio"), (*vals.T, vals.sum(axis=1)))))
    terms = x[["site", "pair", "label"]].copy()
    terms[list(TERMS)] = d
    p = terms.pivot(index=["site", "pair"], columns="label", values=list(TERMS)).reindex(g1.index)
    parts = [p[name, 1] - p[name, 0] for name in TERMS]
    if not np.allclose(np.column_stack(parts).sum(axis=1), v-u, rtol=0, atol=1e-12):
        raise ValueError("Four-term class-gap differences do not reconstruct the total")
    shift.append(dict(quantity="ToP_minus_Pure", pairs=n, **effects(g1.index.get_level_values("site"),
                                                                   (*TERMS, "delta_log_ratio"), (*parts, v-u))))
    return out, shift


def established_views(prior, replay, anchors):
    base, = verified(prior / "mechanism", ("view-rows.csv.gz",))
    pure, = verified(prior / "egress", ("pure-egress-rows.csv.gz",))
    prev = pd.read_csv(base, float_precision="round_trip", low_memory=False)
    adjusted = pd.read_csv(pure, float_precision="round_trip", low_memory=False)
    mask = prev.view.eq("vps_egress") & prev.condition.eq("pure")
    if set(adjusted.sample_id) != set(prev.loc[mask, "sample_id"]) or adjusted.sample_id.duplicated().any():
        raise ValueError("Pure egress amendment does not match the four-view root ledger")
    prev = pd.concat([prev.loc[~mask], adjusted], ignore_index=True)
    if prev.duplicated(["sample_id", "view"]).any():
        raise ValueError("Previous views are not unique")
    prev = prev.assign(alignment="outer_" + prev.phase + prev.budget_s.astype(str), workload="W4m")
    prev["eligible"] = prev.status.eq("available")
    prev["region"] = prev.attempt.map(anchors.set_index("attempt").region)
    for side in ("up", "down"):
        prev[f"{side}_bytes"] = np.rint(np.expm1(prev.loc[prev.eligible, f"log_{side}_bytes"]))
    path, = verified(replay, ("views.jsonl.gz",))
    rows = list(records(path))
    expanded = pd.DataFrame([{k: v for k, v in r.items() if k not in ("counts", "activity_sections", "control_events", "near_control")}
                             | get_counts(r) for r in rows])
    if len(expanded) != 994 * 3 * len(VIEWS) or expanded.duplicated(["attempt", "alignment", "view"]).any():
        raise ValueError("Application replay did not preserve the W4m onset cohort")
    expanded["eligible"] = expanded.status.eq("available")
    axes = ["attempt", "alignment", "view", "site", "pair", "condition", "fold", "carrier"]
    calibration = prev[prev.alignment.isin(["outer_E5", "outer_E10"])].merge(expanded, on=axes, validate="one_to_one",
                                                                           suffixes=("_archive", "_replayed"))
    if len(calibration) != 994 * 2 * len(VIEWS):
        raise ValueError("Original and replayed E view identities differ")
    good = calibration.eligible_archive & calibration.eligible_replayed
    if not np.array_equal(calibration.loc[good, [c+"_archive" for c in COUNTS]], calibration.loc[good, [c+"_replayed" for c in COUNTS]]):
        raise ValueError("Window-replay validation failed for original E byte, event, or connection totals")
    if not calibration.eligible_archive.equals(calibration.eligible_replayed):
        raise ValueError("Original E view support statuses differ on replay")
    main = [*IDENTITY, "alignment", "workload", "view", "status", "eligible", "budget_s", *COUNTS]
    merged = score_rows(pd.concat([prev[main], expanded[expanded.alignment.eq("application_5")][main]], ignore_index=True))
    return merged, rows, [base, pure, path], int(good.sum())


def summarize_views(frame):
    results, comparisons, terms = [], [], []
    for name, subset in [("all", frame), *list(frame.groupby("carrier"))]:
        cells = {(a, v): f for (a, v), f in subset.groupby(["alignment", "view"])}

        def fixed_pair_set(alignments, views):
            return set.intersection(*(support_pairs(cells[a, v]) for a in alignments for v in views))

        for (a, v), f in cells.items():
            base = dict(carrier=name, alignment=a, view=v)
            scoped = {"native": f, "four_view_common": f[f.pair.isin(fixed_pair_set([a], VIEWS))]}
            if name == "all":
                scoped.update({f"region_{region}": r for region, r in f.groupby("region")})
            if a in BASE_PAIRS:
                scoped["onset_application_ML_common"] = f[f.pair.isin(fixed_pair_set(BASE_PAIRS, [v]))]
            results.extend(dict(**base, scope=scope, **overview(x)) for scope, x in scoped.items())

        for before, after in (("outer_E5", "application_5"), ("outer_E5", "outer_M5"), ("outer_E5", "outer_L5"),
                              ("application_5", "outer_M5"), ("application_5", "outer_L5")):
            four = fixed_pair_set([before, after], VIEWS)
            for view in VIEWS:
                x, y = cells[before, view], cells[after, view]
                groups = [(name, "view_pair_common", x, y, None), (name, "four_view_pair_common", x, y, four)]
                if name == "all" and before == "outer_E5" and after == "application_5" and view in {"pre", "client_outer"}:
                    groups += [("region_" + k, "view_pair_common", x[x.region.eq(k)], y[y.region.eq(k)], None) for k in sorted(set(x.region))]
                for cell, scope, left, right, eligibility in groups:
                    result, division = view_contrast(left, right, eligibility)
                    item = dict(contrast="time", carrier=cell, alignment_before=before, alignment_after=after,
                                view_before=view, view_after=view, scope=scope)
                    comparisons.append(item | (result or {"pairs": 0}))
                    terms.extend(item | change for change in division)

        for a in (*BASE_PAIRS, "outer_E10", "outer_M10", "outer_L10"):
            common = fixed_pair_set([a], VIEWS)
            for source, target in zip(VIEWS[:-1], VIEWS[1:], strict=True):
                for scope, required in (("adjacent_common", None), ("four_view_common", common)):
                    result, division = view_contrast(cells[a, source], cells[a, target], required)
                    item = dict(contrast="view", carrier=name, alignment_before=a, alignment_after=a,
                                view_before=source, view_after=target, scope=scope)
                    comparisons.append(item | (result or {"pairs": 0}))
                    terms.extend(item | change for change in division)
    return results, comparisons, terms


def activity_summary(rows):
    totals, log = [], []
    for row in rows:
        if "activity_sections" not in row:
            continue
        meta = {k: row[k] for k in ("condition", "view", "alignment")}
        for part, counts in row["activity_sections"].items():
            z, label = score(counts)
            totals.append(meta | dict(segment=part, attempts=1, up_bytes=counts[0], down_bytes=counts[1],
                                      up_events=counts[2], down_events=counts[3], both_directions=int(np.isfinite(z)),
                                      at_rule=int(label) if np.isfinite(z) else 0))
        if row["condition"] == "top" and row["view"] == "client_outer":
            log.append(meta | dict(attempts=1, up_events=row["counts"][2], down_events=row["counts"][3],
                                   near_up=row["near_control"][0], near_down=row["near_control"][1], **row["control_events"]))
    return (pd.DataFrame(totals).groupby(["condition", "view", "alignment", "segment"], as_index=False).sum(),
            pd.DataFrame(log).groupby(["condition", "view", "alignment"], as_index=False).sum())


def frozen_windows(args, anchors):
    data, inputs = [], []
    for workload in ("W1", "W2", "W4m"):
        location, _, allowed = visit_set(args.short, workload)
        ledger, windows = window_records(location)
        inputs.extend((ledger, location / "coverage.json"))
        enrolled = {a["attempt"] for a in allowed}

        def retain(r):
            if r["attempt"] not in enrolled:
                return False
            if workload == "W4m" and r["phase"] in {"E", "M", "L"} and r["budget_s"] == 10:
                return r["task"] == "regression"
            return r["task"] == "fixed"

        for row in windows:
            if retain(row):
                data.append({k: row[k] for k in IDENTITY + ["sample_id", "phase", "budget_s", "start_s", "window_state", "target_state"]}
                            | get_counts(row) | dict(eligible=row["scorable"], workload=workload))
        if workload == "W4m":
            path, extra = window_records(args.extra)
            inputs.extend((path, args.extra / "coverage.json"))
            for row in extra:
                if row["attempt"] in enrolled:
                    data.append({k: row[k] for k in IDENTITY + ["sample_id", "phase", "budget_s", "start_s", "window_state", "target_state"]}
                                | get_counts(row) | dict(eligible=row["scorable"], workload=workload))
    frame = score_rows(pd.DataFrame(data))
    frame = frame.merge(anchors[["attempt", "workload", "anchor_valid", "request_started", "tor_bootstrapped", "request_finished"]],
                        on=["workload", "attempt"], how="left", validate="many_to_one")
    if frame.anchor_valid.isna().any() or frame.loc[frame.eligible, "anchor_valid"].eq(False).any():
        raise ValueError("Some scored windows did not use the verified common outer anchor")
    return frame, inputs


def window_tables(frame):
    result = []
    for (workload, phase, start, budget), cell in frame.groupby(["workload", "phase", "start_s", "budget_s"]):
        keys = dict(workload=workload, phase=phase, start_s=start, budget_s=budget)
        one = cell[cell.connections.eq(1) & cell.eligible]
        both = one[one.pair.isin(pair_ids(one))]
        equal = cell[cell.eligible].groupby("pair")[list(COUNTS[2:4])].transform("nunique").eq(1).all(axis=1)
        same_counts = cell.loc[equal.index[equal]]
        same_counts = same_counts[same_counts.pair.isin(pair_ids(same_counts))]
        after = cell[cell.request_started.notna() & cell.request_finished.notna() &
                     (cell.start_s >= cell.request_started) & (cell.start_s+cell.budget_s <= cell.request_finished)]
        during = cell[cell.request_started.notna() & (cell.start_s < cell.request_started)
                      & (cell.start_s+cell.budget_s > cell.request_started)]
        cohorts = {"all": cell, "full_budget": cell[cell.window_state.isin({"full_budget", "original_frozen"})],
                   "natural_complete": cell[cell.window_state.eq("natural_complete")], "single": one, "both_one": both,
                   "equal_direction_counts": same_counts, "wholly_application_interval": after, "straddles_request_start": during}
        for scope, part in cohorts.items():
            result.append(dict(**keys, carrier="all", scope=scope, **overview(part)))
        for carrier, part in cell.groupby("carrier"):
            result.append(dict(**keys, carrier=carrier, scope="all", **overview(part)))
    return result


def verify_old_rule(frame, prior):
    path, = verified(prior / "candidate", ("predictions.csv.gz",))
    history = pd.read_csv(path, float_precision="round_trip", low_memory=False)
    history = history[(history.study == "workload") & (history.method == "R1b") & (history["head"] == "logistic")]
    eligible = frame[(frame.phase == "E") & (frame.budget_s == 5) & frame.carrier.isin(W1_CARRIERS)]
    z = history.merge(eligible[["workload", "sample_id", "fold", "label", "prediction"]], left_on=["target", "sample_id"],
                      right_on=["workload", "sample_id"], suffixes=("_previous", "_new"), validate="many_to_one")
    if len(z) != len(history) or not all(z[key+"_previous"].equals(z[key+"_new"]) for key in ("label", "fold", "prediction")):
        raise ValueError("Frozen R1b rule differs from the 15 prior fold fits")
    good = int(z.prediction_new.notna().sum())
    if good != 11172:
        raise ValueError("Historical fixed-rule acceptance was 11,172 valid decisions")
    return path, good, len(z)


def anchor_tables(anchors):
    out = []
    for (load, condition), g in anchors.groupby(["workload", "condition"]):
        row = dict(workload=load, condition=condition, declared=len(g), common_first_syn=int(g.anchor_valid.sum()),
                   accepted_measured=int(g.old_preflight.eq("measured").sum()), post_origin_tor=int((g.tor_started > 0).sum()))
        for state in ("request_started", "tor_bootstrapped"):
            x = g[state]
            for label, mask in (("unknown", x.isna()), ("at_or_before_origin", x <= 0), ("inside_E5", (x > 0) & (x < 5)),
                                ("at_or_after_E5", x >= 5)):
                row[f"{state}_{label}"] = int(mask.sum())
            row[f"{state}_median_s"] = x.median()
        out.append(row)
    return out


def decorate_trajectory(data):
    result = []
    for r in data:
        base = {k: r[k] for k in [*IDENTITY, "workload", "trajectory", "status"]}
        for mode in ("parent", "independent"):
            old, new = [r.get(mode + "_" + end, (0,) * 5) for end in ("first", "second")]
            z1, p1 = score(old)
            z2, p2 = score(new)
            result.append(base | dict(mode=mode, z1=z1, z2=z2, z_delta=z2-z1, p1=p1, p2=p2, label=int(r["condition"] == "top"),
                 nup1=old[2], ndown1=old[3], nup2=new[2], ndown2=new[3], second=new))
    return pd.DataFrame(result)


def trajectories(rows):
    data = decorate_trajectory(rows)
    summaries, comparisons, transitions, dedup = [], [], [], []
    for (workload, experiment), part in data.groupby(["workload", "trajectory"]):
        if experiment == "early_one_second":
            part = part.loc[part.carrier.isin(W1_CARRIERS)]
        controls = [("all", part), *list(part.groupby("carrier"))]
        for carrier, group in controls:
            meta = dict(workload=workload, trajectory=experiment, carrier=carrier)
            current = {mode: q for mode, q in group.groupby("mode")}
            p, q = (current[mode].sort_values("attempt").reset_index(drop=True) for mode in ("parent", "independent"))
            if not p.attempt.equals(q.attempt) or not p.z1.equals(q.z1) or not p.p1.equals(q.p1):
                raise ValueError("Changing the second-slot dedup boundary changed the first-slot evidence")
            common = pair_ids(p[p.z_delta.notna()]) & pair_ids(q[q.z_delta.notna()])
            base = p.loc[p.pair.isin(common)].set_index("attempt").sort_index()
            second = q.loc[q.pair.isin(common)].set_index("attempt").sort_index()
            dedup.append(dict(**meta, all_visits=len(p), parent_supported=int(p.z_delta.notna().sum()),
                              independent_supported=int(q.z_delta.notna().sum()), common_pairs=len(common),
                              changed_second_counts=int((p.second != q.second).sum()),
                              changed_second_decision_common=int((base.p2 != second.p2).sum()),
                              changed_support=int((p.z_delta.notna() != q.z_delta.notna()).sum())))
            for mode, f in current.items():
                for label, all_visits in f.groupby("condition"):
                    v = all_visits[all_visits.z_delta.notna()]
                    counts = v.groupby(["p1", "p2"]).size().to_dict()
                    transitions.append(dict(**meta, mode=mode, condition=label, original=len(all_visits), scored=len(v),
                        **{f"state_{a}{b}": int(counts.get((a,b),0)) for a in (0,1) for b in (0,1)}))
                same = f[f.pair.isin(common)]
                cols = ["nup1", "ndown1", "nup2", "ndown2"]
                match = same.groupby("pair")[cols].transform("nunique").eq(1).all(axis=1)
                for scope, sub in (("both_modes_common_pairs", same), ("equal_counts_both_slots", same.loc[match])):
                    measures = {}
                    for feature in ("z1", "z2", "z_delta"):
                        pairs = paired(sub, feature)
                        g = pairs[1] - pairs[0]
                        scope_meta = dict(**meta, mode=mode, scope=scope, quantity=feature, pairs=len(pairs))
                        if not len(pairs):
                            summaries.append(scope_meta)
                            continue
                        values = (np.sign(g)+1)/2
                        summaries.append(scope_meta | effects(pairs.index.get_level_values("site"), ("theta", "log_gap"), (values, g))
                                         | dict(auroc=fold_auc(sub.assign(score=sub[feature])), sites=sub.site.nunique()))
                        measures[feature] = values
                    if measures:
                        index = measures["z1"].index
                        comparisons.append(dict(**meta, mode=mode, scope=scope, pairs=len(index),
                            **effects(index.get_level_values("site"), ("z2_minus_z1_theta", "change_minus_z1_theta", "change_minus_z2_theta"),
                                      (measures["z2"]-measures["z1"], measures["z_delta"]-measures["z1"], measures["z_delta"]-measures["z2"]))))
            if common:
                pa, sa = paired(base.reset_index(), "z_delta"), paired(second.reset_index(), "z_delta")
                if not pa.index.equals(sa.index):
                    raise ValueError("The dedup check changed paired trajectory identities")
                d = (np.sign(sa[1]-sa[0]) - np.sign(pa[1]-pa[0]))/2
                dedup[-1].update(effects(pa.index.get_level_values("site"), ("independent_minus_parent_theta",), (d,)))
    return summaries, comparisons, transitions, dedup


def sanity():
    assert score((3, 5, 1, 1, 1))[1] == 1 and score((2, 5, 1, 1, 1))[1] == 0
    assert score((6, 5, 2, 1, 1))[1] == 1 and np.isnan(score((0, 5, 0, 1, 1))[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for arg in ("run-root", "short", "extra", "views-prior", "restricted-prior"):
        parser.add_argument(f"--{arg}", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a fresh mechanism result directory")
    start = utc_now()
    sanity()
    replay = {name: args.run_root / f"replay-{name}" for name in ("W1", "W2", "W4m")}
    paths = [verified(folder, ("anchors.jsonl.gz", "trajectories.jsonl.gz")) for folder in replay.values()]
    anchors = pd.DataFrame([r for av, _ in paths for r in records(av)])
    windows, source_files = frozen_windows(args, anchors)
    precedent, decisions, denominator = verify_old_rule(windows, args.restricted_prior)
    views, stages, binding, checked = established_views(args.views_prior, replay["W4m"], anchors[anchors.workload.eq("W4m")])
    metrics, diffs, pieces = summarize_views(views)
    activity, control = activity_summary(stages)
    dynamic, endpoint, states, dedup = trajectories([r for _, tr in paths for r in records(tr)])
    output = {
        "anchor-summary.csv": anchor_tables(anchors), "window-metrics.csv": window_tables(windows),
        "view-metrics.csv": metrics, "same-pair-contrasts.csv": diffs, "ratio-decomposition.csv": pieces,
        "timing-breakdown.csv": activity, "control-overlap.csv": control, "trajectory-metrics.csv": dynamic,
        "trajectory-contrasts.csv": endpoint, "trajectory-transitions.csv": states, "dedup-comparison.csv": dedup,
        "window-scores.csv.gz": windows, "view-scores.csv.gz": views,
    }
    args.output.mkdir(parents=True, exist_ok=False)
    for name, table in output.items():
        pd.DataFrame(table).to_csv(args.output / name, index=False)
    inputs = [p for pair in paths for p in pair] + source_files + binding + [precedent]
    write_json(args.output / "receipt.json", dict(status="complete", source_sha256=file_digest(Path(__file__)),
        started_utc=start, finished_utc=utc_now(), python=sys.version, fixed_rule="5*Bup*Ndown >= 3*Bdown*Nup",
        original_E_view_rows_replayed=checked, matched_prior_decisions=decisions, matched_prior_rows=denominator,
        bootstrap=dict(seed=SEED, replicates=DRAWS, clusters="site", preserve_pairs=True),
        inputs_sha256={str(p): file_digest(p) for p in inputs},
        files_sha256={f.name: file_digest(f) for f in args.output.iterdir()},
        argv={key: str(value) for key, value in vars(args).items()}))


if __name__ == "__main__":
    main()
