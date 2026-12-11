"""Draw the TorClue framework and explain exchange construction."""

import argparse
from itertools import groupby
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle

HERE = Path(__file__).resolve().parent
PLOTS = HERE.parent / "figures-drawing"
sys.path.insert(0, str(PLOTS))

from torclue_plot_style import (
    COLUMN, TEXT, CLASS_COLORS, GRID, INK, METHODS, MUTED,
    configure, save,
)


def box(axis, bounds, fill, edge=MUTED):
    axis.add_patch(Rectangle(bounds[:2], *bounds[2:], fc=fill, ec=edge, lw=.72))


def label(axis, x, y, text, *, size=8.5, color=INK, bold=False):
    axis.text(x, y, text, fontsize=size, color=color, weight="bold" if bold else "normal",
              va="center", linespacing=1.1)


def arrow(axis, start, end, color=MUTED):
    axis.add_patch(FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=7,
                                  lw=.85, color=color, shrinkA=0, shrinkB=0))


def pipeline():
    height = 1.81
    figure = plt.figure(figsize=(TEXT, height))
    axis = figure.add_axes((0, 0, 1, 1), xlim=(0, TEXT), ylim=(0, height))
    axis.set_axis_off()
    global_color = METHODS["R1b-frozen"][1]
    local_color = METHODS["two-units-minimum"][1]
    joint_color = METHODS["TorClue-basic"][1]
    confirmation = METHODS["TorClue-confirmed"][1]

    box(axis, (.055, .16, 1.62, 1.45), "#f3f5f6")
    label(axis, .17, 1.45, "Outer payload events", size=10, bold=True)
    label(axis, .17, 1.23, "Timed from the client SYN")
    arrow(axis, (.18, .98), (1.52, .98))
    for x, displacement in ((.30, .08), (.46, -.12), (.64, .12), (.83, -.07),
                            (1.02, -.08), (1.19, .15), (1.35, -.10)):
        axis.plot((x, x), (.98, .98 + displacement), color=MUTED, lw=1.35)
    label(axis, .17, .66, "Shared directional statistic")
    label(axis, .17, .42, r"$z(S)=Q(p(S))$", size=10.4)

    box(axis, (1.98, .96, 2.25, .65), "#eef5f4", global_color)
    box(axis, (1.98, .16, 2.25, .65), "#f9f2e9", local_color)
    label(axis, 2.10, 1.47, "TorClue-Global", size=10, color=global_color, bold=True)
    label(axis, 2.10, 1.28, r"Entire visit prefix $[0,T)$")
    axis.add_patch(Rectangle((2.10, 1.04), 1.70, .08, fc=global_color, ec="none", alpha=.24))
    axis.vlines((2.10, 3.80), 1.015, 1.145, color=global_color, lw=.7)
    label(axis, 3.90, 1.08, r"$T$", color=global_color)
    label(axis, 2.10, .67, "TorClue-Local", size=10, color=local_color, bold=True)
    label(axis, 2.10, .48, "Minimum bin on one connection")
    axis.hlines(.28, 2.10, 2.35, color=local_color, lw=.65)
    for start, end, unit in ((2.35, 2.90, r"$U_1$"), (2.90, 3.45, r"$U_2$")):
        axis.add_patch(Rectangle((start, .21), end - start, .14,
                                 fc="#f0e0cc", ec=local_color, lw=.55))
        axis.text((start + end) / 2, .28, unit, ha="center", va="center",
                  color=local_color, fontsize=8)
        axis.plot(end, .28, marker="D", ms=2.8, color=local_color, zorder=4)
    label(axis, 3.53, .28, r"$\tau_L$", size=8, color=local_color)

    axis.plot((1.675, 1.81, 1.81), (.88, .88, 1.27), color=MUTED, lw=.85)
    axis.plot((1.81, 1.81), (.88, .48), color=MUTED, lw=.85)
    arrow(axis, (1.81, 1.27), (1.98, 1.27), global_color)
    arrow(axis, (1.81, .48), (1.98, .48), local_color)
    arrow(axis, (4.23, 1.27), (4.55, 1.27), global_color)
    arrow(axis, (4.23, .48), (4.55, .48), local_color)

    box(axis, (4.55, .16, 2.55, 1.45), "#f5f7f9", joint_color)
    label(axis, 4.68, 1.47, "TorClue", size=10, color=joint_color, bold=True)
    label(axis, 4.68, 1.24, r"At $T$, return $G_T$ or stay unresolved")
    arrow(axis, (4.72, .80), (4.72, 1.10))
    label(axis, 4.83, .96, "No early exit", size=8, color=MUTED)
    label(axis, 4.68, .67, r"Early ToP at $\tau_L$ if $z_L=0$ by $T$")
    label(axis, 4.68, .39, r"TorClue-Confirm also requires $G^*(\tau_L)=1$",
          color=confirmation, size=8.2)
    return figure


