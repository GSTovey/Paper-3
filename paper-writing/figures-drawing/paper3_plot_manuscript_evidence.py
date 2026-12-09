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
from matplotlib.patches import FancyArrowPatch, Rectangle
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
import numpy as np

from torclue_plot_style import (
    COLUMN, TEXT, ERROR, FREQUENCY, GRID, INK, METHODS, MUTED,
    PERFORMANCE, PURE, TOP, configure, grid, method_legend, method_marks,
    panel_tag, save,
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
    figure, (span, padding, composition) = plt.subplots(
        1, 3, figsize=(TEXT, 1.91), gridspec_kw={"width_ratios": (1, 1.27, 1)},
    )
    figure.subplots_adjust(left=.082, right=.985, bottom=.215, top=.74, wspace=.35)
    for cohort, marker, line, label in (
        ("late-all", "o", "-", "All late visits"),
        ("late-constant-connections", "D", "--", "Fixed identities"),
    ):
        measurements = []
        for budget in (5000, 10000):
            row = record(metrics, **LATE, cohort=cohort, support="registered", budget_ms=budget, method=LENGTH)
            assert int(row["n"]) == (646 if cohort == "late-all" else 409)
            measurements.append(percent(row, "ber_decided"))
        offset = -.065 if cohort == "late-all" else .065
        span.plot(np.arange(2) + offset, measurements, ls=line, marker=marker, ms=4.4,
                  color=METHODS[LENGTH][1], markerfacecolor=INK if offset < 0 else "white",
                  label=label)
    span.legend(loc="upper left", borderaxespad=.22, labelspacing=.35, handlelength=1.65)
    span.set(xlim=(-.26, 1.25), xticks=(0, 1), xticklabels=("5 s", "10 s"))
    finite_percent_axes(span, 41, (0, 10, 20, 30, 40), "BER (%)")
    panel_tag(span, "a", "Length Statistics", y=1.04)

    methods = (GLOBAL, ECHO, NESTTOR, LENGTH)
    for method, offset in zip(methods, (-.24, -.08, .08, .24)):
        for index, (cohort, count) in enumerate((("anytls-pad-off", 710), ("anytls-pad-shift", 706))):
            row = record(contrasts, study="configuration", support="common", profile="as-frozen",
                         budget_ms=2000, cohort=cohort, method=method)
            assert int(row["n"]) == count
            point, lo, hi = [percent(row, key) for key in ("delta_ber", "delta_ber_lo", "delta_ber_hi")]
            marks = method_marks(method)
            padding.errorbar(index + offset, point, yerr=((point - lo,), (hi - point,)),
                             marker=marks["marker"], color=marks["color"], ms=4.3,
                             linestyle="none", capsize=2.0, elinewidth=.85, capthick=.85)
    padding.axhline(0, color=MUTED, linewidth=.8)
    padding.set(xlim=(-.57, 1.57), ylim=(-17, 28), yticks=(-10, 0, 10, 20),
                xticks=(0, 1), xticklabels=("Padding off", "Size change"),
                ylabel="BER change (pp)")
    grid(padding)
    panel_tag(padding, "b", "AnyTLS", y=1.04)
    handles = [
        plt.Line2D([], [], marker=METHODS[key][3], color=METHODS[key][1], ms=4.3,
                   linestyle="none", label=METHODS[key][0])
        for key in methods
    ]
    figure.legend(handles=handles, loc="upper right", bbox_to_anchor=(.989, 1),
                  ncol=4, columnspacing=.9, handletextpad=.25, handlelength=1, borderaxespad=.18)
    work = rows(STRENGTHENING / "length-frozen-sensitivity.csv")
    metrics = [record(work, change=name) for name in ("original5","mean-change","spread-change","complete10")]
    assert all(int(row["n"]) == 409 for row in metrics)
    composition.bar(np.arange(4), [percent(row, "ber") for row in metrics], width=.59,
                    color=[MUTED, "#b6bdc4", "#b6bdc4", MUTED], edgecolor=INK, lw=.4)
    composition.set(xticks=np.arange(4), xticklabels=("5 s", "Mean", "Spread", "10 s"))
    finite_percent_axes(composition, 41, (0, 10, 20, 30, 40), "BER (%)")
    panel_tag(composition, "c", "Feature substitutions", y=1.04)
    return figure


def observation_conditions():
    data = rows(REFINEMENT / "mechanism/mechanism-metrics.csv")
    figure, axes = plt.subplots(1, 4, figsize=(TEXT, 1.91), sharey=True)
    figure.subplots_adjust(left=.082, right=.987, bottom=.23, top=.745, wspace=.28)
    conditions = (
        ("alignment", "global", ("E", "AP"), 2000, 978, "2 s", ("SYN", "App. start")),
        ("alignment", "global", ("E", "AP"), 5000, 990, "5 s", ("SYN", "App. start")),
        ("position-span", "late-all", ("E", "M", "L"), 5000, 627, "5 s", ("Early", "Middle", "Late")),
        ("position-span", "late-all", ("E", "M", "L"), 10000, 627, "10 s", ("Early", "Middle", "Late")),
    )
    for axis, tag, condition in zip(axes, "abcd", conditions):
        study, cohort, origins, budget, n, title, names = condition
        methods = (GLOBAL, ECHO, NESTTOR) if study == "alignment" else (GLOBAL, ECHO, NESTTOR, LENGTH)
        for i, method in enumerate(methods):
            values = []
            for origin in origins:
                row = record(data, study=study, cohort=cohort, support="common", position=origin,
                             budget_ms=budget, method=method, profile="as-frozen")
                assert int(row["n"]) == n and float(row["balanced_pending"]) == 0
                values.append(percent(row, "ber_decided"))
            x = np.arange(len(origins)) + (i - (len(methods) - 1) / 2) * .135
            marks = method_marks(method)
            if study != "alignment":
                marks["linestyle"] = "none"
            axis.plot(x, values, **marks)
        panel_tag(axis, tag, title, y=1.047)
        axis.set(xticks=np.arange(len(names)), xticklabels=names, xlim=(-.36, len(names) - .64))
        finite_percent_axes(axis, 56, (0, 15, 30, 45), "BER (%)" if tag == "a" else "")
    method_legend(figure, (GLOBAL, ECHO, NESTTOR, LENGTH), top=.991)
    return figure


def binned_states():
    data = rows(EARLY / "early-states/view-state-distribution.csv")
    figure = plt.figure(figsize=(TEXT, 3.12))
    top = figure.add_gridspec(1, 4, left=.072, right=.881, bottom=.478, top=.86, wspace=.16)
    axes = top.subplots(sharex=True, sharey=True)
    bins = np.arange(8)
    valid = np.tri(8, dtype=bool)
    norm = Normalize(vmin=0, vmax=100)
    panels = (("E", "top", "ToP · SYN"), ("E", "pure", "Pure Proxy · SYN"),
              ("AP0", "top", "ToP · App. start"), ("AP0", "pure", "Pure Proxy · App. start"))
    for axis, tag, (anchor, label, title) in zip(axes, "abcd", panels):
        group = [row for row in data if row["scope"] == "same_true_pairs_both_origins"
                 and row["view"] == "client_outer" and row["alignment"] == anchor
                 and row["condition"] == label]
        assert sum(int(row["count"]) for row in group) == 237
        matrix = np.zeros((8, 8))
        recorded = set()
        for row in group:
            lo, hi = int(float(row["lo"])), int(float(row["hi"]))
            assert 0 <= lo <= hi <= 7 and int(row["total"]) == 237 and (lo, hi) not in recorded
            recorded.add((lo, hi))
            matrix[hi, lo] = percent(row, "probability")
        assert np.isclose(matrix.sum(), 100)
        cells = axis.pcolormesh(np.arange(9) - .5, np.arange(9) - .5,
                                np.ma.masked_where(~valid, matrix), cmap=FREQUENCY, norm=norm,
                                linewidth=.32, edgecolors="white")
        for high, low in zip(*np.nonzero(~valid)):
            axis.add_patch(Rectangle((low - .5, high - .5), 1, 1, hatch="//",
                                     facecolor="#f5f5f5", edgecolor="#c9cdd0", lw=.28))
        for high, low in zip(*np.nonzero(matrix >= 8)):
            value = matrix[high, low]
            axis.text(low, high, f"{value:.0f}", ha="center", va="center",
                      color="white" if value >= 58 else INK, fontsize=7.5)
        axis.add_patch(Rectangle((-.5, -.5), 1, 8, fill=False, edgecolor=INK, lw=.65))
        axis.set(xticks=bins, yticks=bins, aspect="equal", xlim=(-.5, 7.5), ylim=(-.5, 7.5))
        axis.tick_params(length=1.9, pad=1.6)
        panel_tag(axis, tag, title, y=1.075)
    axes[0].set_ylabel("Maximum unit bin")
    figure.text(.475, .366, "Minimum unit bin", ha="center", fontsize=8.5)
    color_axis = figure.add_axes((.900, .487, .014, .365))
    scale = figure.colorbar(cells, cax=color_axis, label="Visits within class (%)",
                           ticks=(0, 25, 50, 75, 100))
    scale.solids.set_rasterized(False)

    axis = figure.add_axes((.084, .115, .888, .155))
    effect = rows(STRENGTHENING / "local-paired-order.csv")
    views = ("pre", "client_outer", "vps_ingress", "vps_egress")
    locations = np.arange(len(views))
    for origin, label, marker, color, offset in (
        ("E", "SYN", "o", "#496985", -.11),
        ("AP0", "App. start", "s", "#ab693e", .11),
    ):
        entries = [record(effect, view=view, origin=origin, carrier="all") for view in views]
        center = np.array([float(row["effect"]) for row in entries])
        low = np.array([float(row["effect_low"]) for row in entries])
        high = np.array([float(row["effect_high"]) for row in entries])
        axis.errorbar(locations + offset, center, (center - low, high - center),
                      fmt=marker, color=color, ms=3.6, lw=.9, capsize=1.8, label=label)
    axis.axhline(0, color=MUTED, lw=.55, linestyle=":")
    axis.set(xlim=(-.4, 3.4), ylim=(-1.16, 1.16), yticks=(-1, 0, 1),
             yticklabels=("−1", "0", "+1"), ylabel=r"Paired $\delta$",
             xticks=locations, xticklabels=("Before proxy", "Client outer", "Proxy ingress", "Proxy egress"))
    panel_tag(axis, "e", "Positive effect means a higher ToP minimum", y=1.14)
    axis.legend(loc="upper right", bbox_to_anchor=(1, 1.44), ncol=2, handlelength=1.4)
    return figure


def local_composition():
    distribution = rows(STRENGTHENING / "local-minimum-components.csv")
    mixtures = rows(STRENGTHENING / "global-mixture-summary.csv")
    figure, (before, outer, mixture) = plt.subplots(1, 3, figsize=(TEXT, 1.92))
    figure.subplots_adjust(left=.082, right=.979, bottom=.245, top=.74, wspace=.46)
    x = np.arange(4)
    for axis, letter, view, title in ((before,"a","pre","Before proxy"),
                                      (outer,"b","client_outer","Client outer")):
        cells = [record(distribution, view=view, condition=condition, alignment=origin)
                 for condition in ("top","pure") for origin in ("E","AP0")]
        assert all(int(row["n"]) == 237 for row in cells)
        for offset, direction, marker, color in ((-.11,"up","^",TOP),(.11,"down","v",PURE)):
            data = np.array([[float(row[f"{direction}_mean_p{p}"]) for row in cells] for p in (25,50,75)])
            axis.errorbar(x+offset, data[1], (data[1]-data[0],data[2]-data[1]),
                          color=color, fmt=marker, ms=3.4, capsize=2, lw=.8)
        axis.set(yscale="log", ylim=(1.45,3000), yticks=(2,20,200,2000),
                 xticks=x, xticklabels=("ToP\nSYN","ToP\nApp.","Pure\nSYN","Pure\nApp."))
        axis.yaxis.set_major_formatter(FuncFormatter(lambda number,_: f"{number:g}"))
        axis.yaxis.set_minor_locator(NullLocator())
        grid(axis)
        panel_tag(axis, letter, title, y=1.04)
    before.set_ylabel("Unit direction mean (B)")
    for condition,color,marker in (("top",TOP,"o"),("pure",PURE,"s")):
        cells = [record(mixtures, view="client_outer", condition=condition, alignment="E", group=group)
                 for group in ("units","global")]
        assert all(int(row["n_bidirectional"]) == 237 for row in cells)
        mixture.plot((0,1), [float(row["median_logit"]) for row in cells], marker=marker,
                     ms=3.2, color=color, label="ToP" if condition=="top" else "Pure")
    mixture.axhline(float(np.log(.6)), linestyle=":", lw=.7, color=MUTED)
    mixture.set(xlim=(-.12,1.12), ylim=(-2.65,.25), xticks=(0,1), xticklabels=("Two units","Whole prefix"),
                ylabel=r"Median logit of $p$")
    mixture.legend(loc="upper left", ncol=2, handlelength=1)
    panel_tag(mixture, "c", "Outer SYN window", y=1.04)
    handles = [plt.Line2D([],[],color=c, marker=m, linestyle="none", label=label, ms=4)
               for c,m,label in ((TOP,"^","Uplink"),(PURE,"v","Downlink"))]
    figure.legend(handles=handles, loc="upper center", ncol=2, bbox_to_anchor=(.35,.994),
                  handlelength=1, borderaxespad=.1)
    return figure


def timed_records(method):
    return rows(JOINT / SOURCES.get(method, "internal") / "metrics.csv")


def decision_budgets():
    methods = (TORCLUE, GLOBAL, LOCAL, ECHO, NESTTOR)
    data = {method: timed_records(method) for method in methods}
    figure, axes = plt.subplots(1, 3, figsize=(TEXT, 2.10))
    figure.subplots_adjust(left=.081, right=.985, bottom=.22, top=.77, wspace=.32)
    for axis, tag, (field, label) in zip(
        axes, "abc",
        (("tpr_full", "Recall (%)"), ("fpr_full", "FPR (%)"), ("balanced_correct", "Mean correct coverage (%)")),
    ):
        for method in methods[::-1]:
            series = [
                record(data[method], method=method, study="site", source="W4m-E",
                       target="W4m", profile="as-frozen", budget_ms=budget)
                for budget in BUDGETS
            ]
            assert all((int(row["n_pure"]), int(row["n_top"])) == (497, 497) for row in series)
            times = [budget / 1000 for budget in BUDGETS]
            axis.plot(times, [percent(row, field) for row in series], **method_marks(method))
        axis.set_xscale("log", base=2)
        axis.xaxis.set_major_locator(FixedLocator(times))
        axis.xaxis.set_minor_locator(NullLocator())
        axis.set(xlim=(.94, 10.65), xticklabels=[f"{time:g}" for time in times])
        if field == "fpr_full":
            finite_percent_axes(axis, 12.1, (0, 3, 6, 9, 12), label)
            axis.set_ylim(-.45, 12.1)
        else:
            finite_percent_axes(axis, 105, (0, 25, 50, 75, 100), label)
        panel_tag(axis, tag, y=1.048)
    figure.supxlabel("Observation budget (s)", x=.53, y=.04, fontsize=8.5)
    method_legend(figure, methods, top=.993)
    return figure


def correct_decision_time():
    methods = (TORCLUE, GLOBAL, CONFIRM, ECHO)
    figure, axis = plt.subplots(figsize=(COLUMN, 1.77))
    figure.subplots_adjust(left=.159, right=.975, bottom=.235, top=.73)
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
        times = [0] + [int(row["through_ms"]) / 1000 for row in group]
        recall = [0] + [percent(row, "tpr_full") for row in group]
        marks = method_marks(method)
        axis.step(times, recall, where="post", markevery=[len(times) - 1], **marks)
    axis.set(xlim=(0, 2.065), xticks=(0, .5, 1, 1.5, 2), xlabel="Decision time (s)")
    finite_percent_axes(axis, 105, (0, 50, 100), "Correct ToP (%)")
    method_legend(figure, methods, top=1, columns=2)
    return figure


def annotate_cells(axis, matrix, norm, cmap, *, digits=1):
    visible = np.ma.masked_invalid(matrix)
    image = axis.pcolormesh(
        np.arange(matrix.shape[1] + 1), np.arange(matrix.shape[0] + 1), visible,
        cmap=cmap, norm=norm, edgecolors="white", linewidth=.6,
    )
    axis.set_facecolor("#e8eaeb")
    for (r, c), value in np.ndenumerate(matrix):
        if np.isfinite(value):
            tint = cmap(norm(value))
            brightness = .2126 * tint[0] + .7152 * tint[1] + .0722 * tint[2]
            axis.text(c + .5, r + .5, f"{value:.{digits}f}", ha="center", va="center",
                      fontsize=8, color="white" if brightness < .53 else INK)
    for spine in axis.spines.values():
        spine.set_visible(False)
    axis.tick_params(length=0)
    axis.set_ylim(matrix.shape[0], 0)
    return image


def transfer():
    figure = plt.figure(figsize=(TEXT, 1.97))
    spec = figure.add_gridspec(1, 5, left=.079, right=.918, bottom=.257, top=.82,
                              wspace=.32, width_ratios=(1, 1, 1.02, .13, 2.64))
    fold_rows = {ECHO: rows(JOINT / "echo-workloads/metrics.csv"), NESTTOR: timed_records(NESTTOR)}
    labels = {"W1": 2521, "W2": 472, "W4m": 794}
    norm = Normalize(vmin=65, vmax=100)
    for col, (method, tag) in enumerate(((ECHO, "a"), (NESTTOR, "b"))):
        axis = figure.add_subplot(spec[col])
        matrix = np.full((3, 3), np.nan)
        for i, source in enumerate(WORKLOADS):
            for j, target in enumerate(WORKLOADS):
                if source != target:
                    row = record(fold_rows[method], study="workload", source=source, target=target,
                                 budget_ms=5000, method=method, profile="as-frozen")
                    assert int(row["n"]) == labels[target]
                    matrix[i, j] = percent(row, "balanced_correct")
        plotted = annotate_cells(axis, matrix, norm, PERFORMANCE)
        axis.set(xticks=np.arange(3) + .5, xticklabels=WORKLOADS,
                 yticks=np.arange(3) + .5, yticklabels=WORKLOADS if col == 0 else ())
        if col == 0:
            axis.set_ylabel("Source workload")
        panel_tag(axis, tag, METHODS[method][0], y=1.06)
    global_axis = figure.add_subplot(spec[2].subgridspec(3, 1, hspace=.0)[1, 0])
    global_rows = timed_records(GLOBAL)
    coverage = []
    for target in WORKLOADS:
        candidates = [
            record(global_rows, study="workload", source=source, target=target, budget_ms=5000,
                   method=GLOBAL, profile="as-frozen")
            for source in WORKLOADS if source != target
        ]
        assert all(int(row["n"]) == labels[target] for row in candidates)
        value, = {percent(row, "balanced_correct") for row in candidates}
        coverage.append(value)
    annotate_cells(global_axis, np.array([coverage]), norm, PERFORMANCE)
    global_axis.set(xticks=np.arange(3) + .5, xticklabels=WORKLOADS, yticks=())
    panel_tag(global_axis, "c", METHODS[GLOBAL][0], y=2.18)
    figure.text(.29, .076, "Target workload", ha="center", fontsize=8.5)
    cax = figure.add_subplot(spec[3])
    scale = figure.colorbar(plotted, cax=cax, ticks=(65, 80, 100))
    scale.solids.set_rasterized(False)
    cax.tick_params(labelsize=7.5)

    axis = figure.add_subplot(spec[4])
    carriers = [(target, 200 if target not in ("vmess", "vless") else (198 if target == "vmess" else 196))
                for target in CARRIERS]
    global_metrics = timed_records(GLOBAL)
    series = {}
    for method in ("R1b-source", CONFIRM):
        result = []
        for target, n in carriers:
            row = record(global_metrics, study="carrier", source=f"W4m-exclude-{target}", target=target,
                         budget_ms=2000, method=method, profile="source-FPR-5%")
            assert int(row["n"]) == n and row["feasible"] == "True"
            result.append(row)
        series[method] = result
    x = np.arange(len(carriers))
    fit = series["R1b-source"]
    confirmed = series[CONFIRM]
    for i, (before, after) in enumerate(zip(fit, confirmed)):
        assert before["fpr_full"] == after["fpr_full"]
        axis.plot((i - .105, i + .105), (percent(before, "tpr_full"), percent(after, "tpr_full")),
                  lw=.7, color=MUTED, zorder=2)
    for offset, method, measures, label in (
        (-.105, GLOBAL, fit, "TorClue-Global"),
        (.105, CONFIRM, confirmed, "TorClue-Confirm"),
    ):
        marks = method_marks(method)
        axis.plot(x + offset, [percent(row, "tpr_full") for row in measures],
                  **(marks | {"linestyle": "none", "markersize": 4.6}), label=label)
    axis.set(xlim=(-.42, 4.52), ylim=(43, 100), xticks=x, xticklabels=CARRIER_LABELS,
             yticks=(50, 75, 100), ylabel="Recall (%)")
    axis.yaxis.set_label_position("right")
    axis.yaxis.tick_right()
    axis.spines["left"].set_visible(False)
    axis.spines["right"].set_visible(True)
    grid(axis)
    panel_tag(axis, "d", y=1.06)
    axis.legend(loc="lower center", bbox_to_anchor=(.5, -.42), ncol=2, fontsize=7.8,
                columnspacing=.68, handlelength=.9, handletextpad=.3, borderaxespad=0)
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

    figure, (ranking, decisions, error) = plt.subplots(
        1, 3, figsize=(TEXT, 2.07), gridspec_kw={"width_ratios": (3, 3, 5)})
    figure.subplots_adjust(left=.14, right=.988, bottom=.15, top=.84, wspace=.13)
    annotate_cells(ranking, auc, Normalize(30, 100), PERFORMANCE)
    ranking.set(xticks=np.arange(3) + .5, xticklabels=("Early", "Middle", "Late"),
                yticks=np.arange(len(names)) + .5,
                yticklabels=[METHODS[method][0] for _, method in names])
    panel_tag(ranking, "a", "AUROC (%)", y=1.065)

    annotate_cells(decisions, ber, Normalize(0, 70), ERROR)
    decisions.set(xticks=np.arange(3) + .5, xticklabels=("Early", "Middle", "Late"), yticks=())
    panel_tag(decisions, "b", "BER (%)", y=1.065)
    annotate_cells(error, late_ber, Normalize(0, 70), ERROR)
    error.set(xticks=np.arange(len(CARRIERS)) + .5, xticklabels=CARRIER_LABELS, yticks=())
    panel_tag(error, "c", "Late-window BER by carrier (%)", y=1.065)
    return figure


def computational_cost():
    data = rows(REFINEMENT / "efficiency/metrics.csv")
    methods = (TORCLUE, GLOBAL, LOCAL, CASCADE, ECHO, NESTTOR, ETBERT)
    series = [record(data, method=method, budget_ms=2000) for method in methods]
    assert all(int(row["visits"]) == 100 for row in series)
    figure, axes = plt.subplots(1, 3, figsize=(TEXT, 2.20), sharey=True)
    figure.subplots_adjust(left=.168, right=.986, top=.815, bottom=.25, wspace=.26)
    positions = np.arange(len(series))[::-1]
    for axis, tag in zip(axes, "abc"):
        axis.set(xscale="log", ylim=(-.52, len(series) - .48), yticks=positions)
        axis.spines["left"].set_visible(False)
        axis.tick_params(axis="y", length=0)
        axis.xaxis.set_minor_locator(NullLocator())
        grid(axis, "x")
        for y in positions:
            axis.axhline(y, lw=.38, color=GRID, zorder=0)
        panel_tag(axis, tag, y=1.04)
    axes[0].set(yticklabels=[METHODS[method][0] for method in methods],
                xlim=(.017, 1100), xticks=(.02, .1, 1, 10, 100, 1000),
                xlabel="Processing time (ms)")
    axes[1].set(xlim=(180, 9000), xticks=(200, 500, 1000, 2000, 5000),
                xlabel="State or input buffer (B)")
    axes[2].set(xlim=(1, 16000), xticks=(1, 10, 100, 1000, 10000),
                xlabel="Throughput (visits/s)")
    for axis in axes:
        axis.xaxis.set_major_formatter(FuncFormatter(lambda tick, _: f"{tick:g}"))
    for y, method, row in zip(positions, methods, series):
        tint = METHODS[method][1]
        median = float(row["with_shared_tcp_replay_ms_p50"])
        p95 = float(row["with_shared_tcp_replay_ms_p95"])
        decoded = float(row["process_ms_p50"])
        axes[0].plot((decoded, median), (y, y), color=tint, lw=.8, linestyle=":", zorder=2)
        axes[0].plot(decoded, y, marker="o", mec=tint, mfc="white", ms=4.1, ls="none", zorder=3)
        axes[0].plot((median, p95), (y, y), color=tint, linewidth=1.28, zorder=2)
        axes[0].plot(median, y, marker="o", color=tint, ms=4.4, ls="none", zorder=3)
        axes[0].plot(p95, y, marker="|", color=tint, ms=5.6, mew=1, ls="none")
        state = float(row["online_bytes_p50"])
        buffer = float(row["buffer_bytes_p50"])
        assert (state > 0) != (buffer > 0)
        axes[1].plot(state or buffer, y, marker="o" if state else "s", ms=4.7,
                     mec=tint, mfc=tint if state else "white", mew=.9, ls="none")
        axes[2].plot(float(row["with_shared_tcp_replay_serial_visits_per_s"]), y,
                     marker="o", color=tint, ms=4.4, ls="none")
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
    args = parser.parse_args()
    names = ("torclue-alignment",) if args.alignment_only else (args.figure or FIGURES)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    configure()
    for name in names:
        figure = FIGURES[name]()
        save(figure, args.output_dir / f"{name}.pdf")
        plt.close(figure)


if __name__ == "__main__":
    main()
