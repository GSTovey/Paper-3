#!/usr/bin/env python3
"""M0 full-development wrapper-LOO x site-fold baseline campaign."""
import argparse
import collections
import copy
import csv
import datetime as dt
import gzip
import json
import math
import os
import random
import sys
import time
from pathlib import Path
import joblib
import numpy as np
import torch
from torch.nn import functional as F
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models"))
from outer_gate_models import OuterGRU

ROOT = Path("/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112")
METHODS = ("bce_gru", "generative_gru", "tandem_order1_gru")
HIDDENS = (32, 64, 128)
SEEDS = (42, 43, 44)
BUDGETS = (16, 32, 64, 128, 256)

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def save_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")

def write_rows(path, rows):
    with Path(path).open("w") as f:
        for row in rows:
            f.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")

def flow_weights(indices, meta):
    tasks = collections.Counter(meta[i]["task_uid"] for i in indices)
    totals = collections.Counter()
    for i in indices:
        totals[meta[i]["condition"]] += 1 / tasks[meta[i]["task_uid"]]
    return np.asarray([1 / tasks[meta[i]["task_uid"]] / totals[meta[i]["condition"]]
                       for i in indices], dtype=np.float32)

def loss_per_flow(model, x, lengths, y):
    scores, aux = model(x)
    mask = torch.arange(x.shape[1], device=x.device)[None] < lengths[:, None]
    def average(value):
        return (value * mask).sum(1) / lengths.clamp_min(1)
    if model.kind == "generative_gru":
        selected = aux.gather(2, y.long()[:, None, None].expand(-1, x.shape[1], 1)).squeeze(-1)
        loss = average(-selected)
    elif model.kind == "tandem_order1_gru":
        single, pairs = aux
        loss = average(F.binary_cross_entropy_with_logits(single, y[:, None].expand_as(single), reduction="none"))
        if pairs is not None:
            pair_loss = F.binary_cross_entropy_with_logits(pairs, y[:, None].expand_as(pairs), reduction="none")
            loss = loss + (pair_loss * mask[:, 1:]).sum(1) / (lengths - 1).clamp_min(1)
        loss = loss + average((scores.sigmoid() - y[:, None]).abs())
    else:
        loss = average(F.binary_cross_entropy_with_logits(scores, y[:, None].expand_as(scores), reduction="none"))
    return loss

def batches(indices, lengths, batch_size, rng=None):
    order = np.asarray(indices)
    if rng is not None:
        order = order.copy()
        rng.shuffle(order)
    # Sorting within large shuffled pools avoids padding dominating short flows.
    chunks = []
    for start in range(0, len(order), batch_size * 20):
        pool = order[start:start + batch_size * 20]
        pool = pool[np.argsort(lengths[pool], kind="stable")]
        chunks.extend(pool[i:i + batch_size] for i in range(0, len(pool), batch_size))
    if rng is not None:
        rng.shuffle(chunks)
    return chunks

def check_split(meta, train, cal, target, fold):
    train_sites = {meta[i]["registered_domain"] for i in train}
    cal_sites = {meta[i]["registered_domain"] for i in cal}
    assert train_sites.isdisjoint(cal_sites)
    assert all(meta[i]["wrapper"] != target and meta[i]["site_fold"] != fold for i in train + cal)
    assert all(meta[i]["site_partition"] not in {"confirmation", "confirm_S0", "confirm_S1"} for i in train + cal)
    assert {meta[i]["condition"] for i in train} == {"pure", "top"}

def normalization(raw, lengths, indices, device):
    total = np.zeros(3, dtype=np.float64)
    squares = np.zeros(3, dtype=np.float64)
    n = 0
    for i in indices:
        values = raw[i, :lengths[i], :3].astype(np.float64)
        total += values.sum(0)
        squares += (values * values).sum(0)
        n += len(values)
    mean = total / n
    std = np.maximum(np.sqrt(np.maximum(squares / n - mean * mean, 0)), .1)
    x = torch.from_numpy(np.asarray(raw).copy()).to(device)
    x[:, :, :3] = (x[:, :, :3] - torch.tensor(mean, device=device, dtype=x.dtype)) / torch.tensor(std, device=device, dtype=x.dtype)
    return x, mean.astype(np.float32), std.astype(np.float32)

