"""Run the NestTor PAST encoder with a window-level HGB readout."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path

import numpy as np
from scapy.all import RawPcapReader
from scipy.special import logit

from common import Packet, past_features
from run_confirmatory_classic_fsnet import hgb
from run_residual_hgb_probe import balanced_group_weights

from paper3_a1_stage_data import NS, cohort, window_payload
from paper3_budgeted_transfer_data import frozen_sites, records, write_json
from paper3_carrier_stage1_audit import registered_site_lookup
from paper3_direction_a_data import POSITIONS, authorized_recording, read_a1
from paper3_direction_a_features import build_features
from paper3_w4m_structure_events import file_digest


def frame_sizes(pcap, accepted):
    lengths = {}
    last = max(accepted)
    with closing(RawPcapReader(str(pcap))) as source:
        for number, (_, metadata) in enumerate(source, 1):
            if number in accepted:
                lengths[number] = metadata.wirelen
            if number == last:
                break
    if set(lengths) != accepted:
        raise ValueError("A registered outer packet is missing")
    return lengths


def encode_visit(root, approved, archive, rows, register, folds, features):
    outer, transport, digest, receipt, _ = authorized_recording(
        root, "W4m", approved, register, folds, archive,
    )
    initial = outer[0][0].time
    views = []
    frames = set()
    for index, row in rows:
        phase = row["phase"]
        start = initial + POSITIONS[phase] * NS
        events = window_payload(outer, start, start + 10 * NS)
        rebuilt = build_features(events, 10 * NS, digest, phase)
        if ((transport, digest, receipt) != ("tcp", row["sha256"], row["capture_receipt_sha256"])
                or rebuilt["counts"] != row["counts"]
                or not np.allclose(rebuilt["stats"], row["stats"], rtol=0, atol=1e-10)):
            raise ValueError("NestTor uses a different outer capture or window")
        frames.update(event.frame for event in events)
        views.append((index, events))
    lengths = frame_sizes(Path(approved["raw_directory"]) / "client_outer.pcap", frames)
    flags = {packet.frame: packet.flags for packet, _, _ in outer if packet.frame in frames}
    result = []
    for index, events in views:
        flows = defaultdict(list)
        for event in events:
            source, dest = ("192.0.2.1", "192.0.2.2") if event.direction == 0 else ("192.0.2.2", "192.0.2.1")
            flows[event.connection].append(Packet(
                event.time / NS, source, 1, dest, 1, event.payload, lengths[event.frame], flags[event.frame],
            ))
        vectors = []
        for packets in flows.values():
            flow, _ = past_features(packets)
            vectors.append([flow[column] for column in features])
        result.append((index, np.asarray(vectors, dtype=float).mean(axis=0)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("window_audit", type=Path)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    roster = args.run / "input/windows.jsonl.gz"
    coverage = json.loads((args.run / "input/coverage.json").read_text())
    if file_digest(roster) != coverage["window_sha256"]:
        raise ValueError("NestTor roster differs from the primary comparison")
    rows = list(records(roster))
    metas = json.loads(args.metadata.read_text())
    register = registered_site_lookup(args.root)
    folds, _ = frozen_sites(args.root, register)
    allow = {row["attempt_id"]: row for row in cohort(args.root)}
    archived = read_a1(args.window_audit)
    by_visit = defaultdict(list)
    for index, row in enumerate(rows):
        by_visit[row["attempt"]].append((index, row))

    def encode(item):
        attempt, group = item
        return encode_visit(
            args.root, allow[attempt], archived[attempt], group, register, folds, metas["features"],
        )

    matrix = np.empty((len(rows), len(metas["features"])), dtype=float)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for count, results in enumerate(pool.map(encode, sorted(by_visit.items())), 1):
            for index, values in results:
                matrix[index] = values
            if count % 100 == 0:
                print(f"NestTor PAST: {count}/{len(by_visit)} visits", flush=True)
    if not np.isfinite(matrix).all():
        raise ValueError("The window-averaged PAST representation is invalid")

    out = args.run / "nesttor"
    out.mkdir(exist_ok=False)
    row_folds = np.asarray([row["fold"] for row in rows])
    sites = np.asarray([row["site"] for row in rows])
    source = np.asarray([row["phase"] == "E" for row in rows])
    labels = np.asarray([int(row["condition"] == "top") for row in rows])
    groups = np.asarray([f"{row['carrier']}:{label}" for row, label in zip(rows, labels)])
    for fold in range(5):
        valid_fold = (fold + 1) % 5
        fit = np.flatnonzero(source & (row_folds != fold) & (row_folds != valid_fold))
        valid = np.flatnonzero(source & (row_folds == valid_fold))
        target = np.flatnonzero(row_folds == fold)
        if set(sites[fit]) & set(sites[valid]) or set(sites[fit]) & set(sites[target]):
            raise ValueError("NestTor training crosses site roles")
        model = hgb(metas)
        model.fit(matrix[fit], labels[fit], sample_weight=balanced_group_weights(groups[fit]))

        def score(index):
            return logit(np.clip(model.predict_proba(matrix[index])[:, 1], 1e-7, 1 - 1e-7))

        with (out / f"fold-{fold}.npz").open("xb") as handle:
            np.savez(handle, validation_ids=valid, target_ids=target,
                     validation_scores=score(valid), target_scores=score(target))
        print(f"NestTor scored fold {fold}", flush=True)
    write_json(out / "receipt.json", dict(
        source="released 99-feature PAST view, original v8 HGB settings",
        estimator_parameters=metas["parameters"], pooling="mean feature vectors over window flows",
        observations=len(rows), window_sha256=coverage["window_sha256"],
        checkpoint_config_sha256=file_digest(args.metadata),
    ))


if __name__ == "__main__":
    main()
