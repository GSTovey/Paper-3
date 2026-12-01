#!/usr/bin/env python3
"""Render the registered RQ1 budget curves from the checked metrics file."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.font_manager import findfont
from matplotlib.lines import Line2D
from matplotlib.ticker import MultipleLocator


NAMES = {"ss": "SS", "trojan": "Trojan", "vmess": "VMess", "vless": "VLESS"}
BUDGETS = (2, 4, 8, 16, 32)
STYLES = {
    "M0": ("Source only", "#626e78", "--", ""),
    "M1": ("Target only", "#153d6c", "-", "o"),
    "M2": ("Threshold", "#a66320", "--", "s"),
    "M3": ("Linear probe", "#76549d", "-.", "v"),
    "M4": ("Full fine-tune", "#a93b50", "-", "D"),
    "M5": ("Joint train", "#147966", "-", "^"),
    "M6": ("Full target supervision", "#20272e", ":", ""),
    "LGB-few": ("LightGBM target only", "#525ca3", ":", "x"),
}


def parameter_style(method):
    _, color, linestyle, marker = STYLES[method]
    return dict(color=color, linestyle=linestyle, marker=marker, linewidth=1.4, markersize=3.4)


def caption(scenario):
    _, source_carrier, source_workload, _ = scenario["source_cell"].split("/")
    _, target_carrier, target_workload, _ = scenario["target_cell"].split("/")
    source, target = NAMES[source_carrier], NAMES[target_carrier]
    if scenario["axis"] == "workload":
        return f"{source}  {source_workload} → {target_workload}"
    if scenario["axis"] == "carrier":
        return f"W1  {source} → {target}"
    return f"{source} {source_workload} → {target} {target_workload}"


def panel(ax, result, ymin, label_y):
    scenario = result["scenario"]
    indexed = {(r["method"], r["budget"]): 100 * (1 - r["ber"]) for r in result["measures"]}
    for method in STYLES:
        if method in {"M0", "M6"}:
            ax.axhline(indexed[(method, 0 if method == "M0" else "all")], **parameter_style(method))
        else:
            buds = scenario["budgets"]
            ax.plot([BUDGETS.index(b) for b in buds], [indexed[(method, b)] for b in buds], **parameter_style(method))
    ax.set_title(caption(scenario), fontsize=11.5, loc="left", pad=5)
    ax.set_xlim(-.18, len(BUDGETS) - .82)
    ax.set_ylim(ymin, 102)
    ax.set_xticks(range(len(BUDGETS)), BUDGETS)
    ax.yaxis.set_major_locator(MultipleLocator(20 if ymin < 35 else 10))
    ax.grid(axis="y", color="#d8dfe5", linewidth=.55)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", labelleft=label_y)
    ax.tick_params(color="#45515a", length=2.5)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("bottom", "left"):
        ax.spines[side].set_color("#73808a")


def render(data, output):
    try:
        findfont("Times New Roman", fallback_to_default=False)
        serif = "Times New Roman"
    except ValueError:
        serif = "DejaVu Serif"
    plt.rcParams.update({"font.family": serif, "font.size": 10.5, "text.color": "#20272e",
                         "axes.labelcolor": "#20272e", "xtick.color": "#38434d", "ytick.color": "#38434d"})
    groups = (
        [r for r in data["scenarios"] if r["scenario"]["id"].startswith("W4m-")],
        [r for r in data["scenarios"] if r["scenario"]["id"].startswith("W2-")],
        [r for r in data["scenarios"] if r["scenario"]["axis"] == "carrier"],
        [r for r in data["scenarios"] if r["scenario"]["axis"] == "joint"],
    )
    if [len(group) for group in groups] != [4, 4, 4, 2]:
        raise ValueError("Plot layout does not match the registered 14 contrasts")
    lowest = min(100 * (1 - m["ber"]) for row in data["scenarios"] for m in row["measures"] if m["method"] in STYLES)
    ymin = max(0, 10 * int(lowest // 10) - 2)
    fig = plt.figure(figsize=(12.4, 8.8), facecolor="white", layout="constrained")
    grid = fig.add_gridspec(5, 4, height_ratios=[.44, 1, 1, 1, 1])
    legend = fig.add_subplot(grid[0, :])
    legend.axis("off")
    legend.legend([Line2D([], [], **parameter_style(m)) for m in STYLES],
                  [value[0] for value in STYLES.values()], loc="center", ncol=4,
                  frameon=False, columnspacing=1.6, labelspacing=.45)
    for row, group in enumerate(groups, start=1):
        span = 4 // len(group)
        for col, result in enumerate(group):
            ax = fig.add_subplot(grid[row, col * span:(col + 1) * span])
            panel(ax, result, ymin, col == 0)
    fig.supylabel("Balanced accuracy (%)", fontsize=12)
    fig.supxlabel("Target label budget (Pure–ToP pairs)", fontsize=12)
    with output.open("xb") as handle:
        fig.savefig(handle, dpi=180, format="png", facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metrics", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(json.loads(args.metrics.read_text(encoding="utf-8")), args.output)


if __name__ == "__main__":
    main()
