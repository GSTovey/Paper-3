#!/usr/bin/env python3
"""Evaluate one frozen decision per early prefix against independently fitted clock controls."""

import argparse
from dataclasses import dataclass
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_direction_a_refinement_features import Matrix
from paper3_torclue_behavior_unit_evaluate import HEADS, LOADS, Queue, call, fit, points, signature
from paper3_torclue_behavior_units import ratio_bin
from paper3_torclue_early_replay import BUDGET_MS, MS
from paper3_torclue_local_evaluate import W1_CARRIERS
from paper3_unified_recognition import LGB_PARAMS, ROUNDS, SHARED_L2, source_workpoint
from paper3_w4m_structure_events import file_digest


SOURCE_CAP = 5000 * MS
METHODS = ("E0", "E1", "E2", "E3", "E4", "E5", "S-max", "S-min", "S-table")
MAIN = METHODS[:6]
STATE_SPACE = tuple((lo, hi) for lo in range(8) for hi in range(lo, 8))
STATE_INDEX = {state: i for i, state in enumerate(STATE_SPACE)}
SEED = 13
BOOTSTRAPS = 2000
GROUP = ["study", "source", "target", "head"]
ID = ("sample_id", "attempt", "pair", "site", "fold", "carrier", "workload", "label", "start_s")


@dataclass
class Study:
    name: str
    display_source: str
    source_queue: str
    source_mask: np.ndarray
    targets: list


def load(run, name):
    directory = run / f"replay-{name}"
    receipt = read_json(directory / "receipt.json")
    path = directory / "early.jsonl.gz"
    if receipt["status"] != "complete" or receipt["files_sha256"][path.name] != file_digest(path):
        raise ValueError("The SYN-prefix replay differs from the accepted receipt")
    rows = [r for r in records(path) if r["anchor_valid"]]
    frame = pd.DataFrame([
        {key: r[key] for key in ("attempt", "pair", "site", "fold", "carrier", "workload", "sha256")}
        | dict(sample_id=f"{name}/{r['attempt']}/E", label=int(r["condition"] == "top"), start_s=0,
               source_allowed=r["source_allowed"]) for r in rows
    ])
    if frame.sample_id.duplicated().any() or any(frame.groupby(key).fold.nunique().max() != 1 for key in ("site", "pair", "sha256")):
        raise ValueError("An accepted anchor identity crosses frozen source roles")
    return Queue(rows, frame, path)


def studies(queues):
    w = queues["W4m"].frame
    mask = np.ones(len(w), dtype=bool)
    yield Study("site", "W4m-E", "W4m", mask, [("W4m", "W4m", mask)])
    shared = {name: q.frame.carrier.isin(W1_CARRIERS).to_numpy() for name, q in queues.items()}
    for src in LOADS:
        yield Study("workload", src, src, shared[src], [(t, t, shared[t]) for t in LOADS])
    for carrier in sorted(w.carrier.unique()):
        held = w.carrier.eq(carrier).to_numpy()
        yield Study("carrier", "W4m-exclude-" + carrier, "W4m", ~held, [(carrier, "W4m", held)])


def terminal_protocol(queues):
    summary = {}
    for name, q in queues.items():
        for y in ("pure", "top"):
            rows = [r for r in q.rows if r["condition"] == y]
            candidates = [r["terminal_candidate"] for r in rows if r["terminal_candidate"]]
            summary[f"{name}/{y}"] = dict(
                anchors=len(rows), observable_candidates=len(candidates),
                mismatches=sum(not r["matches_verified_end"] for r in candidates),
                timer_supported={ms:sum(r["horizon_ns"] >= ms * MS for r in rows) for ms in BUDGET_MS},
            )
    used = all(not r["mismatches"] for r in summary.values()) and any(r["observable_candidates"] for r in summary.values())
    return used, summary


def matrix(values, dims):
    x = np.zeros((len(values), dims), dtype=np.float64)
    ready = np.full(len(values), np.nan)
    for i, value in enumerate(values):
        if value is not None:
            x[i], ready[i] = value
    return Matrix(x, np.ones(x.shape, dtype=bool), tuple(f"r{i}" for i in range(dims))), ready