def directional_length_code(events):
    """Evaluate the DLC with integer arithmetic on signed payload lengths."""
    uplink = [length for _, length, _ in events if length > 0]
    downlink = [-length for _, length, _ in events if length < 0]
    assert uplink and downlink
    weighted_up = sum(uplink) * len(downlink)
    weighted_down = sum(downlink) * len(uplink)
    return min(7, (8 * weighted_up) // (weighted_up + weighted_down))


def verify_visit(visit, budget_ns):
    events = visit["events"]
    times = [time for time, _, _ in events]
    assert times == sorted(times) and all(0 <= time < budget_ns for time in times)
    assert all(length and selected in (0, 1) for _, length, selected in events)
    chosen = [event for event in events if event[2]]
    runs = [list(run) for _, run in groupby(chosen, key=lambda event: event[1] > 0)]
    assert len(runs) >= 6
    assert [runs[i][0][0] for i in (1, 3)] == visit["unit_start_ns"]
    assert [runs[i][0][0] for i in (3, 5)] == visit["confirmed_ns"]
    exchanges = (runs[1] + runs[2], runs[3] + runs[4])
    prefix_code = directional_length_code(events)
    exchange_codes = [directional_length_code(exchange) for exchange in exchanges]
    assert prefix_code == visit["global_bin"] and exchange_codes == visit["unit_bins"]
    return runs, prefix_code, exchange_codes


def construction():
    example = json.loads((PLOTS / "torclue-matched-example.json").read_text(encoding="utf-8"))
    assert example["budget_ns"] == 2_000_000_000
    assert [visit["label"] for visit in example["visits"]] == ["top", "pure"]
    top, pure = [verify_visit(visit, example["budget_ns"]) for visit in example["visits"]]
    figure = plt.figure(figsize=(COLUMN, 2.36))
    axis = figure.add_axes((.034, .045, .932, .92), xlim=(0, 1), ylim=(0, 1))
    axis.set_axis_off()
    tint = CLASS_COLORS["top"]

    # Equal markers show the direction and order of the selected events.
    displayed_runs = top[0][:6]
    spacing = .5
    distance = (sum(map(len, displayed_runs)) - 1) + spacing * (len(displayed_runs) - 1)
    step = .738 / distance
    run_start = .233
    run_bounds = []
    for name, y in (("Uplink", .725), ("Downlink", .583)):
        label(axis, 0, y, name, size=8.2)
        axis.hlines(y, .183, .986, color=GRID, lw=.55)
    label(axis, 0, .971, "ToP schematic", size=8.2, bold=True)

    for index, run in enumerate(displayed_runs):
        positions = [run_start + j * step for j in range(len(run))]
        run_bounds.append((positions[0], positions[-1]))
        color = "#a29eab" if index == 0 else tint
        y = .725 if run[0][1] > 0 else .583
        axis.text((positions[0] + positions[-1]) / 2, .817, rf"$b_{index + 1}$",
                  ha="center", va="center", fontsize=8.3, color=INK)
        for event_index, x in enumerate(positions):
            confirmation = index in (3, 5) and event_index == 0
            axis.plot(x, y, marker="D" if confirmation else "s", ms=4.2,
                      mew=.75, mec=color, mfc="white" if confirmation else color, ls="none")
        run_start = positions[-1] + (1 + spacing) * step

    axis.text(run_bounds[0][0] - .02, .902, "Skipped", ha="center", va="center",
              fontsize=8, color=MUTED)
    for left_run, right_run, name in ((1, 2, r"$U_1$"), (3, 4, r"$U_2$")):
        left = run_bounds[left_run][0] - .016
        right = run_bounds[right_run][-1] + .016
        axis.plot((left, left, right, right), (.863, .895, .895, .863),
                  color=tint, lw=.82)
        axis.text((left + right) / 2, .951, name, ha="center", va="center",
                  fontsize=9, color=tint)

    arrow(axis, (.033, .463), (.138, .463))
    label(axis, .161, .463, "Event order", size=8.2)
    axis.plot(.579, .463, marker="D", ms=4.2, mew=.75, mec=tint, mfc="white", ls="none")
    label(axis, .613, .463, "Confirmation", size=8.2)

    columns = (.319, .591, .883)
    axis.hlines((.365, .208), 0, 1, color=GRID, lw=.75)
    for x, title, scope in zip(columns,
                               ("Prefix DLC", "Exchange DLCs", "Minimum DLC"),
                               ("All connections", r"$U_1$ and $U_2$", r"$\min$ of the two")):
        axis.text(x, .314, title, ha="center", va="center", fontsize=8.4, weight="bold")
        axis.text(x, .25, scope, ha="center", va="center", fontsize=7.8, color=MUTED)
    for y, name, (_, prefix, exchanges), color in zip(
        (.136, .049), ("ToP", "Pure Proxy"), (top, pure), (tint, INK),
    ):
        label(axis, .008, y, name, size=8.4, color=color, bold=True)
        values = (str(prefix), f"({exchanges[0]}, {exchanges[1]})", str(min(exchanges)))
        for x, value in zip(columns, values):
            axis.text(x, y, value, ha="center", va="center", fontsize=8.6, color=color)
    return figure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    parser.add_argument("--check-layout", action="store_true")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for make, filename in ((pipeline, "torclue-pipeline.pdf"),
                           (construction, "torclue-evidence-construction.pdf")):
        configure(results=make is construction)
        figure = make()
        save(figure, args.output_dir / filename, check_layout=args.check_layout and make is construction)
        plt.close(figure)


if __name__ == "__main__":
    main()
