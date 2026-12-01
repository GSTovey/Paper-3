"""Build additive Direction A matrices from the frozen outer feature ledger."""

from typing import NamedTuple

import numpy as np

from paper3_direction_a_features import design


# Status columns are explicit only in V1 and the matched +mask controls.
AVAILABILITY_ORDER = ("G1_up", "G1_down", "G2_up", "G2_down", "G3_up", "G3_down")
PRIMARY = {
    "V0": (),
    "V1": ("availability",),
    "V2": ("G1",),
    "V3": ("G1", "G2"),
    "V4": ("G3",),
    "V5": ("G1", "G2", "G3"),
    "V6": ("joint", "G3"),
}
VALUES = {**PRIMARY, "V3-flat": ("joint",)}
REPRESENTATIONS = {
    **VALUES,
    **{name + "+mask": ("availability", *groups)
       for name, groups in VALUES.items() if name not in {"V0", "V1"}},
}


class Matrix(NamedTuple):
    x: np.ndarray
    available: np.ndarray
    groups: tuple


def blocks(rows, bins, *, shuffle=False):
    base = Matrix(*design(rows, "stats", bins))
    structured = Matrix(*design(rows, "structured", bins, shuffle=shuffle))
    flat = Matrix(*design(rows, "flat", bins, shuffle=shuffle))
    result = {"base": base}
    for group in ("G1", "G2", "G3", "joint"):
        source = flat if group == "joint" else structured
        selected = np.asarray(source.groups) == group
        width = int(selected.sum())
        result[group] = Matrix(source.x[:, selected], source.available[:, selected], (group,) * width)
    directions = [np.split(result[group].available, 2, axis=1) for group in ("G1", "G2", "G3")]
    masks = np.column_stack([part[:, 0] for group in directions for part in group])
    result["availability"] = Matrix(masks.astype(float), np.ones_like(masks), ("availability",) * masks.shape[1])
    return result


def assemble(parts, representation):
    columns = [parts[name] for name in ("base", *REPRESENTATIONS[representation])]
    return Matrix(
        np.column_stack([item.x for item in columns]),
        np.column_stack([item.available for item in columns]),
        tuple(group for item in columns for group in item.groups),
    )
