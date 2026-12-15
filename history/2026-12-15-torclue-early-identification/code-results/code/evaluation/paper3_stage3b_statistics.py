"""Empirical work points and distribution replacements for Paper #3 Stage 3B."""

from dataclasses import dataclass

import numpy as np


ALPHA = .01
BOOTSTRAPS = 1_000
BOOTSTRAP_SEED = 42
BUDGETS = np.array(sorted({i / 1000 for i in range(1, 51)} | {.0025, .0075}))
# The rounding guard applies to floating accumulation, not to a count budget.
MASS_TOLERANCE = 32 * np.finfo(float).eps


@dataclass
class Sample:
    """One class in one population. NaN means the candidate cannot alert."""

    scores: np.ndarray
    clusters: np.ndarray
    visits: np.ndarray
    blocks: np.ndarray

    def __post_init__(self):
        if np.isinf(self.scores).any():
            raise ValueError("Scores must be finite or explicitly unscored")
        valid = np.flatnonzero(np.isfinite(self.scores))
        self.order = valid[np.argsort(-self.scores[valid], kind="stable")]
        self.ordered_scores = self.scores[self.order]

    def weights(self, draws):
        return draws[:, self.clusters]

    def prefix_mass(self, weights):
        return np.pad(np.cumsum(weights[:, self.order], axis=1), ((0, 0), (1, 0)))

    def total_by_block(self, weights, block_count):
        out = np.zeros((len(weights), block_count))
        for block in np.unique(self.blocks):
            out[:, block] = weights[:, self.blocks == block].sum(axis=1)
        return out


def work_cutoffs(negative, weights, budgets, integer_budget):
    """Boundary score of the first rejected Pure tie group. Alerts are strictly above it."""
    totals = weights.sum(axis=1)
    limit = totals[:, None] * np.asarray(budgets)[None, :]
    limit = (np.floor(limit + 1e-12) if integer_budget else
             limit + MASS_TOLERANCE * totals[:, None])
    prefix_mass = negative.prefix_mass(weights)
    cutoffs = np.full(limit.shape, -np.inf)
    for budget in range(limit.shape[1]):
        # Append a true sentinel so argmax also gives the index of the unbounded case.
        excess = prefix_mass[:, 1:] > limit[:, budget, None]
        first = np.argmax(np.pad(excess, ((0, 0), (0, 1)), constant_values=True), axis=1)
        cutoffs[:, budget] = np.append(negative.ordered_scores, -np.inf)[first]
    return cutoffs


def exceeds(positive, weights, cutoffs):
    mass = positive.prefix_mass(weights)
    indices = np.searchsorted(-positive.ordered_scores, -cutoffs, side="left")
    amounts = np.take_along_axis(mass, indices, axis=1)
    totals = weights.sum(axis=1)[:, None]
    return np.divide(amounts, totals, out=np.full(amounts.shape, np.nan), where=totals > 0)


def recall(negative, positive, neg_weights, pos_weights, budgets, integer_budget):
    cutoffs = work_cutoffs(negative, neg_weights, budgets, integer_budget)
    values = exceeds(positive, pos_weights, cutoffs)
    return np.where(neg_weights.sum(axis=1)[:, None] > 0, values, np.nan)


def effective_n(weights):
    squared = np.square(weights).sum()
    return float(weights.sum() ** 2 / squared) if squared else 0.0


