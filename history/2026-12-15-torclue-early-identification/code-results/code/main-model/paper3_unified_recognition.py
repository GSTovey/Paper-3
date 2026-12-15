"""Build, save and score the registered Paper#3 readouts."""

from dataclasses import asdict

import lightgbm as lgb
import numpy as np

from paper3_a1_stage_evaluate import LGB_PARAMS, ROUNDS
from paper3_direction_a_features import build_features
from paper3_direction_a_readout import SHARED_L2, Readout, context_columns, fit_readout, fit_standardization
from paper3_direction_a_refinement_features import Matrix, assemble, blocks
from paper3_w4m_structure_events import Event


REPRESENTATIONS = ("V0", "V1", "V2+mask")
CONDITION_FIELDS = ("transport", "anchor_s")


def feature_rows(recordings, representation):
    """Encode closed outer observations from parsed, direction-aligned events."""
    rows = []
    for recording in recordings:
        events = sorted((Event(**event) for event in recording["events"]), key=lambda e: (e.time, e.frame))
        values = build_features(events, recording["duration_ns"], "", "inference")
        rows.append(values | {field: recording.get(field) for field in CONDITION_FIELDS})
    return assemble(blocks(rows, 2), representation), rows


def context_levels(training):
    levels = []
    for field in CONDITION_FIELDS:
        present = {r[field] for r in training if r[field] is not None}
        if len(present) > 1:
            levels.extend([field, value] for value in sorted(present))
    return levels


def context_from_levels(rows, levels):
    return np.asarray([[row.get(field) == value for field, value in levels] for row in rows], dtype=float)


def select_matrix(matrix, indices):
    return Matrix(matrix.x[indices], matrix.available[indices], matrix.groups)


def fit_artifact(matrix, rows, labels, weight, readout):
    levels = context_levels(rows)
    conditions = context_from_levels(rows, levels)
    if not np.array_equal(conditions, context_columns(rows, rows, "outer")[0]):
        raise ValueError("Saved condition encoding differs from the frozen observer")
    artifact = dict(readout=readout, levels=levels, groups=list(matrix.groups))
    if readout == "lightgbm":
        center, scale = fit_standardization(matrix.x, matrix.available, weight)
        design = np.column_stack(((matrix.x-center)/scale*matrix.available, conditions))
        model = lgb.train(LGB_PARAMS, lgb.Dataset(design, label=labels, weight=weight), num_boost_round=ROUNDS)
        artifact.update(center=center.tolist(), scale=scale.tolist(), booster=model.model_to_string())
    elif readout in {"logistic", "interaction"}:
        model = fit_readout(matrix.x, matrix.available, labels, weight, conditions,
                            conditional=readout=="interaction", delta_l2=SHARED_L2)
        artifact.update({k: v.tolist() if isinstance(v,np.ndarray) else v for k,v in asdict(model).items()})
    else:
        raise ValueError(f"Unregistered readout: {readout}")
    return artifact


def predictor(artifact):
    levels = artifact["levels"]
    group_order = tuple(artifact["groups"])
    if artifact["readout"] == "lightgbm":
        model = lgb.Booster(model_str=artifact["booster"])
        center, scale = (np.asarray(artifact[key]) for key in ("center","scale"))

        def score(matrix, rows):
            if matrix.groups != group_order:
                raise ValueError("Feature layout differs from the saved tree model")
            ctx = context_from_levels(rows,levels)
            x = np.column_stack(((matrix.x-center)/scale*matrix.available,ctx))
            return {"score": model.predict(x, raw_score=True, num_threads=1)}
    else:
        model = Readout(
            np.asarray(artifact["center"]), np.asarray(artifact["scale"]), float(artifact["intercept"]),
            np.asarray(artifact["context_bias"]), np.asarray(artifact["shared"]),
            np.asarray(artifact["deviations"]).reshape(len(levels),len(group_order)),
        )

        def score(matrix,rows):
            if matrix.groups != group_order:
                raise ValueError("Feature layout differs from the saved linear model")
            return model.predict(matrix.x,matrix.available,context_from_levels(rows,levels),matrix.groups)
    return score


def source_workpoint(scores, labels, weights):
    """Choose minimum source OOF BER. Ties prefer the finite cut closest to zero."""
    if (not np.isfinite(scores).all() or np.any(weights <= 0)
            or set(labels) != {0,1}):
        raise ValueError("Source workpoint requires finite, weighted two-class scores")
    sort = np.argsort(scores)
    values = scores[sort]
    unique = np.unique(values)
    midpoints = unique[:-1] + (unique[1:]-unique[:-1])/2
    candidates = np.unique(np.r_[0., unique[0], midpoints, np.nextafter(unique[-1],np.inf)])
    counts = np.searchsorted(values,candidates,side="left")
    positive = np.r_[0., np.cumsum(weights[sort]*(labels[sort]==1))]
    negative = np.r_[0., np.cumsum(weights[sort]*(labels[sort]==0))]
    ber = .5*(positive[counts]/positive[-1] + (negative[-1]-negative[counts])/negative[-1])
    best = np.flatnonzero(np.isclose(ber,ber.min(),rtol=0.,atol=1e-12))
    choice = min(best,key=lambda i:(abs(candidates[i]),candidates[i]))
    return float(candidates[choice]),float(ber[choice])


def main():
    import argparse
    import json
    from pathlib import Path
    from paper3_budgeted_transfer_data import records

    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank",required=True,type=Path)
    parser.add_argument("--model-id",required=True)
    parser.add_argument("--input",required=True,type=Path)
    parser.add_argument("--encoded",action="store_true",help="Read previously encoded closed observation records")
    args=parser.parse_args()
    saved=next((item for item in records(args.bank) if item["model_id"]==args.model_id),None)
    if saved is None:
        parser.error("Model ID is absent from the model bank")
    rows=list(records(args.input))
    if not rows:
        parser.error("Provide at least one closed observation")
    if args.encoded:
        matrix=assemble(blocks(rows,2),saved["representation"])
    else:
        matrix, rows=feature_rows(rows,saved["representation"])
    result=predictor(saved["parameters"])(matrix,rows)
    for i,s in enumerate(result["score"]):
        item=dict(model_id=args.model_id,score=float(s),decision_zero=int(s>=0.),
                  decision_source_cv=int(s>=saved["threshold_source_cv"]))
        if "contributions" in result:
            item["contributions"]={k:float(x[i]) for k,x in result["contributions"].items()}
        print(json.dumps(item,allow_nan=False))


if __name__=="__main__":
    main()
