"""Run the Direction A additive representation comparison on its frozen cohort."""

import argparse
from collections import defaultdict
import csv
from dataclasses import asdict, dataclass
import gzip
from pathlib import Path
import platform
import time

import lightgbm as lgb
import numpy as np
import scipy
import sklearn

from paper3_a1_stage_evaluate import (
    BOOT, BOOT_SEED, LGB_PARAMS, MIN_VALID_DRAWS, ROUNDS, WORKPOINT,
    aligned_pairs, csv_out, score_draws, site_resamples,
)
from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json
from paper3_direction_a_evaluate import trial_identity, validate_rows
from paper3_direction_a_features import MIN_RELATION_EVENTS, PERMUTATION_SEED
from paper3_direction_a_metrics import METRICS, cell_identity, interval_fields, pair_positions, score_cells
from paper3_direction_a_readout import (
    CONDITION_L2, FIT_SEED, PAIR_STRENGTH, SHARED_L2, context_columns, fit_readout, fit_standardization,
)
from paper3_direction_a_refinement_features import AVAILABILITY_ORDER, REPRESENTATIONS, assemble, blocks
from paper3_w4m_structure_events import file_digest


BINS = 2
PRIOR_RUN = "paper3-direction-a-prototype-20261201T075414Z"
PRIOR_DATA_SHA = "2e99a239dd930683d2fc2e653ae338a968f01d0100295945b6b381b2aa9c3dff"
TRIALS = (
    ("full", "outer", "full"), ("full", "known", "full"),
    ("window", "outer", "E"), ("window", "outer", "joint"),
)
HEADS = ("logistic", "interaction", "lightgbm")

REPRESENTATION_CONTRASTS = (
    ("availability", "V1", "V0"),
    ("marginals", "V2", "V0"),
    ("marginals_matched", "V2+mask", "V1"),
    ("association", "V3", "V2"),
    ("association_matched", "V3+mask", "V2+mask"),
    ("joint_over_marginals_matched", "V3-flat+mask", "V2+mask"),
    ("composition", "V4", "V0"),
    ("composition_matched", "V4+mask", "V1"),
    ("composition_after_association_matched", "V5+mask", "V3+mask"),
    ("marginals_association_after_composition_matched", "V5+mask", "V4+mask"),
    ("complete_addition", "V5", "V0"),
    ("complete_addition_matched", "V5+mask", "V1"),
    ("flat_addition_matched", "V6+mask", "V1"),
    ("decomposition", "V3", "V3-flat"),
    ("decomposition_matched", "V3+mask", "V3-flat+mask"),
    ("decomposition_with_composition", "V5", "V6"),
    ("decomposition_with_composition_matched", "V5+mask", "V6+mask"),
)


@dataclass(frozen=True)
class Specification:
    representation: str
    readout: str
    control: str = "main"

    @property
    def name(self):
        return f"{self.representation}/{self.readout}/{self.control}"


def specifications(dataset):
    main = [Specification(name, head) for name in REPRESENTATIONS for head in HEADS]
    main += [Specification(name, "A-I") for name in ("V0", "V5+mask")]
    if dataset == "window":
        main += [Specification(name, "interaction", "pair") for name in ("V0", "V3+mask", "V5+mask")]
        main += [Specification(name, "interaction", control)
                 for name in ("V3+mask", "V5+mask") for control in ("shuffle-all", "shuffle-test")]
    return main


def comparisons(dataset):
    for kind, plus, minus in REPRESENTATION_CONTRASTS:
        for head in HEADS:
            yield kind, Specification(plus, head), Specification(minus, head)
    for name in ("V0", "V3+mask", "V5+mask", "V6+mask"):
        yield "condition_interaction", Specification(name, "interaction"), Specification(name, "logistic")
    for name in ("V0", "V5+mask"):
        yield "A-I_shrinkage", Specification(name, "A-I"), Specification(name, "interaction")
    for spec in specifications(dataset):
        if spec.control != "main":
            yield spec.control, spec, Specification(spec.representation, spec.readout)


