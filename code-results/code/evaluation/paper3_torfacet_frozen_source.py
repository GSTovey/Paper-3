"""Score new local windows from the original 10 s E-only source protocol."""

import argparse
from pathlib import Path
import sys

import numpy as np
from scipy.special import logit

from paper3_budgeted_transfer_data import LABELS, read_json, records, utc_now, write_json
from paper3_comparison_methods import METHODS, METHOD_NAMES, formal_rows
from paper3_torfacet_short_compare import load_run
from paper3_w4m_structure_events import file_digest


def save_scores(folder, fold, index, score, **extra):
    with (folder / f"fold-{fold}.npz").open("xb") as handle:
        np.savez(handle, index=index, score=score, **extra)


def nesttor(args):
    from run_confirmatory_classic_fsnet import hgb
    from run_residual_hgb_probe import balanced_group_weights

    rows, y, roles, coverage = load_run(args.source)
    target, _, target_roles, target_coverage = load_run(args.run)
    if any(file_digest(args.config) != c["nesttor_config_sha256"] for c in (coverage, target_coverage)):
        raise ValueError("The registered NestTor parameters changed")
    source_matrix = np.load(args.source / "input/nesttor.npy", allow_pickle=False)
    target_matrix = np.load(args.run / "input/nesttor.npy", allow_pickle=False)
    original = list(records(args.reference / "input/windows.jsonl.gz"))
    expected = [r["attempt"] for r in original if r["phase"] == "E"]
    if expected != [r["attempt"] for r in rows]:
        raise ValueError("The original NestTor E source roster or order changed")
    groups = np.asarray([f"{r['carrier']}:{label}" for r, label in zip(rows, y, strict=True)])
    args.output.mkdir()
    meta = read_json(args.config)
    for fold, ((fit, valid, _), (_, _, test)) in enumerate(zip(roles, target_roles, strict=True)):
        model = hgb(meta)
        model.fit(source_matrix[fit], y[fit], sample_weight=balanced_group_weights(groups[fit]))

        def score(matrix, idx):
            return logit(np.clip(model.predict_proba(matrix[idx])[:, 1], 1e-7, 1 - 1e-7))

        save_scores(args.output, fold, test, score(target_matrix, test), validation=score(source_matrix, valid))
    write_json(args.output / "receipt.json", dict(source_windows=len(rows), target_windows=len(target),
                                                  original_source=args.reference.name))


def tfegnn(args):
    import torch
    from paper3_compare_tfegnn_cached import FlowGraphs, load_graph_cache, score

    sys.path.insert(0, str(args.config))
    from config import Config
    from model import MixTemporalGNN
    from utils import construct_graph

    path = args.run / "input/outer_views.npz"
    with np.load(path, allow_pickle=False) as archive:
        views = FlowGraphs(archive, Config(), construct_graph)
    load_graph_cache(views, path, args.run / "tfegnn-graphs")
    rows = list(records(args.run / "input/windows.jsonl.gz"))
    folds = np.asarray([r["fold"] for r in rows])
    args.output.mkdir()
    device = torch.device("cuda:0")
    torch.backends.cudnn.allow_tf32 = True
    torch.backends.cuda.matmul.allow_tf32 = True
    config = views.config
    for fold in range(5):
        model = MixTemporalGNN(
            num_classes=2, embedding_size=config.EMBEDDING_SIZE, h_feats=config.H_FEATS,
            dropout=config.DROPOUT, downstream_dropout=config.DOWNSTREAM_DROPOUT,
        ).to(device)
        checkpoint = args.reference / "tfegnn" / f"fold-{fold}.pth"
        model.load_state_dict(torch.load(checkpoint, map_location=device, weights_only=True))
        target = np.flatnonzero(folds == fold)
        save_scores(args.output, fold, target, score(model, views, target, device))
    write_json(args.output / "receipt.json", dict(checkpoints={
        str(k): file_digest(args.reference / "tfegnn" / f"fold-{k}.pth") for k in range(5)
    }, target_windows=len(rows), reference=args.reference.name))


