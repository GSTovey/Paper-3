"""Analyze the frozen TorClue cohorts without fitting or changing a readout."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score, roc_auc_score


EARLY = "paper3-torclue-early-identification-20261204T032358Z"
WINDOWS = "paper3-w4m-horizontal-comparison-20261202T021206Z"
REFINEMENT = "paper3-torclue-refinement-20261207T030304Z"
LEGACY_LENGTH = "paper3-torclue-behavioral-evidence-20261203T053437Z"
JOINT = "paper3-torclue-complementary-evidence-20261204T072942Z"
VIEWS = ("pre", "client_outer", "vps_ingress", "vps_egress")
ORIGINS = ("E", "AP0")
METHODS = ("nesttor", "etbert", "yatc", "trafficformer", "netmamba", "tfegnn", "lgbm13")
NS = 1_000_000_000
SEED = 13
DRAWS = 2000


def records(path):
    with gzip.open(path, "rt") as stream:
        return [json.loads(line) for line in stream]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else hashlib.sha256(stream.read()).hexdigest()


def checked(path, expected):
    if digest(path) != expected:
        raise ValueError(f"Archived digest differs for {path}")
    return path


def code(counts):
    up, down, n_up, n_down = counts[:4]
    if n_up and n_down:
        return min(7, 8 * up * n_down // (up * n_down + down * n_up))
    return None


def fold_auc(frame):
    total = weight = 0
    for _, part in frame.dropna(subset=["score"]).groupby("fold"):
        n1 = int(part.label.sum())
        n0 = len(part) - n1
        if n0 and n1:
            total += n0 * n1 * roc_auc_score(part.label, part.score)
            weight += n0 * n1
    return total / weight if weight else None


def decision_metrics(frame, *, within_fold=True):
    labels, out = frame.label, frame.prediction
    pos, neg = labels.eq(1), labels.eq(0)
    n1, n0 = int(pos.sum()), int(neg.sum())
    tp, fp = int((pos & out.eq(1)).sum()), int((neg & out.eq(1)).sum())
    fn, tn = int((pos & out.eq(0)).sum()), int((neg & out.eq(0)).sum())
    pending1, pending0 = n1 - tp - fn, n0 - tn - fp
    decided = frame.dropna(subset=["prediction"])
    ber = (fn / (tp + fn) + fp / (tn + fp)) / 2 if tp + fn and tn + fp else None
    if within_fold:
        auc = fold_auc(frame)
    else:
        scored = frame.dropna(subset=["score"])
        auc = roc_auc_score(scored.label, scored.score) if scored.label.nunique() == 2 else None
    return dict(n=len(frame), top=n1, pure=n0, tp=tp, fp=fp, fn=fn, tn=tn,
                pending_top=pending1, pending_pure=pending0,
                recall=tp / n1, fpr=fp / n0, correct_coverage=(tp / n1 + tn / n0) / 2,
                decided_coverage=(tp + tn + fp + fn) / len(frame),
                balanced_pending=(pending1 / n1 + pending0 / n0) / 2,
                ber=ber, ber_lower=(fn / n1 + fp / n0) / 2,
                ber_upper=((fn + pending1) / n1 + (fp + pending0) / n0) / 2,
                macro_f1=f1_score(decided.label, decided.prediction, average="macro", labels=[0, 1])
                if len(decided) else None, auroc=auc)


def pair_support(archive):
    complete = {
        (row["pair"], row["condition"], row["alignment"], row["view"]): row
        for row in archive if row.get("unit")
    }
    candidates = Counter(key[0] for key in complete)
    pairs = set(pair for pair, n in candidates.items() if n == 2 * len(ORIGINS) * len(VIEWS))
    assert len(pairs) == 237
    return [row for key, row in complete.items() if key[0] in pairs]


def effect_pairs(frame):
    matched = frame.pivot(index=["pair", "site"], columns="label", values="score").reset_index()
    matched["sign"] = np.sign(matched[1] - matched[0]).astype(int)
    sites = matched.groupby("site").sign.agg(["sum", "size"])
    sample = np.random.default_rng(SEED).integers(0, len(sites), size=(DRAWS, len(sites)))
    effects = sites["sum"].to_numpy()[sample].sum(axis=1) / sites["size"].to_numpy()[sample].sum(axis=1)
    delta = matched.sign.mean()
    ci = np.quantile(effects, [.025, .975])
    return dict(pairs=len(matched), sites=len(sites), lower=(matched.sign < 0).mean(),
                higher=(matched.sign > 0).mean(), tie=(matched.sign == 0).mean(),
                ordering=(1 + delta) / 2, effect=delta, effect_low=ci[0], effect_high=ci[1])


def analyze_states(root, out):
    early = root / EARLY / "replay-W4m"
    receipt = json.loads((early / "receipt.json").read_text())
    view_file = checked(early / "views.jsonl.gz", receipt["files_sha256"]["views.jsonl.gz"])
    archive = records(view_file)
    supported = pair_support(archive)
    rows = []
    for row in supported:
        unit = row["unit"]
        lo, hi = sorted(unit["state"])
        rows.append({k: row[k] for k in ("pair", "site", "carrier", "fold", "attempt", "alignment", "view")}
                    | dict(label=int(row["condition"] == "top"), score=lo, hi=hi, u1=unit["state"][0], u2=unit["state"][1],
                           confirm_ms=unit["ready_ns"] / 1e6))
    frame = pd.DataFrame(rows)
    marginal = frame.groupby(["view", "alignment", "label", "score", "hi"]).size().rename("count").reset_index()
    archived = pd.read_csv(root / EARLY / "early-states/view-state-distribution.csv")
    archived = archived[archived.scope.eq("same_true_pairs_both_origins")].assign(
        label=lambda f: f.condition.eq("top").astype(int), score=lambda f: f.lo.astype(int), hi=lambda f: f.hi.astype(int))
    cols = ["view", "alignment", "label", "score", "hi"]
    pd.testing.assert_series_equal(marginal.set_index(cols)["count"].sort_index(),
                                   archived.set_index(cols)["count"].sort_index())
    marginal.to_csv(out / "local-states.csv", index=False)
    frame.groupby(["view", "alignment", "carrier", "label", "score"]).size().rename("count").reset_index().to_csv(
        out / "local-carrier-states.csv", index=False)
    effects, fixed, changes = [], [], []
    for view, viewed in frame.groupby("view"):
        for carrier, group in [("all", viewed), *viewed.groupby("carrier")]:
            for origin, cell in group.groupby("alignment"):
                key = dict(view=view, carrier=carrier, origin=origin)
                assert cell.duplicated(["pair", "label"]).sum() == 0
                effects.append(key | effect_pairs(cell))
                for rule, predicted in [("zero-minimum", cell.score.eq(0)), ("diagnostic-minimum-ge-2", cell.score.ge(2))]:
                    fixed.append(key | dict(rule=rule) | decision_metrics(
                        cell.assign(prediction=predicted.astype(int)), within_fold=False))
            for label, subset in group.groupby("label"):
                same = subset.pivot(index="attempt", columns="alignment", values="score")
                changes.append(dict(view=view, carrier=carrier, label=label, n=len(same),
                                    increased=int(same.AP0.gt(same.E).sum()),
                                    equal=int(same.AP0.eq(same.E).sum()), decreased=int(same.AP0.lt(same.E).sum())))
    pd.DataFrame(effects).to_csv(out / "local-paired-order.csv", index=False)
    pd.DataFrame(fixed).to_csv(out / "local-direction-rules.csv", index=False)
    pd.DataFrame(changes).to_csv(out / "local-within-visit-changes.csv", index=False)
    registered = pd.DataFrame(archive).drop_duplicates(["pair", "condition"])
    registered["common"] = registered.pair.isin(frame.pair.unique())
    composition = registered.groupby(["carrier", "label"] if "label" in registered else ["carrier", "condition"]).agg(
        registered=("pair", "size"), common=("common", "sum"),
    ).reset_index()
    composition.to_csv(out / "local-support-composition.csv", index=False)


def analyze_windows(root, out):
    archive = root / WINDOWS
    receipt = json.loads((archive / "results-final/receipt.json").read_text())
    window_file = checked(archive / "input/windows.jsonl.gz", receipt["input"]["window_sha256"])
    expected = checked(archive / "results-final/predictions.csv.gz", receipt["files_sha256"]["predictions.csv.gz"])
    input_file = checked(archive / "input/outer_views.npz", receipt["input"]["view_sha256"])
    windows = records(window_file)
    prediction = pd.read_csv(expected, float_precision="round_trip")
    assert set(METHODS) <= set(prediction.method)
    identity = ["attempt", "pair", "site", "carrier", "fold", "phase", "condition"]
    cases = pd.DataFrame([{k: w[k] for k in identity} | dict(label=int(w["condition"] == "top"),
                          score=code(w["counts"]), duration_s=w["duration_s"], connections=w["counts"][4],
                          events=sum(w["counts"][2:4])) for w in windows])
    assert len(cases) == 2982 and not cases.duplicated(["attempt", "phase"]).any()
    ordered = cases.sort_values(["attempt", "phase"]).reset_index(drop=True)
    for method, rows in prediction.groupby("method"):
        pd.testing.assert_frame_equal(ordered[identity + ["label"]],
                                      rows.sort_values(["attempt", "phase"])[identity + ["label"]].reset_index(drop=True))
    assert all(row["anchor_s"] == {"E": 0, "M": 30, "L": 50}[row["phase"]] for row in windows)

    cases["prediction"] = np.where(cases.score.notna() & cases.duration_s.ge(10), cases.score.ge(3).astype(int), np.nan)
    cases["score"] = cases.score.where(cases.prediction.notna())
    summary = []
    for phase, group in cases.groupby("phase"):
        for carrier, subset in [("all", group), *group.groupby("carrier")]:
            summary.append(dict(phase=phase, carrier=carrier) | decision_metrics(subset))
    pd.DataFrame(summary).to_csv(out / "ten-second-global.csv", index=False)
    cases.groupby("phase").duration_s.agg(["min", "max", "size"]).to_csv(out / "ten-second-spans.csv")

    workpoints = pd.read_csv(checked(archive / "results-final/workpoints.csv", receipt["files_sha256"]["workpoints.csv"]),
                             float_precision="round_trip")
    source = workpoints[["method", "fold", "source_valid_fold", "threshold"]]
    scored = prediction[prediction.method.isin(("yatc", "netmamba"))].merge(source, validate="many_to_one")
    assert scored.source_valid_fold.eq((scored.fold + 1) % 5).all()
    assert scored.prediction.eq(scored.score.ge(scored.threshold).astype(int)).all()
    scored["margin"] = scored.score - scored.threshold

    with np.load(input_file) as view:
        sizes = view["lengths"]
        owner = view["owner"]
        n_frames = sizes[:, :, 1].astype(bool).sum(axis=1)
        mfr_packets = np.minimum(n_frames, 5)
        real_bytes = sizes[:, :5].sum(axis=(1, 2))
        assert len(sizes) == 4638 and (n_frames > 0).all() and (real_bytes <= 1600).all()
    flows = pd.DataFrame(dict(window=owner, mfr_packets=mfr_packets, stored_frames=n_frames,
                             short=(n_frames < 5), pad_ratio=1 - real_bytes / 1600))
    assert np.array_equal(flows.groupby("window").size().to_numpy(), cases.connections.to_numpy())
    signatures = flows.groupby("window").mfr_packets.agg(lambda s: "+".join(map(str, sorted(s))))
    bound = cases.reset_index(names="window").join(signatures.rename("signature"), on="window")
    per_flow = flows.merge(bound[["window", "carrier", "phase", "label"]], on="window", validate="many_to_one")
    aggregate = bound.groupby(["phase", "carrier", "label"]).agg(
        windows=("attempt", "size"), mean_flows=("connections", "mean"),
        single_share=("connections", lambda a: a.eq(1).mean()),
    )
    flow_stats = per_flow.groupby(["phase", "carrier", "label"]).agg(
        flows=("window", "size"), mean_mfr_packets=("mfr_packets", "mean"),
        short_flow_share=("short", "mean"), mean_padding=("pad_ratio", "mean"),
    )
    aggregate.join(flow_stats).reset_index().to_csv(out / "mfr-input-by-carrier.csv", index=False)
    combined = bound.groupby(["phase","label"]).agg(windows=("attempt","size"), mean_flows=("connections","mean"),
                                                    single_share=("connections",lambda a:a.eq(1).mean()))
    overall = per_flow.groupby(["phase","label"]).agg(mean_mfr_packets=("mfr_packets","mean"),
                                                      short_flow_share=("short","mean"), mean_padding=("pad_ratio","mean"))
    combined.join(overall).reset_index().to_csv(out / "mfr-input-by-class.csv", index=False)
    stable = {
        "all": set(bound.attempt),
        "same-connection-count": set(bound.groupby("attempt").connections.nunique().loc[lambda a: a.eq(1)].index),
        "same-mfr-packet-profile": set(bound.groupby("attempt").signature.nunique().loc[lambda a: a.eq(1)].index),
    }
    stats = []
    for scope, attempts in stable.items():
        subset = scored[scored.attempt.isin(attempts)]
        for (method, phase), group in subset.groupby(["method", "phase"]):
            row = dict(scope=scope, method=method, phase=phase) | decision_metrics(group)
            for label in (0, 1):
                margin = group[group.label.eq(label)].margin
                for p in (.25, .5, .75):
                    row[f"margin_{label}_p{int(100*p)}"] = margin.quantile(p)
            stats.append(row)
    pd.DataFrame(stats).to_csv(out / "mfr-score-controls.csv", index=False)


def summarize_timing(base, out):
    early = base / EARLY / "replay-W1"
    receipt = json.loads((early / "receipt.json").read_text())
    roster = [w for w in records(checked(early / "early.jsonl.gz", receipt["files_sha256"]["early.jsonl.gz"]))
              if w["anchor_valid"]]
    assert len(roster) == 2521
    data = []
    termination = []
    for row in roster:
        first_five = row["fixed"]["5000"]
        context = dict(label=int(row["condition"] == "top"), carrier=row["carrier"], fold=row["fold"])
        key = hashlib.sha256(row["attempt"].encode()).hexdigest()
        horizon = row["horizon_ns"]
        candidate = row.get("terminal_candidate") or {}
        assert first_five["span_ns"] == min(5*NS, horizon)
        fixed = first_five["code"] if horizon >= 5 * NS else None
        offline = first_five["code"]
        matched = bool(candidate.get("matches_verified_end") and candidate["time_ns"] < 5 * NS)
        terminal = fixed if fixed is not None or not matched else candidate["code"]
        policies = [("fixed-deadline", fixed, 5*NS),
                    ("verified-close-subset", terminal, 5*NS if fixed is not None or not matched else candidate["time_ns"]),
                    ("record-end-fallback", offline, min(5*NS, horizon))]
        termination.append(context | dict(visit=key, horizon_s=horizon/NS, archived_natural=row["frozen_natural_ns"] is not None,
                                          candidate=bool(candidate), candidate_agrees=bool(candidate.get("matches_verified_end")),
                                          candidate_before_deadline=bool(candidate and candidate["time_ns"] < 5*NS),
                                          short_capture=horizon < 5*NS, bidirectional=offline is not None))
        for method, z, time in policies:
            data.append(context | dict(visit=key, policy=method, score=z, prediction=int(z >= 3) if z is not None else None,
                                       time_s=time/NS if z is not None else None))
    decisions = pd.DataFrame(data)
    counts = []
    for method, group in decisions.groupby("policy"):
        metrics = decision_metrics(group)
        for cls in (0, 1):
            good = group.label.eq(cls) & group.prediction.eq(cls)
            metrics[f"correct_time_p50_{cls}"] = group.loc[good, "time_s"].median()
        counts.append(dict(policy=method) | metrics)
    pd.DataFrame(counts).to_csv(out / "w1-endpoint-policies.csv", index=False)
    cell = pd.DataFrame(termination)
    cell.groupby(["label", "short_capture", "bidirectional", "archived_natural", "candidate",
                  "candidate_before_deadline", "candidate_agrees"]).size().rename("n").reset_index().to_csv(
                      out / "w1-ending-support.csv", index=False)
    wide = decisions.pivot(index=["visit","label"],columns="policy", values="prediction").reset_index()
    for policy in ("fixed-deadline","verified-close-subset","record-end-fallback"):
        wide[policy] = np.where(wide[policy].isna(), "unresolved", np.where(wide[policy].eq(wide.label), "correct", "error"))
    wide.groupby(["label", "fixed-deadline", "verified-close-subset", "record-end-fallback"]).size().rename("n").reset_index().to_csv(
        out / "w1-ending-transitions.csv", index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    analyze_states(args.runs, args.output)
    analyze_windows(args.runs, args.output)
    summarize_timing(args.runs, args.output)
    print("Completed local ordering, registered ten-second windows, MFR controls and W1 endpoint comparisons.")


if __name__ == "__main__":
    main()
