"""Render TorClue's empirical figures using only archived measurements.

Each figure reads the formal aggregate or compact provenance-bound input named
beside its plot. Run this script with Matplotlib and NumPy installed.
"""

import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap, Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Rectangle
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
import numpy as np

from torclue_plot_style import (
    COLUMN, TEXT, CLASS_COLORS, GRID, INK, MUTED, ORIGIN_COLORS, PURE, PURPLE_SCALE,
    RESULT_METHODS as METHODS, STRUCTURALLY_EMPTY, TOP, configure, draw_exact_markers,
    grid, method_bar_style, method_legend, method_marks, panel_tag, save,
)

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "code-results/results"
DIAGNOSTICS = RESULTS / "diagnostics"
MAIN = RESULTS / "main-experiments"
EARLY = DIAGNOSTICS / "paper3-torclue-early-identification-20261204T032358Z"
JOINT = DIAGNOSTICS / "paper3-torclue-complementary-evidence-20261204T072942Z"
REFINEMENT = DIAGNOSTICS / "paper3-torclue-refinement-20261207T030304Z"
HORIZONTAL = MAIN / "paper3-w4m-horizontal-comparison-20261202T021206Z"
STRENGTHENING = DIAGNOSTICS / "paper3-torclue-strengthening-20261208T082902Z"
COMPACT_FIGURE_WIDTH = 6.4

GLOBAL = "R1b-frozen"
LOCAL = "two-units-minimum"
TORCLUE = "TorClue-basic"
CONFIRM = "TorClue-confirmed"
CASCADE = "confidence-cascade"
ECHO = "ECHO-dist-LR"
NESTTOR = "NestTor-PAST-HGB"
ETBERT = "ET-BERT-pooled"
LENGTH = "F3"
# Keep all main timed comparisons in the order used in Table V.
TIMED_METHODS = (TORCLUE, CASCADE, NESTTOR, ETBERT, ECHO)
ALIGNMENT_METHODS = (GLOBAL, NESTTOR, ECHO)
WORKLOAD_LABELS = {"W1": "SR", "W2": "PL", "W4m": "RR"}
CARRIERS = ("ss", "trojan", "vmess", "vless", "vless-reality")
CARRIER_LABELS = ("SS", "Trojan", "VMess", "VLESS", "REALITY")
BUDGETS = (1000, 1500, 2000, 3000, 4000, 5000, 10000)
SOURCES = {ECHO: "echo", NESTTOR: "external", ETBERT: "external"}
LATE = {"study": "position-span", "position": "L", "profile": "as-frozen"}


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def record(data, **fields):
    matches = [row for row in data if all(row.get(key) == str(value) for key, value in fields.items())]
    if len(matches) != 1:
        raise ValueError(f"Expected one archived row for {fields}, found {len(matches)}")
    return matches[0]


def percent(row, field):
    return 100 * float(row[field])


def finite_percent_axes(axis, hi, ticks, label):
    axis.set(ylim=(0, hi), yticks=ticks, ylabel=label)
    grid(axis)


def route(axis, y, label, end, color):
    boxes = ((0.02, 0.24, label), (0.36, 0.28, "Encrypted proxy"), (0.76, 0.22, end))
    for left, width, text in boxes:
        axis.add_patch(Rectangle((left, y - .105), width, .21, lw=.65, ec=MUTED, fc="white"))
        axis.text(left + width / 2, y, text, ha="center", va="center")
    for start, stop, tint in ((.26, .36, color), (.64, .76, MUTED)):
        axis.add_patch(FancyArrowPatch((start, y), (stop, y), arrowstyle="<->",
                                      mutation_scale=7, lw=1.05, color=tint,
                                      shrinkA=0, shrinkB=0))


def motivation():
    figure = plt.figure(figsize=(COLUMN, .88))
    paths = figure.add_axes((.03, .10, .94, .8), xlim=(0, 1), ylim=(0, 1))
    paths.set_axis_off()
    route(paths, .68, "Web client", "Web server", PURE)
    route(paths, .32, "Tor client", "Tor entry", TOP)
    return figure



