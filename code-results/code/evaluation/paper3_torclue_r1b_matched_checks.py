#!/usr/bin/env python3
"""Recount the matched anchor decisions and independently verify the run outputs."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from paper3_a1_stage_data import VIEWS
from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_torclue_scientific_controls import verified
from paper3_w4m_structure_events import file_digest


def pair_support(frame):
    support = frame[frame.prediction.notna()].groupby("pair").condition.nunique()
    return set(support[support == 2].index)


def threshold_rows(views):
    windows = ("outer_E5", "application_5", "outer_M5", "outer_L5")
    cells = {(window, view): q for (window, view), q in views[views.alignment.isin(windows)].groupby(["alignment", "view"])}
    common_four = set.intersection(*(pair_support(cells[w, v]) for w in windows[:2] for v in VIEWS))
    common_stages = set.intersection(*(pair_support(cells[w, v]) for w in windows for v in VIEWS))
    summaries, transitions = [], []
    for view in VIEWS:
        common_view = pair_support(cells["outer_E5", view]) & pair_support(cells["application_5", view])
        pairs_per_scope = {"same_pairs_this_view": common_view, "same_pairs_four_views": common_four,
                           "same_pairs_four_views_all_stages": common_stages}
        for scope, pairs in pairs_per_scope.items():
            allowed = windows if scope == "same_pairs_four_views_all_stages" else windows[:2]
            sides = {w: cells[w, view].loc[lambda q: q.pair.isin(pairs)].set_index("attempt").sort_index() for w in allowed}
            left, right = sides["outer_E5"], sides["application_5"]
            if not left[["pair", "site", "label"]].equals(right[["pair", "site", "label"]]) or len(left) != 2 * len(pairs):
                raise ValueError("The two anchor conditions must use exactly the same true pairs")
            for phase, frame in sides.items():
                if frame.prediction.isna().any() or not frame[["label", "pair", "site"]].equals(left[["label", "pair", "site"]]):
                    raise ValueError("A threshold contrast drifted outside its joint support")
                pure, top = (frame[frame.label == label] for label in (0, 1))
                fp, fn = int(pure.prediction.sum()), len(top) - int(top.prediction.sum())
                summaries.append(dict(view=view, scope=scope, alignment=phase, pairs=len(pairs), fp=fp, fn=fn,
                                      fpr=fp/len(pairs), recall=1-fn/len(pairs), ber=(fp+fn)/(2*len(pairs)),
                                      pure_ratio_median=float(np.exp(pure.score.median())),
                                      top_ratio_median=float(np.exp(top.score.median()))))
            for label in (0, 1):
                keep = left.label.eq(label)
                a, b = left.loc[keep, "prediction"], right.loc[keep, "prediction"]
                states = {f"state_{i}{j}": int(((a == i) & (b == j)).sum()) for i in (0, 1) for j in (0, 1)}
                transitions.append(dict(view=view, scope=scope, label=label, pairs=len(pairs), **states))
    return pd.DataFrame(summaries), pd.DataFrame(transitions)


def check_scores(frame):
    b0, b1, n0, n1 = (frame[k].fillna(0).to_numpy(dtype=np.int64) for k in ("up_bytes", "down_bytes", "up_events", "down_events"))
    legal = (b0 > 0) & (b1 > 0) & (n0 > 0) & (n1 > 0) & frame.eligible.to_numpy()
    if (not np.array_equal(legal, frame.prediction.notna()) or not np.array_equal(
        frame.loc[legal, "prediction"].to_numpy(), (5*b0*n1 >= 3*b1*n0)[legal]
    )):
        raise ValueError("The jointly verified ledger disagrees with the frozen two-sided rule")
    return int(legal.sum())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh verification directory")
    started = utc_now()
    results = args.root / "results"
    view_path, window_path, decomposition = verified(results, ("view-scores.csv.gz", "window-scores.csv.gz", "ratio-decomposition.csv"))
    views, windows = (pd.read_csv(path, float_precision="round_trip", low_memory=False) for path in (view_path, window_path))
    n_views, n_windows = check_scores(views), check_scores(windows)
    digest_counts = 0
    for name in ("results", "replay-W1", "replay-W2", "replay-W4m"):
        folder = args.root / name
        expected = read_json(folder / "receipt.json")["files_sha256"]
        for file, sha in expected.items():
            if file_digest(folder / file) != sha:
                raise ValueError(f"Invalid recorded SHA-256 for {name}/{file}")
            digest_counts += 1
    anchor_count = 0
    for name in ("W1", "W2", "W4m"):
        anchors, = verified(args.root / f"replay-{name}", ("anchors.jsonl.gz",))
        for row in records(anchors):
            if row["old_preflight"] == "measured":
                if not row["anchor_valid"] or not (row["flags"] & 2) or row["flags"] & 16:
                    raise ValueError("An eligible view lacks independent replay of the common SYN rule")
                anchor_count += 1
    pieces = pd.read_csv(decomposition, float_precision="round_trip")
    lhs = pieces[["log_up_bytes", "minus_log_down_bytes", "minus_log_up_events", "log_down_events"]].sum(axis=1)
    if not np.allclose(lhs, pieces.delta_log_ratio, rtol=0, atol=1e-12):
        raise ValueError("Published average contributions do not sum to the estimated ratio change")
    summary, transitions = threshold_rows(views)
    args.output.mkdir(parents=True, exist_ok=False)
    for name, frame in {"matched-threshold.csv": summary, "class-transitions.csv": transitions}.items():
        frame.to_csv(args.output / name, index=False)
    write_json(args.output / "receipt.json", dict(status="complete", source_sha256=file_digest(Path(__file__)),
        started_utc=started, finished_utc=utc_now(), checked_file_digests=digest_counts, verified_window_decisions=n_windows,
        verified_view_decisions=n_views, verified_common_first_syn_anchors=anchor_count, verified_decomposition_rows=len(pieces),
        files_sha256={file.name: file_digest(file) for file in args.output.iterdir()},
        source_receipt_sha256=file_digest(results / "receipt.json"), argv={k: str(v) for k, v in vars(args).items()}))


if __name__ == "__main__":
    main()