def settings():
    return dict(
        bins=BINS, min_relation_events=MIN_RELATION_EVENTS, availability=list(AVAILABILITY_ORDER),
        representations={name: list(x) for name, x in REPRESENTATIONS.items()},
        left_right={dataset: [[kind, left.name, right.name] for kind, left, right in comparisons(dataset)]
                    for dataset in ("full", "window")},
        settings_by_trial=[trial_identity(dataset, mode, training, BINS) | {
            "models": [asdict(spec) for spec in specifications(dataset)]
        } for dataset, mode, training in TRIALS],
        shared_l2=SHARED_L2, a_i_l2=CONDITION_L2, pair_strength=PAIR_STRENGTH, model_seed=FIT_SEED,
        permutation_seed=PERMUTATION_SEED, bootstrap_seed=BOOT_SEED, bootstrap_draws=BOOT,
        min_valid_draws=MIN_VALID_DRAWS, workpoint=WORKPOINT, lightgbm=LGB_PARAMS, lightgbm_rounds=ROUNDS,
    )


def bindings(prior, plan):
    protocol_path = prior / "protocol.json"
    receipt_path = prior / "results/receipt.json"
    ledger = prior / "extraction/features.jsonl.gz"
    coverage_path = prior / "extraction/coverage.json"
    protocol, receipt, coverage = map(read_json, (protocol_path, receipt_path, coverage_path))
    source = {path.name: file_digest(path) for path in sorted(Path(__file__).resolve().parent.glob("*.py"))}
    if (prior.name != PRIOR_RUN or protocol["run_id"] != PRIOR_RUN or receipt["run_id"] != PRIOR_RUN
            or receipt["status"] != "complete_development_evaluation"
            or receipt["protocol_sha256"] != file_digest(protocol_path)
            or receipt["extraction_sha256"] != file_digest(coverage_path)
            or {file_digest(ledger), coverage["data_sha256"], protocol["data_sha256"], receipt["data_sha256"]}
            != {PRIOR_DATA_SHA}
            or receipt["observations"] != {"full": 1902, "window": 3522}
            or any(source.get(name) != sha for name, sha in receipt["source_sha256"].items())):
        raise ValueError("The predecessor's frozen ledger, scope, or shared source changed")
    return dict(
        prior_run=PRIOR_RUN, data_sha256=PRIOR_DATA_SHA, prior_receipt_sha256=file_digest(receipt_path),
        prior_protocol_sha256=file_digest(protocol_path), extraction_sha256=file_digest(coverage_path),
        source_sha256=source, plan_sha256=file_digest(plan),
    )


def freeze(args):
    config = dict(status="frozen_before_fit", frozen_utc=utc_now(), run_id=args.run_id,
                  git_parent=args.git_parent, **bindings(args.prior, args.plan), settings=settings())
    write_json(args.protocol, config)
    print(f"Frozen {file_digest(args.protocol)}", flush=True)


def fit_trial(rows, trial, specs):
    original = blocks(rows, BINS)
    shuffled = blocks(rows, BINS, shuffle=True) if trial["dataset"] == "window" else None
    base = {name: assemble(original, name) for name in REPRESENTATIONS}
    changed = {name: assemble(shuffled, name) for name in ("V3+mask", "V5+mask")} if shuffled else {}
    labels = np.asarray([int(row["condition"] == "top") for row in rows])
    folds = np.asarray([row["fold"] for row in rows])
    earlier = np.asarray([row["phase"] == "E" for row in rows])
    weight = np.full(len(rows), 1 / 3 if trial["training"] == "joint" else 1.)
    predicted = {spec.name: np.full(len(rows), np.nan) for spec in specs}
    for fold in range(5):
        test = folds == fold
        train = (folds != fold) & earlier if trial["training"] == "E" else folds != fold
        train_rows, test_rows = [[row for row, use in zip(rows, selector, strict=True) if use]
                                 for selector in (train, test)]
        if not train_rows or not test_rows or {r["site"] for r in train_rows} & {r["site"] for r in test_rows}:
            raise ValueError("Missing or overlapping train and evaluation sites")
        train_c, test_c = context_columns(train_rows, test_rows, trial["mode"])
        if trial["dataset"] == "window":
            known = context_columns(train_rows, test_rows, "known")
            if not all(np.array_equal(a, b) for a, b in zip((train_c, test_c), known, strict=True)):
                raise ValueError("Window modes have different condition inputs")
        pairs = pair_positions(train_rows)
        for spec in specs:
            name = spec.representation
            x_train, availability, groups = changed[name] if spec.control == "shuffle-all" else base[name]
            x_test, test_available, _ = changed[name] if spec.control.startswith("shuffle-") else base[name]
            if spec.readout == "lightgbm":
                center, scale = fit_standardization(x_train[train], availability[train], weight[train])
                fit_x = (x_train[train] - center) / scale * availability[train]
                test_x = (x_test[test] - center) / scale * test_available[test]
                model = lgb.train(LGB_PARAMS, lgb.Dataset(np.column_stack((fit_x, train_c)),
                                  label=labels[train], weight=weight[train]), num_boost_round=ROUNDS)
                score = model.predict(np.column_stack((test_x, test_c)), raw_score=True, num_threads=1)
            else:
                model = fit_readout(
                    x_train[train], availability[train], labels[train], weight[train], train_c,
                    conditional=spec.readout in {"A-I", "interaction"},
                    delta_l2=CONDITION_L2 if spec.readout == "A-I" else SHARED_L2,
                    pair_indices=pairs if spec.control == "pair" else None,
                )
                score = model.predict(x_test[test], test_available[test], test_c, groups)["score"]
            predicted[spec.name][test] = score
    if any(not np.isfinite(scores).all() for scores in predicted.values()):
        raise ValueError("Incomplete fold predictions")
    return predicted, original["availability"].x.astype(bool)