def changes():
    results = rows(STRENGTHENING / "length-frozen-sensitivity.csv")
    contrasts = rows(REFINEMENT / "mechanism/mechanism-contrasts.csv")
    figure = plt.figure(figsize=(COLUMN, 2.10))
    substitution = figure.add_axes((.152, .203, .286, .568))
    padding = figure.add_axes((.605, .203, .379, .568))

    variants = ("original5", "mean-change", "spread-change", "complete10")
    samples = [record(results, change=key) for key in variants]
    assert all(int(row["n"]) == 409 for row in samples)
    rates = [percent(row, "ber") for row in samples]
    accent = METHODS[TORCLUE][1]
    substitution.bar(
        range(4), rates, width=.47, color=("#c9c7cf", "#c9c7cf", accent, "#eee6f4"),
        edgecolor=(MUTED, MUTED, accent, accent), lw=.8,
    )
    substitution.set(xticks=range(4), xticklabels=("5 s", "Mean\nonly", "SD\nonly", "10 s"),
                     ylim=(0, 44), yticks=(0, 20, 40), ylabel="BER (%)", xlim=(-.6, 3.6))
    grid(substitution)
    panel_tag(substitution, "a", y=1.045)

    methods = (*ALIGNMENT_METHODS, LENGTH)
    settings = (
        ("anytls-pad-off", 710, "Padding off", "#c4b6d4", "//"),
        ("anytls-pad-shift", 706, "Size changed", "#8164a0", ""),
    )
    centers = np.array((0, 1.14, 2.32, 3.23))
    for offset, (cohort, n, label, color, hatch) in zip((-.15, .15), settings):
        entries = [
            record(contrasts, study="configuration", support="common", profile="as-frozen",
                   budget_ms=2000, cohort=cohort, method=key)
            for key in methods
        ]
        assert all(int(row["n"]) == n for row in entries)
        point, low, high = [np.array([percent(row, field) for row in entries])
                            for field in ("delta_ber", "delta_ber_lo", "delta_ber_hi")]
        padding.bar(centers + offset, point, width=.24, color=color, hatch=hatch,
                    edgecolor=INK, lw=.58, yerr=np.array([point - low, high - point]),
                    error_kw={"elinewidth": .76, "capsize": 1.5, "ecolor": INK}, label=label)
    padding.axhline(0, color=MUTED, lw=.72, zorder=2)
    padding.set(xticks=centers, xticklabels=(METHODS[GLOBAL][0].replace(" ", "\n"), "NestTor", "ECHO", "LS"),
                ylim=(-17, 29), yticks=(-10, 0, 10, 20), ylabel="BER change (pp)", xlim=(-.62, 3.60))
    padding.tick_params(axis="x", labelsize=7.2)
    grid(padding)
    panel_tag(padding, "b", y=1.045)
    handles, labels = padding.get_legend_handles_labels()
    figure.legend(handles, labels, loc="upper center", bbox_to_anchor=(.65, .978),
                  ncol=2, handlelength=1.12, columnspacing=.8)
    return figure


def observation_conditions():
    data = rows(REFINEMENT / "mechanism/mechanism-metrics.csv")
    figure, axes = plt.subplots(1, 4, figsize=(COMPACT_FIGURE_WIDTH, 1.86), sharey=True)
    figure.subplots_adjust(left=.083, right=.985, bottom=.181, top=.755, wspace=.27)
    conditions = (
        ("alignment", "global", ("E", "AP"), 2000, 978, "2 s", ("SYN", "App. start")),
        ("alignment", "global", ("E", "AP"), 5000, 990, "5 s", ("SYN", "App. start")),
        ("position-span", "late-all", ("E", "M", "L"), 5000, 627, "5 s", ("Early", "Middle", "Late")),
        ("position-span", "late-all", ("E", "M", "L"), 10000, 627, "10 s", ("Early", "Middle", "Late")),
    )
    for index, (axis, condition) in enumerate(zip(axes, conditions)):
        study, cohort, origins, budget, n, title, labels = condition
        title = ("Start, " if index < 2 else "Position, ") + title
        methods = ALIGNMENT_METHODS
        x = np.arange(len(labels))
        step = .76 / len(methods)
        for j, method in enumerate(methods):
            entries = [
                record(data, study=study, cohort=cohort, support="common", position=origin,
                       budget_ms=budget, method=method, profile="as-frozen") for origin in origins
            ]
            assert all(int(row["n"]) == n and float(row["balanced_pending"]) == 0 for row in entries)
            heights = [percent(row, "ber_decided") for row in entries]
            positions = x + (j - (len(methods) - 1) / 2) * step
            axis.bar(positions, heights, width=.86 * step, **method_bar_style(method))
            for center, rate in zip(positions, heights):
                if rate < .2:
                    number = f"{rate:.2f}".rstrip("0").rstrip(".")
                    axis.text(center, rate + .92, number, ha="center", va="bottom", fontsize=7.8)
        axis.set(xlim=(-.53, len(labels) - .47), xticks=x, xticklabels=labels,
                 ylim=(0, 56), yticks=(0, 15, 30, 45))
        axis.tick_params(axis="x", length=2.15, pad=2)
        grid(axis)
        panel_tag(axis, "abcd"[index], title, y=1.05)
    axes[0].set_ylabel("BER (%)")
    methods = ALIGNMENT_METHODS
    handles = [Rectangle((0, 0), 1, 1, label=METHODS[key][0], **method_bar_style(key)) for key in methods]
    figure.legend(handles=handles, loc="upper center", bbox_to_anchor=(.531, .983),
                  ncol=3, handlelength=1.16, columnspacing=1.06)
    return figure


