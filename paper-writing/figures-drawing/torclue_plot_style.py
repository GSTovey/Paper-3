"""Final-size IEEEtran styles for TorClue manuscript figures."""

from collections import defaultdict

import matplotlib as mpl
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D

COLUMN = 3.5
TEXT = 7.16
INK = "#24292e"
MUTED = "#59646b"
GRID = "#dce0e2"
TOP = "#356795"
PURE = "#ac6736"

# The motivation and framework figures use their original palette.
METHODS = {
    "TorClue-basic": ("TorClue", "#2b5d88", "-", "o"),
    "R1b-frozen": ("Prefix only", "#397a7d", (0, (5, 2)), "^"),
    "two-units-minimum": ("Exchanges only", "#a96a35", ":", "v"),
    "TorClue-confirmed": ("Prefix check", "#79648f", "-.", "D"),
    "confidence-cascade": ("Confidence Cascade", "#565b67", "--", "X"),
    "ECHO-dist-LR": ("ECHO", "#a34e45", "-.", "s"),
    "NestTor-PAST-HGB": ("NestTor", "#56764a", (0, (2.5, 2)), "P"),
    "ET-BERT-pooled": ("ET-BERT", "#667e9c", ":", "h"),
    "yatc": ("YaTC", "#a37d32", "--", "<"),
    "trafficformer": ("TrafficFormer", "#3c8397", "-.", ">"),
    "netmamba": ("NetMamba", "#665478", ":", "p"),
    "tfegnn": ("TFE-GNN", "#876957", "--", "*"),
    "lgbm13": ("LightGBM", "#6c7075", "-", "d"),
    "F3": ("Length Statistics", "#6c7075", ":", "D"),
}

RESULT_COLORS = {
    "TorClue-basic": "#63448c",
    "R1b-frozen": "#8e73b3",
    "two-units-minimum": "#a26791",
    "TorClue-confirmed": "#432e65",
    "ECHO-dist-LR": "#4e7d9a",
    "NestTor-PAST-HGB": "#268073",
    "ET-BERT-pooled": "#b0743f",
    "F3": "#73737e",
}
RESULT_METHODS = {
    method: (name, RESULT_COLORS.get(method, color), line, marker)
    for method, (name, color, line, marker) in METHODS.items()
}
CLASS_COLORS = {"top": "#7956a4", "pure": "#a29eab"}
ORIGIN_COLORS = {"E": "#667d91", "AP0": "#8b60a1"}
OTHER_CONNECTION = "#85838e"
OPEN_METHODS = {"R1b-frozen", "ECHO-dist-LR"}

PURPLE_SCALE = LinearSegmentedColormap.from_list(
    "torclue-purple", ["#f8f6fb", "#c3aedb", "#7956a4", "#432e65"], N=256,
)
STRUCTURALLY_EMPTY = "#e4e4e8"
BAR_HATCHES = {"ECHO-dist-LR": "//", "NestTor-PAST-HGB": "..", "F3": "xx",
               "TorClue-confirmed": "//", "confidence-cascade": "\\\\", "ET-BERT-pooled": "xx"}


def configure(*, results=False):
    mpl.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Times", "STIXGeneral"],
        "mathtext.fontset": "stix",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.labelpad": 3,
        "axes.facecolor": "white",
        "figure.facecolor": "white",
        "font.size": 8,
        "axes.labelsize": 8.5,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "legend.frameon": False,
        "lines.linewidth": 1.2,
        "xtick.major.size": 2.7,
        "ytick.major.size": 2.7,
        "xtick.major.pad": 2.2,
        "ytick.major.pad": 2.2,
        "text.color": INK,
        "axes.labelcolor": INK,
        "axes.edgecolor": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "savefig.dpi": 300,
        "savefig.pad_inches": 0.02,
    })
    if results:
        mpl.rcParams.update({
            "axes.linewidth": .68,
            "axes.labelsize": 9,
            "legend.fontsize": 8.2,
            "lines.linewidth": 1.25,
        })


