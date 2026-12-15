#!/usr/bin/env python3
"""Fit the frozen M0–M6 baselines on their assigned source and target pairs."""

import argparse
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from hashlib import sha256
import multiprocessing
from pathlib import Path
import sys

import lightgbm as lgb
import numpy as np
import sklearn
from sklearn.preprocessing import StandardScaler
import torch
from torch import nn
from torch.nn import functional as F

from paper3_budgeted_transfer_data import FEATURES, LABELS, file_digest, read_json, records, utc_now, write_json, write_records


BUDGETS = (2, 4, 8, 16, 32)
DRAW_SEEDS = tuple(range(202612010, 202612020))
FIT_SEED = 42
WIDTHS = (64, 32)
BASE_STEPS, ADAPT_STEPS, BASE_LR, ADAPT_LR, WEIGHT_DECAY = 160, 100, .01, .003, .001
LGB_ROUNDS = 160
LGB_PARAMS = dict(objective="binary", num_leaves=15, learning_rate=.05, min_data_in_leaf=5,
                  min_data_in_bin=1, lambda_l2=1., verbosity=-1, num_threads=1,
                  deterministic=True, force_col_wise=True, seed=FIT_SEED)


def configuration():
    return dict(features=list(FEATURES), fit_seed=FIT_SEED, draw_seeds=list(DRAW_SEEDS),
                candidate_budgets=list(BUDGETS), mlp=dict(widths=list(WIDTHS), optimizer="AdamW",
                base_steps=BASE_STEPS, adapt_steps=ADAPT_STEPS, base_lr=BASE_LR, adapt_lr=ADAPT_LR,
                weight_decay=WEIGHT_DECAY, joint_source_weight=.5, joint_target_weight=.5,
                threshold_logit=0.), lightgbm=dict(rounds=LGB_ROUNDS, params=LGB_PARAMS))


def setup_worker():
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)


def network():
    torch.manual_seed(FIT_SEED)
    return nn.Sequential(nn.Linear(len(FEATURES), WIDTHS[0]), nn.ReLU(),
                         nn.Linear(WIDTHS[0], WIDTHS[1]), nn.ReLU(), nn.Linear(WIDTHS[1], 1))


def fit_mlp(x, y, *, scaler=None, source=None, mode="base", weights=None):
    scaler = StandardScaler().fit(x, sample_weight=weights) if scaler is None else scaler
    train = torch.from_numpy(scaler.transform(x).astype(np.float32))
    labels = torch.from_numpy(y.astype(np.float32))
    weights = torch.from_numpy(weights.astype(np.float32)) if weights is not None else None
    steps, rate = BASE_STEPS, BASE_LR
    model = network()
    if mode == "probe":
        model = deepcopy(source)
        model[-1] = network()[-1]
        model[:-1].requires_grad_(False)
    elif mode == "tune":
        model = deepcopy(source)
        steps, rate = ADAPT_STEPS, ADAPT_LR
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=rate,
                                  weight_decay=WEIGHT_DECAY)
    for _ in range(steps):
        optimizer.zero_grad(set_to_none=True)
        loss = F.binary_cross_entropy_with_logits(model(train).flatten(), labels, weight=weights)
        loss.backward()
        optimizer.step()
    return model.eval(), scaler


def logits(fitted, x):
    model, scaler = fitted
    with torch.inference_mode():
        values = model(torch.from_numpy(scaler.transform(x).astype(np.float32))).flatten().numpy()
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite MLP logits")
    return values.tolist()


def lgb_fit(x, y):
    return lgb.train(LGB_PARAMS, lgb.Dataset(x, label=y), num_boost_round=LGB_ROUNDS)


def lgb_logits(model, x):
    values = model.predict(x, raw_score=True, num_threads=1)
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite LightGBM logits")
    return values.tolist()


def threshold_fit(scores, labels):
    scores = np.asarray(scores, dtype=np.float64)
    candidates = sorted({0., *scores, np.nextafter(scores.max(), np.inf)})
    return float(min(candidates, key=lambda t: (np.count_nonzero((scores >= t) != labels), abs(t), t)))