LOCAL_ORIGINS = (("E", "SYN"), ("AP0", "Application start"))
LOCAL_CLASSES = (("top", "ToP"), ("pure", "Pure Proxy"))


def local_state_matrices():
    data = rows(EARLY / "early-states/view-state-distribution.csv")
    matrices = {}
    for origin, _ in LOCAL_ORIGINS:
        for category, _ in LOCAL_CLASSES:
            group = [row for row in data if row["scope"] == "same_true_pairs_both_origins"
                     and row["view"] == "client_outer" and row["alignment"] == origin
                     and row["condition"] == category]
            assert sum(int(row["count"]) for row in group) == 237
            matrix = np.zeros((8, 8))
            recorded = set()
            for row in group:
                low, high = int(float(row["lo"])), int(float(row["hi"]))
                assert 0 <= low <= high <= 7 and int(row["total"]) == 237 and (low, high) not in recorded
                recorded.add((low, high))
                matrix[high, low] = percent(row, "probability")
            assert np.isclose(matrix.sum(), 100)
            matrices[origin, category] = matrix
    return matrices



def binned_states():
    matrices = local_state_matrices()
    figure, axes = plt.subplots(1, 3, figsize=(TEXT, 2.12), width_ratios=(1, 1, 1.48))
    figure.subplots_adjust(left=.077, right=.991, bottom=.24, top=.767, wspace=.31)
    bins = np.arange(8)
    for axis, (origin, title), letter in zip(axes[:2], LOCAL_ORIGINS, "ab"):
        for offset, (category, name) in zip((-.196, .196), LOCAL_CLASSES):
            color = CLASS_COLORS[category] if category == "top" else "#64616c"
            axis.bar(bins + offset, matrices[origin, category].sum(axis=0), width=.35,
                     facecolor=color if category == "top" else "white",
                     edgecolor=color, lw=.78, label=name)
        axis.set(xlim=(-.6, 7.56), ylim=(0, 106), xticks=bins,
                 yticks=(0, 25, 50, 75, 100), xlabel="Minimum DLC")
        grid(axis)
        panel_tag(axis, letter, title, y=1.045)
    axes[0].set_ylabel("Class share (%)")
    axes[1].tick_params(labelleft=False)
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="upper center", bbox_to_anchor=(.302, 1.01),
                  ncol=2, handlelength=1.08, handletextpad=.43, columnspacing=1.15)

    axis = axes[2]
    effect = rows(STRENGTHENING / "local-paired-order.csv")
    views = ("pre", "client_outer", "vps_ingress", "vps_egress")
    x = np.arange(len(views))
    points = []
    for (origin, title), marker, color in zip(LOCAL_ORIGINS, ("o", "D"), ("#395d75", INK)):
        entries = [record(effect, view=view, origin=origin, carrier="all") for view in views]
        assert all(int(row["pairs"]) == 237 for row in entries)
        point, low, high = [np.array([float(row[key]) for row in entries])
                            for key in ("effect", "effect_low", "effect_high")]
        assert np.all((-1 <= low) & (low <= point) & (point <= high) & (high <= 1))
        points.append(point)
        axis.errorbar(x, point, yerr=[point-low, high-point], label=title, ls="none",
                      marker=marker, color=color, ms=4.4, elinewidth=1.05,
                      capsize=2.6, mfc="white" if origin == "E" else INK, zorder=4)
    axis.vlines(x, *points, lw=1.55, color="#b3bcc3", zorder=2)
    axis.axhline(0, color=MUTED, lw=.8, ls="--")
    axis.set(xlim=(-.50, 3.5), ylim=(-1.17, 1.17), yticks=(-1, -.5, 0, .5, 1),
             xticks=x, xticklabels=("Before\nproxy", "Client\nouter", "Proxy\ningress", "Proxy\negress"))
    grid(axis)
    panel_tag(axis, "c", r"Paired effect $\delta$ by view", y=1.045)
    handles, labels = axis.get_legend_handles_labels()
    figure.legend(handles, labels, loc="upper center", bbox_to_anchor=(.817, 1.01),
                  ncol=2, handlelength=1.22, handletextpad=.4, columnspacing=.83)
    return figure