def operating_points(negative, positive, neg_weights, pos_weights, budgets, integer_budget):
    """Reported points use the largest recall and then the smallest FPR, as in G2-A4."""
    n0, n1 = neg_weights.sum(), pos_weights.sum()
    if not n0 or not n1:
        return [None] * len(budgets)
    cutoffs = work_cutoffs(negative, neg_weights[None, :], budgets, integer_budget)[0]
    positive_cumulative = positive.prefix_mass(pos_weights[None, :])[0]
    results = []
    for alpha, cutoff in zip(budgets, cutoffs):
        admitted = positive.ordered_scores > cutoff
        tp_mass = positive_cumulative[int(admitted.sum())]
        last = np.searchsorted(positive_cumulative, tp_mass, side="left")
        threshold = positive.ordered_scores[last - 1] if last else np.inf
        fp_rows = negative.scores >= threshold
        tp_rows = positive.scores >= threshold
        boundary_rows = np.isfinite(negative.scores) & (negative.scores >= cutoff) & (neg_weights > 0)
        budget_rows = np.isfinite(negative.scores) & (negative.scores > cutoff) & (neg_weights > 0)
        fp_mass = neg_weights[fp_rows].sum()
        tp_mass = pos_weights[tp_rows].sum()
        if fp_mass / n0 > alpha + MASS_TOLERANCE:
            raise ArithmeticError("Selected working point exceeds the false-positive budget")
        results.append(dict(
            alpha=float(alpha), threshold=float(threshold), pure_boundary=float(cutoff),
            fp=int((fp_rows & (neg_weights > 0)).sum()), tp=int((tp_rows & (pos_weights > 0)).sum()),
            fpr=float(fp_mass / n0), tpr=float(tp_mass / n1),
            pure_n=int((neg_weights > 0).sum()), top_n=int((pos_weights > 0).sum()),
            pure_scorable=int((np.isfinite(negative.scores) & (neg_weights > 0)).sum()),
            top_scorable=int((np.isfinite(positive.scores) & (pos_weights > 0)).sum()),
            pure_effective_n=effective_n(neg_weights), top_effective_n=effective_n(pos_weights),
            pure_weight_max=float(neg_weights.max() / n0),
            budget_allows_pure_rows=int(budget_rows.sum()),
            boundary_pure_rows=int(boundary_rows.sum()),
            boundary_pure_visits=len(np.unique(negative.visits[boundary_rows])),
            boundary_pure_clusters=len(np.unique(negative.clusters[boundary_rows])),
            support="supported" if budget_rows.any() and len(np.unique(
                negative.clusters[boundary_rows])) >= 2 else "limited",
        ))
    return results


def aucs(negative, positive):
    neg, pos = negative.ordered_scores, positive.ordered_scores
    if not len(neg) or not len(pos):
        return dict(auroc=None, partial_auroc=None)
    scores = np.concatenate((neg, pos))
    is_positive = np.arange(len(scores)) >= len(neg)
    order = np.argsort(-scores, kind="stable")
    ends = np.r_[np.diff(scores[order]) != 0, True]
    tp = np.cumsum(is_positive[order])[ends]
    ranks = np.flatnonzero(ends) + 1
    fpr = np.r_[0., (ranks - tp) / len(neg)]
    tpr = np.r_[0., tp / len(pos)]
    area = float(np.trapezoid(tpr, fpr))
    stop = np.searchsorted(fpr, ALPHA, side="right")
    x = np.r_[fpr[:stop], ALPHA]
    y = np.r_[tpr[:stop], np.interp(ALPHA, fpr[stop - 1:stop + 1], tpr[stop - 1:stop + 1])]
    partial = float(np.trapezoid(y, x))
    min_area = .5 * ALPHA ** 2
    return dict(auroc=area, partial_auroc=.5 * (1 + (partial - min_area) / (ALPHA - min_area)))


def class_effects(r00, r10, r01, r11):
    pure = r10 - r00
    top = r01 - r00
    interaction = r11 - r10 - r01 + r00
    return dict(pure=pure, top=top, interaction=interaction,
                shapley_pure=pure + interaction / 2, shapley_top=top + interaction / 2)


