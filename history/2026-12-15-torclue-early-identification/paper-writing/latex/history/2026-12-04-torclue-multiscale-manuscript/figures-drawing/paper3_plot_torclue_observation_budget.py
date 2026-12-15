"""Draw Figure 3 from the frozen W4m TCP observation-budget metrics."""

import argparse
import csv
from math import isclose, isfinite
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.transforms import offset_copy


BUDGETS = (2, 5, 6, 8, 10)
PHASES = {"M": "Middle start (30 s)", "L": "Late start (50 s)"}
METRICS = {"macro_f1": ("Macro-F1", "#23618C"), "recall": ("ToP recall", "#A34526")}
STYLES = {
    "common_budgets": dict(linestyle=(0, (2.5, 2)), marker="s", markersize=4.6,
                           markerfacecolor="white", linewidth=1.2),
    "eligible": dict(linestyle="-", marker="o", markersize=3.3, linewidth=1.65),
}


def read_metrics(path):
    metrics = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["phase"], int(row["budget_s"]), row["scope"])
            if key in metrics:
                raise ValueError(f"Duplicate observation-budget cell {key}")
            rates = {name: float(row[name]) for name in (*METRICS, "coverage")}
            n, total = int(row["observations"]), int(row["candidate_windows"])
            if (not 0 < n <= total or not isclose(rates["coverage"], n/total)
                    or any(not isfinite(rate) or not 0 <= rate <= 1 for rate in rates.values())):
                raise ValueError(f"Invalid observation-budget cell {key}")
            metrics[key] = dict(**rates, n=n, total=total, pure=int(row["pure"]), top=int(row["top"]))
    expected = {(phase, budget, scope) for phase in PHASES for budget in BUDGETS for scope in STYLES}
    if set(metrics) != expected:
        raise ValueError(f"Unexpected observation-budget cells: {set(metrics) ^ expected}")
    for phase in PHASES:
        shared = [metrics[phase, budget, "common_budgets"] for budget in BUDGETS]
        if (len({(row["n"], row["total"], row["pure"], row["top"]) for row in shared}) != 1
                or any(row["n"] > metrics[phase, budget, "eligible"]["n"]
                       for row, budget in zip(shared, BUDGETS))):
            raise ValueError(f"The common cohort changes across budgets for {phase}")
    return metrics


def values(metrics, phase, scope, metric):
    return [100 * metrics[phase, budget, scope][metric] for budget in BUDGETS]


def build_figure(metrics):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.2, "pdf.fonttype": 42,
                         "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": .65,
                         "axes.axisbelow": True, "text.color": "#24282C", "axes.labelcolor": "#24282C"})
    fig, axes = plt.subplots(1, 3, figsize=(7.1, 2.62), sharey=True)
    for axis, tag, title in zip(axes, "abc", (*PHASES.values(), "Scorable coverage")):
        axis.text(0, 1, tag, transform=offset_copy(axis.transAxes, fig=fig, x=0, y=8, units="points"),
                  fontweight="bold", fontsize=10, va="baseline")
        axis.set_title(title, fontsize=9, pad=8)
        axis.set(xlim=(1.35, 10.65), ylim=(0, 107), xticks=BUDGETS, yticks=(0, 25, 50, 75, 100))
        axis.tick_params(length=2.5, width=.65, labelsize=8, color="#656A6E")
        axis.grid(axis="y", color="#DBE0E3", linewidth=.55)
    axes[0].set_ylabel("Value (%)")
    for phase, axis in zip(PHASES, axes[:2]):
        for scope, style in STYLES.items():
            for metric, (_, color) in METRICS.items():
                axis.plot(BUDGETS, values(metrics, phase, scope, metric), color=color, **style)

    coverage_handles = []
    coverage_styles = (("#456776", "Middle"), ("#C3D0D6", "Late"))
    for phase, shift, (color, label) in zip(PHASES, (-.19, .19), coverage_styles):
        coverage_handles.append(axes[2].bar(
            [budget+shift for budget in BUDGETS], values(metrics, phase, "eligible", "coverage"),
            width=.36, color=color, edgecolor="#51646F", linewidth=.55, label=label,
        ))
    fig.supxlabel("Target observation duration (s)", y=.135, fontsize=9)
    metric_handles = [Line2D([], [], color=color, linewidth=1.65, label=label)
                      for label, color in METRICS.values()]
    scope_handles = [Line2D([], [], color="#494E52", label=label, **STYLES[key]) for key, label in (
        ("eligible", "All scorable"), ("common_budgets", "Common cohort"),
    )]
    fig.legend(handles=[*metric_handles, *scope_handles], ncol=4, loc="lower left",
               bbox_to_anchor=(.062, .002), fontsize=7.6, frameon=False, handlelength=1.6, columnspacing=1.05)
    fig.legend(handles=coverage_handles, ncol=2, loc="lower right", bbox_to_anchor=(.99, .002),
               fontsize=7.6, frameon=False, handlelength=1.35, columnspacing=1.0)
    fig.subplots_adjust(left=.092, right=.986, bottom=.275, top=.84, wspace=.21)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metrics", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--alignment-report", type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".pdf":
        parser.error("The figure output must be a PDF")
    fig = build_figure(read_metrics(args.metrics))
    if args.alignment_report is not None:
        from audit_panel_alignment import require_matplotlib_panel_alignment
        require_matplotlib_panel_alignment(fig, json_out=args.alignment_report, require_panel_labels=True, strict=True)
    with args.output.open("xb") as handle:
        fig.savefig(handle, format="pdf", facecolor="white", metadata={"Title": "TorClue observation budget analysis",
                    "CreationDate": None})


if __name__ == "__main__":
    main()