def joint_local_states():
    matrices = local_state_matrices()
    figure, axes = plt.subplots(1, 4, figsize=(TEXT, 2.01), sharex=True, sharey=True)
    figure.subplots_adjust(left=.08, right=.882, bottom=.246, top=.819, wspace=.29)
    valid = np.tri(8, dtype=bool)
    # On 237 pairs, the smallest positive percentage maps beyond color entry zero.
    cmap = ListedColormap(["white", *PURPLE_SCALE(np.linspace(.15, 1, 255))]).with_extremes(
        bad=STRUCTURALLY_EMPTY,
    )
    panels = [(origin, title if origin == "E" else "App.", category, label)
              for origin, title in LOCAL_ORIGINS for category, label in LOCAL_CLASSES]
    for i, (axis, (origin, title, category, name)) in enumerate(zip(axes, panels)):
        plotted = axis.pcolormesh(
            np.arange(9) - .5, np.arange(9) - .5,
            np.ma.masked_where(~valid, matrices[origin, category]), cmap=cmap,
            norm=Normalize(0, 100), edgecolors="#eeeaf2", linewidth=.31,
        )
        axis.add_patch(Rectangle((-.5, -.5), 1, 8, fill=False, ec=INK, lw=.66))
        axis.set(xticks=(0, 4, 7), yticks=(0, 4, 7), aspect="equal",
                 xlim=(-.5, 7.5), ylim=(-.5, 7.5))
        axis.tick_params(length=2, pad=1.7)
        panel_tag(axis, "abcd"[i], f"{title} · {name}", y=1.055)
    axes[0].set_ylabel("Maximum DLC")
    figure.text(.481, .049, "Minimum DLC", ha="center", fontsize=9)
    scale_axis = figure.add_axes((.903, .253, .015, .559))
    scale = figure.colorbar(plotted, cax=scale_axis, ticks=(0, 50, 100))
    scale.set_label("Class share (%)", size=8.5)
    scale.solids.set_rasterized(False)
    return figure



