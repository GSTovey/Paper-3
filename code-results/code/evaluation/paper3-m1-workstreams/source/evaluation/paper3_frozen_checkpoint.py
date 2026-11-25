"""Replay a selected M0-prime or M1 checkpoint against the frozen development inputs."""

from collections import defaultdict
from pathlib import Path

import numpy as np
import torch

import run_m0_baselines as m0
from paper3_m0_prime_data import read_json, rows, sha256
from paper3_m1_threshold_audit import BASE_RUN, SNAPSHOT_SHA, SPLIT_SHA
from run_m0_prime import BATCH_SIZE, digest_indices


COORDINATES = {"up": 0, "down": 1}


class FrozenDevelopment:
    def __init__(self, base):
        self.base = base.resolve(strict=True)
        self.protocol = read_json(self.base / "protocol.json")
        receipt = read_json(self.base / "snapshot.json")
        if (self.base.name != BASE_RUN or self.protocol["snapshot_sha256"] != SNAPSHOT_SHA
                or receipt["snapshot_sha256"] != SNAPSHOT_SHA or receipt["protected_inputs_read"]
                or self.protocol["split_plan_sha256"] != SPLIT_SHA
                or sha256(self.base / "split_plan.json") != SPLIT_SHA):
            raise ValueError("Expected the registered M0-prime development snapshot and split")
        self.snapshot = self.base / "snapshot"
        for name in ("task_manifest.jsonl", "flow_manifest.jsonl", "features.npy", "lengths.npy",
                     "event_index.jsonl"):
            if sha256(self.snapshot / name) != receipt["files_sha256"][name]:
                raise ValueError(f"Development snapshot hash mismatch: {name}")
        self.tasks = {row["attempt_uid"]: row for row in rows(self.snapshot / "task_manifest.jsonl")}
        self.flows = list(rows(self.snapshot / "flow_manifest.jsonl"))
        if any(row.get("sealed") or row["workload_type"] not in {"W1", "W2", "W3", "W4", "W5", "C4"}
               for row in self.tasks.values()):
            raise ValueError("The development manifest contains a protected or unknown task")
        self.features = np.load(self.snapshot / "features.npy", mmap_mode="r")
        self.lengths = np.load(self.snapshot / "lengths.npy", mmap_mode="r")
        if len(self.features) != len(self.lengths) or len(self.features) != len(self.flows):
            raise ValueError("Inconsistent frozen feature index")
        self.flows_by_attempt = defaultdict(list)
        for index, flow in enumerate(self.flows):
            if flow["attempt_uid"] not in self.tasks:
                raise ValueError("Flow outside the development task manifest")
            self.flows_by_attempt[flow["attempt_uid"]].append(index)
        self.plan = {row["context"]: row for row in read_json(self.base / "split_plan.json")}
        if len(self.plan) != self.protocol["context_count"]:
            raise ValueError("Incomplete frozen split plan")

    def split(self, context):
        planned = self.plan[context]
        split = read_json(self.base / "contexts" / context / "split.json")
        arm = "transfer_source" if planned["axis"] == "w4_transfer" else "m0_prime_full"
        members = split["training"][arm]
        inputs = [members[key] for key in ("train", "calibration", "expanded_calibration")]
        if (digest_indices(*inputs) != planned["arms"][arm]["fingerprint"]
                or set(split["evaluations"]) != set(planned["tests"])):
            raise ValueError(f"Fit or evaluation split mismatch: {context}")
        for name, ids in split["evaluations"].items():
            if digest_indices(ids) != planned["tests"][name]["digest"]:
                raise ValueError(f"Evaluation split mismatch: {context}/{name}")
        return planned, arm, members, split["evaluations"]

    def selected(self, context, selection_path=None):
        planned, _, members, _ = self.split(context)
        if selection_path is None:
            fit = digest_indices(members["train"], members["calibration"], self.protocol["hidden_grid"])
            selection_path = self.base / "fits" / f"{planned['direction']}-base-{fit}" / "selected.json"
        selected = read_json(selection_path)
        if selected["hidden"] != members["base"]["hidden"] or selected["mode"] != "base":
            raise ValueError(f"Unexpected hidden size or input view for {context}")
        models = {item["seed"]: item for item in selected["models"]}
        if set(models) != set(self.protocol["training_seeds"]) or len(models) != len(selected["models"]):
            raise ValueError(f"Missing or duplicated seeds for {context}")
        for model in models.values():
            checkpoint = Path(model["checkpoint"]).resolve(strict=True)
            if selection_path.parent.resolve(strict=True) not in checkpoint.parents:
                raise ValueError(f"Checkpoint outside its frozen fit directory: {checkpoint.name}")
            expected_hash = model.get("checkpoint_sha256")
            if expected_hash and sha256(checkpoint) != expected_hash:
                raise ValueError(f"Checkpoint hash mismatch: {checkpoint.name}")
        return selected, models

    def stored_maxima(self, context, seed):
        _, arm, _, _ = self.split(context)
        path = self.base / "contexts" / context / "score_arrays.npz"
        if not path.is_file():
            return {}
        with np.load(path) as stored:
            field = f"{arm}:base:{seed}"
            if field not in stored:
                return {}
            identifiers, scores = stored["index"], stored[field]
            if len(identifiers) != len(scores) or len(set(identifiers)) != len(identifiers):
                raise ValueError(f"Invalid stored score index: {context}")
            return dict(zip(identifiers.tolist(), scores.tolist()))


def replay_cpu(bundle, record, features, lengths):
    """Return trajectories for scorable rows using the archived model's inference path."""
    active = np.flatnonzero(lengths > 0)
    if not len(active):
        return {}
    device = torch.device("cpu")
    normalized = torch.as_tensor(np.asarray(features[active]), dtype=torch.float32, device=device)
    mean = torch.as_tensor(bundle["mean"], dtype=normalized.dtype, device=device)
    std = torch.as_tensor(bundle["std"], dtype=normalized.dtype, device=device)
    normalized[:, :, :3] = (normalized[:, :, :3] - mean) / std
    chosen = list(range(len(active)))
    traces = m0.neural_traces(record, normalized, lengths[active], chosen, device, BATCH_SIZE)
    return {int(index): traces[position] for position, index in enumerate(active)}


def flow_maxima(data, context, bundle, record, flow_indices, reuse_m0_scores=False):
    """Read saved maxima where available and infer only the missing candidates."""
    coord = COORDINATES[data.plan[context]["direction"]]
    indices = sorted(set(flow_indices))
    saved = data.stored_maxima(context, record["seed"]) if reuse_m0_scores else {}
    scores = {index: saved[index] for index in indices if np.isfinite(saved.get(index, np.nan))}
    needed = np.asarray([index for index in indices if index not in scores and data.lengths[index, coord] > 0],
                        dtype=np.int64)
    traces = replay_cpu(bundle, record, data.features[needed, coord], data.lengths[needed, coord])
    for position, trace in traces.items():
        value = float(np.max(trace))
        if not np.isfinite(value):
            raise ValueError(f"Nonfinite reconstructed score for {context}/{needed[position]}")
        scores[int(needed[position])] = value
    return scores, len(traces)
