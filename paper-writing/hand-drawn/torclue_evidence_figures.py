"""Draw the TorClue framework and plot two archived W4m visit prefixes."""

import argparse
from itertools import groupby
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Rectangle

HERE = Path(__file__).resolve().parent
PLOTS = HERE.parent / "figures-drawing"
sys.path.insert(0, str(PLOTS))

from torclue_plot_style import (
    COLUMN, TEXT, CLASS_COLORS, INK, METHODS, MUTED, OTHER_CONNECTION,
    configure, panel_tag, save,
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


def construction():
    example = json.loads((PLOTS / "torclue-matched-example.json").read_text(encoding="utf-8"))
    time_scale = 1_000_000_000
    assert example["budget_ns"] == 2 * time_scale
    assert [visit["label"] for visit in example["visits"]] == ["top", "pure"]
    figure = plt.figure(figsize=(COLUMN, 3.32))
    axes = [figure.add_axes((.173, bottom, .798, .174)) for bottom in (.62, .218)]

    for axis, tag, name, visit in zip(axes, "ab", ("ToP", "Pure Proxy"), example["visits"]):
        events = [(i, time, length, bool(selected))
                  for i, (time, length, selected) in enumerate(visit["events"], 1)]
        times = [time for _, time, _, _ in events]
        assert times == sorted(times) and all(0 <= time < example["budget_ns"] for time in times)
        selected = [(i, time, length) for i, time, length, on_connection in events if on_connection]
        runs = [list(run) for _, run in groupby(selected, key=lambda event: event[2] > 0)]
        assert len(runs) >= 6
        start_times = [runs[i][0][1] for i in (1, 3)]
        confirm_times = [runs[i][0][1] for i in (3, 5)]
        assert start_times == visit["unit_start_ns"] and confirm_times == visit["confirmed_ns"]

        color = CLASS_COLORS[visit["label"]]
        axis.axvspan(runs[0][0][0] - .5, runs[0][-1][0] + .5,
                     facecolor="#ecebef", edgecolor="#b1aeb7", hatch="///", lw=.5, zorder=.2)
        for unit, (first, last), tint in zip(("1", "2"), ((1, 2), (3, 4)), ("#f0eaf6", "#e4daed")):
            left, right = runs[first][0][0] - .5, runs[last][-1][0] + .5
            axis.axvspan(left, right, facecolor=tint, edgecolor="#b4a0c8", lw=.63, zorder=.2)
            axis.text((left + right) / 2, 1.23, f"$U_{unit}$", transform=axis.get_xaxis_transform(),
                      ha="center", va="bottom", fontsize=8.5, color=INK)
        for run_index, run in enumerate(runs[:6], 1):
            first, last = run[0][0], run[-1][0]
            if 1 < run_index < 6:
                axis.axvline(first - .5, color="#bdb6c5", lw=.55, zorder=.4)
            axis.text((first + last) / 2, 1.01, f"$b_{run_index}$", transform=axis.get_xaxis_transform(),
                      ha="center", va="bottom", fontsize=8)
        for run in (runs[3], runs[5]):
            event_index = run[0][0]
            axis.axvline(event_index, color=INK, lw=.64, ls=":", zorder=.8)
            axis.plot(event_index, 1.269, marker="D", ms=2.8, color=INK, ls="none",
                      transform=axis.get_xaxis_transform(), clip_on=False)
        for on_connection, tint in ((True, color), (False, OTHER_CONNECTION)):
            points = [(i, length) for i, _, length, selected_flag in events if selected_flag == on_connection]
            if points:
                indices, lengths = zip(*points)
                axis.bar(indices, lengths, width=.68, color=tint,
                         ec="#665e70" if on_connection else "#625f69", lw=.42,
                         hatch="" if on_connection else "//", zorder=2.4)
        axis.axhline(0, color=MUTED, lw=.68, zorder=2.7)
        n = len(events)
        axis.set(xlim=(.47, n + .53), xticks=(1, *range(5, n, 5), n),
                 ylim=(-1525, 1525), yticks=(-1000, 0, 1000))
        axis.tick_params(axis="x", pad=1.9)
        panel_tag(axis, tag, name, y=1.455)
        u1, u2 = visit["unit_bins"]
        caption = rf"DLCs  $z_G={visit['global_bin']}$, $(z(U_1),z(U_2))=({u1},{u2})$"
        axis.text(1, 1.455, caption, transform=axis.transAxes, ha="right", va="bottom", fontsize=8.1)
        first, second = [time / time_scale for time in confirm_times]
        axis.text(.5, -.37, f"Confirmations (s)   {first:.6f}, {second:.6f}",
                  transform=axis.transAxes, ha="center", va="top", fontsize=8)

    figure.supylabel("New payload (B)", x=.013, y=.547, fontsize=9)
    figure.supxlabel("Event index", x=.573, y=.049, fontsize=9)
    handles = [
        Rectangle((0, 0), 1, 1, fc=CLASS_COLORS["top"], ec="#665e70", lw=.55, label="Selected"),
        Rectangle((0, 0), 1, 1, fc=OTHER_CONNECTION, ec="#625f69", lw=.55,
                  hatch="//", label="Other connections"),
        Line2D([], [], color=INK, marker="D", ms=3.05, ls="none", label="Confirmation"),
    ]
    figure.legend(handles=handles, loc="upper center", bbox_to_anchor=(.555, .996),
                  ncol=3, handlelength=.9, columnspacing=.62, handletextpad=.39)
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
