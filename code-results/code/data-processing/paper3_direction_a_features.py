"""Direction A outer-traffic representations and matched frequency controls."""

from collections import defaultdict
from hashlib import sha256

import numpy as np

from paper3_structure_feasibility import byte_and_timing_features


# Fixed in units of the within-direction mean length.
LENGTH_EDGES = {2: (1.,), 4: (.5, 1., 1.5)}
BIN_GRIDS = (2, 4)
MIN_RELATION_EVENTS = 4
PERMUTATION_SEED = 20261201
GROUPS = ("G0", "G1", "G2", "G3")


def direction_frequencies(events, duration_ns, bins, rng):
    """Summarize one direction using only its events inside the declared span."""
    size = len(events)
    counts = np.zeros((bins, bins), dtype=int)
    shuffled = counts.copy()
    concentration = deviation = 0.
    if size:
        lengths = np.asarray([event.payload for event in events], dtype=float)
        relative_lengths = lengths / lengths.mean()
        times = np.asarray([event.time for event in events], dtype=np.int64)
        t = times * bins // duration_ns
        l = np.searchsorted(LENGTH_EDGES[bins], relative_lengths, side="right")
        np.add.at(counts, (t, l), 1)
        np.add.at(shuffled, (t, rng.permutation(l)), 1)

        by_connection = defaultdict(list)
        for i, event in enumerate(events):
            by_connection[event.connection].append(i)
        composition_available = size >= MIN_RELATION_EVENTS and len(by_connection) >= 2
        if composition_available:
            overall = counts / size
            for indices in by_connection.values():
                local = np.zeros_like(counts)
                np.add.at(local, (t[indices], l[indices]), 1)
                share = len(indices) / size
                concentration += share ** 2
                deviation += share * np.square(local / len(indices) - overall).sum()
    else:
        composition_available = False

    joint = counts / max(size, 1)
    p_time, p_length = joint.sum(axis=1), joint.sum(axis=0)
    independent = np.outer(p_time, p_length)
    shuffled_joint = shuffled / max(size, 1)
    if not (np.array_equal(counts.sum(axis=0), shuffled.sum(axis=0))
            and np.array_equal(counts.sum(axis=1), shuffled.sum(axis=1))):
        raise ValueError("Permutation altered the direction marginals")
    return dict(
        events=size, marginal=p_time.tolist() + p_length.tolist(),
        joint=joint.ravel().tolist(), residual=(joint - independent).ravel().tolist(),
        shuffled_residual=(shuffled_joint - independent).ravel().tolist(),
        composition=[float(concentration), float(deviation)],
        association_available=size >= MIN_RELATION_EVENTS,
        composition_available=composition_available,
    )


def build_features(events, duration_ns, capture_sha, phase):
    """Return the existing 13 statistics plus G0–G3 and fixed-shuffle controls."""
    if duration_ns <= 0 or any(event.direction not in (0, 1) or event.payload <= 0
                               or not 0 <= event.time < duration_ns for event in events):
        raise ValueError("An event lies outside the supported outer observation")
    directions = [[event for event in events if event.direction == d] for d in (0, 1)]
    payload = [sum(event.payload for event in direction) for direction in directions]
    counts = [*payload, *(len(direction) for direction in directions),
              len({event.connection for event in events})]
    stats = byte_and_timing_features(events)["timing"]
    if not np.allclose(np.log1p(counts), stats[:5], rtol=0, atol=1e-12):
        raise ValueError("Structured and historical measurements disagree")
    representations = {}
    for bins in BIN_GRIDS:
        summaries = []
        for d, direction in enumerate(directions):
            description = f"{PERMUTATION_SEED}/{capture_sha}/{phase}/{d}/{bins}"
            seed = int.from_bytes(sha256(description.encode()).digest()[:8], "big")
            summaries.append(direction_frequencies(direction, duration_ns, bins, np.random.default_rng(seed)))
        representations[str(bins)] = summaries
    return dict(stats=stats.tolist(), counts=counts, representations=representations,
                duration_s=duration_ns / 1e9)


def design(rows, kind, bins, *, dropped=(), shuffle=False):
    """Produce a matrix, per-feature availability, and a group for each column."""
    if kind in {"stats", "scale"}:
        width = 13 if kind == "stats" else 4
        x = np.asarray([row["stats"][:width] for row in rows])
        groups = ["G0"] * min(5, width) + ["classic_length"] * (4 if width == 13 else 0)
        groups += ["classic_gap"] * (4 if width == 13 else 0)
        return x, np.ones(x.shape, dtype=bool), tuple(groups)
    if kind not in {"structured", "flat"}:
        raise ValueError(f"Unknown representation {kind}")

    widths = {"G0": 5, "G1": 4 * bins, "G2": 2 * bins ** 2, "G3": 4,
              "joint": 2 * bins ** 2}
    keys = ("G0", "joint", "G3") if kind == "flat" else GROUPS
    groups = tuple(group for group in keys if group not in dropped for _ in range(widths[group]))
    values, masks = [], []
    for row in rows:
        x = {"G0": row["stats"][:5]}
        m = {"G0": [True] * 5}
        for group in keys[1:]:
            x[group], m[group] = [], []
        for direction in row["representations"][str(bins)]:
            n = direction["events"]
            marginal = direction["marginal"]
            association = direction["association_available"]
            residual = direction["shuffled_residual" if shuffle else "residual"]
            if kind == "flat":
                # Match the structured model's information when the residual is masked.
                independent = np.outer(marginal[:bins], marginal[bins:]).ravel()
                joint = independent + residual if association else independent
                x["joint"].extend(joint)
                m["joint"].extend([n > 0] * (bins ** 2))
            else:
                x["G1"].extend(marginal)
                m["G1"].extend([n > 0] * (2 * bins))
                x["G2"].extend(residual)
                m["G2"].extend([association] * (bins ** 2))
            x["G3"].extend(direction["composition"])
            m["G3"].extend([direction["composition_available"]] * 2)
        values.append([v for group in keys if group not in dropped for v in x[group]])
        masks.append([v for group in keys if group not in dropped for v in m[group]])
    return np.asarray(values, dtype=float), np.asarray(masks, dtype=bool), groups
