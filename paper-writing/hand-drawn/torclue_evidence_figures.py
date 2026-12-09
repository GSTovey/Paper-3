"""Draw the TorClue framework and plot two archived W4m visit prefixes."""

import argparse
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
    COLUMN, TEXT, GRID, INK, METHODS, MUTED, PURE, TOP, configure, panel_tag, save,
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
    figure, axes = plt.subplots(2, 1, figsize=(COLUMN, 2.77), sharex=True, sharey=True)
    figure.subplots_adjust(left=.21, right=.961, top=.89, bottom=.19, hspace=.38)
    time_scale = 1_000_000_000
    assert example["budget_ns"] == 2 * time_scale
    assert [visit["label"] for visit in example["visits"]] == ["top", "pure"]
    for axis, tag, color, title, visit in zip(
        axes, "ab", (TOP, PURE), ("ToP", "Pure Proxy"), example["visits"],
    ):
        units = zip(visit["unit_start_ns"], visit["confirmed_ns"])
        for j, (start, end) in enumerate(units, 1):
            left, right = start / time_scale, end / time_scale
            axis.axvspan(left, right, color=color, alpha=.10, zorder=0)
            axis.axvline(right, color=color, lw=.65, ls="--", zorder=1)
            axis.text((left + right) / 2, 1350, rf"$U_{j}$", ha="center", va="center",
                      fontsize=8.3, color=color)
            axis.plot(right, -1450, marker="D", color=color, ms=2.7, clip_on=True)
        axis.axhline(0, color=GRID, lw=.8, zorder=0)
        axis.axvline(2, color=MUTED, lw=.72, ls=":", zorder=1)
        for t, signed_payload, selected in visit["events"]:
            if selected:
                axis.vlines(t / time_scale, 0, signed_payload, color=color, lw=.94, zorder=3)
            else:
                axis.vlines(t / time_scale, 0, signed_payload, color=MUTED, lw=1.22, zorder=2)
                axis.plot(t / time_scale, signed_payload, marker="o", ms=2.25, mfc="white",
                          mec=MUTED, mew=.68, ls="none", zorder=4)
        axis.set(xlim=(0, 2.015), ylim=(-1530, 1540), yticks=(-1000, 0, 1000))
        panel_tag(axis, tag, title, y=1.045)
        u1, u2 = visit["unit_bins"]
        axis.text(.998, 1.045, rf"$z_G={visit['global_bin']}$, $z(U_1),z(U_2)=({u1},{u2})$",
                  transform=axis.transAxes, ha="right", va="bottom", fontsize=8)
    axes[1].set(xticks=(0, .5, 1, 1.5, 2), xlabel="Time from SYN (s)")
    figure.supylabel("New payload (B)", x=.023, y=.54, fontsize=8.5)
    return figure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    configure()
    for make, filename in ((pipeline, "torclue-pipeline.pdf"),
                           (construction, "torclue-evidence-construction.pdf")):
        figure = make()
        save(figure, args.output_dir / filename)
        plt.close(figure)


if __name__ == "__main__":
    main()
