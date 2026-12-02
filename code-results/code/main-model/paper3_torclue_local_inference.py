"""Score a closed local observation using a fitted TorClue artifact."""

import argparse
import json
from pathlib import Path

import numpy as np

from paper3_budgeted_transfer_data import records
from paper3_comparison_methods import TORCLUE_SOURCE_GROUP, TORCLUE_VARIANT
from paper3_direction_a_features import build_features
from paper3_direction_a_refinement_features import assemble, blocks
from paper3_torclue_local_evaluate import local_matrix
from paper3_torclue_local_observations import gap_features
from paper3_unified_recognition import predictor
from paper3_w4m_structure_events import Event


def local_features(events, duration_ns, transport, representation):
    row = dict(build_features(events, duration_ns, "", "local"), transport=transport, anchor_s=None)
    if representation != "raw":
        row.update(gap_features(events, duration_ns))
    raw = assemble(blocks([row], 2), "V2+mask")
    return local_matrix(raw, [row], representation), [row]


def score_observation(record, model, predict):
    duration = record["duration_ns"]
    transport = record["transport"]
    if type(duration) is not int or duration <= 0 or transport not in {"tcp", "udp"}:
        raise ValueError("Supply a positive observed duration in nanoseconds and an observed transport")
    events = sorted((Event(**e) for e in record["events"]), key=lambda event: (event.time, event.frame))
    if not events:
        return dict(scorable=False, reason="no_new_payload")
    matrix, rows = local_features(events, duration, transport, model["representation"])
    score = float(predict(matrix, rows)["score"][0])
    if not np.isfinite(score):
        raise ValueError("The local observation produced a nonfinite score")
    return dict(scorable=True, score=score, prediction=int(score >= model["threshold"]),
                threshold=model["threshold"], observed_seconds=duration / 1_000_000_000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--train-group", default=TORCLUE_SOURCE_GROUP)
    parser.add_argument("--variant", default=TORCLUE_VARIANT)
    parser.add_argument("--fold", type=int, choices=range(5), required=True)
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    chosen = [m for m in records(args.models) if (m["train_group"], m["method"], m["fold"])
              == (args.train_group, args.variant, args.fold)]
    if len(chosen) != 1:
        parser.error("Select exactly one model by training group, variant and fold")
    model = chosen[0]
    predict = predictor(model["parameters"])
    for record in records(args.input):
        print(json.dumps(score_observation(record, model, predict), allow_nan=False))


if __name__ == "__main__":
    main()
