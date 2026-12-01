"""Freeze and validate the existing candidate on matched, historical C1 development arms."""

import argparse
from collections import defaultdict
from pathlib import Path
import platform

import lightgbm as lgb
import numpy as np
import scipy
import sklearn

from paper3_a1_stage_evaluate import BOOT, BOOT_SEED, LGB_PARAMS, ROUNDS, csv_out, score_draws, site_resamples
from paper3_budgeted_transfer_data import FEATURES, REGIONS, read_json, records, utc_now, write_json, write_records
from paper3_direction_a_frozen_readouts import fit_frozen
from paper3_direction_a_mechanism_data import ARMS, CONFIGURATIONS, FOLD_SEED, matched_blocks
from paper3_direction_a_method_audit import CANDIDATE, LATENCY_REPEATS, LATENCY_WARMUP, method_audit, slice_matrix
from paper3_direction_a_metrics import METRICS, interval_fields
from paper3_direction_a_readout import SHARED_L2, context_columns
from paper3_direction_a_refinement_features import AVAILABILITY_ORDER, assemble, blocks
from paper3_w4m_structure_events import file_digest


MODELS = (
    ("V0", "logistic"), ("V1", "logistic"), CANDIDATE,
    ("V0", "lightgbm"), ("V2+mask", "lightgbm"),
)
BASES = {source: [target for src, target in CONFIGURATIONS if src == source]
         for source in dict(CONFIGURATIONS)}


def settings():
    return dict(
        model_groups=[list(t) for t in MODELS], candidate=list(CANDIDATE),
        configuration_contrasts=[list(t) for t in CONFIGURATIONS],
        bins=2, lr_l2=SHARED_L2, tree_parameters=LGB_PARAMS, tree_rounds=ROUNDS,
        fold_seed=FOLD_SEED, bootstrap_seed=BOOT_SEED, bootstrap_draws=BOOT,
        workpoint=0., latency_warmup=LATENCY_WARMUP, latency_repeats=LATENCY_REPEATS,
        transfer="Fit source configuration at other sites; hold out all rows from test sites",
        reference="Other sites, same configuration as the evaluated visits",
        observation="Full target connection lifetime in C1 W1, after excluding AnyTLS warmup streams",
        weights="One per recording, at most one recording per class in each retained pairing",
    )


def bindings(args):
    prior_protocol = args.previous / "protocol.json"
    prior_receipt = args.previous / "results/receipt.json"
    prior = read_json(prior_receipt)
    coverage_path, ledger = (args.c1 / name for name in ("coverage.json", "features.jsonl.gz"))
    coverage = read_json(coverage_path)
    source = {p.name: file_digest(p) for p in sorted(Path(__file__).resolve().parent.glob("*.py"))}
    if (coverage["status"] != "extracted_c1_development" or file_digest(ledger) != coverage["data_sha256"]
            or coverage["source_sha256"] != source["paper3_direction_a_mechanism_data.py"]
            or file_digest(prior_protocol) != prior["protocol_sha256"]
            or file_digest(args.a1_features) != prior["data_sha256"]
            or any(source.get(name) != sha for name, sha in prior["source_sha256"].items())):
        raise ValueError("Candidate or C1 provenance has changed")
    return dict(
        c1_data_sha256=coverage["data_sha256"], c1_coverage_sha256=file_digest(coverage_path),
        predecessor_id=prior["run_id"], predecessor_receipt_sha256=file_digest(prior_receipt),
        predecessor_protocol_sha256=file_digest(prior_protocol), predecessor_data_sha256=prior["data_sha256"],
        plan_sha256=file_digest(args.plan), source_sha256=source,
    )


def freeze(args):
    write_json(args.protocol, {"status": "frozen_before_fit", "run_id": args.run_id, "git_parent": args.git_parent,
                               "frozen_utc": utc_now(), **bindings(args), "settings": settings()})
    print("Frozen", file_digest(args.protocol), flush=True)