def train_one(kind, hidden, seed, x, lengths_np, train, cal, y, meta, out, epochs, batch_size, device):
    saved = out / f"{kind}-h{hidden}-s{seed}.json"
    checkpoint = saved.with_suffix(".pt")
    if saved.exists() and checkpoint.exists():
        return json.loads(saved.read_text())
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    model = OuterGRU(kind, hidden).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=.001, weight_decay=.0001)
    weights = torch.zeros(len(meta), device=device)
    weights[train] = torch.from_numpy(flow_weights(train, meta)).to(device)
    cal_weights = flow_weights(cal, meta)
    cal_weight_map = np.zeros(len(meta), np.float32)
    cal_weight_map[cal] = cal_weights
    lengths_gpu = torch.as_tensor(lengths_np, device=device)
    best, best_epoch, best_state = float("inf"), None, None
    history = []
    rng = np.random.default_rng(seed)
    started = time.monotonic()
    for epoch in range(epochs):
        model.train()
        numerator = denominator = 0.
        for ids in batches(train, lengths_np, batch_size, rng):
            count = int(lengths_np[ids].max())
            optimizer.zero_grad(set_to_none=True)
            losses = loss_per_flow(model, x[ids, :count], lengths_gpu[ids], y[ids])
            loss = (losses * weights[ids]).sum() / weights[ids].sum()
            if not torch.isfinite(loss):
                raise ValueError(f"nonfinite training loss {kind}/{hidden}/{seed}")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.)
            optimizer.step()
            numerator += float((losses.detach() * weights[ids]).sum())
            denominator += float(weights[ids].sum())
        model.eval()
        cal_loss = cal_denominator = 0.
        with torch.no_grad():
            for ids in batches(cal, lengths_np, batch_size):
                count = int(lengths_np[ids].max())
                values = loss_per_flow(model, x[ids, :count], lengths_gpu[ids], y[ids])
                cw = torch.as_tensor(cal_weight_map[ids], device=device)
                cal_loss += float((values * cw).sum())
                cal_denominator += float(cw.sum())
        value = cal_loss / cal_denominator
        history.append(dict(epoch=epoch + 1, train_loss=numerator / denominator, calibration_loss=value))
        if value < best:
            best, best_epoch = value, epoch + 1
            best_state = {key: val.detach().cpu().clone() for key, val in model.state_dict().items()}
    torch.save(dict(model=best_state, kind=kind, hidden=hidden, seed=seed, best_epoch=best_epoch,
                    optimizer="AdamW", learning_rate=.001, weight_decay=.0001, epochs=epochs), checkpoint)
    record = dict(kind=kind, hidden=hidden, seed=seed, best_calibration_loss=best, best_epoch=best_epoch,
                  history=history, seconds=time.monotonic() - started, checkpoint=str(checkpoint),
                  parameter_count=sum(p.numel() for p in model.parameters()), device=str(device))
    save_json(saved, record)
    print(json.dumps(dict(event="trained", **{k:record[k] for k in ("kind", "hidden", "seed", "best_calibration_loss", "seconds")})), flush=True)
    return record

def neural_traces(record, x, lengths, indices, device, batch_size):
    checkpoint = torch.load(record["checkpoint"], map_location=device, weights_only=True)
    model = OuterGRU(record["kind"], record["hidden"]).to(device)
    model.load_state_dict(checkpoint["model"])
    model.eval()
    traces = {}
    with torch.no_grad():
        for ids in batches(indices, lengths, batch_size):
            count = int(lengths[ids].max())
            scores, _ = model(x[ids, :count])
            values = scores.detach().cpu().numpy()
            for j, i in enumerate(ids):
                traces[int(i)] = values[j, :lengths[i]].astype(np.float64)
    return traces