def local_composition():
    distribution = rows(STRENGTHENING / "local-minimum-components.csv")
    mixtures = rows(STRENGTHENING / "global-mixture-summary.csv")
    figure = plt.figure(figsize=(COLUMN, 3.10))
    before = figure.add_axes((.207, .588, .320, .268))
    outer = figure.add_axes((.623, .588, .332, .268), sharey=before)
    mixture = figure.add_axes((.207, .148, .748, .211))
    conditions = (("top", "E"), ("top", "AP0"), ("pure", "E"), ("pure", "AP0"))
    rows_at = np.arange(len(conditions))
    for axis, letter, view, title in (
        (before, "a", "pre", "Before proxy"), (outer, "b", "client_outer", "Client outer"),
    ):
        entries = [record(distribution, view=view, condition=category, alignment=origin)
                   for category, origin in conditions]
        assert all(int(row["n"]) == 237 for row in entries)
        axis.axhline(1.5, color=GRID, lw=.6, zorder=.2)
        for y, ((category, _), row) in enumerate(zip(conditions, entries)):
            color = CLASS_COLORS[category]
            for offset, direction, marker in ((-.145, "up", "^"), (.145, "down", "v")):
                low, center, high = [float(row[f"{direction}_mean_p{p}"]) for p in (25, 50, 75)]
                axis.errorbar(center, y + offset, xerr=[[center - low], [high - center]],
                              color=color, marker=marker, mfc=color if direction == "up" else "white",
                              capsize=1.6, lw=.9, ms=4.1, ls="none")
        axis.set(xscale="log", xlim=(1.45, 3000), xticks=(2, 20, 200, 2000),
                 yticks=rows_at, ylim=(3.49, -.49))
        axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}"))
        axis.xaxis.set_minor_locator(NullLocator())
        axis.tick_params(axis="y", length=0)
        grid(axis, "x")
        panel_tag(axis, letter, title, y=1.061)
    before.set_yticklabels(("ToP / SYN", "ToP / app.", "Pure / SYN", "Pure / app."))
    outer.tick_params(labelleft=False)
    figure.text(.573, .494, "Mean event length (B)", ha="center", fontsize=8.5)

    for y, category in enumerate(("top", "pure")):
        entries = [
            record(mixtures, view="client_outer", condition=category, alignment="E", group=group)
            for group in ("units", "global")
        ]
        assert all(int(row["n_bidirectional"]) == 237 for row in entries)
        pooled, full = [float(row["median_logit"]) for row in entries]
        tint = CLASS_COLORS[category]
        mixture.hlines(y, pooled, full, color=tint, lw=1.17)
        mixture.plot(pooled, y, marker="o", ms=4.3, color=tint, mfc="white", ls="none")
        mixture.plot(full, y, marker="s", ms=4.2, color=tint, ls="none")
    crossing = record(rows(STRENGTHENING / "global-mixture-changes.csv"),
                      view="client_outer", alignment="E", condition="top")
    mixture.text(-.79, -.135, f"{crossing['opposite']}/{crossing['count']} cross",
                 ha="center", va="bottom", fontsize=7.45, color=METHODS[TORCLUE][1])
    mixture.axvline(float(np.log(.6)), linestyle=":", lw=.82, color=MUTED)
    mixture.set(xlim=(-1.28, .12), xticks=(-1, -.5, 0), ylim=(1.44, -.42),
                yticks=(0, 1), yticklabels=("ToP", "Pure"),
                xlabel=r"Median log odds of $p$")
    mixture.tick_params(axis="y", length=0)
    grid(mixture, "x")
    panel_tag(mixture, "c", "Outer SYN", y=1.09)
    for center, top, entries in (
        (.565, .98, (("^", "Uplink"), ("v", "Downlink"))),
        (.734, .444, (("o", "Pooled exchanges"), ("s", "Full prefix"))),
    ):
        handles = [Line2D([], [], ls="none", color=INK, marker=mark, ms=4.5,
                          mfc=("white" if mark in ("v", "o") else INK), label=label)
                   for mark, label in entries]
        figure.legend(handles=handles, loc="upper center", ncol=2,
                      bbox_to_anchor=(center, top), handlelength=.9, columnspacing=.63)
    return figure


def timed_records(method):
    return rows(JOINT / SOURCES.get(method, "internal") / "metrics.csv")