def sampling_order(target, fold, seed, pairs):
    digest = sha256(f"{target}:{fold}:{seed}".encode()).digest()
    rng = np.random.default_rng(int.from_bytes(digest[:8], "big"))
    by_site = defaultdict(list)
    for pair in sorted(pairs):
        by_site[pairs[pair][0]["site"]].append(pair)
    sites = sorted(by_site)
    rng.shuffle(sites)
    queue = deque()
    for site in sites:
        rng.shuffle(by_site[site])
        queue.append(deque(by_site[site]))
    order = []
    while queue:
        site_pairs = queue.popleft()
        order.append(site_pairs.popleft())
        if site_pairs:
            queue.append(site_pairs)
    return order


def group_pairs(rows):
    pairs = defaultdict(list)
    for row in sorted(rows, key=lambda r: r["attempt"]):
        pairs[row["pair"]].append(row)
    if any(len(mates) != 2 or {r["label"] for r in mates} != set(LABELS)
           or len({(r["fold"], r["site"], r["cell"]) for r in mates}) != 1 for mates in pairs.values()):
        raise ValueError("Incomplete or crossed pair in the frozen cohort")
    return pairs


def partition(rows, fold):
    train = sorted((r for r in rows if r["fold"] != fold), key=lambda r: r["attempt"])
    held = sorted((r for r in rows if r["fold"] == fold), key=lambda r: r["attempt"])
    if not train or not held:
        raise ValueError("Empty fold role")
    return train, held


def assert_roles(source_train, target_pool, target_held):
    for key in ("attempt", "pair", "sha256", "site"):
        dev = {r[key] for r in source_train + target_pool}
        if dev & {r[key] for r in target_held}:
            raise ValueError(f"Fold role overlap: {key}")
    for key in ("attempt", "pair", "sha256"):
        if {r[key] for r in source_train} & {r[key] for r in target_pool}:
            raise ValueError(f"Source and target use the same capture: {key}")


def inputs(rows):
    return np.asarray([r["features"] for r in rows], dtype=np.float64)


def supervised(rows):
    return inputs(rows), np.asarray([LABELS[r["label"]] for r in rows], dtype=np.int8)


def score_row(method, budget, repeat, scores, threshold=0.):
    return dict(method=method, budget=budget, repeat=repeat, threshold=threshold, logits=scores)


