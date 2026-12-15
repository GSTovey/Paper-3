"""Freeze and run the unified Direction A development evaluation on Linux."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path
import platform
import sys
import time

import lightgbm as lgb
import numpy as np
import scipy
import sklearn

from paper3_a1_stage_evaluate import BOOT, BOOT_SEED, LGB_PARAMS, ROUNDS, WORKPOINT, csv_out
from paper3_budgeted_transfer_data import read_json, records, utc_now, write_json, write_records
from paper3_direction_a_features import BIN_GRIDS, LENGTH_EDGES, MIN_RELATION_EVENTS, PERMUTATION_SEED, design
from paper3_direction_a_metrics import COMPARISONS, pair_positions, summarize_trial
from paper3_direction_a_readout import (
    CONDITION_L2, FIT_SEED, PAIR_STRENGTH, SHARED_L2, context_columns, fit_readout,
)
from paper3_w4m_structure_events import file_digest


@dataclass(frozen=True)
class Specification:
    name: str
    representation: str
    conditional: bool = False
    pair_loss: bool = False
    delta_l2: float = CONDITION_L2
    lightgbm: bool = False
    dropped: tuple = ()
    shuffle_training: bool = False
    shuffle_testing: bool = False


CORE = (
    Specification("M0", "stats"),
    Specification("M1", "stats", conditional=True),
    Specification("M2", "structured"),
    Specification("M3", "structured", conditional=True),
)
BASELINES = (
    Specification("SCALE4", "scale"),
    Specification("LGBM13", "stats", lightgbm=True),
    Specification("LGBM_FLAT", "flat", lightgbm=True),
    Specification("FLAT", "flat"),
    Specification("FLAT_COND", "flat", conditional=True),
    Specification("INTERACTION13", "stats", conditional=True, delta_l2=SHARED_L2),
    Specification("INTERACTION_STRUCT", "structured", conditional=True, delta_l2=SHARED_L2),
)
CONTROLS = tuple(replace(s, name=f"{s.name}_PAIR", pair_loss=True) for s in CORE) + tuple(
    item for s in CORE[2:] for item in (
        replace(s, name=f"{s.name}_NO_G2", dropped=("G2",)),
        replace(s, name=f"{s.name}_NO_G3", dropped=("G3",)),
        replace(s, name=f"{s.name}_SHUFFLE_BOTH", shuffle_training=True, shuffle_testing=True),
        replace(s, name=f"{s.name}_SHUFFLE_TEST", shuffle_testing=True),
    )
)
TRIALS = tuple(
    (dataset, mode, training, bins, specs)
    for dataset, mode, training in (
        ("full", "outer", "full"), ("full", "known", "full"),
        ("window", "outer", "joint"), ("window", "outer", "E"),
    )
    for bins, specs in (
        (2, CORE + BASELINES + CONTROLS if training != "E" else CORE + (BASELINES[1], BASELINES[3])),
        (4, CORE + tuple(spec for spec in BASELINES if spec.name in {"FLAT", "FLAT_COND", "LGBM_FLAT"})),
    )
    if training != "E" or bins == 2
)


def trial_identity(dataset, mode, training, bins):
    return dict(dataset=dataset, mode=mode, training=training, bins=bins)


def settings():
    return dict(
        bin_grids=list(BIN_GRIDS), relative_length_edges={str(k): list(v) for k, v in LENGTH_EDGES.items()},
        min_relation_events=MIN_RELATION_EVENTS, model_seed=FIT_SEED, permutation_seed=PERMUTATION_SEED,
        bootstrap_seed=BOOT_SEED, bootstrap_draws=BOOT, workpoint=WORKPOINT, shared_l2=SHARED_L2,
        conditional_l2=CONDITION_L2, pair_strength=PAIR_STRENGTH, lightgbm=LGB_PARAMS,
        lightgbm_rounds=ROUNDS, trials=[
            trial_identity(dataset, mode, training, bins) | {
                "specifications": [asdict(spec) | {"dropped": list(spec.dropped)} for spec in specs]}
            for dataset, mode, training, bins, specs in TRIALS
        ], contrasts=COMPARISONS,
        observation_modes=dict(
            outer=["observed_transport", "externally_anchored_window_position_if_available"],
            known=["observed_transport", "externally_anchored_window_position_if_available", "scheduled_workload"],
            window_known_equivalent_to_outer="Only W4m is present in window trials",
        ),
    )


def bindings(bundle, plan):
    data, coverage = bundle / "features.jsonl.gz", bundle / "coverage.json"
    source = Path(__file__).resolve().parent
    digest = file_digest(data)
    evidence = read_json(coverage)
    if evidence["status"] != "extracted" or evidence["data_sha256"] != digest:
        raise ValueError("Unverified feature ledger")
    return dict(data_sha256=digest, extraction_sha256=file_digest(coverage),
                plan_sha256=file_digest(plan),
                source_sha256={p.name: file_digest(p) for p in sorted(source.glob("*.py"))})


def freeze(args):
    value = dict(status="frozen_before_fit", frozen_utc=utc_now(), run_id=args.run_id,
                 git_parent=args.git_parent, settings=settings(), **bindings(args.bundle, args.plan))
    write_json(args.protocol, value)
    print(f"Frozen protocol {file_digest(args.protocol)}", flush=True)


def validate_rows(rows):
    if len({(r["attempt"], r["phase"]) for r in rows}) != len(rows):
        raise ValueError("Duplicate evaluated visit/window observation")
    for key in ("site", "attempt", "pair", "sha256"):
        assignments = {}
        for row in rows:
            fold = row["fold"]
            if fold not in range(5) or assignments.setdefault(row[key], fold) != fold:
                raise ValueError(f"Site, visit, physical capture or pair crosses folds: {key}")
    for dataset in ("full", "window"):
        part = [r for r in rows if (r["phase"] == "full") == (dataset == "full")]
        counts = Counter(r["attempt"] for r in part)
        if set(counts.values()) != {1 if dataset == "full" else 3}:
            raise ValueError("A recording's window weights would differ from the protocol")
        pair_positions(part)


def fit_trial(rows, trial, specs):
    bins, mode, training = (trial[key] for key in ("bins", "mode", "training"))
    prepared = {}
    labels = np.asarray([int(row["condition"] == "top") for row in rows])
    folds = np.asarray([row["fold"] for row in rows])
    positions = np.asarray([row["phase"] for row in rows])
    weights = np.full(len(rows), 1 / 3 if training == "joint" else 1.)
    predicted = {}
    for spec in specs:
        for shuffle in {spec.shuffle_training, spec.shuffle_testing}:
            key = spec.representation, spec.dropped, shuffle
            if key not in prepared:
                prepared[key] = design(rows, key[0], bins, dropped=key[1], shuffle=key[2])
        train_matrix, train_mask, groups = prepared[spec.representation, spec.dropped, spec.shuffle_training]
        test_matrix, test_mask, _ = prepared[spec.representation, spec.dropped, spec.shuffle_testing]
        output = {}
        for fold in range(5):
            testing = folds == fold
            fit = (folds != fold) & (positions == "E") if training == "E" else folds != fold
            fit_rows, test_rows = [[row for row, keep in zip(rows, relevant, strict=True) if keep]
                                   for relevant in (fit, testing)]
            if not fit_rows or not test_rows or {r["site"] for r in fit_rows} & {r["site"] for r in test_rows}:
                raise ValueError(f"Missing or leaking site fold {fold}")
            c_fit, c_test = context_columns(fit_rows, test_rows, mode)
            if trial["dataset"] == "window":
                known = context_columns(fit_rows, test_rows, "known")
                if not (np.array_equal(c_fit, known[0]) and np.array_equal(c_test, known[1])):
                    raise ValueError("Window observation modes no longer have equivalent inputs")
            if spec.lightgbm:
                f_x = np.column_stack((train_matrix[fit] * train_mask[fit], c_fit))
                t_x = np.column_stack((test_matrix[testing] * test_mask[testing], c_test))
                model = lgb.train(LGB_PARAMS, lgb.Dataset(f_x, label=labels[fit], weight=weights[fit]),
                                  num_boost_round=ROUNDS)
                fitted = dict(score=model.predict(t_x, raw_score=True, num_threads=1))
            else:
                model = fit_readout(train_matrix[fit], train_mask[fit], labels[fit], weights[fit], c_fit,
                                    conditional=spec.conditional, delta_l2=spec.delta_l2,
                                    pair_indices=pair_positions(fit_rows) if spec.pair_loss else None)
                fitted = model.predict(test_matrix[testing], test_mask[testing], c_test, groups)
            for name, values in fitted.items():
                if isinstance(values, dict):
                    target = output.setdefault(name, {k: np.full(len(rows), np.nan) for k in values})
                    for group, array in values.items():
                        target[group][testing] = array
                else:
                    output.setdefault(name, np.full(len(rows), np.nan))[testing] = values
        arrays = [v for item in output.values() for v in (item.values() if isinstance(item, dict) else (item,))]
        if not all(np.isfinite(array).all() for array in arrays):
            raise ValueError(f"Missing or nonfinite OOF values for {spec.name}")
        predicted[spec.name] = output
    return predicted


def prediction_rows(trials):
    keys = ("attempt", "pair", "site", "fold", "workload", "phase", "transport", "carrier", "region", "condition")
    for trial, rows, methods in trials:
        for name, outputs in methods.items():
            for i, row in enumerate(rows):
                scores = {k: ({component: float(array[i]) for component, array in value.items()}
                              if isinstance(value, dict) else float(value[i]))
                          for k, value in outputs.items()}
                yield trial | {k: row[k] for k in keys} | {"method": name} | scores


def run(args):
    start = utc_now()
    protocol = read_json(args.protocol)
    current = bindings(args.bundle, args.plan)
    if (protocol["status"] != "frozen_before_fit" or protocol["settings"] != settings()
            or any(protocol[key] != value for key, value in current.items())):
        raise ValueError("Source, design or evaluated data differ from the frozen protocol")
    rows = list(records(args.bundle / "features.jsonl.gz"))
    validate_rows(rows)
    parts = {dataset: [r for r in rows if (r["phase"] == "full") == (dataset == "full")]
             for dataset in ("full", "window")}
    trial_outputs, timings = [], []
    tables = {name: [] for name in ("metrics", "contrasts", "responses", "support")}
    for dataset, mode, training, bins, specs in TRIALS:
        start_trial = time.monotonic()
        trial = trial_identity(dataset, mode, training, bins)
        selected = parts[dataset]
        predictions = fit_trial(selected, trial, specs)
        evaluation = summarize_trial(selected, predictions, trial)
        for table, results in zip(tables.values(), evaluation, strict=True):
            table.extend(results)
        trial_outputs.append((trial, selected, predictions))
        timings.append(trial | {"fits": len(specs) * 5, "observations": len(selected),
                                "seconds": round(time.monotonic() - start_trial, 3)})
        print(f"Completed {trial} ({len(selected)} observations, {len(specs)} comparisons)", flush=True)
    for name, table in tables.items():
        csv_out(args.output / f"{name}.csv", table, tuple(table[0]))
    predictions_path = args.output / "predictions.jsonl.gz"
    write_records(predictions_path, prediction_rows(trial_outputs))
    write_json(args.output / "receipt.json", dict(
        status="complete_development_evaluation", run_id=protocol["run_id"], started_utc=start,
        finished_utc=utc_now(), protocol_sha256=file_digest(args.protocol), git_parent=protocol["git_parent"],
        observations={key: len(part) for key, part in parts.items()},
        predictions=sum(len(part) * len(methods) for _, part, methods in trial_outputs),
        fits=sum(t["fits"] for t in timings), trials=timings,
        runtime=dict(executable=sys.executable, python=platform.python_version(), numpy=np.__version__,
                     scipy=scipy.__version__, sklearn=sklearn.__version__, lightgbm=lgb.__version__),
        artifacts_sha256={p.name: file_digest(p) for p in
                          [predictions_path, *(args.output / f"{name}.csv" for name in tables)]},
        **current,
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for command in ("freeze", "run"):
        sub = subs.add_parser(command)
        for name in ("bundle", "plan", "protocol"):
            sub.add_argument(f"--{name}", type=Path, required=True)
        if command == "freeze":
            sub.add_argument("--run-id", required=True)
            sub.add_argument("--git-parent", required=True)
        else:
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    {"freeze": freeze, "run": run}[args.command](args)


if __name__ == "__main__":
    main()
