"""Draw the TorClue framework and plot two archived W4m visit prefixes."""

import argparse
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
    COLUMN, TEXT, CLASS_COLORS, GRID, INK, METHODS, MUTED, OTHER_CONNECTION,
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


def payload_stems(axis, visit):
    color = CLASS_COLORS[visit["label"]]
    for selected, tint in ((False, OTHER_CONNECTION), (True, color)):
        events = [(time / 1_000_000_000, length) for time, length, locked in visit["events"]
                  if bool(locked) == selected]
        if events:
            times, lengths = zip(*events)
            axis.vlines(times, 0, lengths, color=tint, lw=.94 if selected else 1.02,
                        zorder=3 if selected else 2)
            if not selected:
                axis.plot(times, lengths, marker="o", ms=2.35, mfc="white", mec=tint,
                          ls="none", mew=.7, zorder=4)
    axis.axhline(0, color=GRID, lw=.72, zorder=0)
    axis.set(ylim=(-1525, 1525), yticks=(-1000, 0, 1000))


def construction():
    example = json.loads((PLOTS / "torclue-matched-example.json").read_text(encoding="utf-8"))
    time_scale = 1_000_000_000
    assert example["budget_ns"] == 2 * time_scale
    assert [visit["label"] for visit in example["visits"]] == ["top", "pure"]
    figure = plt.figure(figsize=(COLUMN, 3.77))
    upper = figure.add_axes((.178, .646, .797, .199))
    lower = figure.add_axes((.178, .353, .797, .196), sharey=upper, sharex=upper)
    detail = figure.add_axes((.178, .106, .797, .128), sharey=upper)
    zoom_bounds = (.521, .541)
    upper.axvspan(*zoom_bounds, color="#c9d4df", alpha=.6, zorder=.3)
    for axis, tag, title, visit in zip(
        (upper, lower), "ab", ("ToP", "Pure Proxy"), example["visits"],
    ):
        color = CLASS_COLORS[visit["label"]]
        for j, (start, end) in enumerate(zip(visit["unit_start_ns"], visit["confirmed_ns"]), 1):
            left, right = start / time_scale, end / time_scale
            axis.axvspan(left, right, color=color, alpha=.08, zorder=0)
            axis.axvline(right, color=color, lw=.66, ls="--", zorder=1)
            axis.text((left + right) / 2, 1.05, rf"$U_{j}$", ha="center", va="bottom",
                      transform=axis.get_xaxis_transform(), fontsize=8.2, color=color)
            axis.plot(right, 1.096, transform=axis.get_xaxis_transform(), marker="D",
                      color=color, ms=2.85, clip_on=False, ls="none")
        axis.axvline(2, color=MUTED, lw=.62, ls=":", zorder=1)
        payload_stems(axis, visit)
        axis.set(xlim=(-.015, 2.04), xticks=(0, .5, 1, 1.5, 2))
        panel_tag(axis, tag, title, y=1.24)
        u1, u2 = visit["unit_bins"]
        axis.text(.997, 1.24, rf"$z_G={visit['global_bin']}$, $z(U_1),z(U_2)=({u1},{u2})$",
                  transform=axis.transAxes, ha="right", va="bottom", fontsize=8.1)
    upper.tick_params(labelbottom=False)
    visit = example["visits"][0]
    detail.axvspan(visit["unit_start_ns"][0] / time_scale, zoom_bounds[1],
                   color=CLASS_COLORS["top"], alpha=.08, zorder=0)
    payload_stems(detail, visit)
    detail.set(xlim=zoom_bounds, xticks=(.522, .528, .534, .540))
    detail.set_xticklabels(("0.522", "0.528", "0.534", "0.540"))
    panel_tag(detail, "c", "ToP detail", y=1.075)
    figure.supylabel("New payload (B)", x=.013, y=.534, fontsize=9)
    figure.supxlabel("Time from SYN (s)", x=.585, y=.021, fontsize=9)
    handles = [
        Line2D([], [], color=INK, lw=1.05, label="Selected connection"),
        Line2D([], [], color=OTHER_CONNECTION, marker="o", mfc="white", ms=3, lw=1,
               label="Other connection"),
    ]
    figure.legend(handles=handles, loc="upper center", bbox_to_anchor=(.56, .995),
                  ncol=2, handlelength=1.25, columnspacing=.75)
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