def decision_budgets():
    methods = TIMED_METHODS
    times = [budget / 1000 for budget in BUDGETS]
    data = {}
    for method in methods:
        records = timed_records(method)
        data[method] = [
            record(records, method=method, study="site", source="W4m-E",
                   target="W4m", profile="as-frozen", budget_ms=budget)
            for budget in BUDGETS
        ]
        assert all((int(row["n_pure"]), int(row["n_top"])) == (497, 497) for row in data[method])

    data[GLOBAL] = [record(timed_records(GLOBAL), method=GLOBAL, study="site",
                           source="W4m-E", target="W4m", profile="as-frozen", budget_ms=ms)
                    for ms in BUDGETS]
    contrasts = rows(JOINT / "internal/contrasts.csv")
    paired = [record(contrasts, study="site", source="W4m-E", target="W4m", budget_ms=ms,
                     profile="as-frozen", method=TORCLUE, reference=GLOBAL) for ms in BUDGETS]
    figure, axes = plt.subplots(2, 3, figsize=(TEXT, 3.42), sharex=True,
                                gridspec_kw={"height_ratios": (1.26, 1)})
    figure.subplots_adjust(left=.079, right=.982, bottom=.153, top=.812, hspace=.29, wspace=.268)
    metrics = (
        ("tpr_full", "Recall", (0, 106), (0, 25, 50, 75, 100), (-3, 36), (0, 10, 20, 30)),
        ("fpr_full", "False positive rate", (-.26, 110), (0, 1, 3, 10, 30, 100), (-.7, 9.1), (0, 2, 4, 6, 8)),
        ("balanced_correct", "Mean correct coverage", (0, 106), (0, 25, 50, 75, 100),
         (-5, 17), (-4, 0, 4, 8, 12, 16)),
    )
    for index, (field, title, limits, ticks, delta_limits, delta_ticks) in enumerate(metrics):
        full, detail = axes[:, index]
        coords = {}
        for method in methods[::-1]:
            values = [percent(row, field) for row in data[method]]
            assert all(limits[0] <= v <= limits[1] for v in values)
            full.plot(times, values, **(method_marks(method) | {"marker": "none"}))
            coords[method] = list(zip(times, values))
        draw_exact_markers(full, coords)
        key = "delta_" + field
        mid, low, high = [np.array([percent(row, key + suffix) for row in paired])
                          for suffix in ("", "_lo", "_hi")]
        assert np.allclose(mid, [percent(a, field)-percent(b, field)
                                 for a, b in zip(data[TORCLUE], data[GLOBAL])])
        assert np.all((delta_limits[0] <= low) & (low <= mid) & (mid <= high)
                      & (high <= delta_limits[1]))
        detail.axhline(0, color=INK, lw=.85, ls="--")
        detail.errorbar(times, mid, yerr=[mid-low, high-mid], marker="o", color=METHODS[TORCLUE][1],
                        ms=3.9, capsize=2.3, lw=1.13, elinewidth=.96, zorder=3)
        detail.set(ylim=delta_limits, yticks=delta_ticks, xlim=(.91, 11.0))
        detail.set_xscale("log", base=2)
        detail.xaxis.set_major_locator(FixedLocator(times))
        detail.xaxis.set_minor_locator(NullLocator())
        detail.set_xticklabels([f"{time:g}" for time in times])
        if field == "fpr_full":
            full.set_yscale("function", functions=(np.log1p, np.expm1))
            full.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}"))
        full.set(ylim=limits, yticks=ticks)
        grid(full)
        grid(detail)
        panel_tag(full, "abc"[index], title, y=1.061)
    axes[0, 0].set_ylabel("Rate (%)")
    axes[1, 0].set_ylabel("Change (pp)")
    figure.supxlabel("Observation budget (s)", x=.529, y=.011, fontsize=9)
    method_legend(figure, methods, top=.994, columns=5, center=.526)
    return figure


def correct_decision_time():
    methods = TIMED_METHODS
    figure, axis = plt.subplots(figsize=(COLUMN, 2.56))
    figure.subplots_adjust(left=.172, right=.958, bottom=.186, top=.689)
    endpoints = {}
    for method in methods[::-1]:
        group = [
            row for row in rows(JOINT / SOURCES.get(method, "internal") / "decision-cdf.csv")
            if row["study"] == "site" and row["target"] == "W4m" and row["budget_ms"] == "2000"
            and row["profile"] == "as-frozen" and row["method"] == method
        ]
        group.sort(key=lambda row: int(row["through_ms"]))
        end = record(timed_records(method), study="site", source="W4m-E", target="W4m",
                     method=method, profile="as-frozen", budget_ms=2000)
        assert int(group[-1]["through_ms"]) == 2000 and group[-1]["tpr_full"] == end["tpr_full"]
        time = [int(row["through_ms"]) / 1000 for row in group]
        assert np.allclose(time, np.arange(41)/20)
        recall = [percent(row, "tpr_full") for row in group]
        axis.step(time, recall, where="post", **(method_marks(method) | {"marker": "none"}))
        endpoints[method] = [(time[-1], recall[-1])]
    axis.axvline(2, color=MUTED, lw=.75, ls="--", zorder=.7)
    # At the deadline the endpoints are close. Label the exact values in the key.
    draw_exact_markers(axis, endpoints)
    axis.set(xlim=(-.027, 2.10), xticks=(0, .5, 1, 1.5, 2), xlabel="Decision time (s)",
             ylim=(-3, 106), yticks=(0, 25, 50, 75, 100), ylabel="Correct ToP (%)")
    grid(axis)
    # A compact endpoint key separates
    # overlapping final markers without obscuring early decisions.
    for j, method in enumerate(methods):
        share = endpoints[method][0][1]
        y = 81 - 13*j
        axis.plot(.10, y, **(method_marks(method) | {"linestyle": "none"}))
        axis.text(.19, y, f"{share:.2f}%", va="center", ha="left", fontsize=7.7)
    axis.text(.049, 92, "At 2 s", fontsize=7.8, color=MUTED)
    method_legend(figure, methods, top=.997, columns=2, center=.51)
    return figure