def stats_trace(x):
    n = np.arange(1, len(x) + 1)[:, None]
    mean = x.cumsum(0) / n
    std = np.sqrt(np.maximum((x * x).cumsum(0) / n - mean * mean, 0))
    return np.concatenate((np.log1p(n), mean[:, :3], std[:, :3], mean[:, 3:]), axis=1)

def fit_lr(raw, lengths, train, cal, test, meta, out):
    checkpoint = out / "causal-statistics-lr.joblib"
    features, labels, weights = [], [], []
    tw = flow_weights(train, meta)
    for j, i in enumerate(train):
        f = stats_trace(raw[i, :lengths[i]])
        positions = sorted(set([b - 1 for b in BUDGETS if b <= len(f)] + [len(f) - 1]))
        for pos in positions:
            features.append(f[pos]); labels.append(int(meta[i]["condition"] == "top"))
            weights.append(float(tw[j]) / len(positions))
    features = np.asarray(features)
    mean = features.mean(0)
    std = np.maximum(features.std(0), .1)
    # Unit-mean weights retain the C=1 regularization scale.
    weights = np.asarray(weights)
    weights = weights * len(weights) / weights.sum()
    model = LogisticRegression(C=1., max_iter=1000, random_state=42)
    model.fit((features - mean) / std, labels, sample_weight=weights)
    joblib.dump(dict(model=model, mean=mean, std=std, method="causal_statistics_lr"), checkpoint)
    return {i: model.decision_function((stats_trace(raw[i, :lengths[i]]) - mean) / std)
            for i in sorted(set(cal + test)) if lengths[i] > 0}

def threshold(values):
    values = np.sort(np.asarray(values))
    if not len(values):
        raise ValueError("no Pure calibration scores")
    allowed = int(math.floor(.01 * len(values)))
    return float(np.nextafter(values[len(values) - allowed - 1], np.inf))

def metric(ids, traces, cutoff, meta, context):
    y = np.asarray([meta[i]["condition"] == "top" for i in ids])
    observed = np.asarray([i in traces for i in ids])
    scores = np.asarray([np.max(traces[i]) if i in traces else -np.inf for i in ids])
    hit = observed & (scores >= cutoff)
    pos, neg = int(y.sum()), int((~y).sum())
    tp, fp = int((hit & y).sum()), int((hit & ~y).sum())
    sites = sorted({meta[i]["registered_domain"] for i in ids})
    by_site = []
    for site in sites:
        mask = np.asarray([meta[i]["registered_domain"] == site for i in ids])
        by_site.append([int((hit & y & mask).sum()), int((y & mask).sum()),
                        int((hit & ~y & mask).sum()), int((~y & mask).sum())])
    totals = np.asarray(by_site, dtype=float)
    if sites:
        draw = np.random.default_rng(42).integers(0, len(sites), (500, len(sites)))
        boot = totals[draw].sum(1)
        rci = np.quantile(boot[:, 0] / np.maximum(1, boot[:, 1]), [.025, .975])
        fci = np.quantile(boot[:, 2] / np.maximum(1, boot[:, 3]), [.025, .975])
    else:
        rci = fci = [None, None]
    negative_sites = {meta[i]["registered_domain"] for i in ids if meta[i]["condition"] == "pure"}
    false_sites = {meta[i]["registered_domain"] for i, alert in zip(ids, hit) if alert and meta[i]["condition"] == "pure"}
    auc = float(roc_auc_score(y[observed], scores[observed])) if len(set(y[observed])) == 2 else None
    return dict(**context, positive=pos, negative=neg, tp=tp, fp=fp,
                recall=tp / pos if pos else None, fpr=fp / neg if neg else None,
                coverage=float(observed.mean()) if len(ids) else None, flows=len(ids),
                sites=len(sites), negative_sites=len(negative_sites), false_alert_sites=len(false_sites),
                site_any_false_alert_rate=len(false_sites) / len(negative_sites) if negative_sites else None,
                recall_ci95=list(rci), fpr_ci95=list(fci), threshold=cutoff, auroc=auc)