def matching_support(masks, pos, neg):
    for name, columns in (("same_G2_support", slice(2, 4)), ("same_G3_support", slice(4, 6))):
        left, right = masks[pos, columns], masks[neg, columns]
        yield name, (left == right).all(axis=1) & left.any(axis=1)


def scope_cells(rows, masks):
    for key, members, size in score_cells(rows):
        indices = np.asarray(members)
        yield key, indices, size
        if key[0] == "all":
            local = [rows[i] for i in indices]
            pos, neg = aligned_pairs(local)
            for name, flag in matching_support(masks[indices], pos, neg):
                selected = np.sort(np.concatenate((pos[flag], neg[flag])))
                yield (name, *key[1:]), indices[selected], size


def summarize_trial(rows, predicted, specs, trial, masks):
    resamples = site_resamples(rows)
    macro = defaultdict(list)
    metrics, contrasts, support = [], [], []

    def report(info, counts, arrays):
        for spec in specs:
            entry = info | counts | asdict(spec)
            for metric, draws in zip(METRICS, arrays[spec.name], strict=True):
                entry.update(interval_fields(draws, metric))
            metrics.append(entry)
        for kind, left, right in comparisons(trial["dataset"]):
            entry = info | counts | {"contrast": kind, "left": left.name, "right": right.name}
            for metric, draws in zip(METRICS, arrays[left.name] - arrays[right.name], strict=True):
                entry.update(interval_fields(draws, metric + "_delta"))
            contrasts.append(entry)

    for key, indices, size in scope_cells(rows, masks):
        selected = [rows[i] for i in indices]
        folds = sorted({row["fold"] for row in selected})
        info = trial | cell_identity(key)
        counts = dict(pairs=len(indices) // 2, sites=len({r["site"] for r in selected}),
                      folds=len(folds), coverage=len(indices) / size)
        values = info | counts
        for label in ("pure", "top"):
            local = [i for i in indices if rows[i]["condition"] == label]
            for column, group in enumerate(AVAILABILITY_ORDER):
                values[f"{label}_{group}"] = float(masks[local, column].mean()) if local else None
        support.append(values)
        if not selected:
            continue
        positions = [np.asarray([i for i in indices if rows[i]["fold"] == fold]) for fold in folds]
        inputs = [[rows[i] for i in fold_rows] for fold_rows in positions]
        arrays = {name: np.mean([score_draws(scores[ix], table, resamples)
                                 for ix, table in zip(positions, inputs, strict=True)], axis=0)
                  for name, scores in predicted.items()}
        report(info, counts, arrays)
        if key[0] == "all":
            macro[key[1:3]].append((counts["pairs"], arrays))
            macro["all", "all"].append((counts["pairs"], arrays))
    for (workload, phase), cells in macro.items():
        info = trial | cell_identity(("all", workload, phase, "macro"))
        counts = dict(pairs=sum(size for size, _ in cells), sites=None, folds=5, coverage=1.)
        arrays = {name: np.mean([entry[name] for _, entry in cells], axis=0) for name in predicted}
        report(info, counts, arrays)
    return metrics, contrasts, support


