"""Create label-free pooled embeddings using the released flow backbones."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import torch

from vastbench.common import sha256_file
from vastbench.etbert_adapter import _arguments, _load_pretrained, _load_upstream
from vastbench.export_views import _byte_bigrams


def bigram_flows(payloads, lengths):
    return [
        " ".join(
            token for packet, size in zip(flow[:5], sizes[:5])
            if (token := _byte_bigrams(bytes(packet[:size])))
        )
        for flow, sizes in zip(payloads, lengths)
    ]


def verify_checkpoint(path, sha256):
    if sha256_file(path) != sha256:
        raise ValueError(f"Unexpected pretrained checkpoint identity: {path}")


def model_encoder(method, bundle, device, batch_size):
    torverse = bundle / "torverse"
    if method == "trafficformer":
        root = bundle / "trafficformer"
        provenance = json.loads((root / "assets" / "pretrained.json").read_text())
        pretrained = root / "assets" / "pre-trained_model.bin"
        verify_checkpoint(pretrained, provenance["checkpoint_sha256"])
        sys.path.insert(0, str(root / "nesttor"))
        from run_trafficformer_full_manifest import build_model, encode

        checkout = root / "upstream"
        model, tokenizer, _ = build_model(
            checkout, checkout / "models/encryptd_vocab.txt", pretrained, 320, device,
        )
        model.requires_grad_(False).eval()

        def embed(headers, payloads, lengths):
            text = bigram_flows(payloads, lengths[:, :, 1])
            src, seg = (tensor.to(device) for tensor in encode(
                pd.DataFrame({"text_a": text}), tokenizer, 320,
            ))
            return model.encoder(model.embedding(src, seg), seg)[:, 0, :].cpu().numpy()

        return embed, provenance["checkpoint_sha256"], "CLS before native classification head, 320 tokens"

    origin = json.loads((torverse / "origins.json").read_text())["methods"][method]
    pretrained = Path(origin["pretrained_checkpoint"])
    repository = torverse / "external_methods" / method
    verify_checkpoint(pretrained, origin["pretrained_sha256"])
    if method == "etbert":
        sys.path.insert(0, str(bundle))
        from paper3_etbert_window_pool import flow_embeddings

        upstream = _load_upstream(repository)
        config = _arguments(
            upstream, repository, repository, repository, 1, 13, batch_size, 2e-5,
        )
        model = upstream.Classifier(config)
        loaded = _load_pretrained(model, pretrained)
        if any(name.startswith(("embedding.", "encoder.")) for name in loaded["missing_keys"]):
            raise ValueError("Incomplete ET-BERT encoder")
        model.requires_grad_(False).to(device).eval()

        def embed(headers, payloads, lengths):
            text = bigram_flows(payloads, lengths[:, :, 1])
            return flow_embeddings(model, config, text, upstream.CLS_TOKEN, device)

        return embed, origin["pretrained_sha256"], "CLS before native classification head, 128 tokens"

    from vastbench.mfr_adapter import _build_model, _load_pretrained as load_mfr

    model = _build_model(method, repository)
    load_mfr(model, pretrained)
    model.requires_grad_(False).to(device).eval()
    features = []
    model.head.register_forward_pre_hook(lambda _module, args: features.append(args[0]))

    def embed(headers, payloads, lengths):
        image = np.concatenate((headers[:, :5], payloads[:, :5]), axis=2)
        image = torch.as_tensor(image.reshape(-1, 1, 40, 40), device=device, dtype=torch.float32)
        features.clear()
        model(image / 127.5 - 1)
        if len(features) != 1 or features[0].ndim != 2:
            raise ValueError(f"Cannot isolate the final flow representation for {method}")
        return features[0].cpu().numpy()

    return embed, origin["pretrained_sha256"], "40x40 MFR, activation before native classification head"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=["etbert", "trafficformer", "yatc", "netmamba"])
    parser.add_argument("input", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args()

    torch.manual_seed(13)
    device = torch.device("cuda:0")
    embed, pretraining_sha, representation = model_encoder(
        args.method, args.bundle, device, args.batch_size,
    )
    with np.load(args.input, allow_pickle=False) as views:
        headers, payloads, lengths, owner = (
            views[name] for name in ("headers", "payloads", "lengths", "owner")
        )
    counts = np.bincount(owner)
    if not len(counts) or not counts.all():
        raise ValueError("The pooled cohort contains an empty window")

    pooled = None
    with torch.inference_mode():
        for start in range(0, len(owner), args.batch_size):
            batch = slice(start, start + args.batch_size)
            encoded = embed(headers[batch], payloads[batch], lengths[batch])
            if len(encoded) != len(owner[batch]) or not np.isfinite(encoded).all():
                raise ValueError(f"Invalid encoded batch for {args.method} at flow {start}")
            if pooled is None:
                pooled = np.zeros((len(counts), encoded.shape[1]), dtype=np.float64)
            np.add.at(pooled, owner[batch], encoded)
            if start % (args.batch_size * 30) == 0:
                print(f"{args.method}: {start + len(encoded)}/{len(owner)} flows", flush=True)
    pooled /= counts[:, None]
    with args.output.open("xb") as handle:
        np.save(handle, pooled)
    receipt = {
        "method": args.method, "device": str(device), "torch": torch.__version__,
        "pretrained_sha256": pretraining_sha, "sequence_representation": representation,
        "shape": list(pooled.shape), "flows": int(len(owner)),
        "input_sha256": sha256_file(args.input), "embedding_sha256": sha256_file(args.output),
    }
    with args.output.with_suffix(".json").open("x", encoding="utf-8") as handle:
        json.dump(receipt, handle, indent=2)
        handle.write("\n")
    print(receipt, flush=True)


if __name__ == "__main__":
    main()
