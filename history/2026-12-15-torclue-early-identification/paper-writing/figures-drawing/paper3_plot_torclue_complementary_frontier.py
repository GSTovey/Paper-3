#!/usr/bin/env python3
"""Plot W4m performance and observation time directly from the frozen-policy tables."""

import argparse
import csv
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, MaxNLocator, NullLocator, PercentFormatter
import numpy as np


STYLES = {
    "R1b-frozen": ("Frozen R1b", "#343944", "-", "o"),
    "R1b-source": ("Source-fit R1b", "#31558e", "--", "o"),
    "TorClue-basic": ("Local OR global", "#ae4a2c", "-", "^"),
    "TorClue-confirmed": ("Confirmed OR", "#6d4b85", "--", "s"),
    "confidence-cascade": ("Confidence cascade", "#00766b", "-.", "D"),
    "two-units-minimum": ("Two-unit minimum", "#7d7968", ":", "v"),
    "NestTor-PAST-HGB": ("NestTor PAST–HGB", "#8b610c", "--", "P"),
    "ET-BERT-pooled": ("Pooled ET-BERT", "#6c7a89", ":", "X"),
    "ECHO-dist-LR": ("ECHO dist–LR", "#005e9e", "-", "h"),
}
FROZEN = ("R1b-frozen", "TorClue-basic", "TorClue-confirmed", "confidence-cascade", "two-units-minimum")
CALIBRATED = ("R1b-source", "TorClue-confirmed", "confidence-cascade", "NestTor-PAST-HGB",
              "ET-BERT-pooled", "ECHO-dist-LR")
CLOCKS = (1, 1.5, 2, 3, 4, 5, 10)


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return [r for r in csv.DictReader(stream) if r["study"] == "site" and r["target"] == "W4m"]


def filter_rows(rows, method, profile, budget_ms=None):
    return sorted([row for row in rows if row["method"] == method and row["profile"] == profile
                   and row.get("feasible", "True") == "True"
                   and (budget_ms is None or int(row["budget_ms"]) == budget_ms)],
                  key=lambda r: int(r.get("through_ms", r["budget_ms"])))


def plot_values(ax, data, xkey, ykey, method, *, steps=False):
    _, color, line, mark = STYLES[method]
    x = [float(row[xkey]) / 1000 for row in data]
    y = [float(row[ykey]) for row in data]
    if not x:
        raise ValueError(f"The plotted source is missing {method}/{ykey}")
    if not np.isfinite(y).all() or min(y) < 0 or max(y) > 1:
        raise ValueError(f"The phase curve contains invalid ratios for {method}/{ykey}")
    if steps:
        ax.step(x, y, where="post", lw=1.35, color=color, ls=line)
    else:
        ax.plot(x, y, color=color, lw=1.24, ls=line, marker=mark,
                ms=3.3, markerfacecolor="white", markeredgewidth=.85)