def evaluate(context, traces, cal, tests, meta, out):
    source_pure = [float(np.max(traces[i])) for i in cal if i in traces and meta[i]["condition"] == "pure"]
    cutoff = threshold(source_pure)
    rows = [metric(ids, traces, cutoff, meta, dict(context, cohort=cohort, calibration_pure=len(source_pure)))
            for cohort, ids in tests.items()]
    predictions = out / f"predictions-{context['method']}-s{context['seed']}.jsonl.gz"
    with gzip.open(predictions, "wt") as f:
        for cohort, ids in tests.items():
            for i in ids:
                trace = traces.get(i)
                score = float(np.max(trace)) if trace is not None else None
                where = np.flatnonzero(trace >= cutoff) if trace is not None else []
                row = dict(candidate_id=meta[i]["candidate_id"], site=meta[i]["registered_domain"],
                           task_uid=meta[i]["task_uid"], cohort=cohort, condition=meta[i]["condition"],
                           carrier_id=meta[i]["carrier_id"], region=meta[i]["region"],
                           score=score, alert=bool(score is not None and score >= cutoff),
                           first_alert_event=int(where[0]) + 1 if len(where) else None)
                f.write(json.dumps(row, separators=(",", ":")) + "\n")
    return rows

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--only-wrapper")
    parser.add_argument("--only-fold", type=int)
    parser.add_argument("--only-direction", choices=("up","down"))
    args = parser.parse_args()
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    device = torch.device(args.device)
    assert device.type == "cuda" and torch.cuda.is_available()
    meta = list(read_meta())
    features = np.load(ROOT / "features.npy", mmap_mode="r")
    lengths_all = np.load(ROOT / "lengths.npy", mmap_mode="r")
    wrappers = sorted({r["wrapper"] for r in meta})
    planned_contexts = len(wrappers) * 5 * 2
    protocol = dict(run_id="paper3-m0-20261112", created=now(), stage="M0",
                    view="request_offset32", budget=256, policy="ever_alert", beta=.01,
                    base_wrappers=wrappers, fold_count=5, hidden_grid=list(HIDDENS), seeds=list(SEEDS),
                    neural_methods=list(METHODS), classical_method="causal_statistics_lr",
                    epochs=args.epochs, batch_size=args.batch_size, device=str(device),
                    calibration_fold="(test_fold+1)%5", train_folds="other three folds",
                    selection="mean calibration proper loss over seeds; smaller hidden breaks ties",
                    early_checkpoint="minimum calibration loss within 12 epochs",
                    wrapper_exclusion="all carrier_id arms of heldout base wrapper",
                    weighting="equal task total weight and balanced class totals",
                    normalization="training events only; first three dimensions",
                    tandem_identity="existing TANDEM order-1 GRU adaptation",
                    eval_cohorts=["unseen_wrapper_unseen_site", "seen_wrapper_unseen_site", "unseen_wrapper_seen_site"],
                    confirmation_used=False, training_sources=["core","C1","C2_dev_v3","C3_development"],
                    test_selection_used=False, planned_neural_fits=planned_contexts * 27,
                    planned_lr_fits=planned_contexts)
    if not (ROOT / "protocol.json").exists():
        save_json(ROOT / "protocol.json", protocol)
    save_json(ROOT / "runtime.json", dict(torch=torch.__version__, numpy=np.__version__,
        python=sys.version, cuda=torch.version.cuda, gpu=torch.cuda.get_device_name(device),
        command=sys.argv, started=now()))
    y = torch.as_tensor([int(r["condition"] == "top") for r in meta], dtype=torch.float32, device=device)
    status = ROOT / "status.json"
    context_count = 0
    for direction_index, direction in enumerate(("up", "down")):
        if args.only_direction and args.only_direction != direction: continue
        raw = features[:, direction_index]
        lengths = np.asarray(lengths_all[:, direction_index])
        for target in wrappers:
            if args.only_wrapper and args.only_wrapper != target: continue
            for fold in range(5):
                if args.only_fold is not None and args.only_fold != fold: continue
                context_id = f"{direction}-{target}-fold{fold}"
                out = ROOT / "contexts" / context_id
                if (out / "complete.json").exists(): context_count += 1; continue
                out.mkdir(parents=True, exist_ok=True)
                cal_fold = (fold + 1) % 5
                train = [i for i, r in enumerate(meta) if r["wrapper"] != target
                         and r["site_fold"] not in (fold, cal_fold) and lengths[i] > 0]
                cal = [i for i, r in enumerate(meta) if r["wrapper"] != target and r["site_fold"] == cal_fold and lengths[i] > 0]
                tests = dict(
                    unseen_wrapper_unseen_site=[i for i, r in enumerate(meta) if r["wrapper"] == target and r["site_fold"] == fold],
                    seen_wrapper_unseen_site=[i for i, r in enumerate(meta) if r["wrapper"] != target and r["site_fold"] == fold],
                    unseen_wrapper_seen_site=[i for i, r in enumerate(meta) if r["wrapper"] == target and r["site_fold"] not in (fold, cal_fold)])
                check_split(meta, train, cal, target, fold)
                save_json(out / "split.json", dict(train=train, calibration=cal, evaluation=tests,
                          train_sites=sorted({meta[i]["registered_domain"] for i in train}),
                          calibration_sites=sorted({meta[i]["registered_domain"] for i in cal})))
                save_json(status, dict(status="running", stage="training", current_context=context_id,
                                       completed_contexts=context_count, planned_contexts=planned_contexts, updated=now()))
                x, mean, std = normalization(raw, lengths, train, device)
                save_json(out / "normalization.json", dict(mean=mean.tolist(), std=std.tolist()))
                records = []
                for kind in METHODS:
                    for hidden in HIDDENS:
                        for seed in SEEDS:
                            records.append(train_one(kind, hidden, seed, x, lengths, train, cal, y, meta, out,
                                                     args.epochs, args.batch_size, device))
                selections = {}
                metrics = []
                wanted = sorted(set(cal + [i for ids in tests.values() for i in ids if lengths[i] > 0]))
                for kind in METHODS:
                    best_hidden = min(HIDDENS, key=lambda h: (np.mean([r["best_calibration_loss"] for r in records
                                                          if r["kind"] == kind and r["hidden"] == h]), h))
                    selections[kind] = int(best_hidden)
                    for record in records:
                        if record["kind"] != kind or record["hidden"] != best_hidden: continue
                        traces = neural_traces(record, x, lengths, wanted, device, args.batch_size)
                        context = dict(heldout_wrapper=target, fold=fold, direction=direction, method=kind,
                                       hidden=best_hidden, seed=record["seed"], budget=256, policy="ever_alert")
                        metrics.extend(evaluate(context, traces, cal, tests, meta, out))
                save_json(out / "selected_hidden.json", selections)
                test_union = [i for ids in tests.values() for i in ids]
                traces = fit_lr(raw, lengths, train, cal, test_union, meta, out)
                context = dict(heldout_wrapper=target, fold=fold, direction=direction, method="causal_statistics_lr",
                               hidden=None, seed=0, budget=256, policy="ever_alert")
                metrics.extend(evaluate(context, traces, cal, tests, meta, out))
                write_rows(out / "metrics.jsonl", metrics)
                save_json(out / "complete.json", dict(status="complete", context=context_id, neural_fits=len(records),
                                                       selected_hidden=selections, metric_rows=len(metrics), updated=now()))
                context_count += 1
                print("CONTEXT_COMPLETE", context_id, selections, flush=True)
                del x
                torch.cuda.empty_cache()
    save_json(status, dict(status="complete", completed_contexts=context_count, planned_contexts=planned_contexts, updated=now()))
    print("M0_COMPLETE", context_count, flush=True)

def read_meta():
    with (ROOT / "flow_manifest.jsonl").open() as f:
        for line in f:
            yield json.loads(line)

if __name__ == "__main__":
    main()

