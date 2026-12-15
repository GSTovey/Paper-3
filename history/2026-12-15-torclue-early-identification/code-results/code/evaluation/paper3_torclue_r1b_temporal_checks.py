#!/usr/bin/env python3
"""Control time-budget denominators and mirror the registered trajectories in application time."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from paper3_a1_stage_data import NS, cohort, initiator, time_ns, window_payload
from paper3_budgeted_transfer_data import FOLD_SOURCE, W4M_MANIFEST, frozen_sites, records, utc_now, write_json
from paper3_carrier_stage1_audit import registered_site_lookup
from paper3_direction_a_data import read_a1
from paper3_torclue_local_evaluate import W1_CARRIERS
from paper3_torclue_local_observations import bind
from paper3_torclue_r1b_mechanism import effects, fold_auc, overview, paired, score
from paper3_torclue_r1b_replay import slots
from paper3_torclue_scientific_controls import verified
from paper3_w4m_structure_events import file_digest


def nested(path):
    data = pd.read_csv(path, float_precision="round_trip", low_memory=False)
    results, contrasts = [], []
    for (load, start), cell in data.groupby(["workload", "start_s"]):
        durations = tuple(sorted(cell.budget_s.unique()))
        if cell.duplicated(["attempt", "budget_s"]).any():
            raise ValueError("Nested views must have one registered observation per visit and budget")
        physical = cell.groupby("attempt").budget_s.nunique()
        eligible = cell[cell.eligible].groupby("attempt").budget_s.nunique()
        scored = cell[cell.prediction.notna()].groupby("attempt").budget_s.nunique()
        full = cell[cell.prediction.notna() & cell.window_state.isin({"full_budget", "original_frozen"})].groupby("attempt").budget_s.nunique()
        panels = {key: set(values.index[values == len(durations)]) for key, values in (
            ("registered_all", physical), ("eligible_all", eligible), ("scorable_all", scored), ("full_and_scorable_all", full))}
        for scope, attempts in panels.items():
            for budget, phase in cell[["budget_s", "phase"]].drop_duplicates().itertuples(index=False):
                f = cell[cell.budget_s.eq(budget) & cell.attempt.isin(attempts)]
                results.append(dict(workload=load, phase=phase, start_s=start, budget_s=budget, scope=scope, **overview(f)))
        for from_budget, to_budget in ((1, 5), (2, 5), (5, 10)):
            if not {from_budget, to_budget} <= set(durations):
                continue
            for scope in ("scorable_all", "full_and_scorable_all"):
                chosen = cell[cell.attempt.isin(panels[scope])]
                parts = [chosen[chosen.budget_s.eq(t)].set_index("attempt").sort_index() for t in (from_budget, to_budget)]
                left, right = parts
                assert left[["condition", "pair", "site"]].equals(right[["condition", "pair", "site"]])
                if not len(left) or left.label.nunique() < 2:
                    continue
                result = [overview(f) for f in parts]
                pair_deltas = (right.prediction.ne(right.label).astype(int)-left.prediction.ne(left.label).astype(int))
                block = left.assign(delta=pair_deltas).groupby(["site", "pair"]).filter(lambda r: r.label.nunique()==2)
                per = block.groupby(["site", "pair"]).delta.mean()
                stats = effects(per.index.get_level_values("site"), ("paired_ber_delta",), (per.to_numpy(),)) if len(per) else {}
                contrasts.append(dict(workload=load, start_s=start, from_budget=from_budget, to_budget=to_budget, scope=scope,
                                      visits=len(left), paired_visits=len(per), ber_before=result[0]["ber"], ber_after=result[1]["ber"],
                                      auc_before=result[0]["auroc"], auc_after=result[1]["auroc"], **stats))
    single = data[data.workload.eq("W4m") & data.budget_s.eq(5) & data.phase.isin({"M", "L"})
                  & data.connections.eq(1) & data.prediction.notna()]
    counts_control = []
    for phase, g in single.groupby("phase"):
        group = g.groupby("pair")
        same = group[["up_events", "down_events"]].transform("nunique").eq(1).all(axis=1)
        valid = g[same & group.label.transform("nunique").eq(2)]
        counts_control.append(dict(phase=phase, **overview(valid)))
    return results, contrasts, counts_control


def app_trajectories(root, a1_path, replay):
    paths, app_path, anchor_path = verified(replay, ("trajectories.jsonl.gz", "views.jsonl.gz", "anchors.jsonl.gz"))
    allowed = {r["attempt"] for r in records(app_path)
               if r["view"] == "client_outer" and r["alignment"] == "application_5" and r["status"] == "available"}
    anchors = pd.DataFrame(list(records(anchor_path))).set_index("attempt")
    # Mirror only the already designated early, middle and late trajectory shapes.
    conditions = {"early_one_second": (0, 1), "M": (30, 5), "L": (50, 5)}
    observations = []
    for r in records(paths):
        period = r["trajectory"]
        if period not in conditions or r["status"] != "available":
            continue
        if period == "early_one_second" and r["carrier"] not in W1_CARRIERS:
            continue
        if not all(np.isfinite(score(r[k])[0]) for k in ("parent_first", "parent_second", "independent_first", "independent_second")):
            continue
        z1, z2 = (score(r[k])[0] for k in ("parent_first", "parent_second"))
        observations.append({k: r[k] for k in ("attempt", "pair", "site", "condition", "carrier", "fold", "region", "sha256")}
                            | dict(trajectory=period, z1=z1, z2=z2, z_delta=z2-z1, label=int(r["condition"] == "top")))
    original = pd.DataFrame(observations)
    both = original.groupby(["trajectory", "pair"]).label.transform("nunique").eq(2)
    original = original.loc[both].copy()
    by_attempt = {name: list(group.itertuples(index=False)) for name, group in original.groupby("attempt")}
    roster = [r for r in cohort(root) if r["attempt_id"] in by_attempt]
    if len(roster) != len(by_attempt) or not set(by_attempt).issubset(allowed):
        raise ValueError("Application trajectories must come from the matched, verified W4m onset pairs")
    sites = registered_site_lookup(root)
    folds, _ = frozen_sites(root, sites)
    saved = read_a1(a1_path)

    def work(row):
        attempt = row["attempt_id"]
        _, receipt, outer, _, identity = bind(root, "W4m", row, sites, folds, saved[attempt])
        if any(r.sha256 != identity["sha256"] for r in by_attempt[attempt]) or not initiator(outer[0][0], outer[0][1]):
            raise ValueError("A matched trajectory changed its original capture or anchor")
        phases = receipt["phases"]
        start = time_ns(phases["request_started"])
        end = min(time_ns(phases[key]) for key in ("request_finished", "teardown_started", "captures_stopped"))
        results = []
        for row in by_attempt[attempt]:
            offset, step = conditions[row.trajectory]
            low, mid, high = (start + delta * NS for delta in (offset, offset + step, offset + 2 * step))
            z1, z2 = np.nan, np.nan
            if time_ns(phases["captures_ready"]) <= low and high <= end:
                first, second = slots(window_payload(outer, low, high), low, mid)
                z1, z2 = score(first)[0], score(second)[0]
            results.append(dict(attempt=attempt, trajectory=row.trajectory, z1=z1, z2=z2, z_delta=z2-z1))
        return results

    with ThreadPoolExecutor(12) as pool:
        measurements = [r for visit in pool.map(work, roster) for r in visit]
    app = original.drop(columns=["z1", "z2", "z_delta"]).merge(
        pd.DataFrame(measurements), on=["attempt", "trajectory"], validate="one_to_one")
    output = []
    for period, before in original.groupby("trajectory"):
        offset, step = conditions[period]
        timing = anchors.loc[before.attempt.to_numpy()]
        same_app = before[(timing.request_started.to_numpy() <= offset)
                          & (timing.request_finished.to_numpy() >= offset + 2 * step)]
        fully_inside = int(same_app.groupby("pair").label.nunique().eq(2).sum())
        after = app[app.trajectory.eq(period) & app.z_delta.notna()]
        qualified = after.groupby("pair").label.nunique()
        eligible_pairs = set(qualified[qualified.eq(2)].index)
        a, b = (f[f.pair.isin(eligible_pairs)] for f in (before, after))
        for field in ("z1", "z2", "z_delta"):
            x, y = paired(a, field), paired(b, field)
            if not x.index.equals(y.index):
                raise ValueError("Changing alignment must keep the matched trajectory identities")
            if not len(x):
                output.append(dict(trajectory=period, quantity=field, originally_supported_pairs=len(before)//2, matched_pairs=0,
                                   original_wholly_application_pairs=fully_inside))
                continue
            theta1, theta2 = (np.sign(x[1]-x[0])+1)/2, (np.sign(y[1]-y[0])+1)/2
            impact = effects(x.index.get_level_values("site"), ("theta_outer", "theta_application", "theta_delta"),
                             (theta1, theta2, theta2-theta1))
            output.append(dict(trajectory=period, quantity=field, originally_supported_pairs=len(before)//2, matched_pairs=len(x),
                               original_wholly_application_pairs=fully_inside,
                               outer_auc=fold_auc(a.assign(score=a[field])), application_auc=fold_auc(b.assign(score=b[field])), **impact))
    return output, [paths, app_path, anchor_path, root / W4M_MANIFEST, root / FOLD_SOURCE, a1_path]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    for key in ("run-root", "data-root", "a1"):
        p.add_argument(f"--{key}", type=Path, required=True)
    args = p.parse_args()
    if args.output.exists():
        p.error("Choose a fresh temporal report directory")
    start = utc_now()
    windows, = verified(args.run_root / "results", ("window-scores.csv.gz",))
    tables, comparisons, count_control = nested(windows)
    early, source = app_trajectories(args.data_root, args.a1, args.run_root / "replay-W4m")
    args.output.mkdir(parents=True, exist_ok=False)
    for out, value in (("nested-window-metrics.csv", tables), ("nested-window-contrasts.csv", comparisons),
                       ("single-direction-count-control.csv", count_control),
                       ("trajectory-application.csv", early)):
        pd.DataFrame(value).to_csv(args.output / out, index=False)
    write_json(args.output / "receipt.json", dict(status="complete", started_utc=start, finished_utc=utc_now(),
        source_sha256=file_digest(Path(__file__)), inputs_sha256={str(f): file_digest(f) for f in [windows, *source]},
        files_sha256={f.name: file_digest(f) for f in args.output.iterdir()}, argv={k: str(v) for k, v in vars(args).items()}))


if __name__ == "__main__":
    main()
