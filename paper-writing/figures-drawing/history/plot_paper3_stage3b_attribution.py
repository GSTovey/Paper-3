"""Plot the verified Stage 3B contribution curves from aggregate development results."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np


COLORS = {
    "delta": "#192533",
    "composition": "#64748b",
    "pure": "#a95013",
    "top": "#147a80",
    "interaction": "#754b93",
}
LABELS = dict(delta="Recall difference", composition="Composition", pure="Pure", top="ToP",
              interaction="Interaction")


def render(result_dir, output):
    receipt = json.loads((result_dir / "complete.json").read_bytes())
    source = (result_dir / "curves.json.gz").read_bytes()
    if (receipt["status"] != "complete"
            or hashlib.sha256(source).hexdigest() != receipt["artifacts_sha256"]["curves.json.gz"]):
        raise ValueError("Expected the verified stage result")
    rows = json.loads(gzip.decompress(source))
    budgets = np.array(receipt["budgets"])
    plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"],
                         "font.size": 11, "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(3, 2, figsize=(10.3, 8.0), sharex=True, sharey=True)
    panels = (("E2", "W1→W4/multi_site", "shared", "W1 to W4 multisite"),
              ("E2", "W1→W2/default", "shared", "W1 to W2"),
              ("E3", "W2/default", "full", "W2, same candidates"))
    primary = int(np.flatnonzero(budgets == .01)[0])
    for (analysis, comparison, scope, title), pair in zip(panels, axes):
        for direction, ax in zip(("up", "down"), pair):
            selected = {r["alpha"]: r for r in rows if (
                r["axis"], r["comparison"], r["direction"], r["scope"], r["view"], r["role"]
            ) == (analysis, comparison, direction, scope, "base", "all")}
            if not selected:
                raise ValueError(f"Missing curve {analysis}/{comparison}/{direction}")
            ax.axhline(0, color="#b2bac2", lw=.75)
            ax.axvline(1, color="#8995a3", lw=.9, linestyle=":")
            ax.grid(axis="y", color="#e4e8ec", linewidth=.65)
            ax.set_axisbelow(True)
            ax.set_title(f"{title}  ·  {'Uplink' if direction == 'up' else 'Downlink'}",
                         fontsize=12, loc="left", pad=6)
            channels = ("delta", "composition", "pure", "top", "interaction") if analysis == "E2" else (
                "delta", "pure", "top", "interaction")
            tail_supported = np.array([selected.get(a, {}).get("tail_supported", False) for a in budgets])
            supported = tail_supported[primary]
            for channel in channels:
                def data(name):
                    return np.array([selected.get(a, {}).get(name) for a in budgets], dtype=float) * 100

                if analysis == "E3" and channel != "delta":
                    lo, hi = data("midrank_" + channel), data("median_iqr_" + channel)
                    both = np.isfinite(lo) & np.isfinite(hi)
                    if not both.any():
                        continue
                    ax.fill_between(budgets * 100, np.minimum(lo, hi), np.maximum(lo, hi),
                                    where=both, step="post", alpha=.17, color=COLORS[channel])
                    y = (lo + hi) / 2
                else:
                    y = data(channel)
                style = "--" if channel == "delta" else "-"
                ax.step(budgets * 100, y, where="post", color=COLORS[channel],
                        linestyle=style, lw=1.55, alpha=.48)
                if tail_supported.any():
                    ax.step(budgets * 100, np.where(tail_supported, y, np.nan), where="post",
                            color=COLORS[channel], linestyle=style, lw=1.55)
                if np.isfinite(y[primary]):
                    ax.plot(1, y[primary], marker="o", markersize=4.4, markeredgewidth=1,
                            markeredgecolor=COLORS[channel],
                            markerfacecolor=COLORS[channel] if supported else "white")
            if analysis == "E3" and all(
                selected.get(float(a), {}).get(f"midrank_{k}") is None
                or selected.get(float(a), {}).get(f"median_iqr_{k}") is None
                for a in budgets for k in ("pure", "top", "interaction")
            ):
                ax.text(.02, .07, "Attribution unresolved across both scales",
                        transform=ax.transAxes, color="#526070", fontsize=9)
            ax.set_xlim(0, 5)
            ax.set_xticks([0, 1, 2, 3, 4, 5])

    fig.suptitle("Low-FPR recall attribution", fontsize=19, x=.09, ha="left", y=.975)
    fig.text(.09, .928, "Frozen M0′ scores on reused development folds 0–4",
             fontsize=11, color="#48566a")
    handles = [Line2D([0], [0], color=COLORS[key], label=label, lw=1.65,
                      linestyle="--" if key == "delta" else "-") for key, label in LABELS.items()]
    fig.legend(handles=handles, ncol=5, frameon=False, fontsize=10,
               bbox_to_anchor=(.083, .909), loc="upper left", handlelength=2.3, columnspacing=1.42)
    fig.supxlabel("False-positive rate budget (%)", y=.076, fontsize=12)
    fig.supylabel("Recall change (percentage points)", x=.025, fontsize=12)
    fig.text(.09, .029,
             "Faint curves and open markers indicate limited tail support. Unsupported budgets below 1% are omitted.",
             fontsize=9, color="#48566a")
    fig.subplots_adjust(left=.09, right=.975, bottom=.125, top=.835, wspace=.13, hspace=.34)
    with output.open("xb") as stream:
        fig.savefig(stream, format="png", dpi=218, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    render(args.results, args.output)


if __name__ == "__main__":
    main()