class Mixture:
    """Two environments, two classes and common observed strata."""

    def __init__(self, reference, target):
        self.samples = (reference, target)
        self.block_count = 1 + max(int(s.blocks.max()) for pair in self.samples for s in pair)

    def weighted(self, draws):
        counts = [[s.weights(draws) for s in pair] for pair in self.samples]
        totals = [[s.total_by_block(counts[e][y], self.block_count) for y, s in enumerate(pair)]
                  for e, pair in enumerate(self.samples)]
        for composition in range(2):
            weighted = []
            for distribution, pair in enumerate(self.samples):
                current = []
                for label, sample in enumerate(pair):
                    reference = totals[composition][label]
                    available = totals[distribution][label]
                    if np.any((reference > 0) & (available == 0)):
                        raise ArithmeticError("Replacement requests an unsupported stratum")
                    ratio = np.divide(reference, available, out=np.zeros_like(reference), where=available > 0)
                    current.append(counts[distribution][label] * ratio[:, sample.blocks])
                weighted.append(current)
            yield weighted

    def evaluate(self, draws, budgets, details=False):
        populations = []
        point_details = {}
        for composition, weights in enumerate(self.weighted(draws)):
            points = []
            for pure_env, top_env in ((0, 0), (1, 0), (0, 1), (1, 1)):
                neg, pos = self.samples[pure_env][0], self.samples[top_env][1]
                neg_w, pos_w = weights[pure_env][0], weights[top_env][1]
                points.append(recall(neg, pos, neg_w, pos_w, budgets, integer_budget=False))
                if details:
                    point_details[f"c{composition}_r{pure_env}{top_env}"] = operating_points(
                        neg, pos, neg_w[0], pos_w[0], budgets, integer_budget=False)
            populations.append(points)
        c0, c1 = populations
        before, after = class_effects(*c0), class_effects(*c1)
        effects = {name: (value + after[name]) / 2 for name, value in before.items()}
        effects["composition"] = ((c1[0] - c0[0]) + (c1[3] - c0[3])) / 2
        effects["delta"] = c1[3] - c0[0]
        if not np.allclose(
            sum(effects[name] for name in ("composition", "pure", "top", "interaction")),
            effects["delta"], equal_nan=True, rtol=0, atol=2e-14
        ):
            raise ArithmeticError("The weighted decomposition does not close")
        return effects, point_details


class ScoreAnchor:
    """Common-reference scales. Transform only supported boundaries, never candidates."""

    def __init__(self, anchor_values, method):
        self.method = method
        self.nodes = []
        for values in anchor_values:
            scores, counts = np.unique(values[np.isfinite(values)], return_counts=True)
            if len(scores) < 2:
                self.nodes = []
                break
            if method == "midrank":
                mapped = (np.cumsum(counts) - counts / 2) / counts.sum()
            else:
                q25, median, q75 = np.quantile(values[np.isfinite(values)], [.25, .5, .75])
                if q75 <= q25:
                    self.nodes = []
                    break
                mapped = (scores - median) / (q75 - q25)
            if not np.all(np.diff(mapped) > 0):
                self.nodes = []
                break
            self.nodes.append((scores, mapped))

    def transfer(self, cutoffs, source, target):
        if not self.nodes:
            return np.full(cutoffs.shape, np.nan)
        sx, sy = self.nodes[source]
        tx, ty = self.nodes[target]
        coordinates = np.interp(cutoffs, sx, sy, left=np.nan, right=np.nan)
        return np.interp(coordinates, ty, tx, left=np.nan, right=np.nan)


def anchored_effects(samples, draws, budgets, anchor):
    weights = [[s.weights(draws) for s in pair] for pair in samples]
    cuts = [work_cutoffs(pair[0], weights[i][0], budgets, True) for i, pair in enumerate(samples)]
    values = []
    for p, t in ((0, 0), (1, 0), (0, 1), (1, 1)):
        cutoff = cuts[p] if p == t else anchor.transfer(cuts[p], p, t)
        current = exceeds(samples[t][1], weights[t][1], cutoff)
        valid = (weights[p][0].sum(axis=1)[:, None] > 0) & ~np.isnan(cutoff)
        values.append(np.where(valid, current, np.nan))
    effects = class_effects(*values)
    effects["delta"] = values[3] - values[0]
    return effects, tuple(values)