def execute_fold(task):
    scenario, fold, source, target, output = task
    source_train, source_eval = partition(source, fold)
    target_pool, target_eval = partition(target, fold)
    assert_roles(source_train, target_pool, target_eval)
    assert_roles(source_train, [], source_eval)
    x_src, y_src = supervised(source_train)
    x_pool, y_pool = supervised(target_pool)
    x_eval, x_src_eval = inputs(target_eval), inputs(source_eval)
    target_pairs = group_pairs(target_pool)
    if any(budget > len(target_pairs) for budget in scenario["budgets"]):
        raise ValueError("Selected budget exceeds frozen target pool")

    src = fit_mlp(x_src, y_src)
    src_training_scale = src[1]
    base_scores = logits(src, x_eval)
    src_lgb = lgb_fit(x_src, y_src)
    fit_rows = [score_row("M0", 0, None, base_scores),
                score_row("M6", "all", None, logits(fit_mlp(x_pool, y_pool), x_eval)),
                score_row("LGB-source", 0, None, lgb_logits(src_lgb, x_eval)),
                score_row("LGB-target", "all", None, lgb_logits(lgb_fit(x_pool, y_pool), x_eval))]
    source_scores = {"M0": logits(src, x_src_eval), "LGB-source": lgb_logits(src_lgb, x_src_eval)}
    selections = []
    for seed in DRAW_SEEDS:
        order = sampling_order(scenario["target_cell"], fold, seed, target_pairs)
        for budget in scenario["budgets"]:
            selected = [r for pair in order[:budget] for r in target_pairs[pair]]
            x_b, y_b = supervised(selected)
            selections.append(dict(repeat=seed, budget=budget, pairs=order[:budget],
                                   attempts=[r["attempt"] for r in selected],
                                   sites=len({r["site"] for r in selected}), runs=len(selected)))
            threshold = threshold_fit(logits(src, x_b), y_b)
            joint_x, joint_y = np.concatenate((x_src, x_b)), np.concatenate((y_src, y_b))
            weights = np.repeat([.5 * len(joint_y) / len(y_src), .5 * len(joint_y) / len(y_b)],
                                [len(y_src), len(y_b)])
            fit_rows.extend([
                score_row("M1", budget, seed, logits(fit_mlp(x_b, y_b), x_eval)),
                score_row("M2", budget, seed, base_scores, threshold),
                score_row("M3", budget, seed, logits(fit_mlp(x_b, y_b, scaler=src_training_scale,
                                                           source=src[0], mode="probe"), x_eval)),
                score_row("M4", budget, seed, logits(fit_mlp(x_b, y_b, scaler=src_training_scale,
                                                           source=src[0], mode="tune"), x_eval)),
                score_row("M5", budget, seed, logits(fit_mlp(joint_x, joint_y, weights=weights), x_eval)),
                score_row("LGB-few", budget, seed, lgb_logits(lgb_fit(x_b, y_b), x_eval)),
            ])
    receipt = dict(scenario=scenario["id"], fold=fold, source_eval=[r["attempt"] for r in source_eval],
                   source_train=[r["attempt"] for r in source_train], source_eval_logits=source_scores,
                   target_eval=[r["attempt"] for r in target_eval], target_train=[r["attempt"] for r in target_pool],
                   budget_draws=selections)
    stem = f"{scenario['id']}-fold{fold}"
    write_json(output / f"{stem}-roles.json", receipt)
    write_records(output / f"{stem}-scores.jsonl.gz", fit_rows)
    return dict(scenario=scenario["id"], fold=fold, score_vectors=len(fit_rows),
                model_fits=4 + (len(fit_rows) - 4) * 5 // 6, threshold_fits=len(selections))


def scenario_rows(scenario, by_cell):
    source, target = (by_cell[scenario[key]] for key in ("source_cell", "target_cell"))
    if scenario["match_sites"]:
        shared = {r["site"] for r in source} & {r["site"] for r in target}
        source, target = ([r for r in side if r["site"] in shared] for side in (source, target))
    return source, target


def run(args):
    started = utc_now()
    protocol = read_json(args.protocol)
    if protocol["settings"] != configuration() or protocol["features_sha256"] != file_digest(args.features):
        raise ValueError("Features or fit settings differ from the frozen protocol")
    source_root = Path(__file__).parent
    if any(file_digest(source_root / name) != digest for name, digest in protocol["code_sha256"].items()):
        raise ValueError("Source differs from the frozen protocol")
    rows = list(records(args.features))
    group_pairs(rows)
    by_cell = defaultdict(list)
    for row in rows:
        by_cell[row["cell"]].append(row)
    tasks = []
    for scenario in protocol["scenarios"]:
        source, target = scenario_rows(scenario, by_cell)
        tasks.extend((scenario, fold, source, target, args.output) for fold in range(5))
    args.output.mkdir()
    with ProcessPoolExecutor(max_workers=args.workers, initializer=setup_worker,
                             mp_context=multiprocessing.get_context("fork")) as pool:
        jobs = []
        for job in pool.map(execute_fold, tasks):
            jobs.append(job)
            print(job, flush=True)
    write_json(args.output / "fit-receipt.json", dict(
        run_id=protocol["run_id"], started_utc=started, finished_utc=utc_now(),
        protocol_sha256=file_digest(args.protocol), status="completed_oof_scoring",
        workers=args.workers, jobs=jobs, python=sys.version.split()[0],
        torch=torch.__version__, lightgbm=lgb.__version__, sklearn=sklearn.__version__, numpy=np.__version__,
        files_sha256={path.name: file_digest(path) for path in sorted(args.output.iterdir())},
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--features", required=True, type=Path)
    parser.add_argument("--protocol", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=16)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