def features(queue, use_fin):
    fixed = {}
    for ms in BUDGET_MS:
        ns = ms * MS
        values = []
        for r in queue.rows:
            end = r["terminal_candidate"] if use_fin else None
            if end and end["time_ns"] < ns:
                code, ready = end["code"], end["time_ns"]
            elif r["horizon_ns"] >= ns:
                code, ready = r["fixed"][str(ms)]["code"], ns
            else:
                code, ready = None, None
            values.append(([code], ready) if code is not None else None)
        fixed[ms] = matrix(values, 1)
    dynamic = {method: [] for method in METHODS[2:]}
    for r in queue.rows:
        event, unit = r["event"], r["unit"]
        code = ratio_bin(event["counts"]) if event else None
        end = r["terminal_candidate"] if use_fin else None
        end_ns = end["time_ns"] if end else r["horizon_ns"]
        if event and code is not None and event["ready"] <= end_ns:
            dynamic["E2"].append(([code], event["ready"]))
        else:
            dynamic["E2"].append(None)
        if unit and unit["ready_ns"] <= end_ns:
            low, high = sorted(unit["state"])
            t = unit["ready_ns"]
            values = (
                (unit["state"], t), ([low, high], t), ([unit["pooled"]], t),
                ([high], t), ([low], t), ([low, high], t),
            )
        else:
            values = [None] * 6
        for m, value in zip(METHODS[3:], values, strict=True):
            dynamic[m].append(value)
    dims = (1, 2, 2, 1, 1, 1, 2)
    values = {m: matrix(dynamic[m], dimension) for m, dimension in zip(METHODS[2:], dims, strict=True)}
    return fixed, values


def history(previous):
    names = [("stage2-3-earliest", {"B0", "B1", "B3", "B4", "B-sorted"}), ("stage4-peak", {"B-max"})]
    old_fits, old_points, paths = {}, {}, []
    for stage, methods in names:
        d = previous / stage
        files = [d / f for f in ("source-fits.csv", "predictions.csv.gz")]
        receipt = read_json(d / "receipt.json")
        if receipt["status"] != "complete" or any(file_digest(p) != receipt["files_sha256"][p.name] for p in files):
            raise ValueError("Prior predictions failed their run receipt")
        paths.extend(files)
        f = pd.read_csv(files[0], dtype={"comparison": str}, keep_default_na=False, na_values=[""])
        s = f[(f.k == 2) & f.method.isin(methods) & (f.study.eq("workload") |
              (f.study.eq("site") & f.source.eq("W4m-E"))) & f.cap.isin([5, 10])]
        for r in s.itertuples():
            old_fits[r.study, r.source, r.cap, r.method, r.head, r.fold] = (r.fit_hash, r.cal_hash, r.threshold)
        columns = ["study", "source", "cap", "k", "method", "head", "position", "target", "sample_id", "score", "prediction", "wait"]
        for chunk in pd.read_csv(files[1], usecols=columns, chunksize=220000):
            filt = chunk.k.eq(2) & chunk.position.eq("E") & chunk.prediction.notna() & chunk.method.isin(methods)
            filt &= chunk.study.eq("workload") | (chunk.study.eq("site") & chunk.source.eq("W4m-E"))
            filt &= chunk.cap.eq(5) | (chunk.cap.eq(10) & chunk.method.eq("B0"))
            for r in chunk.loc[filt].itertuples():
                old_points[r.study, r.source, r.cap, r.method, r.head, r.target, r.sample_id] = (
                    r.score, r.prediction, int(round(r.wait * 1e9)),
                )
    return old_fits, old_points, paths


def table_model(queue, x, train, cal):
    lab = queue.frame.label.to_numpy()
    if len(np.unique(lab[train])) < 2 or len(np.unique(lab[cal])) < 2:
        return None, np.nan

    def ids(m):
        return np.asarray([STATE_INDEX[tuple(row.astype(int))] for row in m.x], dtype=int)

    ix = ids(x)
    by_class = np.zeros((2, len(STATE_SPACE)), dtype=float)
    np.add.at(by_class, (lab[train], ix[train]), 1)
    smoothed = by_class + .5
    probability = smoothed / smoothed.sum(axis=1, keepdims=True)
    table = np.log(probability[1]) - np.log(probability[0])
    threshold, _ = source_workpoint(table[ix[cal]], lab[cal], np.ones(len(cal)))
    return lambda m, _: {"score": table[ids(m)]}, threshold


def role_for(source, target, rules, fold):
    valid_fold = (fold + 1) % 5
    admitted = rules & source.frame.source_allowed.to_numpy()
    fits = np.flatnonzero(admitted & ~source.frame.fold.isin((fold, valid_fold)).to_numpy())
    validators = np.flatnonzero(admitted & source.frame.fold.eq(valid_fold).to_numpy())
    site_keys = set(source.frame.iloc[np.r_[fits, validators]].site)
    traces = set(source.frame.iloc[np.r_[fits, validators]].sha256)
    for _, queue, mask in target:
        if site_keys.intersection(queue.frame.loc[mask, "site"]) or traces.intersection(queue.frame.loc[mask, "sha256"]):
            raise ValueError("A held-out site or capture entered a source role")
    return fits, validators