def axis_grid(ax, letter, title):
    ax.set_title(letter + "  " + title, loc="left", pad=8, fontweight="medium")
    ax.grid(axis="y", color="#e0e5eb", linewidth=.6)
    ax.set_axisbelow(True)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.yaxis.set_major_locator(MaxNLocator(5))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    groups = [args.results / name for name in ("internal", "external", "echo")]
    rows = [row for path in groups for row in read(path / "metrics.csv")]
    cdf = [row for path in groups for row in read(path / "decision-cdf.csv")]
    mpl.rcParams.update({
        "font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif", "DejaVu Serif"],
        "font.size": 8.2, "axes.titlesize": 9, "axes.labelsize": 8.2, "legend.fontsize": 8,
        "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": .6,
        "xtick.major.width": .55, "ytick.major.width": .55, "pdf.fonttype": 42,
        "text.color": "#202832", "axes.labelcolor": "#202832", "savefig.facecolor": "white",
    })
    fig, grid = plt.subplots(2, 3, figsize=(7.4, 5.36))
    fig.subplots_adjust(left=.098, right=.976, bottom=.102, top=.752, wspace=.4, hspace=.56)
    top_a, top_b, top_c, timing, risk, tradeoff = grid.flat
    fig.text(.098, .966, "W4m site holdout · Performance and observation time", fontsize=12, weight="bold",
             ha="left", va="top")
    fig.text(.098, .925, "994 visits from the verified outer SYN · 497 ToP and 497 Pure",
             color="#475561", ha="left", va="top")
    handles = [Line2D([], [], color=color, lw=1.1, ls=line, marker=mark, ms=3.5,
                      markerfacecolor="white", label=label) for label, color, line, mark in STYLES.values()]
    fig.legend(handles=handles, loc="upper left", ncol=3, bbox_to_anchor=(.092, .906), frameon=False,
               borderaxespad=0, columnspacing=1.35, handlelength=1.8)
    for ax, letter, title, field in (
        (top_a, "a", "ToP recall", "tpr_full"), (top_b, "b", "Pure false-positive rate", "fpr_full"),
        (top_c, "c", "Correct Pure coverage", "pure_correct"),
    ):
        axis_grid(ax, letter, title)
        for method in FROZEN:
            plot_values(ax, filter_rows(rows, method, "as-frozen"), "budget_ms", field, method)
        ax.set_xscale("log", base=2)
        ax.set_xlim(.95, 10.5)
        ax.xaxis.set_major_locator(FixedLocator(CLOCKS))
        ax.set_xticklabels([f"{s:g}" for s in CLOCKS])
        ax.xaxis.set_minor_locator(NullLocator())
        ax.set_xlabel("Observation budget (s)")
        ax.set_ylim(0, .17 if field == "fpr_full" else 1.025)

    axis_grid(timing, "d", "Correct ToP by time")
    for method in CALIBRATED:
        plot_values(timing, filter_rows(cdf, method, "source-FPR-1%", 2000), "through_ms", "tpr_full", method, steps=True)
    timing.set_xlim(.95, 2.07)
    timing.set_ylim(0, 1.025)
    timing.set_xlabel("Decision time within 2 s (s)")
    timing.text(.04, .92, "1% source FPR cap", transform=timing.transAxes, color="#475561",
                bbox=dict(facecolor="white", edgecolor="none", pad=.8))

    axis_grid(risk, "e", "2 s risk and recall")
    for method in CALIBRATED:
        for profile, marker in (("source-FPR-1%", "o"), ("source-FPR-5%", "s")):
            point, = filter_rows(rows, method, profile, 2000)
            color = STYLES[method][1]
            risk.scatter(float(point["fpr_full"]), float(point["tpr_full"]), edgecolors=color,
                         facecolors="white" if marker == "o" else color, marker=marker, s=25, zorder=3)
    basic, = filter_rows(rows, "TorClue-basic", "as-frozen", 2000)
    risk.scatter(float(basic["fpr_full"]), float(basic["tpr_full"]), color=STYLES["TorClue-basic"][1], marker="^", s=25)
    risk.set_xlim(left=-.004)
    risk.set_ylim(0, 1.025)
    risk.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    risk.xaxis.set_major_locator(MaxNLocator(4))
    risk.set_xlabel("Observed Pure FPR")
    risk.legend(handles=[
        Line2D([], [], ls="", marker="o", ms=4, mfc="white", mec="#475561", label="1% source"),
        Line2D([], [], ls="", marker="s", ms=4, color="#475561", label="5% source"),
        Line2D([], [], ls="", marker="^", ms=4, color=STYLES["TorClue-basic"][1], label="Frozen OR"),
    ], frameon=False, loc="lower right", handlelength=.85, borderpad=.2, labelspacing=.32)

    axis_grid(tradeoff, "f", "5 s coverage and latency")
    for method in CALIBRATED:
        point, = filter_rows(rows, method, "source-FPR-5%", 5000)
        q50, q90 = float(point["correct_top_p50_s"]), float(point["correct_top_p90_s"])
        _, color, line, mark = STYLES[method]
        covered = float(point["balanced_correct"])
        tradeoff.plot([q50, q90], [covered, covered], color=color, ls=line, lw=1.4)
        tradeoff.scatter([q50], [covered], edgecolors=color, facecolors="white", marker=mark, s=24, zorder=4)
    tradeoff.set_xlim(.9, 5.23)
    tradeoff.set_ylim(top=1.015)
    tradeoff.set_xlabel("Correct ToP latency P50–P90 (s)")
    tradeoff.set_ylabel("Average correct coverage")
    tradeoff.text(.05, .06, "5% source FPR cap", transform=tradeoff.transAxes, color="#475561")
    fig.savefig(args.output, metadata={"Title": "TorClue W4m performance and observation time",
                                      "Subject": "Verified early prefixes and frozen source workpoints"})


if __name__ == "__main__":
    main()
