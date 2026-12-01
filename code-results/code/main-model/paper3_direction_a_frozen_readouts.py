"""Use the already registered logistic and tree readouts without retuning."""

import lightgbm as lgb
import numpy as np

from paper3_a1_stage_evaluate import LGB_PARAMS, ROUNDS
from paper3_direction_a_readout import SHARED_L2, fit_readout, fit_standardization


def fit_frozen(training, labels, weights, context, head):
    if head == "lightgbm":
        center, scale = fit_standardization(training.x, training.available, weights)

        def inputs(matrix, conditions):
            z = (matrix.x - center) / scale * matrix.available
            return np.column_stack((z, conditions))

        model = lgb.train(LGB_PARAMS, lgb.Dataset(inputs(training, context), label=labels, weight=weights),
                          num_boost_round=ROUNDS)

        def scores(matrix, conditions):
            return model.predict(inputs(matrix, conditions), raw_score=True, num_threads=1)

        trees = model.dump_model()["tree_info"]
        leaves = sum(tree["num_leaves"] for tree in trees)
        size = dict(trees=len(trees), leaves=leaves, internal_nodes=leaves-len(trees),
                    coefficients=None, scaler_values=len(center)+len(scale),
                    representation_columns=training.x.shape[1], context_columns=context.shape[1])
    elif head in {"logistic", "interaction"}:
        model = fit_readout(training.x, training.available, labels, weights, context,
                            conditional=head == "interaction", delta_l2=SHARED_L2)

        def scores(matrix, conditions):
            return model.predict(matrix.x, matrix.available, conditions, matrix.groups)["score"]

        # The shared implementation stores a zero interaction matrix for a shared head.
        interaction_terms = model.deviations.size if head == "interaction" else 0
        size = dict(
            trees=None, leaves=None, internal_nodes=None,
            coefficients=1+model.shared.size+model.context_bias.size+interaction_terms,
            scaler_values=model.center.size+model.scale.size, representation_columns=training.x.shape[1],
            context_columns=context.shape[1],
        )
    else:
        raise ValueError(f"Unknown frozen readout {head}")
    return scores, size