def fit_sources(rows):
    features = blocks(rows, 2)
    designs = {rep: assemble(features, rep) for rep, _ in MODELS}
    labels = np.array([int(row["condition"] == "top") for row in rows])
    folds = np.asarray([r["fold"] for r in rows])
    carriers = np.asarray([r["carrier"] for r in rows])
    predictions, layouts = {}, []
    for arm in ARMS:
        destinations = (arm, *BASES.get(arm, []))
        for fold in range(5):
            train = (folds != fold) & (carriers == arm)
            test = (folds == fold) & np.isin(carriers, destinations)
            train_rows, test_rows = [[r for r, used in zip(rows, selected, strict=True) if used]
                                     for selected in (train, test)]
            if not train_rows or not test_rows or {r["site"] for r in train_rows} & {r["site"] for r in test_rows}:
                raise ValueError("C1 fitting crossed a test site")
            c, t = context_columns(train_rows, test_rows, "outer")
            if c.shape[1] != 0 or t.shape[1] != 0:
                raise ValueError("A one-arm C1 source unexpectedly supplied a differing predictor condition")
            for rep, head in MODELS:
                design = designs[rep]
                predictor, _ = fit_frozen(slice_matrix(design, train), labels[train], np.ones(train.sum()), c, head)
                values = predictor(slice_matrix(design, test), t)
                if not np.isfinite(values).all():
                    raise ValueError("Nonfinite C1 model scores")
                predictions.setdefault((arm, rep, head), np.full(len(rows), np.nan))[test] = values
                layouts.append(dict(fit_arm=arm, fold=fold, train_visits=len(train_rows),
                                    scored_visits=len(test_rows), context_columns=0, representation=rep, readout=head))
    return predictions, layouts


def matched_model_results(rows, predictions):
    indices = {r["task_id"]: i for i, r in enumerate(rows)}
    resampled = site_resamples(rows)
    metrics, contrasts = [], []
    for source, target in CONFIGURATIONS:
        blocks_ = matched_blocks(rows, source, target)
        for region in ("all", *REGIONS):
            groups = [g for g in blocks_ if region == "all" or g[0]["region"] == region]
            if not groups:
                continue
            source_rows = [r for b in groups for r in b[:2]]
            target_rows = [r for b in groups for r in b[2:]]
            if {r["site"] for r in source_rows} != {r["site"] for r in target_rows}:
                raise ValueError("Configurations are evaluated on different sites")
            condition = dict(source=source, target=target, region=region, blocks=len(groups),
                             sites=len({r["site"] for r in source_rows}))

            def condition_draws(fit, rep, head, cohort):
                values = predictions[fit, rep, head]
                parts = [[r for r in cohort if r["fold"] == f] for f in range(5)]
                return np.mean([score_draws(values[[indices[r["task_id"]] for r in p]], p, resampled)
                                for p in parts if p], axis=0)

            settings_ = (("source_reference", source, source_rows), ("source_to_target", source, target_rows),
                         ("target_reference", target, target_rows))
            comparisons_ = {}
            for evaluation, fit, cohort in settings_:
                for rep, head in MODELS:
                    draws = condition_draws(fit, rep, head, cohort)
                    comparisons_[evaluation, (rep, head)] = draws
                    r = condition | dict(evaluation=evaluation, fit_arm=fit, evaluated_arm=cohort[0]["carrier"],
                                         representation=rep, readout=head)
                    for name, vector in zip(METRICS, draws, strict=True):
                        r.update(interval_fields(vector, name))
                    metrics.append(r)

            def emit(kind, left, right):
                left_phase, left_model = left
                right_phase, right_model = right
                r = condition | dict(contrast=kind, left=left_phase+"/"+"/".join(left_model),
                                     right=right_phase+"/"+"/".join(right_model))
                delta = comparisons_[left] - comparisons_[right]
                for name, vector in zip(METRICS, delta, strict=True):
                    r.update(interval_fields(vector, name+"_delta"))
                contrasts.append(r)

            for model in MODELS:
                emit("fixed_rule_change", ("source_to_target", model), ("source_reference", model))
                emit("target_refit_difference", ("target_reference", model), ("source_to_target", model))
                if model != CANDIDATE:
                    emit("candidate_vs_comparator", ("source_to_target", CANDIDATE), ("source_to_target", model))
    return metrics, contrasts


def measurement_values(row):
    values = dict(zip(FEATURES, row["stats"], strict=True))
    values.update(dict(zip(("up_bytes", "down_bytes", "up_events", "down_events", "connections"), row["counts"], strict=True)))
    values["observed_duration_s"] = row["duration_s"]
    flags = []
    for direction in row["representations"]["2"]:
        flags.append((direction["events"] > 0, direction["association_available"], direction["composition_available"]))
    values.update(zip(AVAILABILITY_ORDER, (int(flags[d][g]) for g in range(3) for d in range(2)), strict=True))
    for i, d in enumerate(row["representations"]["2"]):
        prefix = ("up", "down")[i]
        values[prefix+"_early_time_mass"] = d["marginal"][0] if d["events"] > 0 else None
        values[prefix+"_relative_short_mass"] = d["marginal"][2] if d["events"] > 0 else None
        values[prefix+"_G2_norm"] = float(np.linalg.norm(d["residual"])) if d["association_available"] else None
        for label, v in zip(("G3_concentration", "G3_deviation"), d["composition"], strict=True):
            values[prefix+"_"+label] = v if d["composition_available"] else None
    return values


