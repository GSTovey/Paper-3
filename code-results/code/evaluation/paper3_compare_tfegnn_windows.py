"""Train the official TFE-GNN backbone with window-level supervision."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import json
import multiprocessing
from pathlib import Path
import sys
import time

import dgl
import numpy as np
from scipy.special import expit
from sklearn.metrics import log_loss, roc_auc_score
import torch
import torch.nn.functional as F

from paper3_budgeted_transfer_data import records, write_json
from paper3_w4m_structure_events import file_digest


FLOW_BATCH = 24


class FlowGraphs:
    def __init__(self, views, config, construct_graph):
        self.owner = views["owner"]
        self.headers = views["headers"]
        self.payloads = views["payloads"]
        self.lengths = views["lengths"]
        self.config = config
        self.construct_graph = construct_graph
        cuts = np.flatnonzero(np.diff(self.owner)) + 1
        self.by_window = np.split(np.arange(len(self.owner)), cuts)
        self.saved = None

    @lru_cache(maxsize=8192)
    def packet(self, raw, width):
        padded = np.full(width, self.config.PAD_TRUNC_DIGIT, dtype=np.int32)
        padded[:len(raw)] = np.frombuffer(raw, dtype=np.uint8)
        graph = self.construct_graph(padded, self.config.PMI_WINDOW_SIZE)
        graph.ndata["feat"] = graph.ndata["feat"].reshape(-1, 1)
        return graph

    @lru_cache(maxsize=None)
    def flow(self, index):
        if self.saved is not None:
            return self.saved[index]
        views = []
        for packets, lengths, width in (
            (self.headers[index], self.lengths[index, :, 0], self.config.HEADER_BYTE_PAD_TRUNC_LENGTH),
            (self.payloads[index], self.lengths[index, :, 1], self.config.BYTE_PAD_TRUNC_LENGTH),
        ):
            views.append(dgl.batch([
                self.packet(bytes(packet[:min(int(length), width)]), width)
                for packet, length in zip(packets, lengths)
            ]))
        return views

    def batches(self, indices):
        batch, count = [], 0
        for index in indices:
            size = len(self.by_window[index])
            if size > FLOW_BATCH:
                raise ValueError("A window exceeds the registered per-batch flow capacity")
            if count + size > FLOW_BATCH:
                yield batch
                batch, count = [], 0
            batch.append(index)
            count += size
        if batch:
            yield batch

    def forward(self, model, indices, device):
        flow_ids = [self.by_window[index] for index in indices]
        counts = [len(ids) for ids in flow_ids]
        flow_views = [self.flow(int(index)) for group in flow_ids for index in group]
        header, payload = (
            dgl.batch(list(view)).to(device) for view in zip(*flow_views)
        )
        # This upstream argument only supplies the number of flows for reshape.
        shape = torch.empty(len(flow_views), dtype=torch.long, device=device)
        logits = model(header, payload, shape)
        index = torch.as_tensor(np.repeat(np.arange(len(counts)), counts), device=device)
        totals = logits.new_zeros((len(counts), 2)).index_add(0, index, logits)
        return totals / torch.as_tensor(counts, device=device)[:, None]

    def prepare_source(self, source_ids):
        began = time.monotonic()
        for index, number in enumerate(np.concatenate([self.by_window[i] for i in source_ids]), 1):
            self.flow(int(number))
            if index % 200 == 0:
                print(f"TFE-GNN source graphs: {index} flows, {time.monotonic() - began:.0f}s", flush=True)


def init_worker(views, directory):
    global worker_views, worker_output
    worker_views, worker_output = views, directory


def save_graph_part(bounds):
    first, stop = bounds
    graphs = [graph for index in range(first, stop) for graph in worker_views.flow(index)]
    packet_counts = {
        "nodes": torch.vstack([g.batch_num_nodes() for g in graphs]),
        "edges": torch.vstack([g.batch_num_edges() for g in graphs]),
    }
    filename = f"flows-{first:05d}-{stop:05d}.dgl"
    path = worker_output / filename
    dgl.save_graphs(str(path), graphs, packet_counts)
    return dict(first=first, stop=stop, file=filename, sha256=file_digest(path))


def prepare_graph_cache(views, inputs, output, workers):
    output.mkdir(parents=True, exist_ok=False)
    total = len(views.owner)
    work = [(i, min(i + 64, total)) for i in range(0, total, 64)]
    began = time.monotonic()
    with ProcessPoolExecutor(
        max_workers=workers, mp_context=multiprocessing.get_context("fork"),
        initializer=init_worker, initargs=(views, output),
    ) as pool:
        manifest = []
        for part in pool.map(save_graph_part, work):
            manifest.append(part)
            if len(manifest) % 8 == 0 or part["stop"] == total:
                print(f"TFE-GNN cached graphs: {part['stop']}/{total} flows, "
                      f"{time.monotonic() - began:.0f}s", flush=True)
    write_json(output / "receipt.json", dict(input_sha256=file_digest(inputs), parts=manifest))


def load_graph_cache(views, inputs, directory):
    receipt = json.loads((directory / "receipt.json").read_text())
    if receipt["input_sha256"] != file_digest(inputs):
        raise ValueError("TFE-GNN graph cache has a different byte input")
    result = []
    for part in receipt["parts"]:
        path = directory / part["file"]
        if part["first"] != len(result) or file_digest(path) != part["sha256"]:
            raise ValueError("TFE-GNN graph cache order or hash changed")
        graphs, sizes = dgl.load_graphs(str(path))
        if len(graphs) != 2 * (part["stop"] - part["first"]):
            raise ValueError("TFE-GNN graph cache loses a flow")
        for index, graph in enumerate(graphs):
            graph.set_batch_num_nodes(sizes["nodes"][index])
            graph.set_batch_num_edges(sizes["edges"][index])
        result.extend(zip(graphs[::2], graphs[1::2]))
    if len(result) != len(views.owner):
        raise ValueError("TFE-GNN graph cache does not cover the full input")
    views.saved = result


@torch.no_grad()
def score(model, views, indices, device):
    model.eval()
    pieces = []
    for batch in views.batches(indices):
        logits = views.forward(model, batch, device)
        pieces.append((logits[:, 1] - logits[:, 0]).cpu().numpy())
    combined = np.concatenate(pieces)
    if not np.isfinite(combined).all():
        raise ValueError("Nonfinite source validation or target scores")
    return combined


def train_fold(fold, rows, views, model_type, device, settings, output):
    phases = np.asarray([r["phase"] for r in rows])
    folds = np.asarray([r["fold"] for r in rows])
    sites = np.asarray([r["site"] for r in rows])
    is_source = phases == "E"
    valid_fold = (fold + 1) % 5
    train = np.flatnonzero(is_source & (folds != fold) & (folds != valid_fold))
    valid = np.flatnonzero(is_source & (folds == valid_fold))
    target = np.flatnonzero(folds == fold)
    if (set(sites[train]) & set(sites[valid])
            or set(sites[train]) & set(sites[target])
            or set(sites[valid]) & set(sites[target])):
        raise ValueError("Sites overlap across training, validation or target")

    labels = np.asarray([int(row["condition"] == "top") for row in rows])
    rng = np.random.default_rng(settings["seed"])
    torch.manual_seed(settings["seed"])
    model = model_type(
        num_classes=2, embedding_size=views.config.EMBEDDING_SIZE, h_feats=views.config.H_FEATS,
        dropout=views.config.DROPOUT, downstream_dropout=views.config.DOWNSTREAM_DROPOUT,
    ).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=settings["learning_rate"])
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=settings["epoch_budget"], eta_min=0.0001,
    )
    best, best_state, best_epoch, curve, stale = None, None, 0, [], 0
    began = time.monotonic()
    for epoch in range(1, settings["epoch_budget"] + 1):
        model.train()
        loss_total = torch.zeros((), device=device)
        for batch in views.batches(rng.permutation(train)):
            optimizer.zero_grad(set_to_none=True)
            logits = views.forward(model, batch, device)
            loss = F.cross_entropy(logits, torch.as_tensor(labels[batch], device=device))
            loss.backward()
            optimizer.step()
            loss_total += loss.detach() * len(batch)
        schedule.step()
        train_loss = float(loss_total) / len(train)
        scores = score(model, views, valid, device)
        auc = roc_auc_score(labels[valid], scores)
        val_loss = log_loss(labels[valid], expit(scores).astype(float))
        order = (float(auc), -float(val_loss))
        if best is None or order > best:
            best, best_epoch, stale = order, epoch, 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            stale += 1
        curve.append(dict(epoch=epoch, train_loss=train_loss, val_auroc=auc, val_loss=val_loss))
        print(f"TFE-GNN fold {fold} epoch {epoch}: source val AUROC={auc:.5f}, "
              f"loss={val_loss:.4f}, best={best_epoch}, elapsed={time.monotonic() - began:.0f}s", flush=True)
        if stale >= 5:
            break

    model.load_state_dict(best_state)
    val_score = score(model, views, valid, device)
    target_score = score(model, views, target, device)
    with (output / f"fold-{fold}.pth").open("xb") as handle:
        torch.save(best_state, handle)
    with (output / f"fold-{fold}.npz").open("xb") as handle:
        np.savez(handle, validation_ids=valid, validation_scores=val_score,
                 target_ids=target, target_scores=target_score)
    write_json(output / f"fold-{fold}.json", dict(
        fold=fold, seed=settings["seed"], selected_epoch=best_epoch, curve=curve,
        torch=torch.__version__, dgl=dgl.__version__, device=str(device),
        fit_seconds=time.monotonic() - began, training_windows=len(train),
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("--fold", type=int, choices=range(5))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--prepare-graphs", type=Path)
    parser.add_argument("--graphs", type=Path)
    parser.add_argument("--graph-workers", type=int, default=12)
    args = parser.parse_args()
    sys.path.insert(0, str(args.upstream))
    from config import Config
    from model import MixTemporalGNN
    from utils import construct_graph

    settings = json.loads((args.run / "protocol.json").read_text())["TFE_GNN"]
    rows = list(records(args.run / "input/windows.jsonl.gz"))
    inputs = args.run / "input/outer_views.npz"
    with np.load(inputs, allow_pickle=False) as archive:
        views = FlowGraphs(archive, Config(), construct_graph)
    if len(views.by_window) != len(rows) or views.headers.shape[1] != Config.FLOW_PAD_TRUNC_LENGTH:
        raise ValueError("Shared input differs from TFE-GNN flow length or cohort")
    if args.prepare_graphs:
        prepare_graph_cache(views, inputs, args.prepare_graphs, args.graph_workers)
        return
    device = torch.device("cuda:0")
    torch.backends.cudnn.allow_tf32 = True
    torch.backends.cuda.matmul.allow_tf32 = True
    root = args.output or args.run / "tfegnn"
    root.mkdir(parents=True, exist_ok=True)
    # Build graphs from fixed observed packet bytes before any model fits.
    if args.graphs:
        load_graph_cache(views, inputs, args.graphs)
    else:
        views.prepare_source([i for i, row in enumerate(rows) if row["phase"] == "E"])
    for fold in range(5) if args.fold is None else [args.fold]:
        train_fold(fold, rows, views, MixTemporalGNN, device, settings, root)


if __name__ == "__main__":
    main()
