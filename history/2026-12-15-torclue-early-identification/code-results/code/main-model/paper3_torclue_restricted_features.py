"""Bounded condition-free behavior coordinates and explicit eligibility."""

from fractions import Fraction
from math import log, log1p


BINS = 8
MAIN = {
    "R1a": ("byte_share",),
    "R1b": ("mean_share",),
    "R2": ("up_span", "down_span"),
    "R3": ("gap_contrast",),
    "R4": ("mean_share", "up_span", "down_span", "gap_contrast"),
    "R1b-matched-R4": ("mean_share",),
}
DIAGNOSTIC = {
    "R1a-exact": ("exact_byte_share",),
    "R1b-exact": ("exact_mean_logratio",),
    "R1c": ("byte_share", "mean_share"),
    "R1c-exact": ("exact_byte_share", "exact_mean_logratio"),
    "S": ("up_visible", "down_visible", "up_repeated", "down_repeated", "timing_visible"),
}
LOCAL = {
    "L0": ("whole_mean_share",),
    "L1": ("first_mean_share",),
    "L2": ("second_mean_share",),
    "L3": ("first_mean_share", "second_mean_share"),
    "L4": ("pooled_mean_share", "local_spread"),
    "S-local": ("whole_visible", "first_visible", "second_visible"),
}
PERTURBATIONS = {
    "quantize32": lambda n: max(1, 32 * ((n + 16) // 32)),
    "quantize128": lambda n: max(1, 128 * ((n + 64) // 128)),
    "scale075": lambda n: max(1, round(Fraction(3 * n, 4))),
    "offset32": lambda n: n + 32,
}


def bounded(numerator, denominator):
    if not 0 <= numerator <= denominator or denominator <= 0:
        raise ValueError("A relative statistic lies outside its support")
    return int(min(BINS - 1, (BINS * numerator) // denominator))


def twice_median(samples):
    ordered = sorted(samples)
    n = len(ordered)
    return ordered[n // 2] + ordered[(n - 1) // 2]


def describe_events(events):
    """Compute primitive results. Auxiliary fields stay outside the model matrix."""
    sizes = ([], [])
    same, switch = [], []
    previous = None
    for event in events:
        if event.direction not in (0, 1) or event.payload <= 0:
            raise ValueError("Only positive payload events with an assigned direction are admissible")
        sizes[event.direction].append(event.payload)
        if previous is not None:
            gap = event.time - previous.time
            if gap < 0:
                raise ValueError("Payload events must be in capture order")
            if gap > 0:
                (same if event.direction == previous.direction else switch).append(gap)
        previous = event
    nu, nd = map(len, sizes)
    up, down = map(sum, sizes)
    both, timing = bool(nu and nd), bool(same and switch)
    v = dict(up_visible=int(nu > 0), down_visible=int(nd > 0), up_repeated=int(nu >= 2),
             down_repeated=int(nd >= 2), timing_visible=int(timing),
             byte_share=None, mean_share=None, up_span=None, down_span=None, gap_contrast=None,
             exact_byte_share=None, exact_mean_logratio=None)
    if both:
        up_cross, down_cross = up * nd, down * nu
        v.update(byte_share=bounded(up, up + down), mean_share=bounded(up_cross, up_cross + down_cross),
                 exact_byte_share=float(up / (up + down)), exact_mean_logratio=log(up_cross / down_cross))
    for group, key in zip(sizes, ("up_span", "down_span"), strict=True):
        if len(group) >= 2:
            high, low = max(group), min(group)
            v[key] = bounded(high - low, high + low)
    if timing:
        gap_a, gap_b = twice_median(switch), twice_median(same)
        v["gap_contrast"] = bounded(gap_a, gap_a + gap_b)
    return v, (up, down, nu, nd)


def local_coordinates(whole, early, late):
    a, b = early["mean_share"], late["mean_share"]
    return dict(whole_mean_share=whole["mean_share"], first_mean_share=a, second_mean_share=b,
                pooled_mean_share=(a + b) / 2 if a is not None and b is not None else None,
                local_spread=abs(a - b) if a is not None and b is not None else None,
                whole_visible=int(whole["mean_share"] is not None), first_visible=int(a is not None),
                second_visible=int(b is not None))


def ratio_audit(values, counts):
    """Return the exact identity error and what two coarse bins alone imply."""
    a, b = values["byte_share"], values["mean_share"]
    if a is None:
        return None
    up, down = counts[2:4]
    truth = log(up / down)
    p = values["exact_byte_share"]
    logit = log(p) - log1p(-p)
    err = abs((logit - values["exact_mean_logratio"]) - truth)

    def odds(index):
        if index == 0:
            return float("-inf")
        if index == BINS:
            return float("inf")
        return log(index / (BINS - index))

    lower, upper = odds(a) - odds(b + 1), odds(a + 1) - odds(b)
    assert lower - 1e-12 <= truth <= upper + 1e-12
    return dict(exact_error=err, finite_interval=all(abs(x) != float("inf") for x in (lower, upper)),
                interval_logwidth=upper - lower if lower != float("-inf") and upper != float("inf") else None,
                strict_ratio_direction=int(lower > 0 or upper < 0))


def verify_invariance(events):
    original, _ = describe_events(events)
    renamed = {key: f"{i}-renumbered" for i, key in enumerate(dict.fromkeys(e.connection for e in events))}
    changed = {
        "connection_renumber": [e._replace(connection=renamed[e.connection]) for e in events],
        "common_length_scale": [e._replace(payload=Fraction(3 * e.payload, 4)) for e in events],
        "common_time_scale": [e._replace(time=5 * e.time) for e in events],
        "time_translation": [e._replace(time=e.time + 123456789) for e in events],
    }
    for name, items in changed.items():
        current, _ = describe_events(items)
        if original != current:
            raise ValueError(f"Restricted event representation violated {name}")
    return tuple(changed)
