#!/usr/bin/env python3
"""Score the archived native-view adaptations on the identical early cohorts."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import logit
import sklearn
from sklearn.linear_model import LogisticRegression

from paper3_budgeted_transfer_data import read_json, utc_now, write_json
from paper3_torclue_behavior_unit_evaluate import signature
from paper3_torclue_complementary import (
    CLOCKS, FPR_TARGETS, TRAINED, add_trial, cap_cut, contexts, fixed_choice, load, role_for,
)
from paper3_torclue_complementary_metrics import CANDIDATES, EXTERNAL, SEED, policy_tables
from paper3_torclue_early_evaluate import LOADS
from paper3_unified_recognition import source_workpoint
from paper3_w4m_structure_events import file_digest
from run_confirmatory_classic_fsnet import hgb
from run_residual_hgb_probe import balanced_group_weights


def accepted_native(directory, metadata, encoder_origin):
    receipt = read_json(directory / "receipt.json")
    encoder = read_json(directory / "etbert.json")
    origin = read_json(encoder_origin)["methods"]["etbert"]
    if (receipt["status"] != "complete" or receipt["past_config_sha256"] != file_digest(metadata)
            or any(file_digest(directory / name) != digest for name, digest in receipt["files_sha256"].items())
            or encoder["input_sha256"] != receipt["files_sha256"]["outer-byte-views.npz"]
            or encoder["embedding_sha256"] != file_digest(directory / "etbert.npy")
            or encoder["pretrained_sha256"] != origin["pretrained_sha256"]):
        raise ValueError("The early native views differ from their input or model receipt")
    roster = pd.read_csv(directory / "roster.csv")
    if roster.duplicated().any():
        raise ValueError("The native view roster repeats an observation")
    index = pd.MultiIndex.from_frame(roster)
    matrices = {method: np.load(directory / name, allow_pickle=False)
                for method, name in zip(EXTERNAL, ("past.npy", "etbert.npy"), strict=True)}
    if any(len(x) != len(index) for x in matrices.values()):
        raise ValueError("The native feature views do not match the common index")
    return index, matrices, encoder


def registry(queues, index):
    targets = {}
    for name, queue in queues.items():
        for ms in CLOCKS:
            sample = pd.MultiIndex.from_arrays([queue.frame.sample_id, np.full(len(queue.frame), ms)])
            targets[name, ms] = index.get_indexer(sample)
    mapped = np.concatenate(list(targets.values()))
    present = mapped[mapped >= 0]
    if sorted(present) != list(range(len(index))):
        raise ValueError("The native windows include observations outside the EARLY cohort")
    return targets


def fit_one(method, matrix, metadata, train, labels, groups):
    if method == EXTERNAL[0]:
        estimator = hgb(metadata)
        estimator.fit(matrix[train], labels, sample_weight=balanced_group_weights(groups))
        return lambda x: logit(np.clip(estimator.predict_proba(x)[:, 1], 1e-7, 1 - 1e-7))
    estimator = LogisticRegression(class_weight="balanced", max_iter=1000, random_state=SEED)
    estimator.fit(matrix[train], labels)
    return estimator.decision_function


def score_windows(matrix, window, predict):
    scores = np.full(len(window), np.nan)
    available = window >= 0
    if available.any() and predict is not None:
        scores[available] = predict(matrix[window[available]])
    return scores


def one_fold(job, queues, rows, matrices, metadata):
    study, targets, fold = job
    source = queues[study.source_queue]
    panels, workpoints = [], []
    masks = [(title, queues[name], mask & queues[name].frame.fold.eq(fold).to_numpy())
             for title, name, _, _, mask in targets]
    train, cal = role_for(source, masks, study.source_mask, fold)
    for ms in CLOCKS:
        locations = rows[study.source_queue, ms]
        supported = train[locations[train] >= 0]
        y = source.frame.label.iloc[supported].to_numpy()
        group = np.array([f"{carrier}:{label}" for carrier, label in
                          zip(source.frame.carrier.iloc[supported], y, strict=True)])
        y_cal = source.frame.label.iloc[cal].to_numpy()
        for method, matrix in matrices.items():
            score = fit_one(method, matrix, metadata, locations[supported], y, group) if np.unique(y).size == 2 else None
            cal_values = score_windows(matrix, locations[cal], score)
            finite = np.isfinite(cal_values)
            terminal = np.nan
            if np.unique(y_cal[finite]).size == 2:
                terminal, _ = source_workpoint(cal_values[finite], y_cal[finite], np.ones(finite.sum()))
            target_scores = []
            for title, name, frame, indices, _ in targets:
                selected = frame.fold.eq(fold).to_numpy()
                if selected.any():
                    target_scores.append((title, frame.loc[selected],
                                          score_windows(matrix, rows[name, ms][indices[selected]], score)))
            for profile, alpha in [("as-frozen", None), *((f"source-FPR-{v:.0%}", v) for v in FPR_TARGETS)]:
                cut = terminal if alpha is None else cap_cut(cal_values, y_cal, np.zeros(len(cal), dtype=bool), alpha)[0]
                feasible = bool(score is not None and not np.isnan(cut))
                false_alarms = int(np.sum((y_cal == 0) & finite & (cal_values >= cut))) if feasible else None
                if alpha is not None and feasible and false_alarms > int(np.floor(alpha * np.sum(y_cal == 0) + 1e-9)):
                    raise ValueError("A native baseline exceeded the source false-positive budget")
                workpoints.append(dict(
                    study=study.name, source=study.display_source, budget_ms=ms, fold=fold, method=method,
                    profile=profile, fit_rows=len(supported), fit_hash=signature(source, supported),
                    cal_hash=signature(source, cal), cal_n_pure=int(np.sum(y_cal == 0)), cal_scored=int(finite.sum()),
                    cal_false_alarms=false_alarms, threshold=cut, feasible=feasible,
                ))
                for title, subset, scores in target_scores:
                    if not feasible:
                        scores = np.full(len(subset), np.nan)
                    add_trial(panels, subset, (study.name, study.display_source, title), ms, method, profile,
                              fixed_choice(scores, cut, ms), feasible)
    return panels, workpoints


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("prior", "native", "internal", "past_config", "encoder_origin", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    started = utc_now()
    queues = {name: load(args.prior, name) for name in LOADS}
    index, matrices, encoder = accepted_native(args.native, args.past_config, args.encoder_origin)
    rows = registry(queues, index)
    metadata = read_json(args.past_config)
    internal_receipt = read_json(args.internal / "receipt.json")
    internal_path = args.internal / "policy-decisions.csv.gz"
    if internal_receipt["files_sha256"][internal_path.name] != file_digest(internal_path):
        raise ValueError("The stored internal decisions differ from the run receipt")
    internal = pd.read_csv(internal_path)
    internal = internal[internal.method.isin((*CANDIDATES, TRAINED))]
    args.output.mkdir()
    decisions, source_fits = [], []
    jobs = [(study, targets, fold) for study, targets in contexts(queues) for fold in range(5)]
    with ThreadPoolExecutor(max_workers=args.workers) as workers:
        for i, (policies, workpoints) in enumerate(workers.map(
            lambda job: one_fold(job, queues, rows, matrices, metadata), jobs
        ), 1):
            decisions.extend(policies)
            source_fits.extend(workpoints)
            if i % 5 == 0:
                print(f"Native baselines: {i}/{len(jobs)} source folds", flush=True)
    native = pd.concat(decisions, ignore_index=True)
    native.to_csv(args.output / "decisions.csv.gz", index=False)
    pd.DataFrame(source_fits).to_csv(args.output / "source-workpoints.csv", index=False)
    policy_tables(pd.concat([native, internal], ignore_index=True), args.output, native_only=True)
    write_json(args.output / "receipt.json", dict(
        status="complete", started_utc=started, finished_utc=utc_now(), budgets_ms=CLOCKS, fpr_caps=FPR_TARGETS,
        seed=SEED, cluster_bootstraps=2000, scikit_learn=sklearn.__version__,
        source_sha256=file_digest(Path(__file__)), past_parameters=hgb(metadata).get_params(),
        past_metadata_sha256=file_digest(args.past_config), etbert=encoder,
        etbert_origin_sha256=file_digest(args.encoder_origin), native_receipt_sha256=file_digest(args.native / "receipt.json"),
        internal_decision_sha256=file_digest(internal_path), workers=args.workers,
        files_sha256={path.name: file_digest(path) for path in args.output.iterdir()},
    ))


if __name__ == "__main__":
    main()