def get_design(bank, method, budget):
    fixed, dynamic = bank
    return fixed[budget] if budget else dynamic[method]


def archived_key(study, method, budget, head):
    other = {"E1":"B0", "E2":"B1", "E3":"B4", "E4":"B-sorted", "E5":"B3", "S-max":"B-max"}.get(method)
    cap = (budget // 1000) if method == "E1" else 5
    if other is None or cap not in (5, 10):
        return None
    return study.name, study.display_source, cap, other, head


def fit_and_score(study, source, targets, bank, method, budget, head, fold, sites, older):
    train, cal = sites
    matrix_, clock = get_design(bank[study.source_queue], method, budget)
    supported = np.isfinite(clock) & (True if budget else clock <= SOURCE_CAP)
    tr, vl = train[supported[train]], cal[supported[cal]]
    key = archived_key(study, method, budget, head)
    old_fits, old_points = older
    snapshot = old_fits.get((*key, fold)) if key is not None else None
    hashes = signature(source, tr), signature(source, vl)
    reusable = snapshot is not None and hashes == snapshot[:2]
    release = []
    for target_name, q_name, queue, ix in targets:
        x, delay = get_design(bank[q_name], method, budget)
        ready = np.flatnonzero(np.isfinite(delay[ix]))
        saved = {}
        if reusable:
            for j in ready:
                old = old_points.get((*key, target_name, queue.frame.sample_id.iat[ix[j]]))
                if old and old[2] == int(delay[ix[j]]):
                    saved[j] = old[:2]
        release.append((target_name, queue, ix, x, delay, ready, saved))

    score, cut, status = None, np.nan, dict(fitted=False)
    if method == "E0":
        score, cut, status = (lambda m, _: {"score": m.x[:, 0]}), 3, {"fitted": True, "origin": "frozen_rule"}
    elif reusable and np.isfinite(snapshot[2]) and all(len(saved) == len(ready) for *_, ready, saved in release):
        cut, status = snapshot[2], {"fitted": True, "origin": "archived_predictions"}
    elif method == "S-table":
        score, cut = table_model(source, matrix_, tr, vl)
        status = {"fitted": score is not None, "origin": "source_state_table"}
    else:
        score, cut, status = fit(source, matrix_, supported, train, cal, head)
        status["origin"] = "archive_plus_fit" if reusable else "source_fit"
        if reusable and np.isfinite(snapshot[2]) and not np.isclose(snapshot[2], cut, rtol=0, atol=1e-9):
            raise ValueError("Reused source identities did not reproduce the old workpoint")

    panels = []
    reused_n = 0
    for target, queue, ix, x, delay, ready, saved in release:
        scores = np.full(len(ix), np.nan)
        choices = np.full(len(ix), np.nan)
        needed = np.array([j for j in ready if j not in saved], dtype=int)
        if len(needed) and score is not None:
            scores[needed], choices[needed], _ = call(score, x, delay, ix[needed], cut)
        if saved:
            where = list(saved)
            scores[where], choices[where] = np.asarray(list(saved.values())).T
            reused_n += len(saved)
        record = queue.frame.iloc[ix][list(ID)].assign(
            study=study.name, source=study.display_source, target=target, method=method, head=head,
            clock_ms=budget, score=scores, prediction=choices, tau_ns=np.where(np.isfinite(choices), delay[ix], np.nan),
        )
        panels.append(record)
    return panels, dict(study=study.name, source=study.display_source, head=head, method=method, fold=fold,
                        clock_ms=budget, fit_hash=hashes[0], cal_hash=hashes[1], fitted_rows=len(tr),
                        calibration_rows=len(vl), fit_top=int(source.frame.label.iloc[tr].sum()),
                        validation_top=int(source.frame.label.iloc[vl].sum()), threshold=cut,
                        prior_roles_match=reusable, reused_predictions=reused_n) | status


def evaluate(queues, bank, older):
    results, fits = [], []
    for study in studies(queues):
        source = queues[study.source_queue]
        for fold in range(5):
            screens = [(t, name, mask & queues[name].frame.fold.eq(fold).to_numpy())
                       for t, name, mask in study.targets]
            train = role_for(source, [(t, queues[name], mask) for t, name, mask in screens],
                             study.source_mask, fold)
            targets = [(t, name, queues[name], np.flatnonzero(mask)) for t, name, mask in screens]
            for head in HEADS:
                for m in METHODS:
                    clocks = BUDGET_MS if m in ("E0", "E1") else (0,)
                    for ms in clocks:
                        p, f = fit_and_score(study, source, targets, bank, m, ms, head, fold, train, older)
                        results.extend(p)
                        fits.append(f)
        print(f"{study.name}/{study.display_source}: source folds complete", flush=True)
    frame = pd.concat(results, ignore_index=True)
    if frame.duplicated([*GROUP, "method", "clock_ms", "sample_id"]).any():
        raise ValueError("A method produced repeated decisions")
    fit_frame = pd.DataFrame(fits)
    grouped = fit_frame[fit_frame.method.isin({"E3", "E4", "E5", "S-max", "S-min", "S-table"})]
    key_cols = ["study", "source", "head", "fold"]
    if grouped.groupby(key_cols)[["fit_hash", "cal_hash"]].nunique().max().max() != 1:
        raise ValueError("Composition readouts used different source or validation identities")
    return frame, fit_frame


def at_time(frame, ms):
    obs = frame[frame.clock_ms.isin([0, ms])].copy()
    late = obs.tau_ns.isna() | (obs.tau_ns > ms * MS)
    obs.loc[late, ["prediction", "score", "tau_ns"]] = np.nan
    return obs


def metrics(frame):
    kept = frame[frame.prediction.notna()]
    partial = points(kept)
    output, wrong, pending, correct = {}, [], [], []
    for label, name in ((0, "pure"), (1, "top")):
        obs = frame[frame.label.eq(label)]
        n = len(obs)
        right = obs.prediction.eq(label).sum()
        incorrect = (obs.prediction.notna() & obs.prediction.ne(label)).sum()
        wait = n - right - incorrect
        rates = [count / n if n else np.nan for count in (right, incorrect, wait)]
        output.update({f"{name}_{key}": value for key, value in zip(
            ("n", "decided", "coverage", "correct", "wrong", "pending"),
            (n, right + incorrect, 1 - rates[-1], *rates), strict=True)})
        correct.append(rates[0])
        wrong.append(rates[1])
        pending.append(rates[2])
    delays = kept.tau_ns / 1e9
    return partial | output | dict(
        n=len(frame), balanced_correct=float(np.mean(correct)), ber_min=float(np.mean(wrong)),
        ber_max=float(np.mean(wrong) + np.mean(pending)),
        tau_p50=delays.quantile(.5), tau_p90=delays.quantile(.9), tau_p95=delays.quantile(.95),
    )


def intervals(a, b, full):
    sites = pd.Index(sorted(a.site.unique()))
    if a.label.nunique() < 2 or len(sites) < 3:
        return np.nan, np.nan
    codes = sites.get_indexer(a.site)
    draws = np.random.default_rng(SEED).integers(len(sites), size=(BOOTSTRAPS, len(sites)))
    totals = np.zeros((2, len(sites)), dtype=int)
    for y in (0, 1):
        np.add.at(totals[y], codes[a.label.eq(y).to_numpy()], 1)

    def by_class(frame):
        count = np.zeros_like(totals)
        indicator = (frame.prediction.eq(frame.label) if full else frame.prediction.ne(frame.label)).to_numpy()
        for y in (0, 1):
            np.add.at(count[y], codes[frame.label.eq(y).to_numpy() & indicator], 1)
        with np.errstate(divide="ignore", invalid="ignore"):
            return (count[:, draws].sum(axis=2) / totals[:, draws].sum(axis=2)).mean(axis=0)

    lo, hi = np.nanquantile(by_class(b) - by_class(a), [.025, .975])
    return float(lo), float(hi)


def comparisons(per_method, base, ms):
    pairs = (
        ("E0", "E3"), ("E1", "E3"), ("E2", "E3"), ("E5", "E3"), ("E4", "E3"), ("E1", "E4"),
        ("E5", "S-min"), ("E3", "S-min"), ("S-max", "S-min"), ("E4", "S-table"), ("E1", "S-table"),
    )
    for left, right in pairs:
        a, b = (per_method[k].sort_values("sample_id").reset_index(drop=True) for k in (left, right))
        if not a[list(ID)].equals(b[list(ID)]):
            raise ValueError("Methods do not share the full target denominator")
        same = a.prediction.notna() & b.prediction.notna()
        aa, bb = a[same], b[same]
        p, q, full_a, full_b = points(aa), points(bb), metrics(a), metrics(b)
        result = base | dict(
            budget_ms=ms, reference=left, method=right, common=len(aa), common_pure=p["pure"], common_top=p["top"],
            ref_ber=p["ber"], method_ber=q["ber"], delta_ber=q["ber"]-p["ber"],
            delta_auroc=q["auroc"]-p["auroc"], ref_tau_p50=aa.tau_ns.median()/1e9,
            method_tau_p50=bb.tau_ns.median()/1e9, delta_full_correct=full_b["balanced_correct"]-full_a["balanced_correct"],
            ref_ber_min=full_a["ber_min"], method_ber_min=full_b["ber_min"],
            ref_ber_max=full_a["ber_max"], method_ber_max=full_b["ber_max"],
        )
        if (base["study"] == "site" or (base["study"] == "workload" and ms in (2000, 5000))) and right in {"E3", "S-min", "S-table"}:
            result["ber_delta_lo"], result["ber_delta_hi"] = intervals(aa, bb, full=False)
            result["full_correct_delta_lo"], result["full_correct_delta_hi"] = intervals(a, b, full=True)
        yield result


def report(frame, output):
    blocks, deltas, cdf = [], [], []
    for labels, group in frame.groupby(GROUP):
        base = dict(zip(GROUP, labels, strict=True))
        for ms in BUDGET_MS:
            data = at_time(group, ms)
            methods = dict(tuple(data.groupby("method")))
            blocks.extend(base | dict(budget_ms=ms, method=m) | metrics(part) for m, part in methods.items())
            deltas.extend(comparisons(methods, base, ms))
        if base["study"] == "site":
            for (method, label), rows in group[group.method.isin(MAIN) & group.clock_ms.isin((0, 5000))].groupby(["method", "label"]):
                delays = np.sort(rows.loc[rows.tau_ns.le(1e10), "tau_ns"].to_numpy() / 1e9)
                x = np.r_[0, delays, 10]
                y = np.r_[0, np.arange(1, len(delays) + 1), len(delays)] / len(rows)
                cdf.extend(base | dict(method=method, label=label, seconds=t, decided=f) for t, f in zip(x, y, strict=True))
    metrics_frame = pd.DataFrame(blocks)
    metrics_frame.to_csv(output / "metrics.csv", index=False)
    pd.DataFrame(deltas).to_csv(output / "contrasts.csv", index=False)
    pd.DataFrame(cdf).to_csv(output / "decision-cdf.csv", index=False)
    load_only = metrics_frame[metrics_frame.study.eq("workload") & metrics_frame.source.ne(metrics_frame.target)]
    aggregate = load_only.groupby(["head", "budget_ms", "method"]).agg(
        tasks=("target", "size"), ber_tasks=("ber", "count"), ber_mean=("ber", "mean"), ber_worst=("ber", "max"),
        pure_coverage_mean=("pure_coverage", "mean"), top_coverage_mean=("top_coverage", "mean"),
        balanced_correct_mean=("balanced_correct", "mean"), balanced_correct_worst=("balanced_correct", "min"),
        ber_max_mean=("ber_max", "mean"), ber_max_worst=("ber_max", "max"), median_tau_p50=("tau_p50", "median"),
    ).reset_index()
    aggregate.to_csv(output / "workload-summary.csv", index=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("previous", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    started = utc_now()
    queues = {name: load(args.run, name) for name in LOADS}
    use_fin, terminal = terminal_protocol(queues)
    print(f"Validated natural stop used: {use_fin}", flush=True)
    bank = {name: features(q, use_fin) for name, q in queues.items()}
    fits, outputs, paths = history(args.previous)
    args.output.mkdir(parents=True, exist_ok=False)
    frame, source = evaluate(queues, bank, (fits, outputs))
    source.to_csv(args.output / "source-fits.csv", index=False)
    frame.to_csv(args.output / "decisions.csv.gz", compression={"method":"gzip", "compresslevel":2}, index=False)
    report(frame, args.output)
    write_json(args.output / "receipt.json", dict(
        status="complete", budget_ms=BUDGET_MS, source_cap_ms=SOURCE_CAP // MS,
        natural_stop_used=use_fin, termination_check=terminal, permutation_and_bootstrap_seed=SEED,
        cluster_bootstraps=BOOTSTRAPS, lgb_parameters=LGB_PARAMS, lgb_rounds=ROUNDS,
        lgb_version=lgb.__version__, lr_l2=SHARED_L2,
        fits=len(source), decisions=len(frame), prior_prediction_reuses=int(source.reused_predictions.sum()),
        source_sha256=file_digest(Path(__file__)), started_utc=started, finished_utc=utc_now(),
        argv={key: str(value) for key, value in vars(args).items()},
        inputs_sha256={str(path):file_digest(path) for path in [*(q.file for q in queues.values()), *paths]},
        files_sha256={path.name:file_digest(path) for path in args.output.iterdir()},
    ))


if __name__ == "__main__":
    main()
