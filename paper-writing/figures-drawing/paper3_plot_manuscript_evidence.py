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
    substitution.set(xticks=range(4), xticklabels=("5 s", "Mean", "SD", "10 s"),
                     ylim=(0, 44), yticks=(0, 20, 40), ylabel="BER (%)", xlim=(-.6, 3.6))
    grid(substitution)
    panel_tag(substitution, "a", y=1.045)

    methods = (GLOBAL, ECHO, NESTTOR, LENGTH)
    settings = (
        ("anytls-pad-off", 710, "Padding off", "#c4b6d4", "//"),
        ("anytls-pad-shift", 706, "Size changed", "#8164a0", ""),
    )
    centers = np.array((0, .87, 2.13, 3))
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
    padding.set(xticks=centers, xticklabels=("G", "ECHO", "NestTor", "LS"),
                ylim=(-17, 29), yticks=(-10, 0, 10, 20), ylabel="BER change (pp)", xlim=(-.53, 3.53))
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
        methods = (GLOBAL, ECHO, NESTTOR) if study == "alignment" else (GLOBAL, ECHO, NESTTOR, LENGTH)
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
    methods = (GLOBAL, ECHO, NESTTOR, LENGTH)
    handles = [Rectangle((0, 0), 1, 1, label=METHODS[key][0], **method_bar_style(key)) for key in methods]
    figure.legend(handles=handles, loc="upper center", bbox_to_anchor=(.531, .983),
                  ncol=4, handlelength=1.16, columnspacing=1.06)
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
    figure = plt.figure(figsize=(COLUMN, 2.72))
    bins = np.arange(8)
    syn = figure.add_axes((.153, .62, .381, .217))
    app = figure.add_axes((.597, .62, .381, .217), sharex=syn, sharey=syn)
    for axis, (origin, title), letter in zip((syn, app), LOCAL_ORIGINS, "ab"):
        for offset, (category, name) in zip((-.19, .19), LOCAL_CLASSES):
            color = CLASS_COLORS[category]
            axis.bar(bins + offset, matrices[origin, category].sum(axis=0), width=.33,
                     facecolor=color if category == "top" else "white",
                     edgecolor=color if category == "top" else "#77737f", lw=.75, label=name)
        axis.set(xlim=(-.55, 7.53), ylim=(0, 107), xticks=bins, yticks=(0, 50, 100))
        grid(axis)
        panel_tag(axis, letter, title if origin == "E" else "App. start", y=1.045)
    syn.set_ylabel("Class share (%)")
    app.tick_params(labelleft=False)
    figure.supxlabel("Minimum DLC", x=.566, y=.505, fontsize=9)
    handles, labels = syn.get_legend_handles_labels()
    figure.legend(handles, labels, loc="upper center", bbox_to_anchor=(.566, .982),
                  ncol=2, handlelength=.88, handletextpad=.35, columnspacing=.57)

    axis = figure.add_axes((.153, .134, .825, .261))
    effect = rows(STRENGTHENING / "local-paired-order.csv")
    views = ("pre", "client_outer", "vps_ingress", "vps_egress")
    x = np.arange(len(views))
    for offset, ((origin, title), hatch) in zip((-.17, .17), zip(LOCAL_ORIGINS, ("//", ""))):
        entries = [record(effect, view=view, origin=origin, carrier="all") for view in views]
        assert all(int(row["pairs"]) == 237 for row in entries)
        point, low, high = [np.array([float(row[key]) for row in entries])
                            for key in ("effect", "effect_low", "effect_high")]
        axis.bar(x + offset, point, width=.28, color=ORIGIN_COLORS[origin], ec=INK,
                 hatch=hatch, lw=.56, label=title if origin == "E" else "App. start",
                 yerr=np.array([point - low, high - point]),
                 error_kw={"capsize": 1.5, "elinewidth": .8, "ecolor": INK})
    axis.axhline(0, color=MUTED, lw=.83)
    axis.set(xlim=(-.54, 3.54), ylim=(-1.14, 1.14), yticks=(-1, 0, 1),
             ylabel=r"Paired effect $\delta$", xticks=x,
             xticklabels=("Before\nproxy", "Client\nouter", "Proxy\ningress", "Proxy\negress"))
    grid(axis)
    panel_tag(axis, "c", y=1.044)
    handles, labels = axis.get_legend_handles_labels()
    figure.legend(handles, labels, loc="upper center", bbox_to_anchor=(.71, .469),
                  ncol=2, handlelength=.9, handletextpad=.36, columnspacing=.65)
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
    methods = (TORCLUE, GLOBAL, LOCAL, ECHO, NESTTOR)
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

    figure, axes = plt.subplots(2, 3, figsize=(COMPACT_FIGURE_WIDTH, 3.10),
                                gridspec_kw={"height_ratios": (1.28, 1)})
    figure.subplots_adjust(left=.091, right=.981, bottom=.142, top=.799, hspace=.72, wspace=.34)
    metrics = (
        ("tpr_full", "Recall (%)", (0, 105), (0, 25, 50, 75, 100), (96, 100.4), (96, 98, 100)),
        ("fpr_full", "FPR (%)", (-.85, 12.2), (0, 3, 6, 9, 12), (-.24, 2.55), (0, 1, 2)),
        ("balanced_correct", "Mean correct coverage (%)", (0, 105), (0, 25, 50, 75, 100),
         (94, 100.5), (94, 96, 98, 100)),
    )
    for index, (field, label, limits, ticks, zoom, zoom_ticks) in enumerate(metrics):
        full, detail = axes[:, index]
        full.add_patch(Rectangle((3, max(zoom[0], 0)), 7, zoom[1] - max(zoom[0], 0),
                                 fc="none", ec="#84808c", lw=.6, ls=(0, (3, 2)), zorder=.5))
        for axis, view_times, yrange, yticks in (
            (full, times, limits, ticks), (detail, times[3:], zoom, zoom_ticks),
        ):
            coords = {}
            for method in methods[::-1]:
                values = [percent(row, field) for row in data[method]][-len(view_times):]
                axis.plot(view_times, values, **(method_marks(method) | {"marker": "none"}))
                coords[method] = [(t, v) for t, v in zip(view_times, values)
                                  if yrange[0] <= v <= yrange[1]]
            draw_exact_markers(axis, coords)
            axis.set_xscale("log", base=2)
            axis.xaxis.set_major_locator(FixedLocator(view_times))
            axis.xaxis.set_minor_locator(NullLocator())
            xlimits = (.94, 10.73) if axis == full else (2.76, 10.73)
            axis.set(xlim=xlimits, xticklabels=[f"{time:g}" for time in view_times],
                     ylim=yrange, yticks=yticks)
            grid(axis)
        full.set_ylabel(label)
        panel_tag(full, "abc"[index], y=1.035)
    axes[1, 0].text(0, 1.065, "Detail at 3–10 s", transform=axes[1, 0].transAxes,
                    fontsize=8.15, ha="left", va="bottom")
    figure.supxlabel("Observation budget (s)", x=.535, y=.021, fontsize=9)
    method_legend(figure, methods, top=.991, columns=3, center=.53)
    return figure


