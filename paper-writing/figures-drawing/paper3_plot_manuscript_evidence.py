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
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Rectangle
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
import numpy as np

from torclue_plot_style import (
    COLUMN, TEXT, CLASS_COLORS, ERROR, FREQUENCY, GRID, INK, MUTED, ORIGIN_COLORS,
    PERFORMANCE, PURE, RESULT_METHODS as METHODS, TOP, configure, draw_exact_markers,
    grid, method_legend, method_marks, panel_tag, save,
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

GLOBAL = "R1b-frozen"
LOCAL = "two-units-minimum"
TORCLUE = "TorClue-basic"
CONFIRM = "TorClue-confirmed"
CASCADE = "confidence-cascade"
ECHO = "ECHO-dist-LR"
NESTTOR = "NestTor-PAST-HGB"
ETBERT = "ET-BERT-pooled"
LENGTH = "F3"
WORKLOADS = ("W1", "W2", "W4m")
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
    source = MAIN / "paper3-unified-framework-20261201T113020Z/evidence-comparisons.csv"
    item = record(rows(source), source="workload/W2/full/tcp", target="workload/W4m/full/tcp",
                  feature="connections", basis="site_carrier_overlap")
    assert int(item["common_blocks"]) == 42 and int(item["common_sites"]) == 21
    figure = plt.figure(figsize=(COLUMN, 2.20))
    paths = figure.add_axes((.03, .59, .94, .32), xlim=(0, 1), ylim=(0, 1))
    paths.set_axis_off()
    panel_tag(paths, "a", y=.98)
    route(paths, .68, "Web client", "Web server", PURE)
    route(paths, .32, "Tor client", "Tor entry", TOP)

    axis = figure.add_axes((.16, .11, .80, .39))
    panel_tag(axis, "b", y=.99)
    labels = ("W2", "W4m")
    bars = [percent(item, f"{side}_order") for side in ("source", "target")]
    lows = [percent(item, f"{side}_low") for side in ("source", "target")]
    highs = [percent(item, f"{side}_high") for side in ("source", "target")]
    x = np.arange(len(labels))
    axis.bar(x, bars, width=.33, color=TOP, edgecolor=INK, linewidth=.55,
             yerr=np.array([np.array(bars) - lows, np.array(highs) - bars]),
             error_kw={"elinewidth": .9, "capsize": 2.4, "color": INK, "zorder": 4})
    axis.axhline(50, color=MUTED, linestyle="--", linewidth=.8)
    for index, (value, offset) in enumerate(zip(bars, (15, -22))):
        axis.text(index, value + offset, f"{value:.1f}", ha="center", va="center",
                  color=INK if offset > 0 else "white", fontsize=8)
    axis.set(xlim=(-.66, 1.66), xticks=x, xticklabels=labels)
    finite_percent_axes(axis, 112, (0, 50, 100), "ToP win rate (%)")
    return figure


def changes():
    metrics = rows(REFINEMENT / "mechanism/mechanism-metrics.csv")
    contrasts = rows(REFINEMENT / "mechanism/mechanism-contrasts.csv")
    figure = plt.figure(figsize=(TEXT, 3.02))
    span = figure.add_axes((.135, .665, .315, .202))
    composition = figure.add_axes((.135, .166, .315, .243))
    padding_axes = [figure.add_axes((left, .238, .156, .548)) for left in (.623, .817)]
    for y, (cohort, n) in enumerate((("late-all", 646), ("late-constant-connections", 409))):
        windows = [
            record(metrics, **LATE, cohort=cohort, support="registered", budget_ms=budget, method=LENGTH)
            for budget in (5000, 10000)
        ]
        assert all(int(row["n"]) == n for row in windows)
        first, last = [percent(row, "ber_decided") for row in windows]
        span.hlines(y, first, last, color=MUTED, lw=1.1)
        span.plot(first, y, marker="o", ms=4.2, mfc="white", mec=INK, ls="none")
        span.plot(last, y, marker="s", ms=4.2, color=INK, ls="none")
    span.set(xlim=(-2, 42), xticks=(0, 10, 20, 30, 40), xlabel="BER (%)",
             yticks=(0, 1), yticklabels=("All 646 visits", "409 fixed IDs"), ylim=(1.55, -.55))
    grid(span, "x")
    panel_tag(span, "a", "W4m observation span", y=1.08)
    legend = [Line2D([], [], ls="none", marker=marker, ms=4.2, color=INK, mfc=fill, label=label)
              for marker, fill, label in (("o", "white", "5 s"), ("s", INK, "10 s"))]
    figure.legend(handles=legend, loc="upper center", bbox_to_anchor=(.31, .995), ncol=2,
                  handlelength=.9)

    methods = (GLOBAL, ECHO, NESTTOR, LENGTH)
    settings = (("anytls-pad-off", 710, "Padding off"), ("anytls-pad-shift", 706, "Size change"))
    for index, (axis, (cohort, n, name)) in enumerate(zip(padding_axes, settings)):
        for y, method in enumerate(methods):
            row = record(contrasts, study="configuration", support="common", profile="as-frozen",
                         budget_ms=2000, cohort=cohort, method=method)
            assert int(row["n"]) == n
            point, low, high = [percent(row, key) for key in ("delta_ber", "delta_ber_lo", "delta_ber_hi")]
            marks = method_marks(method)
            axis.errorbar(point, y, xerr=[[point - low], [high - point]],
                          marker=marks["marker"], color=marks["color"], ms=4.6,
                          markerfacecolor=marks["markerfacecolor"], linestyle="none",
                          capsize=1.8, elinewidth=1.05)
        axis.axvline(0, color=MUTED, lw=.74, ls=":")
        axis.set(xlim=(-17, 29), xticks=(-10, 0, 10, 20),
                 yticks=range(len(methods)), ylim=(3.55, -.55))
        axis.set_yticklabels([METHODS[k][0] for k in methods] if index == 0 else [])
        axis.tick_params(axis="y", length=0)
        axis.set_title(name, fontsize=8.5, pad=5)
        grid(axis, "x")
    figure.text(.623, .895, "(b)  AnyTLS at 2 s", fontsize=8.5)
    figure.text(.80, .105, "BER change (pp)", ha="center", fontsize=9)

    work = rows(STRENGTHENING / "length-frozen-sensitivity.csv")
    samples = [record(work, change=name) for name in ("original5", "mean-change", "spread-change", "complete10")]
    assert all(int(row["n"]) == 409 for row in samples)
    rates = [percent(row, "ber") for row in samples]
    composition.bar(
        range(4), rates, width=.59,
        color=("#c3cbd1", "#c3cbd1", METHODS[TORCLUE][1], "white"),
        edgecolor=INK, lw=.75,
    )
    for i, value in enumerate(rates):
        composition.text(i, value + .9, f"{value:.2f}", ha="center", va="bottom", fontsize=8)
    composition.set(xticks=range(4), xticklabels=("5 s", "Mean", "Std. dev.", "10 s"), xlim=(-.6, 3.6))
    finite_percent_axes(composition, 45, (0, 20, 40), "BER (%)")
    panel_tag(composition, "c", "Length Statistics", y=1.08)
    return figure


def observation_conditions():
    data = rows(REFINEMENT / "mechanism/mechanism-metrics.csv")
    figure, axes = plt.subplots(2, 2, figsize=(TEXT, 3.16), sharey=True)
    figure.subplots_adjust(left=.102, right=.974, bottom=.125, top=.805, wspace=.25, hspace=.61)
    conditions = (
        ("alignment", "global", ("E", "AP"), 2000, 978, "2 s", ("SYN", "App. start")),
        ("alignment", "global", ("E", "AP"), 5000, 990, "5 s", ("SYN", "App. start")),
        ("position-span", "late-all", ("E", "M", "L"), 5000, 627, "5 s", ("Early", "Middle", "Late")),
        ("position-span", "late-all", ("E", "M", "L"), 10000, 627, "10 s", ("Early", "Middle", "Late")),
    )
    for index, (axis, condition) in enumerate(zip(axes.flat, conditions)):
        study, cohort, origins, budget, n, title, labels = condition
        methods = (GLOBAL, ECHO, NESTTOR) if study == "alignment" else (GLOBAL, ECHO, NESTTOR, LENGTH)
        for origin in range(len(origins)):
            axis.axvline(origin, color=GRID, lw=.5, zorder=.3)
        for method_index, method in enumerate(methods):
            values = []
            for origin in origins:
                row = record(data, study=study, cohort=cohort, support="common", position=origin,
                             budget_ms=budget, method=method, profile="as-frozen")
                assert int(row["n"]) == n and float(row["balanced_pending"]) == 0
                values.append(percent(row, "ber_decided"))
            x = np.arange(len(origins)) + (method_index - (len(methods) - 1) / 2) * .14
            style = method_marks(method)
            if study == "position-span":
                style.update(linestyle="none", markersize=4.75)
            axis.plot(x, values, **style)
        panel_tag(axis, "abcd"[index], title, y=1.045)
        axis.set(xticks=np.arange(len(origins)), xticklabels=labels,
                 xlim=(-.42, len(origins) - .58), yticks=(0, 15, 30, 45), ylim=(-2.4, 56))
        axis.axhline(0, color="#a5adb3", lw=.58, zorder=.4)
        grid(axis)
    figure.supylabel("BER (%)", x=.022, y=.467, fontsize=9)
    method_legend(figure, (GLOBAL, ECHO, NESTTOR, LENGTH), top=.983, center=.525)
    return figure


def binned_states():
    data = rows(EARLY / "early-states/view-state-distribution.csv")
    figure = plt.figure(figsize=(TEXT, 3.86))
    bins = np.arange(8)
    origins = (("E", "SYN"), ("AP0", "Application start"))
    classes = (("top", "ToP"), ("pure", "Pure Proxy"))
    matrices = {}
    for origin, _ in origins:
        for category, _ in classes:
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

    margins = [
        figure.add_axes((left, .593, .195, .267)) for left in (.098, .321)
    ]
    for index, (axis, (origin, title)) in enumerate(zip(margins, origins)):
        for offset, (category, _) in zip((-.19, .19), classes):
            axis.bar(bins + offset, matrices[origin, category].sum(axis=0), width=.32,
                     facecolor=CLASS_COLORS[category] if category == "top" else "white",
                     edgecolor=CLASS_COLORS[category], lw=.88)
        axis.set(xlim=(-.55, 7.53), ylim=(0, 107), xticks=bins, yticks=(0, 50, 100))
        if index == 0:
            axis.set_ylabel("Visits within class (%)")
        else:
            axis.tick_params(labelleft=False)
        axis.axvspan(-.49, .49, color=GRID, alpha=.27, zorder=0)
        grid(axis)
        panel_tag(axis, "ab"[index], title, y=1.056)
    figure.text(.306, .492, "Minimum unit bin", ha="center", fontsize=9)
    class_handles = [
        Rectangle((0, 0), 1, 1, fc=CLASS_COLORS[k] if k == "top" else "white",
                  ec=CLASS_COLORS[k], label=label, lw=.85)
        for k, label in classes
    ]
    figure.legend(handles=class_handles, loc="upper center", bbox_to_anchor=(.305, .993),
                  ncol=2, handlelength=1.1)

    effect_axis = figure.add_axes((.66, .593, .314, .267))
    effect_axis.axvline(0, color=MUTED, lw=.7, ls=":")
    effect = rows(STRENGTHENING / "local-paired-order.csv")
    views = ("pre", "client_outer", "vps_ingress", "vps_egress")
    for i, view in enumerate(views):
        entries = [record(effect, view=view, origin=origin, carrier="all") for origin, _ in origins]
        assert all(int(row["pairs"]) == 237 for row in entries)
        values = [float(row["effect"]) for row in entries]
        ys = (i - .11, i + .11)
        effect_axis.plot(values, ys, color="#a9afb6", lw=1, zorder=1)
        for j, ((key, _), row, value) in enumerate(zip(origins, entries, values)):
            low, high = float(row["effect_low"]), float(row["effect_high"])
            effect_axis.errorbar(
                value, ys[j], xerr=[[value - low], [high - value]], color=ORIGIN_COLORS[key],
                marker=("o", "s")[j], mfc="white" if j == 0 else ORIGIN_COLORS[key],
                ms=4.5, capsize=1.6, elinewidth=.95, ls="none", zorder=3,
            )
    effect_axis.set(xlim=(-1.13, 1.13), xticks=(-1, -.5, 0, .5, 1),
                    xticklabels=("−1", "−0.5", "0", "+0.5", "+1"), ylim=(3.56, -.56),
                    yticks=range(4), yticklabels=("Pre-proxy", "Client outer", "Proxy ingress", "Proxy egress"),
                    xlabel=r"Paired effect $\delta$")
    effect_axis.tick_params(axis="y", length=0)
    grid(effect_axis, "x")
    panel_tag(effect_axis, "c", "Four observation points", y=1.056)
    origin_handles = [
        Line2D([], [], ls="none", marker=marker, ms=4.3, color=ORIGIN_COLORS[key],
               mfc=fill, label=text)
        for (key, text), marker, fill in zip(origins, ("o", "s"), ("white", ORIGIN_COLORS["AP0"]))
    ]
    figure.legend(handles=origin_handles, loc="upper center", bbox_to_anchor=(.817, .993),
                  ncol=2, handlelength=.9)

    state_axes = figure.add_gridspec(1, 4, left=.10, right=.893, bottom=.126, top=.397, wspace=.23)
    valid = np.tri(8, dtype=bool)
    cmap = FREQUENCY.with_extremes(bad="#e5e8eb")
    panels = [(origin, time, category, label)
              for origin, time in origins for category, label in classes]
    for i, (origin, time, category, label) in enumerate(panels):
        axis = figure.add_subplot(state_axes[i])
        plotted = axis.pcolormesh(
            np.arange(9) - .5, np.arange(9) - .5,
            np.ma.masked_where(~valid, matrices[origin, category]),
            cmap=cmap, norm=Normalize(0, 100), edgecolors="white", linewidth=.3,
        )
        axis.add_patch(Rectangle((-.5, -.5), 1, 8, fill=False, ec=INK, lw=.7))
        axis.set(xticks=(0, 2, 4, 7), yticks=(0, 2, 4, 7), aspect="equal",
                 xlim=(-.5, 7.5), ylim=(-.5, 7.5))
        if i == 0:
            axis.set_ylabel("Maximum unit bin")
        else:
            axis.tick_params(labelleft=False)
        axis.tick_params(length=2, pad=1.7)
        panel_tag(axis, "defg"[i], f"{'App.' if origin == 'AP0' else time} · {label}", y=1.046)
    figure.text(.50, .049, "Minimum unit bin", ha="center", fontsize=9)
    scale_axis = figure.add_axes((.916, .128, .014, .264))
    scale = figure.colorbar(plotted, cax=scale_axis, ticks=(0, 50, 100))
    scale.set_label("Class share (%)", size=8.5)
    scale.solids.set_rasterized(False)
    return figure


def local_composition():
    distribution = rows(STRENGTHENING / "local-minimum-components.csv")
    mixtures = rows(STRENGTHENING / "global-mixture-summary.csv")
    figure = plt.figure(figsize=(TEXT, 2.52))
    before = figure.add_axes((.138, .261, .235, .494))
    outer = figure.add_axes((.417, .261, .235, .494))
    mixture = figure.add_axes((.769, .261, .205, .494))
    conditions = (("top", "E"), ("top", "AP0"), ("pure", "E"), ("pure", "AP0"))
    rows_at = np.arange(len(conditions))
    for axis, letter, view, title in (
        (before, "a", "pre", "Before proxy"), (outer, "b", "client_outer", "Client outer"),
    ):
        entries = [record(distribution, view=view, condition=category, alignment=origin)
                   for category, origin in conditions]
        assert all(int(row["n"]) == 237 for row in entries)
        axis.axhspan(1.5, 3.49, color="#f3f5f7", zorder=.2)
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
        panel_tag(axis, letter, title, y=1.08)
    before.set_yticklabels(("ToP / SYN", "ToP / app.", "Pure / SYN", "Pure / app."))
    outer.tick_params(labelleft=False)
    figure.text(.397, .084, "Median directional mean length (B)", ha="center", fontsize=9)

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
    boundary = float(np.log(.6))
    mixture.axvline(boundary, linestyle=":", lw=.82, color=MUTED)
    mixture.text(boundary, 1.045, "Global cut", transform=mixture.get_xaxis_transform(),
                 fontsize=7.9, ha="center", va="bottom", color=MUTED)
    mixture.set(xlim=(-1.28, .12), xticks=(-1, -.5, 0), ylim=(1.44, -.42),
                yticks=(0, 1), yticklabels=("ToP", "Pure"),
                xlabel=r"Median logit of $p$")
    mixture.tick_params(axis="y", length=0)
    grid(mixture, "x")
    panel_tag(mixture, "c", "Outer SYN window", y=1.20)
    for center, entries in (
        (.395, (("^", "Uplink"), ("v", "Downlink"))),
        (.868, (("o", "Two units"), ("s", "Whole prefix"))),
    ):
        handles = [Line2D([], [], ls="none", color=INK, marker=mark, ms=4.5,
                          mfc=("white" if mark in ("v", "o") else INK), label=label)
                   for mark, label in entries]
        figure.legend(handles=handles, loc="upper center", ncol=2,
                      bbox_to_anchor=(center, .991), handlelength=.9, columnspacing=.67)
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

    figure, axes = plt.subplots(2, 3, figsize=(TEXT, 3.48),
                                gridspec_kw={"height_ratios": (1.28, 1)})
    figure.subplots_adjust(left=.089, right=.981, bottom=.136, top=.807, hspace=.67, wspace=.32)
    metrics = (
        ("tpr_full", "Recall (%)", (0, 105), (0, 25, 50, 75, 100), (96, 100.4), (96, 98, 100)),
        ("fpr_full", "FPR (%)", (-.45, 12.2), (0, 3, 6, 9, 12), (-.14, 2.55), (0, 1, 2)),
        ("balanced_correct", "Mean correct coverage (%)", (0, 105), (0, 25, 50, 75, 100),
         (94, 100.5), (94, 96, 98, 100)),
    )
    for index, (field, label, limits, ticks, zoom, zoom_ticks) in enumerate(metrics):
        full, detail = axes[:, index]
        full.add_patch(Rectangle((3, max(zoom[0], 0)), 7, zoom[1] - max(zoom[0], 0),
                                 fc="#e8eef3", ec="#8b97a1", lw=.55, zorder=.5))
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
        detail.set_facecolor("#f6f8fa")
    axes[1, 0].text(0, 1.065, "Shaded ranges at 3–10 s", transform=axes[1, 0].transAxes,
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
    axis.axvline(2, color="#a5adb4", lw=.85, ls="--", zorder=.7)
    draw_exact_markers(axis, endpoints)
    axis.set(xlim=(-.027, 2.10), xticks=(0, .5, 1, 1.5, 2), xlabel="Decision time (s)",
             ylim=(-3, 106), yticks=(0, 25, 50, 75, 100), ylabel="Correct ToP (%)")
    grid(axis)
    inset = figure.add_axes((.265, .477, .235, .174), facecolor="#f3f5f7")
    draw_exact_markers(inset, {method: endpoints[method] for method in (GLOBAL, CONFIRM)})
    inset.set(xlim=(1.78, 2.22), xticks=(), ylim=(77.8, 80.2), yticks=(78, 79, 80))
    inset.tick_params(length=1.9, pad=2)
    inset.set_title("At 2 s", fontsize=8.1, pad=3)
    grid(inset)
    method_legend(figure, methods, top=.982, columns=2, center=.541)
    return figure


def matrix_heatmap(axis, matrix, norm, cmap, *, labels=None, missing=""):
    image = axis.pcolormesh(
        np.arange(matrix.shape[1] + 1), np.arange(matrix.shape[0] + 1), np.ma.masked_invalid(matrix),
        cmap=cmap, norm=norm, edgecolors="white", linewidth=.56,
    )
    axis.set_facecolor("#e6e9eb")
    for (y, x), value in np.ndenumerate(matrix):
        if not np.isfinite(value):
            axis.text(x + .5, y + .5, missing, ha="center", va="center", fontsize=8, color=MUTED)
        elif labels is None or labels[y, x]:
            red, green, blue, _ = cmap(norm(value))
            luminance = .2126 * red + .7152 * green + .0722 * blue
            axis.text(x + .5, y + .5, f"{value:.1f}", ha="center", va="center",
                      fontsize=8, color="white" if luminance < .53 else INK)
    for spine in axis.spines.values():
        spine.set_visible(False)
    axis.tick_params(length=0)
    axis.set_ylim(matrix.shape[0], 0)
    return image


def transfer():
    figure = plt.figure(figsize=(TEXT, 3.07))
    fold_rows = {ECHO: rows(JOINT / "echo-workloads/metrics.csv"), NESTTOR: timed_records(NESTTOR)}
    sample_counts = {"W1": 2521, "W2": 472, "W4m": 794}
    tables = {}
    for method in (ECHO, NESTTOR):
        matrix = np.full((3, 3), np.nan)
        for i, source in enumerate(WORKLOADS):
            for j, target in enumerate(WORKLOADS):
                if source != target:
                    row = record(fold_rows[method], study="workload", source=source, target=target,
                                 budget_ms=5000, method=method, profile="as-frozen")
                    assert int(row["n"]) == sample_counts[target]
                    matrix[i, j] = percent(row, "balanced_correct")
        tables[method] = matrix
    global_rows = timed_records(GLOBAL)
    coverage = []
    for target in WORKLOADS:
        estimates = [
            record(global_rows, study="workload", source=source, target=target, budget_ms=5000,
                   method=GLOBAL, profile="as-frozen") for source in WORKLOADS if source != target
        ]
        assert all(int(row["n"]) == sample_counts[target] for row in estimates)
        value, = {percent(row, "balanced_correct") for row in estimates}
        coverage.append(value)
    worst = min(min(coverage), *(np.nanmin(matrix) for matrix in tables.values()))
    floor = 5 * np.floor(worst / 5)
    assert 0 <= floor < 100 and max(max(coverage), *(np.nanmax(m) for m in tables.values())) <= 100
    norm = Normalize(floor, 100)

    for index, (method, left, tag) in enumerate(((ECHO, .105, "a"), (NESTTOR, .313, "b"))):
        axis = figure.add_axes((left, .526, .177, .333))
        plotted = matrix_heatmap(axis, tables[method], norm, PERFORMANCE, missing="—")
        axis.set(xticks=np.arange(3) + .5, xticklabels=WORKLOADS, yticks=np.arange(3) + .5,
                 yticklabels=WORKLOADS if index == 0 else ())
        if index == 0:
            axis.set_ylabel("Source workload")
        panel_tag(axis, tag, METHODS[method][0], y=1.07)

    fixed = figure.add_axes((.211, .276, .177, .111))
    matrix_heatmap(fixed, np.array([coverage]), norm, PERFORMANCE)
    fixed.set(xticks=np.arange(3) + .5, xticklabels=WORKLOADS, yticks=())
    panel_tag(fixed, "c", "TorClue-Global", y=1.11)
    figure.text(.30, .179, "Target workload", ha="center", fontsize=8.5)
    cax = figure.add_axes((.11, .111, .373, .025))
    scale = figure.colorbar(plotted, cax=cax, orientation="horizontal", ticks=(floor, 80, 100))
    scale.set_label("Mean correct coverage (%)", labelpad=2, size=8.2)
    scale.solids.set_rasterized(False)

    axis = figure.add_axes((.661, .275, .314, .501))
    positions = np.arange(len(CARRIERS))
    markers = {GLOBAL: [], CONFIRM: []}
    for y, (carrier, n) in enumerate(zip(CARRIERS, (200, 200, 198, 196, 200))):
        base, confirmed = [
            record(global_rows, study="carrier", source=f"W4m-exclude-{carrier}", target=carrier,
                   budget_ms=2000, method=method, profile="source-FPR-5%")
            for method in ("R1b-source", CONFIRM)
        ]
        assert all(int(row["n"]) == n and row["feasible"] == "True" for row in (base, confirmed))
        assert base["fpr_full"] == confirmed["fpr_full"]
        first, last = percent(base, "tpr_full"), percent(confirmed, "tpr_full")
        axis.hlines(y, first, last, color="#a3aab1", lw=1.1, zorder=2)
        markers[GLOBAL].append((first, y))
        markers[CONFIRM].append((last, y))
    draw_exact_markers(axis, markers)
    axis.set(xlim=(43, 103), xticks=(50, 75, 100), xlabel="Recall (%)",
             yticks=positions, yticklabels=("SS", "Trojan", "VMess+TLS", "VLESS+TLS", "VLESS+REALITY"),
             ylim=(4.55, -.55))
    axis.tick_params(axis="y", length=0)
    grid(axis, "x")
    panel_tag(axis, "d", "Held-out carriers", y=1.07)
    method_legend(figure, (GLOBAL, CONFIRM), top=.987, columns=2, center=.811, lines=False)
    return figure


def historical_comparison():
    overall = rows(HORIZONTAL / "metrics.csv")
    by_carrier = rows(HORIZONTAL / "by-carrier.csv")
    global_results = rows(STRENGTHENING / "ten-second-global.csv")
    names = ((GLOBAL, GLOBAL), ("nesttor", NESTTOR), ("etbert", ETBERT), ("yatc", "yatc"),
             ("trafficformer", "trafficformer"), ("netmamba", "netmamba"),
             ("tfegnn", "tfegnn"), ("lgbm13", "lgbm13"))
    positions = ("E", "M", "L")
    auc = np.empty((len(names), len(positions)))
    ber = np.empty_like(auc)
    late_ber = np.empty((len(names), len(CARRIERS)))
    for i, (archive, _) in enumerate(names):
        for j, position in enumerate(positions):
            if archive == GLOBAL:
                row = record(global_results, phase=position, carrier="all")
                assert int(row["n"]) == 994 and float(row["decided_coverage"]) == 1
            else:
                row = record(overall, method=archive, target=position)
                assert (int(row["windows"]), int(row["pairs"]), int(row["sites"])) == (994, 497, 100)
            auc[i, j] = percent(row, "auroc")
            ber[i, j] = percent(row, "ber")
        strata = [
            record(global_results, phase="L", carrier=carrier) if archive == GLOBAL
            else record(by_carrier, method=archive, target="L", carrier=carrier)
            for carrier in CARRIERS
        ]
        assert sum(int(row.get("n", row.get("windows"))) for row in strata) == 994
        late_ber[i] = [percent(row, "ber") for row in strata]

    figure = plt.figure(figsize=(TEXT, 2.81))
    ranking = figure.add_axes((.142, .226, .23, .543))
    decisions = figure.add_axes((.408, .226, .228, .543))
    error = figure.add_axes((.677, .226, .302, .543))
    y = np.arange(len(names)) + .5
    stages = (
        ("Early", "#415f84", "o", -.21, "white"),
        ("Middle", "#a96a22", "^", 0, "#a96a22"),
        ("Late", "#78558b", "s", .21, "#78558b"),
    )
    for axis, tag, values, xlabel, limits, ticks in (
        (ranking, "a", auc, "AUROC (%)", (25, 104), (30, 50, 75, 100)),
        (decisions, "b", ber, "BER (%)", (-3, 65), (0, 20, 40, 60)),
    ):
        for level in y:
            axis.axhline(level, color=GRID, lw=.42, zorder=0)
        for level, sequence in zip(y, values):
            axis.plot(sequence, level + np.array([stage[3] for stage in stages]),
                      color="#aeb5bc", lw=.75, zorder=2)
        for (name, color, marker, offset, fill), data in zip(stages, values.T):
            axis.plot(data, y + offset, marker=marker, color=color, mfc=fill, ms=4.1,
                      ls="none", zorder=3)
        axis.set(xlim=limits, xticks=ticks, xlabel=xlabel, ylim=(len(names), 0), yticks=y)
        axis.tick_params(axis="y", length=0)
        axis.axvline(50, color=MUTED, lw=.6, ls=":", zorder=.4)
        grid(axis, "x")
        panel_tag(axis, tag, y=1.052)
    ranking.set_yticklabels([METHODS[method][0] for _, method in names])
    decisions.tick_params(labelleft=False)
    phase_handles = [
        Line2D([], [], ls="none", color=color, marker=marker, mfc=fill, ms=4.6, label=label)
        for label, color, marker, _, fill in stages
    ]
    figure.legend(handles=phase_handles, loc="upper center", bbox_to_anchor=(.397, .974),
                  ncol=3, handlelength=.9)

    minima = np.isclose(late_ber, late_ber.min(axis=0))
    plotted = matrix_heatmap(error, late_ber, Normalize(0, 70), ERROR, labels=minima)
    error.set(xticks=np.arange(len(CARRIERS)) + .5, xticklabels=CARRIER_LABELS, yticks=())
    panel_tag(error, "c", "Late BER (%) by carrier", y=1.052)
    color_axis = figure.add_axes((.724, .101, .213, .024))
    scale = figure.colorbar(plotted, cax=color_axis, orientation="horizontal", ticks=(0, 35, 70))
    scale.solids.set_rasterized(False)
    return figure


def computational_cost():
    data = rows(REFINEMENT / "efficiency/metrics.csv")
    methods = (TORCLUE, GLOBAL, LOCAL, CASCADE, ECHO, NESTTOR, ETBERT)
    series = [record(data, method=method, budget_ms=2000) for method in methods]
    assert all(int(row["visits"]) == 100 for row in series)
    figure, (speed, memory) = plt.subplots(1, 2, figsize=(TEXT, 2.44), sharey=True)
    figure.subplots_adjust(left=.183, right=.981, top=.739, bottom=.213, wspace=.22)
    positions = np.arange(len(methods))[::-1]
    for axis, tag in ((speed, "a"), (memory, "b")):
        axis.set(xscale="log", ylim=(-.54, len(methods) - .46), yticks=positions)
        axis.spines["left"].set_visible(False)
        axis.tick_params(axis="y", length=0)
        axis.xaxis.set_minor_locator(NullLocator())
        axis.xaxis.set_major_formatter(FuncFormatter(lambda tick, _: f"{tick:g}"))
        grid(axis, "x")
        for position in positions:
            axis.axhline(position, lw=.42, color=GRID, zorder=0)
        panel_tag(axis, tag, y=1.06)
    speed.set(yticklabels=[METHODS[method][0] for method in methods],
              xlim=(.017, 1100), xticks=(.02, .1, 1, 10, 100, 1000), xlabel="Processing time (ms)")
    memory.set(xlim=(180, 9250), xticks=(200, 500, 1000, 2000, 5000),
               xlabel="State or input buffer (B)")
    memory.tick_params(labelleft=False)
    for y, method, row in zip(positions, methods, series):
        tint = METHODS[method][1]
        median = float(row["with_shared_tcp_replay_ms_p50"])
        p95 = float(row["with_shared_tcp_replay_ms_p95"])
        decoded = float(row["process_ms_p50"])
        speed.plot((decoded, median), (y, y), color=tint, lw=.9, linestyle=":", zorder=2)
        speed.plot(decoded, y, marker="o", mec=tint, mfc="white", ms=5.25, ls="none", zorder=3)
        speed.plot((median, p95), (y, y), color=tint, linewidth=1.2, zorder=2)
        speed.plot(median, y, marker="o", color=tint, ms=3.45, ls="none", zorder=4)
        speed.plot(p95, y, marker="|", color=tint, ms=6.6, mew=1.02, ls="none", zorder=4)
        state = float(row["online_bytes_p50"])
        buffer = float(row["buffer_bytes_p50"])
        assert (state > 0) != (buffer > 0)
        memory.plot(state or buffer, y, marker="o" if state else "s", ms=4.8,
                    mec=tint, mfc=tint if state else "white", mew=.9, ls="none")
    for center, entries in (
        (.358, (("o", "white", "Events P50"), ("o", INK, "Replay P50"), ("|", INK, "Replay P95"))),
        (.807, (("o", INK, "Behavioral state"), ("s", "white", "Native buffer"))),
    ):
        handles = [Line2D([], [], ls="none", color=INK, marker=marker, mfc=fill,
                          ms=4.65, label=label) for marker, fill, label in entries]
        figure.legend(handles=handles, loc="upper center", bbox_to_anchor=(center, .978),
                      ncol=len(entries), handlelength=.9, columnspacing=.7)
    return figure


FIGURES = {
    "torclue-motivation": motivation,
    "torclue-condition-dependence": changes,
    "torclue-alignment": observation_conditions,
    "torclue-two-unit-states": binned_states,
    "torclue-local-composition": local_composition,
    "torclue-decision-performance": decision_budgets,
    "torclue-transfer": transfer,
    "torclue-window-comparison": historical_comparison,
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