def write_gzip_csv(path, fields, values):
    with gzip.open(path, "xt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        writer.writerows(values)


def run(args):
    start = utc_now()
    protocol = read_json(args.protocol)
    current = bindings(args.prior, args.plan)
    config = settings()
    if (protocol["status"] != "frozen_before_fit" or protocol["settings"] != config
            or any(protocol[k] != v for k, v in current.items())):
        raise ValueError("Source, settings, or observations differ from the freeze")
    rows = list(records(args.prior / "extraction/features.jsonl.gz"))
    validate_rows(rows)
    parts = {name: [i for i, row in enumerate(rows) if (row["phase"] == "full") == (name == "full")]
             for name in ("full", "window")}
    if {name: len(pos) for name, pos in parts.items()} != {"full": 1902, "window": 3522}:
        raise ValueError("The intended full/window sample identities are incomplete")

    timings, predictions = [], []
    tables = {name: [] for name in ("metrics", "contrasts", "support")}
    for dataset, mode, training in TRIALS:
        trial_start = time.monotonic()
        trial, pos = trial_identity(dataset, mode, training, BINS), parts[dataset]
        selected, specs = [rows[i] for i in pos], specifications(dataset)
        scores, masks = fit_trial(selected, trial, specs)
        for table, values in zip(tables.values(), summarize_trial(selected, scores, specs, trial, masks), strict=True):
            table.extend(values)
        predictions.append((dataset, mode, training, pos, specs, scores))
        timings.append(trial | dict(observations=len(selected), models=len(specs), fits=len(specs) * 5,
                                    seconds=round(time.monotonic() - trial_start, 3)))
        print(f"Completed {trial} with {len(specs) * 5} fits", flush=True)

    score_path = args.output / "predictions.csv.gz"
    write_gzip_csv(score_path, ("dataset", "mode", "training", "representation", "readout",
                               "control", "observation", "score"),
                   ((dataset, mode, training, spec.representation, spec.readout, spec.control, i, score)
                    for dataset, mode, training, pos, specs, scores in predictions
                    for spec in specs for i, score in zip(pos, scores[spec.name], strict=True)))
    identity_path = args.output / "observations.csv.gz"
    identity = ("attempt", "pair", "site", "fold", "workload", "phase", "transport", "carrier", "region", "condition")
    flags = blocks(rows, BINS)["availability"].x.astype(int)
    write_gzip_csv(identity_path, ("observation", *identity, "up_bytes", "down_bytes", "up_events",
                                 "down_events", "connections", *AVAILABILITY_ORDER),
                   ((i, *(row[k] for k in identity), *row["counts"], *flags[i])
                    for i, row in enumerate(rows)))
    for name, values in tables.items():
        csv_out(args.output / f"{name}.csv", values, tuple(values[0]))
    files = [score_path, identity_path, *(args.output / f"{name}.csv" for name in tables)]
    write_json(args.output / "receipt.json", dict(
        status="complete_development_evaluation", run_id=protocol["run_id"], started_utc=start,
        finished_utc=utc_now(), protocol_sha256=file_digest(args.protocol), git_parent=protocol["git_parent"],
        observations={name: len(ix) for name, ix in parts.items()}, timings=timings,
        fits=sum(t["fits"] for t in timings), predictions=sum(t["models"] * t["observations"] for t in timings),
        runtime=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__,
                     sklearn=sklearn.__version__, lightgbm=lgb.__version__),
        artifacts_sha256={p.name: file_digest(p) for p in files}, **current,
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("freeze", "run"):
        options = sub.add_parser(command)
        for name in ("prior", "plan", "protocol"):
            options.add_argument(f"--{name}", type=Path, required=True)
        if command == "freeze":
            options.add_argument("--run-id", required=True)
            options.add_argument("--git-parent", required=True)
        else:
            options.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    {"freeze": freeze, "run": run}[args.command](args)


if __name__ == "__main__":
    main()