def transfer():
    figure, axes = plt.subplots(1, 2, figsize=(TEXT, 2.44), sharey=True)
    figure.subplots_adjust(left=.085, right=.985, bottom=.168, top=.764, wspace=.095)
    sample_counts = {"W1": 2521, "W2": 472, "W4m": 794}
    pairs = [(src, dst) for dst in WORKLOAD_LABELS for src in WORKLOAD_LABELS if src != dst]
    datasets = {m: (rows(JOINT / "echo-workloads/metrics.csv") if m == ECHO else timed_records(m))
                for m in TIMED_METHODS}
    for axis, ms, tag in zip(axes, (2000, 5000), "ab"):
        for i, m in enumerate(TIMED_METHODS):
            panel = [record(datasets[m], study="workload", source=src, target=dst, budget_ms=ms,
                            method=m, profile="as-frozen") for src, dst in pairs]
            assert all(int(row["n"]) == sample_counts[dst] and row["feasible"]=="True"
                       for row, (_,dst) in zip(panel,pairs))
            values = [percent(row, "balanced_correct") for row in panel]
            if m == TORCLUE:
                assert values[::2] == values[1::2]
            axis.bar(np.arange(len(pairs))+(i-2)*.164, values, width=.15, **method_bar_style(m))
        axis.set(xlim=(-.55, 5.55), xticks=np.arange(len(pairs)),
                 xticklabels=[f"{WORKLOAD_LABELS[src]}→{WORKLOAD_LABELS[dst]}" for src,dst in pairs],
                 ylim=(0,105), yticks=(0,25,50,75,100))
        axis.tick_params(axis="x", labelsize=7.6)
        for x in (1.5,3.5):
            axis.axvline(x, color=GRID, lw=.75)
        grid(axis)
        panel_tag(axis, tag, f"{ms//1000} s", y=1.04)
    axes[0].set_ylabel("Mean correct coverage (%)")
    handles = [Rectangle((0, 0), 1, 1, label=METHODS[m][0], **method_bar_style(m)) for m in TIMED_METHODS]
    figure.legend(handles=handles, ncol=len(handles), loc="upper center", bbox_to_anchor=(.525,1.009),
                  handlelength=1.14, handletextpad=.42, columnspacing=1.24)
    return figure


def historical_carrier_ber():
    by_carrier = rows(HORIZONTAL / "by-carrier.csv")
    global_results = rows(STRENGTHENING / "ten-second-global.csv")
    names = ((GLOBAL, GLOBAL), ("nesttor", NESTTOR), ("etbert", ETBERT), ("yatc", "yatc"),
             ("trafficformer", "trafficformer"), ("netmamba", "netmamba"),
             ("tfegnn", "tfegnn"), ("lgbm13", "lgbm13"))
    matrix = np.empty((len(names), len(CARRIERS)))
    for i, (archive, _) in enumerate(names):
        strata = [
            record(global_results, phase="L", carrier=carrier) if archive == GLOBAL
            else record(by_carrier, method=archive, target="L", carrier=carrier)
            for carrier in CARRIERS
        ]
        assert sum(int(row.get("n", row.get("windows"))) for row in strata) == 994
        matrix[i] = [percent(row, "ber") for row in strata]
    assert np.isfinite(matrix).all() and 0 <= matrix.min() <= matrix.max() <= 70
    figure, axis = plt.subplots(figsize=(COLUMN, 2.16))
    figure.subplots_adjust(left=.289, right=.973, bottom=.351, top=.96)
    cmap = PURPLE_SCALE.with_extremes(bad=STRUCTURALLY_EMPTY)
    norm = Normalize(0, 70)
    plotted = axis.pcolormesh(
        np.arange(len(CARRIERS) + 1), np.arange(len(names) + 1), np.ma.masked_invalid(matrix),
        cmap=cmap, norm=norm, edgecolors="white", linewidth=.56,
    )
    for y, x in zip(*np.where(np.isclose(matrix, matrix.min(axis=0)))):
        axis.text(x + .5, y + .5, f"{matrix[y, x]:.1f}", ha="center", va="center", fontsize=8)
    axis.set(ylim=(len(names), 0), xticks=np.arange(len(CARRIERS)) + .5, xticklabels=CARRIER_LABELS,
             yticks=np.arange(len(names)) + .5, yticklabels=[METHODS[method][0] for _, method in names])
    for spine in axis.spines.values():
        spine.set_visible(False)
    axis.tick_params(length=0, pad=2.4)
    scale_axis = figure.add_axes((.363, .228, .537, .045))
    scale = figure.colorbar(plotted, cax=scale_axis, orientation="horizontal", ticks=(0, 35, 70))
    scale.set_label("Late BER (%)", size=8.5, labelpad=2)
    scale.solids.set_rasterized(False)
    return figure



