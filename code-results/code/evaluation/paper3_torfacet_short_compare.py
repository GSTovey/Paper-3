"""Score the active ten methods on a shared 2 s, 5 s, or natural cohort."""

import argparse
from hashlib import sha256
from pathlib import Path

import numpy as np
from scipy.special import logit

from paper3_budgeted_transfer_data import LABELS, read_json, records, utc_now, write_json
from paper3_comparison_methods import METHODS, METHOD_NAMES, formal_rows
from paper3_w4m_structure_events import file_digest


def load_run(run):
    folder = run / "input"
    coverage = read_json(folder / "coverage.json")
    for name, digest in (("windows.jsonl.gz", "window_sha256"), ("outer_views.npz", "view_sha256"),
                         ("nesttor.npy", "nesttor_sha256")):
        if file_digest(folder / name) != coverage[digest]:
            raise ValueError(f"The registered common input changed: {name}")
    rows = list(records(folder / "windows.jsonl.gz"))
    folds = np.asarray([r["fold"] for r in rows])
    y = np.asarray([LABELS[r["condition"]] for r in rows])
    early = np.asarray([r["phase"] == "E" for r in rows])
    roles = []
    for fold in range(5):
        other = (fold + 1) % 5
        fit = np.flatnonzero(early & (folds != fold) & (folds != other))
        valid = np.flatnonzero(early & (folds == other))
        test = np.flatnonzero(folds == fold)
        partitions = [{rows[i]["site"] for i in indices} for indices in (fit, valid, test)]
        if any(partitions[i] & partitions[j] for i, j in ((0, 1), (0, 2), (1, 2))):
            raise ValueError("A registered site crosses comparison roles")
        roles.append((fit, valid, test))
    return rows, y, roles, coverage


def nesttor(run, model_config):
    from run_confirmatory_classic_fsnet import hgb
    from run_residual_hgb_probe import balanced_group_weights

    rows, y, roles, coverage = load_run(run)
    if file_digest(model_config) != coverage["nesttor_config_sha256"]:
        raise ValueError("NestTor parameters differ from the input binding")
    matrix = np.load(run / "input/nesttor.npy", allow_pickle=False)
    metadata = read_json(model_config)
    output = run / "nesttor"
    output.mkdir()
    groups = np.asarray([f"{row['carrier']}:{label}" for row, label in zip(rows, y)])
    for fold, (fit, valid, test) in enumerate(roles):
        model = hgb(metadata)
        model.fit(matrix[fit], y[fit], sample_weight=balanced_group_weights(groups[fit]))
        valid_score, test_score = (logit(np.clip(model.predict_proba(matrix[index])[:, 1], 1e-7, 1 - 1e-7))
                                   for index in (valid, test))
        with (output / f"fold-{fold}.npz").open("xb") as handle:
            np.savez(handle, validation_ids=valid, target_ids=test,
                     validation_scores=valid_score, target_scores=test_score)
    write_json(output / "receipt.json", dict(window_sha256=coverage["window_sha256"],
                                             nesttor_config_sha256=file_digest(model_config)))


def share_predictions(args, rows, protocol, experiment):
    import pandas as pd

    budget = protocol["budget_s"]
    workload = protocol["workload"]
    key = f"{workload}_E{budget}_tcp" if budget else f"{workload}_natural_tcp"
    output = pd.read_csv(args.torfacet / "predictions.csv.gz", float_precision="round_trip")
    selected = output[(output["train_group"] == key) & (output["method"] == args.variant)
                      & (output["experiment"] == ("same_budget" if budget else "natural_same_load"))].copy()
    if len(selected) != len(rows) or set(selected["sample_id"]) != {row["sample_id"] for row in rows}:
        raise ValueError("TorFacet and the comparison do not share the same evaluation windows")
    fitted = [r for r in records(args.torfacet / "models.jsonl.gz") if r["train_group"] == key
              and r["method"] == args.variant]
    return selected.assign(method="torfacet", experiment=experiment, train_group=key), fitted, key


