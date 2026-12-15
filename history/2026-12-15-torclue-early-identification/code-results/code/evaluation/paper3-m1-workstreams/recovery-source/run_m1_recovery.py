"""Train the frozen M1 and C1 matrix, using only source calibration for selection."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import math
from pathlib import Path
import random
import time

import numpy as np
import torch
from torch.nn import functional as F

import run_m0_baselines as m0
from m1_supported_tail import PureEnvironmentSampler, environment_ids, stratified_pure_tail
from paper3_frozen_checkpoint import COORDINATES, FrozenDevelopment
from paper3_m0_prime_data import read_json, sha256, write_json, write_rows
from run_m0_prime import arrange_tests, evaluations


WEIGHTS = (.3, 1., 3.)
EPOCHS = 12
BATCH = 256


class InvalidTrial(ValueError):
    """A candidate meets the registered loss or recall stopping rule."""


def write_csv(path, rows):
    if not rows:
        raise ValueError(f"No records for {path.name}")
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def finite_maxima(record, x, lengths, ids, device):
    traces = m0.neural_traces(record, x, lengths, ids, device, BATCH)
    maxima = {index: float(score.max()) for index, score in traces.items()}
    if len(maxima) != len(ids) or not all(math.isfinite(value) for value in maxima.values()):
        raise InvalidTrial("missing or nonfinite score")
    return maxima


def fit_trial(method, weight, seed, hidden, x, lengths, labels, flows, train, cal,
              output, device, smoke=False):
    output.mkdir(exist_ok=True)
    if (output / "fit.json").is_file():
        cached = read_json(output / "fit.json")
        if (cached["method"], cached["weight"], cached["seed"], cached["hidden"]) != (method, weight, seed, hidden):
            raise ValueError("Cached trial identity mismatch")
        if sha256(Path(cached["checkpoint"])) != cached["checkpoint_sha256"]:
            raise ValueError("Cached trial checkpoint hash mismatch")
        return cached
    if (output / "checkpoint.pt").exists():
        raise ValueError("Uncommitted checkpoint needs explicit reconciliation")
    started = time.monotonic()
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    model = m0.OuterGRU("bce_gru", hidden).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=.001, weight_decay=.0001)
    train_weights = torch.zeros(len(flows), device=device)
    train_weights[train] = torch.from_numpy(m0.flow_weights(train, flows)).to(device)
    cal_weights = np.zeros(len(flows), np.float32)
    cal_weights[cal] = m0.flow_weights(cal, flows)
    lengths_gpu = torch.as_tensor(lengths, device=device)
    batches_rng = np.random.default_rng(seed)
    pure_sampler = PureEnvironmentSampler(flows, train, lengths, seed=seed)
    history = []
    best_loss, best_epoch, best_state = math.inf, None, None
    for epoch in range(1 if smoke else EPOCHS):
        model.train()
        worst_counts = Counter()
        tail_values = []
        training_losses = []
        optimization_batches = m0.batches(train, lengths, BATCH, batches_rng)
        for step, ids in enumerate(optimization_batches[:2] if smoke else optimization_batches):
            optimizer.zero_grad(set_to_none=True)
            cutoff = int(lengths[ids].max())
            losses = m0.loss_per_flow(model, x[ids, :cutoff], lengths_gpu[ids], labels[ids])
            base_loss = (losses * train_weights[ids]).sum() / train_weights[ids].sum()
            environments, sampled = pure_sampler.sample()
            extra = sampled.ravel()
            extra_lengths = lengths_gpu[extra]
            extra_x = x[extra, :int(lengths[extra].max())]
            if method == "C1":
                penalty = m0.loss_per_flow(model, extra_x, extra_lengths, labels[extra]).mean()
            else:
                logits, _ = model(extra_x)
                tails = stratified_pure_tail(logits.reshape(*sampled.shape, -1),
                                             extra_lengths.reshape(sampled.shape), .1)
                worst, position = tails.max(dim=0)
                penalty = F.softplus(worst - tails.mean() if method == "M1-rel" else worst)
                tail_values.append(worst.detach())
                worst_counts[environments[int(position)]] += 1
            loss = base_loss + weight * penalty
            if not bool(torch.isfinite(loss)):
                raise InvalidTrial(f"nonfinite loss at epoch {epoch + 1}, step {step + 1}")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.)
            optimizer.step()
            training_losses.append(loss.detach())
        model.eval()
        with torch.no_grad():
            numerator = 0.
            for ids in m0.batches(cal, lengths, BATCH):
                stop = int(lengths[ids].max())
                loss = m0.loss_per_flow(model, x[ids, :stop], lengths_gpu[ids], labels[ids])
                weights = torch.as_tensor(cal_weights[ids], device=device)
                numerator += float((loss * weights).sum())
        calibration_loss = numerator / float(cal_weights.sum())
        if not math.isfinite(calibration_loss):
            raise InvalidTrial("nonfinite calibration loss")
        history.append(dict(epoch=epoch + 1, training_loss=float(torch.stack(training_losses).mean()),
                            calibration_loss=calibration_loss,
                            mean_maximum_tail=float(torch.stack(tail_values).mean()) if tail_values else None,
                            worst_environment_steps={"/".join(key): count for key, count in worst_counts.items()}))
        if calibration_loss < best_loss:
            best_loss, best_epoch = calibration_loss, epoch + 1
            best_state = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
    checkpoint = output / "checkpoint.pt"
    torch.save(dict(model=best_state, kind="bce_gru", hidden=hidden, seed=seed, best_epoch=best_epoch), checkpoint)
    record = dict(kind="bce_gru", method=method, hidden=hidden, seed=seed, weight=weight,
                  checkpoint=str(checkpoint), checkpoint_sha256=sha256(checkpoint),
                  best_epoch=best_epoch, best_calibration_loss=best_loss, history=history,
                  seconds=time.monotonic() - started)
    write_json(output / "fit.json", record)
    return record


def threshold(scores, ids, flows):
    return m0.threshold([scores[index] for index in ids if flows[index]["condition"] == "pure"])


def calibration_stats(scores, ids, flows):
    cutoff = threshold(scores, ids, flows)
    environments = environment_ids(flows[index] for index in ids)
    counts, alarms, positive, true_positive = Counter(), Counter(), 0, 0
    for index, environment in zip(ids, environments):
        alert = scores[index] >= cutoff
        if flows[index]["condition"] == "top":
            positive += 1
            true_positive += alert
        else:
            key = "/".join(environment)
            counts[key] += 1
            alarms[key] += alert
    if not positive:
        raise ValueError("Calibration lacks ToP support")
    return dict(threshold=cutoff, tp=int(true_positive), positive=positive, recall=float(true_positive / positive),
                fpr={key: alarms[key] / count for key, count in counts.items()},
                fp={key: int(alarms[key]) for key in counts}, negative=dict(counts))


def select_method(method, x, lengths, y, data, fit, original, reference, out, device, smoke):
    grid = (1.,) if smoke else WEIGHTS
    seeds = (42,) if smoke else tuple(data.protocol["training_seeds"])
    selection = []
    choices = []
    for weight in grid:
        trial = dict(method=method, weight=weight, seeds=[], status="evaluated")
        fitted = []
        trial_directory = out / f"lambda-{weight:g}"
        trial_directory.mkdir(exist_ok=True)
        for seed in seeds:
            try:
                record = fit_trial(method, weight, seed, original["hidden"], x, lengths, y, data.flows,
                                   fit["train"], fit["calibration"], trial_directory / f"seed-{seed}",
                                   device, smoke)
                scores = finite_maxima(record, x, lengths, fit["expanded_calibration"], device)
                cal = calibration_stats(scores, fit["expanded_calibration"], data.flows)
                trial["seeds"].append(dict(seed=seed, **cal))
                fitted.append(record)
                if cal["recall"] < .5 and not smoke:
                    raise InvalidTrial("calibration recall below 50%")
            except InvalidTrial as exc:
                trial.update(status="stopped", stop_seed=seed, reason=str(exc))
                break
        if trial["status"] == "evaluated":
            recall_delta = float(np.mean([item["recall"] - reference[item["seed"]]["recall"]
                                          for item in trial["seeds"]]))
            by_environment = defaultdict(list)
            for item in trial["seeds"]:
                for key, value in item["fpr"].items():
                    by_environment[key].append(value)
            worst_fpr = max(float(np.mean(values)) for values in by_environment.values())
            trial.update(recall_delta=recall_delta, worst_environment_fpr=worst_fpr)
            if recall_delta < -.02 and not smoke:
                trial["status"] = "recall_gate_failed"
            else:
                choices.append((worst_fpr, weight, fitted))
        selection.append(trial)
        print("G1_CANDIDATE", out.parent.name, method, weight, trial["status"], flush=True)
    if choices:
        _, weight, models = min(choices, key=lambda row: row[:2])
        selected = dict(mode="base", method=method, hidden=original["hidden"], mean=original["mean"],
                        std=original["std"], selected_weight=weight, models=models)
        write_json(out / "selected.json", selected)
    else:
        selected = None
    write_json(out / "selection.json", dict(status="selected" if selected else "no_eligible_weight",
                                            selected_weight=selected["selected_weight"] if selected else None,
                                            c0_calibration=reference, trials=selection))
    return selected


def score_context(data, context, output, methods, device, smoke=False):
    plan, _, fit, tests = data.split(context)
    original, baseline = data.selected(context)
    coordinate = COORDINATES[plan["direction"]]
    lengths = np.asarray(data.lengths[:, coordinate])
    x = torch.tensor(np.asarray(data.features[:, coordinate]), device=device)
    x[:, :, :3] = (x[:, :, :3] - x.new_tensor(original["mean"])) / x.new_tensor(original["std"])
    labels = torch.as_tensor([float(flow["condition"] == "top") for flow in data.flows], device=device)
    calibration = fit["expanded_calibration"]
    base_seeds = (42,) if smoke else tuple(data.protocol["training_seeds"])
    base_cal = {seed: finite_maxima(baseline[seed], x, lengths, calibration, device) for seed in base_seeds}
    reference = {seed: calibration_stats(scores, calibration, data.flows) for seed, scores in base_cal.items()}
    chosen = []
    for method in methods:
        method_directory = output / method
        method_directory.mkdir(exist_ok=True)
        selected = select_method(method, x, lengths, labels, data, fit, original, reference,
                                 method_directory, device, smoke)
        if selected is not None:
            chosen.extend((method, record) for record in selected["models"])
    if smoke:
        return
    tests_arranged = arrange_tests(tests, data.tasks, data.flows_by_attempt)
    all_test = sorted({index for _, _, groups in tests_arranged for group in groups for index in group})
    active_test = [index for index in all_test if lengths[index] > 0]
    recorded = {"index": np.asarray(all_test)}
    metrics = []
    for method, record in [("C0", baseline[seed]) for seed in base_seeds] + chosen:
        seed = record["seed"]
        if method == "C0":
            cached = data.stored_maxima(context, seed)
            test_scores = {index: cached[index] for index in active_test if np.isfinite(cached.get(index, np.nan))}
            needs = [index for index in active_test if index not in test_scores]
            if needs:
                test_scores.update(finite_maxima(record, x, lengths, needs, device))
            cal_scores = base_cal[seed]
        else:
            test_scores = finite_maxima(record, x, lengths, active_test, device)
            cal_scores = finite_maxima(record, x, lengths, calibration, device)
        scores = np.full(len(data.flows), np.nan)
        if test_scores:
            scores[list(test_scores)] = list(test_scores.values())
        recorded[f"{method}:{seed}"] = scores[all_test].astype(np.float32)
        for source, ids in (("full_source", calibration), ("w1_common", fit["calibration"])):
            cutoff = threshold(cal_scores, ids, data.flows)
            recorded[f"{method}:{seed}:{source}"] = np.array(cutoff)
            meta = dict(context=context, axis=plan["axis"], heldout=plan["heldout"], fold=plan["fold"],
                        direction=plan["direction"], seed=seed, hidden=record["hidden"], method=method,
                        threshold_source=source, threshold=cutoff,
                        calibration_pure=sum(data.flows[index]["condition"] == "pure" for index in ids))
            metrics.extend(evaluations(tests_arranged, data.flows, scores, cutoff, meta))
    np.savez_compressed(output / "scores.npz", **recorded)
    write_rows(output / "metrics.jsonl", metrics)
    write_json(output / "complete.json", dict(status="complete", context=context,
                                             models=len(chosen), metric_rows=len(metrics)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--phase", choices=("smoke", "primary", "relative"), required=True)
    args = parser.parse_args()
    run = args.run.resolve()
    data = FrozenDevelopment(args.base)
    audit_path = run / "threshold_sensitivity.json"
    audit = read_json(audit_path)
    if audit["primary_threshold"] != "full_source" or audit["status"] != "complete":
        raise ValueError("Threshold audit is not complete")
    if not torch.cuda.is_available():
        raise RuntimeError("G1 needs the assigned GPU")
    phase = run / args.phase
    phase.mkdir(exist_ok=True)
    methods = ("M1-rel",) if args.phase == "relative" else ("M1", "C1")
    protocol = run / "protocol.json"
    if args.phase == "primary" and not protocol.exists():
        sources = {str(path.relative_to(run)): sha256(path) for path in sorted((run / "source").rglob("*.py"))}
        write_json(protocol, dict(status="frozen", frozen_at=datetime.now(timezone.utc).isoformat(),
                                  run_id=run.name, base_run=args.base.name, source_sha256=sources,
                                  threshold_audit_sha256=sha256(audit_path),
                                  snapshot_sha256=data.protocol["snapshot_sha256"],
                                  split_plan_sha256=data.protocol["split_plan_sha256"],
                                  primary_threshold="full_source", sensitivity_threshold="w1_common",
                                  source_model_calibration_epoch_selection="minimum calibration BCE (same as M0 prime)",
                                  seeds=data.protocol["training_seeds"], epochs=EPOCHS, lambda_grid=list(WEIGHTS),
                                  batch_size=BATCH, pure_environments_per_step=8, pure_flows_per_environment=32,
                                  resampling="without replacement within each environment where support permits",
                                  tail_statistic="cvar", top_fraction=.1, margin=0,
                                  relative_branch="execute once if the primary layer A decision fails",
                                  calibration_positive_recall_floor=.5, calibration_recall_noninferiority=.02,
                                  gpu=torch.cuda.get_device_name(0), sealed_inputs_used=False))
    contexts = ["site-up-f0"] if args.phase == "smoke" else list(data.plan)
    for number, context in enumerate(contexts, 1):
        print("G1_CONTEXT", args.phase, number, len(contexts), context, flush=True)
        directory = phase / context
        if (directory / "complete.json").is_file():
            continue
        directory.mkdir(exist_ok=True)
        score_context(data, context, directory, methods, torch.device("cuda:0"), args.phase == "smoke")
    if args.phase == "smoke":
        write_json(phase / "complete.json", dict(status="complete", trials=2, development_smoke_only=True))


if __name__ == "__main__":
    main()