def computational_cost():
    data = rows(REFINEMENT / "efficiency/metrics.csv")
    figure, axes = plt.subplots(2, 1, figsize=(COLUMN, 3.2))
    figure.subplots_adjust(left=.324, right=.961, bottom=.141, top=.881, hspace=1.14)
    positions = np.arange(len(TIMED_METHODS))[::-1]
    for axis, tag in zip(axes, "ab"):
        axis.set(xscale="log", ylim=(-.6, len(TIMED_METHODS)-.4), yticks=positions,
                 yticklabels=[METHODS[m][0] for m in TIMED_METHODS])
        axis.tick_params(axis="y", length=0)
        axis.spines["left"].set_visible(False)
        axis.xaxis.set_minor_locator(NullLocator())
        axis.xaxis.set_major_formatter(FuncFormatter(lambda tick, _: f"{tick:g}"))
        grid(axis, "x")
        for y in positions:
            axis.axhline(y, lw=.45, color=GRID, zorder=0)
        panel_tag(axis, tag, y=1.085)
    speed, throughput = axes
    speed.set(xlim=(.085, 1050), xticks=(.1, 1, 10, 100, 1000), xlabel="Processing time (ms)")
    throughput.set(xlim=(1, 10500), xticks=(1, 10, 100, 1000, 10000), xlabel="Throughput (visits/s)")
    for y,m in zip(positions, TIMED_METHODS):
        row=record(data,method=m,budget_ms=2000)
        assert int(row["visits"]) == 100
        p50,p95,rate=[float(row["with_shared_tcp_replay_"+field]) for field in
                      ("ms_p50","ms_p95","serial_visits_per_s")]
        assert .085<p50<=p95<1050 and 1<rate<10500
        color=METHODS[m][1]
        speed.plot([p50,p95],[y,y],color=color,lw=1.5)
        speed.plot(p50,y,marker="o",ms=4.4,color=color)
        speed.plot(p95,y,marker="|",ms=6.2,mew=1.05,color=color)
        throughput.hlines(y,1,rate,color=color,lw=1.1)
        throughput.plot(rate,y,**(method_marks(m) | {"linestyle":"none", "markerfacecolor":color}))
        throughput.annotate(f"{rate:,.0f}" if rate>=10 else f"{rate:.1f}", (rate,y),
                            xytext=(-6 if rate>1000 else 6,0),textcoords="offset points",
                            fontsize=7.9,va="center",ha="right" if rate>1000 else "left",
                            bbox=dict(fc="white",ec="none",pad=.3))
    handles=[Line2D([],[],color=INK,ls="none",marker=mark,label=name,ms=5)
             for mark,name in (("o","Median"),("|","95th percentile"))]
    figure.legend(handles=handles,loc="upper center",bbox_to_anchor=(.68,.993),ncol=2,
                  handlelength=.79,handletextpad=.35,columnspacing=.68)
    return figure


FIGURES = {
    "torclue-motivation": motivation,
    "torclue-condition-dependence": changes,
    "torclue-alignment": observation_conditions,
    "torclue-two-unit-states": binned_states,
    "torclue-joint-local-states": joint_local_states,
    "torclue-local-composition": local_composition,
    "torclue-decision-performance": decision_budgets,
    "torclue-transfer": transfer,
    "torclue-window-comparison": historical_carrier_ber,
    "torclue-efficiency": computational_cost,
    "torclue-cumulative-decisions": correct_decision_time,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    parser.add_argument("--figure", choices=FIGURES, action="append")
    parser.add_argument("--alignment-only", action="store_true",
                        help="render only the alignment figure")
    parser.add_argument("--check-layout", action="store_true",
                        help="report text collisions and labels outside the vector canvas")
    args = parser.parse_args()
    names = ("torclue-alignment",) if args.alignment_only else (args.figure or FIGURES)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        configure(results=name != "torclue-motivation")
        figure = FIGURES[name]()
        save(figure, args.output_dir / f"{name}.pdf", check_layout=args.check_layout)
        plt.close(figure)


if __name__ == "__main__":
    main()