def correct_decision_time():
    methods = (TORCLUE, GLOBAL, CONFIRM, ECHO)
    figure, axis = plt.subplots(figsize=(COLUMN, 2.24))
    figure.subplots_adjust(left=.172, right=.958, bottom=.211, top=.729)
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
        time = [0] + [int(row["through_ms"]) / 1000 for row in group]
        recall = [0] + [percent(row, "tpr_full") for row in group]
        axis.step(time, recall, where="post", **(method_marks(method) | {"marker": "none"}))
        endpoints[method] = [(time[-1], recall[-1])]
    axis.axvline(2, color=MUTED, lw=.75, ls="--", zorder=.7)
    draw_exact_markers(axis, endpoints)
    axis.set(xlim=(-.027, 2.10), xticks=(0, .5, 1, 1.5, 2), xlabel="Decision time (s)",
             ylim=(-3, 106), yticks=(0, 25, 50, 75, 100), ylabel="Correct ToP (%)")
    grid(axis)
    inset = figure.add_axes((.265, .477, .235, .174), facecolor="white")
    for spine in inset.spines.values():
        spine.set(visible=True, color=GRID, linewidth=.6)
    draw_exact_markers(inset, {method: endpoints[method] for method in (GLOBAL, CONFIRM)})
    inset.set(xlim=(1.78, 2.22), xticks=(), ylim=(77.8, 80.2), yticks=(78, 79, 80))
    inset.tick_params(length=1.9, pad=2)
    inset.set_title("At 2 s", fontsize=8.1, pad=3)
    grid(inset)
    method_legend(figure, methods, top=.982, columns=2, center=.541)
    return figure


