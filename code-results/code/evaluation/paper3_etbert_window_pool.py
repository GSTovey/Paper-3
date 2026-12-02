"""Evaluate a window-level linear head over frozen ET-BERT flow embeddings."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression

from vastbench.common import require_new_path, sha256_file
from vastbench.etbert_adapter import _arguments, _load_pretrained, _load_upstream


def read_windows(path: Path, training: bool) -> pd.DataFrame:
    columns = ["sample_id", "site"]
    if training:
        columns.append("label")
    windows = pd.read_csv(path, usecols=columns, dtype=str, keep_default_na=False)
    if windows.empty or windows[["sample_id", "site"]].apply(
        lambda column: column.str.strip().eq("").any()
    ).any():
        raise ValueError(f"{path} requires nonempty sample IDs and site keys")
    if training:
        if not windows["label"].isin(["0", "1"]).all():
            raise ValueError(f"{path} has an invalid binary label")
        windows["label"] = windows["label"].astype(int)
    return windows.set_index("sample_id", verify_integrity=True)


@torch.inference_mode()
def flow_embeddings(model, config, text, cls_token, device) -> np.ndarray:
    source = np.zeros((len(text), config.seq_length), dtype=np.int64)
    segments = np.zeros_like(source)
    for row, value in enumerate(text):
        tokens = config.tokenizer.tokenize(value)[: config.seq_length - 1]
        token_ids = config.tokenizer.convert_tokens_to_ids([cls_token, *tokens])
        source[row, :len(token_ids)] = token_ids
        segments[row, :len(token_ids)] = 1

    src = torch.as_tensor(source, device=device)
    seg = torch.as_tensor(segments, device=device)
    return model.encoder(model.embedding(src, seg), seg)[:, 0, :].cpu().numpy()


def window_embeddings(
    windows: pd.DataFrame,
    flow_path: Path,
    model,
    config,
    cls_token: str,
    device: torch.device,
    batch_size: int,
) -> tuple[np.ndarray, np.ndarray]:
    totals = np.zeros((len(windows), config.hidden_size), dtype=np.float64)
    counts = np.zeros(len(windows), dtype=np.int64)
    seen = set()
    batches = pd.read_csv(
        flow_path, sep="\t", usecols=["sample_id", "flow_id", "text_a"],
        dtype=str, keep_default_na=False, chunksize=batch_size,
    )
    for flows in batches:
        indices = windows.index.get_indexer(flows["sample_id"])
        if (indices < 0).any():
            raise ValueError(f"{flow_path} contains a flow without a matching window")
        if flows["flow_id"].str.strip().eq("").any():
            raise ValueError(f"{flow_path} contains an empty flow ID")
        keys = set(zip(flows["sample_id"], flows["flow_id"]))
        if len(keys) != len(flows) or keys & seen:
            raise ValueError(f"{flow_path} contains repeated window and flow IDs")
        seen.update(keys)

        available = flows["text_a"].str.strip().ne("").to_numpy()
        if not available.any():
            continue
        embeddings = flow_embeddings(
            model, config, flows.loc[available, "text_a"], cls_token, device,
        )
        if not np.isfinite(embeddings).all():
            raise ValueError("ET-BERT produced a nonfinite flow embedding")
        np.add.at(totals, indices[available], embeddings)
        np.add.at(counts, indices[available], 1)

    present = counts > 0
    totals[present] /= counts[present, None]
    return totals, counts


def evaluate(args: argparse.Namespace) -> None:
    source = read_windows(args.source_windows, training=True)
    target = read_windows(args.target_windows, training=False)
    if not source.index.intersection(target.index).empty:
        raise ValueError("Source and target share a window ID")
    if set(source["site"]) & set(target["site"]):
        raise ValueError("Source and target share a site")

    require_new_path(args.output_dir)
    device = torch.device(args.device)
    upstream = _load_upstream(args.repository)
    config = _arguments(
        upstream, args.repository, args.output_dir, args.output_dir,
        epochs=1, seed=13, batch_size=args.batch_size, learning_rate=2e-5,
    )
    model = upstream.Classifier(config)
    pretraining = _load_pretrained(model, args.pretrained)
    if any(key.startswith(("embedding.", "encoder.")) for key in pretraining["missing_keys"]):
        raise ValueError("Pretrained checkpoint is missing encoder parameters")
    model.requires_grad_(False).to(device).eval()

    source_x, source_counts = window_embeddings(
        source, args.source_flows, model, config, upstream.CLS_TOKEN, device, args.batch_size,
    )
    observed = source_counts > 0
    labels = source["label"].to_numpy()[observed]
    if len(np.unique(labels)) != 2:
        raise ValueError("Observed source windows must include both classes")
    head = LogisticRegression(class_weight="balanced", max_iter=1000)
    head.fit(source_x[observed], labels)

    target_x, target_counts = window_embeddings(
        target, args.target_flows, model, config, upstream.CLS_TOKEN, device, args.batch_size,
    )
    scorable = target_counts > 0
    scores = np.full(len(target_counts), np.nan)
    if scorable.any():
        scores[scorable] = head.predict_proba(target_x[scorable])[:, 1]
    pd.DataFrame({
        "sample_id": target.index,
        "encoded_flows": target_counts,
        "score": scores,
    }).to_csv(args.output_dir / "scores.csv", index=False)

    inputs = {
        name: sha256_file(getattr(args, name))
        for name in ("source_windows", "source_flows", "target_windows", "target_flows")
    }
    receipt = {
        "method": "etbert-window-mean",
        "pretraining": pretraining,
        "device": str(device),
        "sequence_length": config.seq_length,
        "embedding_dimension": config.hidden_size,
        "batch_size": args.batch_size,
        "inputs_sha256": inputs,
        "source_windows": len(source),
        "source_scorable_windows": int(observed.sum()),
        "target_windows": len(target),
        "target_scorable_windows": int(scorable.sum()),
    }
    (args.output_dir / "run.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-windows", type=Path, required=True,
                        help="CSV with sample_id, site, and binary label")
    parser.add_argument("--target-windows", type=Path, required=True,
                        help="CSV with sample_id and site")
    parser.add_argument("--source-flows", type=Path, required=True,
                        help="TSV with sample_id, flow_id, and ET-BERT bigrams in text_a")
    parser.add_argument("--target-flows", type=Path, required=True,
                        help="TSV with the same columns as --source-flows")
    parser.add_argument("--repository", type=Path, required=True,
                        help="Migrated ET-BERT checkout")
    parser.add_argument("--pretrained", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args()
    if args.batch_size <= 0:
        parser.error("--batch-size must be positive")
    evaluate(args)


if __name__ == "__main__":
    main()