def panel_tag(axis, letter, context="", *, y=1.028):
    text = f"({letter})" + (f"  {context}" if context else "")
    axis.text(0, y, text, transform=axis.transAxes, ha="left", va="bottom", fontsize=8.5)


def grid(axis, direction="y"):
    axis.set_axisbelow(True)
    axis.grid(axis=direction, color=GRID, linewidth=0.5)


def method_marks(method):
    _, color, line, marker = RESULT_METHODS[method]
    return {
        "color": color, "linestyle": line, "marker": marker,
        "linewidth": 1.68 if method == "TorClue-basic" else 1.22,
        "markersize": 4, "markerfacecolor": "none" if method in OPEN_METHODS else color,
        "markeredgewidth": .83,
    }


def method_bar_style(method):
    return {
        "facecolor": RESULT_METHODS[method][1],
        "edgecolor": "#39343f",
        "linewidth": .55,
        "hatch": BAR_HATCHES.get(method, ""),
    }


def method_legend(figure, methods, *, top=1, columns=None, center=0.53):
    handles = [
        Line2D([], [], label=RESULT_METHODS[method][0], **method_marks(method))
        for method in methods
    ]
    figure.legend(handles=handles, ncol=columns or len(handles), loc="upper center",
                  bbox_to_anchor=(center, top), handlelength=1.75, handletextpad=0.45,
                  columnspacing=1.05, borderaxespad=0.16)


def draw_exact_markers(axis, points):
    """Draw every symbol at its measured coordinates, nesting marks at ties."""
    by_position = defaultdict(list)
    for method, series in points.items():
        for x, y in series:
            by_position[x, y].append(method)
    for (x, y), methods in by_position.items():
        for index, method in enumerate(methods):
            style = method_marks(method) | {"linestyle": "none"}
            if len(methods) > 1:
                style.update(markersize=3.5 + 2.2 * (len(methods) - index - 1),
                             markerfacecolor="none")
            axis.plot(x, y, zorder=4 + index, **style)


def layout_issues(figure):
    """Check visible text and legends at the final figure size."""
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    texts = list(figure.texts)
    legends = list(figure.legends)
    for axis in figure.axes:
        if not axis.get_visible():
            continue
        texts.extend(axis.texts + [axis.title, axis._left_title, axis._right_title])
        if axis.axison:
            for dimension in (axis.xaxis, axis.yaxis):
                if dimension.get_visible():
                    texts.extend(dimension.get_ticklabels())
                    texts.extend((dimension.label, dimension.get_offset_text()))
        if axis.get_legend():
            legends.append(axis.get_legend())
    for legend in legends:
        texts.extend(legend.get_texts())

    bounds = figure.bbox
    tolerance = figure.dpi / 72
    items = [
        (artist.get_text(), artist.get_window_extent(renderer))
        for artist in dict.fromkeys(texts) if artist.get_visible() and artist.get_text().strip()
    ]
    issues = []
    for label, box in items + [("legend", legend.get_window_extent(renderer)) for legend in legends]:
        if (box.x0 < bounds.x0 - tolerance or box.x1 > bounds.x1 + tolerance
                or box.y0 < bounds.y0 - tolerance or box.y1 > bounds.y1 + tolerance):
            issues.append(f"outside canvas: {label}")
    for index, (label, box) in enumerate(items):
        for other, neighbor in items[index + 1:]:
            width = min(box.x1, neighbor.x1) - max(box.x0, neighbor.x0)
            height = min(box.y1, neighbor.y1) - max(box.y0, neighbor.y0)
            if width > tolerance and height > tolerance:
                issues.append(f"overlap: {label} / {other}")
    return issues


def save(figure, path, *, check_layout=False):
    # Geometry is laid out at the inclusion size. Keep the canvas width fixed.
    if check_layout:
        for issue in layout_issues(figure):
            print(f"{path.name}: {issue}")
    figure.savefig(path, bbox_inches=None, metadata={"Creator": "TorClue figure scripts"})