def scores(args):
    import pandas as pd

    from paper3_compare_w4m_evaluate import EMBEDDERS, get_scores
    from paper3_direction_a_refinement_features import assemble, blocks
    from paper3_torfacet_local_evaluate import predict_frame, tables
    from paper3_unified_recognition import source_workpoint

    target_rows, target_labels, target_roles, target_coverage = load_run(args.run)
    old_path = args.reference / "input/windows.jsonl.gz"
    ref = read_json(args.reference / "results-final/receipt.json")
    if file_digest(old_path) != ref["input"]["window_sha256"]:
        raise ValueError("Frozen source windows differ from the original run")
    original = list(records(old_path))
    combined = original + target_rows
    labels = np.r_[np.asarray([LABELS[r["condition"]] for r in original]), target_labels]
    phases, folds = (np.asarray([r[field] for r in original]) for field in ("phase", "fold"))
    cutoff = pd.read_csv(args.reference / "results-final/workpoints.csv", float_precision="round_trip").set_index(
        ["method", "fold"],
    )
    variant, experiment, group = "T4_rate", "E10_to_short", "W4m_E10"
    t = pd.read_csv(args.torfacet / "predictions.csv.gz", float_precision="round_trip")
    chosen = t[(t["method"] == variant) & (t["experiment"] == "fixed_E10") & (t["workload"] == "W4m")
               & t["sample_id"].isin({r["sample_id"] for r in target_rows})].copy()
    if len(chosen) != len(target_rows):
        raise ValueError("TorFacet and the transferred baselines use different target windows")
    shared = chosen.set_index("sample_id")["common_budgets"]
    predictions = [chosen.assign(method="torfacet", experiment=experiment, train_group=group)]
    native = blocks(combined, 2)
    matrices = {key: assemble(native, key) for key in ("V0", "V2+mask")}
    embeddings = {}
    for method in EMBEDDERS:
        parts = []
        for run, digest in ((args.reference, ref["input"]["view_sha256"]), (args.run, target_coverage["view_sha256"])):
            f = run / "embeddings" / (method + ".npy")
            receipt = read_json(f.with_suffix(".json"))
            if receipt["input_sha256"] != digest or file_digest(f) != receipt["embedding_sha256"]:
                raise ValueError("A frozen embedding binds to a different source view")
            parts.append(np.load(f, allow_pickle=False))
        embeddings[method] = np.concatenate(parts)
    for fold, (_, _, test) in enumerate(target_roles):
        val_fold = (fold + 1) % 5
        train = np.flatnonzero((phases == "E") & (folds != fold) & (folds != val_fold))
        valid = np.flatnonzero((phases == "E") & (folds == val_fold))
        for method in METHODS:
            if method == "torfacet":
                continue
            cut = cutoff.loc[(method, fold), "threshold"]
            if method in {"nesttor", "tfegnn"}:
                with np.load(args.run / (method + "-E10") / f"fold-{fold}.npz", allow_pickle=False) as cached:
                    if not np.array_equal(cached["index"], test):
                        raise ValueError("Frozen upstream method uses different target identities")
                    score = cached["score"]
                    val_score = cached["validation"] if "validation" in cached.files else None
            else:
                val_score, score = get_scores(method, train, valid, len(original) + test,
                                              combined, labels, matrices, embeddings, args.run, fold)
            if val_score is not None:
                recovered, _ = source_workpoint(val_score, labels[valid], np.ones(len(valid)))
                if abs(cut - recovered) > 1e-8:
                    raise ValueError(f"{method}, fold {fold}: original threshold was not reproduced")
            frame = predict_frame(target_rows, test, score, cut, method, experiment, group)
            frame["common_budgets"] = frame["sample_id"].map(shared)
            predictions.append(frame)
    full = pd.concat(predictions, ignore_index=True)
    if any(len(v) != len(target_rows) or set(v["sample_id"]) != set(shared.index)
           for _, v in full.groupby("method")):
        raise ValueError("The transported source models did not cover identical targets")
    den = {}
    source = read_json(args.data / "coverage.json")
    for task, phase, budget, _, transport, _, _, _, _, count in source["coverage"]:
        if transport == "tcp" and task == "fixed":
            key = "W4m", "tcp", task, phase, budget
            den[key] = den.get(key, 0) + count
    summary, detail = tables(full, den, {experiment: "torfacet"})
    args.output.mkdir()
    formal_rows(summary).to_csv(args.output / "metrics.csv", index=False)
    formal_rows(detail).to_csv(args.output / "by-carrier.csv", index=False)
    full.to_csv(args.output / "predictions.csv.gz", index=False)
    write_json(args.output / "receipt.json", dict(
        method_names=METHOD_NAMES, target_windows=len(target_rows), target_window_sha256=target_coverage["window_sha256"],
        reference=ref["run_id"], reference_workpoint_sha256=file_digest(args.reference / "results-final/workpoints.csv"),
        torfacet_variant=variant, torfacet_source=args.torfacet.name, finished_utc=utc_now(),
        files_sha256={p.name: file_digest(p) for p in sorted(args.output.iterdir())},
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for action in ("nesttor", "tfegnn", "scores"):
        command = sub.add_parser(action)
        command.add_argument("reference", type=Path)
        command.add_argument("run", type=Path)
        command.add_argument("output", type=Path)
        if action == "nesttor":
            command.add_argument("--source", type=Path, required=True)
        if action != "scores":
            command.add_argument("--config", type=Path, required=True)
        else:
            command.add_argument("--torfacet", type=Path, required=True)
            command.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    {"nesttor": nesttor, "tfegnn": tfegnn, "scores": scores}[args.command](args)


if __name__ == "__main__":
    main()