def behavior_responses(rows):
    values = {r["task_id"]: measurement_values(r) for r in rows}
    history = site_resamples(rows)
    result = []
    for source, target in CONFIGURATIONS:
        matched = matched_blocks(rows, source, target)
        w = np.asarray([history[b[0]["site"]] for b in matched]).T
        for name in next(iter(values.values())):
            data = np.asarray([[values[r["task_id"]][name] for r in group] for group in matched], dtype=float)
            shared = np.isfinite(data).all(axis=1)
            source_n = int(np.isfinite(data[:, :2]).all(axis=1).sum())
            target_n = int(np.isfinite(data[:, 2:]).all(axis=1).sum())
            entry = dict(source=source, target=target, measure=name, blocks=len(matched),
                         source_defined=source_n, target_defined=target_n, jointly_defined=int(shared.sum()))
            base_top, base_pure, alt_top, alt_pure = data[shared].T
            weights = w[:, shared]
            den = weights.sum(axis=1)
            with np.errstate(invalid="ignore", divide="ignore"):
                def emit(key, x):
                    if len(x):
                        entry.update(interval_fields((weights @ x)/den, key))
                    else:
                        entry.update({key:None, key+"_low":None, key+"_high":None, key+"_valid_draws":0})
                left, right = base_top-base_pure, alt_top-alt_pure
                emit("source_pair_order", (left > 0) + .5*(left == 0))
                emit("target_pair_order", (right > 0) + .5*(right == 0))
                emit("pair_order_change", ((right > 0) + .5*(right == 0))-((left > 0)+.5*(left == 0)))
                emit("source_mean_top_minus_pure", left)
                emit("target_mean_top_minus_pure", right)
                emit("pair_mean_change", right-left)
                emit("top_level_change", alt_top-base_top)
                emit("pure_level_change", alt_pure-base_pure)
            result.append(entry)
    return result


def prediction_records(rows, predictions):
    tags = ("attempt", "task_id", "pair", "block", "fold", "site", "region", "condition", "carrier")
    for (arm, rep, head), values in predictions.items():
        for row, value in zip(rows, values, strict=True):
            if np.isfinite(value):
                yield {k: row[k] for k in tags} | dict(fit_arm=arm, representation=rep, readout=head, score=float(value))


def run(args):
    started = utc_now()
    prior = read_json(args.protocol)
    hashes = bindings(args)
    if (prior["status"] != "frozen_before_fit" or prior["settings"] != settings()
            or any(prior[k] != v for k, v in hashes.items())):
        raise ValueError("Frozen C1 or candidate identity changed")
    method_audit(args.previous, args.a1_features, args.output)
    print("Archived strong baseline and E-only timing audit complete", flush=True)

    rows = list(records(args.c1 / "features.jsonl.gz"))
    scores, layout = fit_sources(rows)
    metrics, contrasts = matched_model_results(rows, scores)
    table_map = {"c1-metrics.csv": metrics, "c1-differences.csv": contrasts,
                 "c1-behavior-responses.csv": behavior_responses(rows), "c1-fit-layout.csv": layout}
    for name, values in table_map.items():
        csv_out(args.output / name, values, tuple(values[0]))
    write_records(args.output / "c1-predictions.jsonl.gz", prediction_records(rows, scores))
    write_json(args.output / "receipt.json", dict(
        status="complete_development_mechanism_evaluation", run_id=prior["run_id"], git_parent=prior["git_parent"],
        protocol_sha256=file_digest(args.protocol), started_utc=started, finished_utc=utc_now(),
        C1_fits=len(layout), C1_paired_visits=len(rows),
        C1_predictions=sum(int(np.isfinite(v).sum()) for v in scores.values()),
        runtime=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__,
                     sklearn=sklearn.__version__, lightgbm=lgb.__version__),
        artifacts_sha256={p.name: file_digest(p) for p in sorted(args.output.iterdir()) if p.is_file()}, **hashes,
    ))
    print("C1 configuration evaluation complete", len(layout), "fits", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("freeze", "run"):
        command = sub.add_parser(name)
        for arg in ("c1", "previous", "a1-features", "plan", "protocol"):
            command.add_argument("--"+arg, type=Path, required=True)
        if name == "freeze":
            command.add_argument("--run-id", required=True)
            command.add_argument("--git-parent", required=True)
        else:
            command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    {"freeze": freeze, "run": run}[args.command](args)


if __name__ == "__main__":
    main()
