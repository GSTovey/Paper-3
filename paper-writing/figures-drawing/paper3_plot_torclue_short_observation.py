"""Plot W4m BER across budgets under the shared original E-source protocol."""

import argparse
import csv
import math
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code-results/code/evaluation"))
from paper3_comparison_methods import METHOD_NAMES, canonical_method_id


BUDGETS = (2, 5, 10)
STYLES = {
    "lr13": ("#4076a0", "^", "-"),
    "lgbm13": ("#777269", "o", ":"),
    "lgbm27": ("#929889", "s", "--"),
    "nesttor": ("#aa724f", "D", "-."),
    "etbert": ("#826a9d", "P", ":"),
    "trafficformer": ("#545a65", "X", "-."),
    "yatc": ("#447f62", "v", "-"),
    "netmamba": ("#799334", "<", "--"),
    "tfegnn": ("#a07716", ">", "--"),
    "torclue": ("#a6293e", "o", "-"),
}


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["method"] = canonical_method_id(row["method"])
    return rows


def plot_rows(path, phase):
    archive = read_csv(path / "reference-10s/metrics.csv")
    improved = read_csv(path / "refinement/metrics.csv")
    source_torclue, = (row for row in improved if row["method"] == "T4_rate"
                        and row["scope"] == "eligible" and row["experiment"] == "original_regression"
                        and row["phase"] == phase)
    table = {}
    samples = {}
    for budget in BUDGETS:
        if budget == 10:
            selected = [row for row in archive if row["target"] == phase and row["method"] != "torclue"]
            selected.append(dict(source_torclue, method="torclue", windows=source_torclue["observations"]))
        else:
            selected = [row for row in read_csv(path / f"W4m-{budget}s/results-E10/metrics.csv")
                        if row["phase"] == phase and row["scope"] == "eligible"]
        cohort = {int(row.get("windows", row.get("observations"))) for row in selected}
        values = {row["method"]: float(row["ber"]) for row in selected}
        if (len(selected) != len(METHOD_NAMES) or set(values) != set(METHOD_NAMES)
                or len(cohort) != 1 or any(not math.isfinite(v) or not 0 <= v <= 1 for v in values.values())):
            raise ValueError(f"Invalid shared input for phase {phase} and budget {budget}")
        table[budget] = values
        samples[budget] = cohort.pop()
    return table, samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--alignment-report", type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".pdf":
        parser.error("The figure output must be a PDF")
    plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"],
                         "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.titleweight": "semibold", "pdf.fonttype": 42})
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.3), sharey=True)
    for panel, phase, title in zip(axes, ("M", "L"), ("Middle start (30 s)", "Late start (50 s)")):
        data, samples = plot_rows(args.results, phase)
        for method, name in METHOD_NAMES.items():
            color, marker, line = STYLES[method]
            active = method == "torclue"
            panel.plot(BUDGETS, [100 * data[budget][method] for budget in BUDGETS],
                       label=name, color=color, marker=marker, linestyle=line,
                       linewidth=2.2 if active else 1.05, markersize=5 if active else 4,
                       zorder=4 if active else 3, alpha=1. if active else .85)
        panel.set_title(title)
        panel.set_xticks(BUDGETS, [f"{b} s\n$n$={samples[b]:,}" for b in BUDGETS])
        plt.setp(panel.get_xticklabels(), linespacing=1.45)
        panel.set_ylim(0, 65)
        panel.set_xlim(1.45, 10.55)
        panel.yaxis.grid(color="#e7e7e7", linewidth=.65)
        panel.tick_params(length=3, color="#777777")
        panel.set_xlabel("Target observation budget")
    axes[0].set_ylabel("Balanced error rate (%)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", frameon=False, ncol=5, fontsize=8, columnspacing=1.55)
    fig.subplots_adjust(left=.10, right=.985, bottom=.31, top=.89, wspace=.22)
    if args.alignment_report is not None:
        from audit_panel_alignment import require_matplotlib_panel_alignment
        require_matplotlib_panel_alignment(fig, json_out=args.alignment_report, strict=True)
    with args.output.open("xb") as handle:
        fig.savefig(handle, format="pdf", facecolor="white", metadata={"Title": "W4m short-observation comparison",
                    "CreationDate": None})


if __name__ == "__main__":
    main()