def transfer():
    figure, (workloads, carriers) = plt.subplots(
        1, 2, figsize=(COMPACT_FIGURE_WIDTH, 2.20),
        gridspec_kw={"width_ratios": (1.36, 1)}, sharey=True,
    )
    figure.subplots_adjust(left=.089, right=.983, bottom=.24, top=.716, wspace=.23)
    fold_rows = {ECHO: rows(JOINT / "echo-workloads/metrics.csv"), NESTTOR: timed_records(NESTTOR)}
    global_rows = timed_records(GLOBAL)
    sample_counts = {"W1": 2521, "W2": 472, "W4m": 794}
    directions = [(source, target) for target in WORKLOAD_LABELS for source in WORKLOAD_LABELS
                  if source != target]
    heights = {}
    for method, result in ((ECHO, fold_rows[ECHO]), (NESTTOR, fold_rows[NESTTOR]), (GLOBAL, global_rows)):
        estimates = []
        for source, target in directions:
            row = record(result, study="workload", source=source, target=target,
                         budget_ms=5000, method=method, profile="as-frozen")
            assert int(row["n"]) == sample_counts[target]
            estimates.append(percent(row, "balanced_correct"))
        if method == GLOBAL:
            assert estimates[::2] == estimates[1::2]
        heights[method] = estimates
    x = np.arange(len(directions))
    for offset, key in zip((-.25, 0, .25), (ECHO, NESTTOR, GLOBAL)):
        workloads.bar(x + offset, heights[key], width=.213, label=METHODS[key][0],
                      **method_bar_style(key))
    workloads.set(xlim=(-.56, len(directions) - .44), xticks=x,
                  xticklabels=[f"{WORKLOAD_LABELS[source]}→{WORKLOAD_LABELS[target]}"
                               for source, target in directions],
                  ylabel="Mean correct coverage (%)")
    workloads.tick_params(axis="x", labelsize=8, pad=2)
    panel_tag(workloads, "a", "Across workloads", y=1.065)
    handles, keys = workloads.get_legend_handles_labels()
    figure.legend(handles, keys, loc="upper center", bbox_to_anchor=(.315, .987),
                  ncol=3, handlelength=1.17, columnspacing=.78)

    scores = {GLOBAL: [], CONFIRM: []}
    for carrier, n in zip(CARRIERS, (200, 200, 198, 196, 200)):
        base, confirmed = [
            record(global_rows, study="carrier", source=f"W4m-exclude-{carrier}", target=carrier,
                   budget_ms=2000, method=method, profile="source-FPR-5%")
            for method in ("R1b-source", CONFIRM)
        ]
        assert all(int(row["n"]) == n and row["feasible"] == "True" for row in (base, confirmed))
        assert base["fpr_full"] == confirmed["fpr_full"]
        scores[GLOBAL].append(percent(base, "tpr_full"))
        scores[CONFIRM].append(percent(confirmed, "tpr_full"))
    x = np.arange(len(CARRIERS))
    for offset, method, label in (
        (-.19, GLOBAL, "TorClue-Global (cal.)"), (.19, CONFIRM, "TorClue-Confirm"),
    ):
        carriers.bar(x + offset, scores[method], width=.30, label=label, **method_bar_style(method))
    carriers.set(xlim=(-.55, 4.55), xticks=x,
                 xticklabels=("SS", "Trojan", "VMess\n+TLS", "VLESS\n+TLS", "VLESS\n+REALITY"),
                 ylabel="Recall (%)")
    carriers.tick_params(axis="x", labelsize=8, pad=2)
    carriers.tick_params(axis="y", labelleft=True)
    panel_tag(carriers, "b", "Held-out carriers", y=1.065)
    handles, keys = carriers.get_legend_handles_labels()
    figure.legend(handles, keys, loc="upper center", bbox_to_anchor=(.813, .987),
                  ncol=1, handlelength=1.17, borderaxespad=.1, labelspacing=.26)
    for axis in (workloads, carriers):
        axis.set(ylim=(0, 105), yticks=(0, 25, 50, 75, 100))
        grid(axis)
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
    methods = (TORCLUE, GLOBAL, LOCAL, CASCADE, ECHO, NESTTOR, ETBERT)
    series = [record(data, method=method, budget_ms=2000) for method in methods]
    assert all(int(row["visits"]) == 100 for row in series)
    figure = plt.figure(figsize=(COLUMN, 3.47))
    speed = figure.add_axes((.318, .616, .648, .264))
    memory = figure.add_axes((.318, .148, .648, .267), sharey=speed)
    positions = np.arange(len(methods))[::-1]
    for axis, tag in ((speed, "a"), (memory, "b")):
        axis.set(xscale="log", ylim=(-.54, len(methods) - .46), yticks=positions,
                 yticklabels=[METHODS[method][0] for method in methods])
        axis.spines["left"].set_visible(False)
        axis.tick_params(axis="y", length=0)
        axis.xaxis.set_minor_locator(NullLocator())
        axis.xaxis.set_major_formatter(FuncFormatter(lambda tick, _: f"{tick:g}"))
        grid(axis, "x")
        for position in positions:
            axis.axhline(position, lw=.42, color=GRID, zorder=0)
        panel_tag(axis, tag, y=1.051)
    speed.set(xlim=(.017, 1100), xticks=(.02, .1, 1, 10, 100, 1000),
              xlabel="Processing time (ms)")
    memory.set(xlim=(180, 9250), xticks=(200, 500, 1000, 2000, 5000),
               xlabel="State or input buffer (B)")
    for y, method, row in zip(positions, methods, series):
        tint = METHODS[method][1]
        median = float(row["with_shared_tcp_replay_ms_p50"])
        p95 = float(row["with_shared_tcp_replay_ms_p95"])
        decoded = float(row["process_ms_p50"])
        speed.plot((decoded, median), (y, y), color=tint, lw=.9, linestyle=":", zorder=2)
        speed.plot(decoded, y, marker="o", mec=tint, mfc="white", ms=5, ls="none", zorder=3)
        speed.plot((median, p95), (y, y), color=tint, linewidth=1.2, zorder=2)
        speed.plot(median, y, marker="o", color=tint, ms=3.45, ls="none", zorder=4)
        speed.plot(p95, y, marker="|", color=tint, ms=6.6, mew=1.02, ls="none", zorder=4)
        state = float(row["online_bytes_p50"])
        buffer = float(row["buffer_bytes_p50"])
        assert (state > 0) != (buffer > 0)
        memory.plot(state or buffer, y, marker="o" if state else "s", ms=4.8,
                    mec=tint, mfc=tint if state else "white", mew=.9, ls="none")
    for top, entries in (
        (.995, (("o", "white", "Events P50"), ("o", INK, "Replay P50"), ("|", INK, "Replay P95"))),
        (.508, (("o", INK, "Behavioral state"), ("s", "white", "Native buffer"))),
    ):
        handles = [Line2D([], [], ls="none", color=INK, marker=marker, mfc=fill,
                          ms=4.65, label=label) for marker, fill, label in entries]
        figure.legend(handles=handles, loc="upper center", bbox_to_anchor=(.608, top),
                      ncol=len(entries), handlelength=.89, columnspacing=.66, handletextpad=.42)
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