def score(args):
    import pandas as pd

    from paper3_compare_w4m_evaluate import EMBEDDERS, get_scores
    from paper3_direction_a_refinement_features import assemble, blocks
    from paper3_torfacet_local_evaluate import predict_frame, tables
    from paper3_unified_recognition import source_workpoint

    rows, labels, roles, coverage = load_run(args.run)
    protocol = read_json(args.run / "protocol.json")
    experiment = "short_comparison" if protocol["budget_s"] else "natural_comparison"
    t_scores, t_models, group = share_predictions(args, rows, protocol, experiment)
    parts = blocks(rows, 2)
    matrices = {rep: assemble(parts, rep) for rep in ("V0", "V2+mask")}
    embeddings = {}
    for method in EMBEDDERS:
        path = args.run / "embeddings" / f"{method}.npy"
        receipt = read_json(path.with_suffix(".json"))
        if receipt["input_sha256"] != coverage["view_sha256"] or file_digest(path) != receipt["embedding_sha256"]:
            raise ValueError(f"The frozen {method} embedding no longer uses the common view")
        values = np.load(path, allow_pickle=False)
        if values.shape[0] != len(rows):
            raise ValueError(f"The frozen {method} embedding has a different row count")
        embeddings[method] = values

    methods = [m for m in METHODS if not (args.without_tfegnn and m == "tfegnn")]
    predictions, cuts = [t_scores], []
    allowed = {row["sample_id"]: row["phase"] for row in rows}
    shared_budget = t_scores.set_index("sample_id")["common_budgets"]
    for fold, (fit, valid, test) in enumerate(roles):
        def hash_indices(index):
            keys = sorted(rows[i]["sample_id"] for i in index)
            return sha256("\n".join(keys).encode()).hexdigest()

        for method in methods:
            if method == "torfacet":
                fit_record, = (r for r in t_models if r["fold"] == fold)
                if (fit_record["train_primary_sha256"] != hash_indices(fit)
                        or fit_record["validation_primary_sha256"] != hash_indices(valid)):
                    raise ValueError("TorFacet uses different base source windows")
                cut, val_ber = fit_record["threshold"], fit_record["validation_ber"]
                train_windows, val_windows = fit_record["train_windows"], fit_record["validation_windows"]
            else:
                val_score, test_score = get_scores(method, fit, valid, test, rows, labels, matrices, embeddings,
                                                   args.run, fold)
                cut, val_ber = source_workpoint(val_score, labels[valid], np.ones(len(valid)))
                if not np.isfinite(test_score).all():
                    raise ValueError(f"{method} generated nonfinite scores")
                batch = predict_frame(rows, test, test_score, cut, method, experiment, group)
                batch["common_budgets"] = batch["sample_id"].map(shared_budget)
                if not protocol["budget_s"]:
                    batch["phase"] = "N"
                predictions.append(batch)
                train_windows, val_windows = len(fit), len(valid)
            cuts.append(dict(method=method, fold=fold, threshold=cut, source_validation_ber=val_ber,
                             common_train_windows=len(fit), common_validation_windows=len(valid),
                             common_train_window_sha256=hash_indices(fit),
                             common_validation_window_sha256=hash_indices(valid),
                             native_train_view_count=train_windows, native_validation_view_count=val_windows))
    all_scores = pd.concat(predictions, ignore_index=True)
    for method, frame in all_scores.groupby("method"):
        if len(frame) != len(allowed) or set(frame["sample_id"]) != allowed.keys():
            raise ValueError(f"The scored identities differ for {method}")
    data = read_json(args.data / "coverage.json")
    if data["files"]["windows.jsonl.gz"] != coverage["data_sha256"]:
        raise ValueError("Coverage is from a different observation ledger")
    denominators = {}
    for task, phase, budget, _, transport, _, _, _, _, count in data["coverage"]:
        if transport == "tcp" and task == protocol["task"] and budget == protocol["budget_s"]:
            k = (protocol["workload"], transport, task, phase, budget)
            denominators[k] = denominators.get(k, 0) + count
    summary, detail = tables(all_scores, denominators, {experiment: "torfacet"})
    args.output.mkdir()
    formal_rows(summary).to_csv(args.output / "metrics.csv", index=False)
    formal_rows(detail).to_csv(args.output / "by-carrier.csv", index=False)
    formal_rows(pd.DataFrame(cuts)).to_csv(args.output / "workpoints.csv", index=False)
    all_scores.to_csv(args.output / "predictions.csv.gz", index=False)
    write_json(args.output / "receipt.json", dict(
        case=args.run.name, methods={m: METHOD_NAMES[m] for m in methods},
        active_torfacet_variant=args.variant, comparison_status="partial" if args.without_tfegnn else "complete",
        target_windows=len(rows), protocol_sha256=file_digest(args.run / "protocol.json"),
        cohort_sha256=coverage["window_sha256"], torfacet_receipt_sha256=file_digest(args.torfacet / "receipt.json"),
        finished_utc=utc_now(), artifacts_sha256={p.name: file_digest(p) for p in sorted(args.output.iterdir())},
    ))


def current_reference(source, output):
    import pandas as pd

    output.mkdir()
    for name in ("metrics.csv", "by-carrier.csv", "workpoints.csv"):
        path = source / name
        formal_rows(pd.read_csv(path, float_precision="round_trip")).to_csv(output / name, index=False)
    write_json(output / "receipt.json", dict(
        method_names=METHOD_NAMES, reference=source.parent.name,
        reference_receipt_sha256=file_digest(source / "receipt.json"),
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    nest = sub.add_parser("nesttor")
    nest.add_argument("run", type=Path)
    nest.add_argument("config", type=Path)
    baseline = sub.add_parser("reference")
    baseline.add_argument("source", type=Path)
    baseline.add_argument("output", type=Path)
    comparison = sub.add_parser("score")
    comparison.add_argument("run", type=Path)
    comparison.add_argument("output", type=Path)
    comparison.add_argument("--data", required=True, type=Path)
    comparison.add_argument("--torfacet", required=True, type=Path)
    comparison.add_argument("--variant", required=True)
    comparison.add_argument("--without-tfegnn", action="store_true")
    args = parser.parse_args()
    if args.action == "nesttor":
        nesttor(args.run, args.config)
    elif args.action == "reference":
        current_reference(args.source, args.output)
    else:
        score(args)


if __name__ == "__main__":
    main()
