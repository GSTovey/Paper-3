"""Final-size IEEEtran styles for TorClue manuscript figures."""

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

# Display names, color, line style, and marker. The data files retain their run IDs.
METHODS = {
    "TorClue-basic": ("TorClue", "#2b5d88", "-", "o"),
    "R1b-frozen": ("TorClue-Global", "#397a7d", (0, (5, 2)), "^"),
    "two-units-minimum": ("TorClue-Local", "#a96a35", ":", "v"),
    "TorClue-confirmed": ("TorClue-Confirm", "#79648f", "-.", "D"),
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

FREQUENCY = LinearSegmentedColormap.from_list(
    "frequency", ["#fbfdfd", "#91b6c8", "#22496d"], N=256,
)
PERFORMANCE = LinearSegmentedColormap.from_list(
    "performance", ["#fbfcfc", "#98b6b5", "#1b4a53"], N=256,
)
ERROR = LinearSegmentedColormap.from_list(
    "error", ["#fcfaf7", "#cfaa7c", "#774527"], N=256,
)


def configure():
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


def panel_tag(axis, letter, context="", *, y=1.028):
    text = f"({letter})" + (f"  {context}" if context else "")
    axis.text(0, y, text, transform=axis.transAxes, ha="left", va="bottom", fontsize=8.5)


def grid(axis, direction="y"):
    axis.set_axisbelow(True)
    axis.grid(axis=direction, color=GRID, linewidth=0.5)


def method_marks(method):
    _, color, line, marker = METHODS[method]
    return {
        "color": color, "linestyle": line, "marker": marker,
        "linewidth": 1.55 if method == "TorClue-basic" else 1.1,
        "markersize": 3.8, "markerfacecolor": color,
        "markeredgewidth": 0.65,
    }


def method_legend(figure, methods, *, top=1, columns=None, center=0.53):
    handles = [
        Line2D([], [], label=METHODS[method][0], **method_marks(method))
        for method in methods
    ]
    figure.legend(handles=handles, ncol=columns or len(handles), loc="upper center",
                  bbox_to_anchor=(center, top), handlelength=1.75, handletextpad=0.45,
                  columnspacing=1.05, borderaxespad=0.16)


def save(figure, path):
    # Geometry is laid out at the inclusion size. Keep the canvas width fixed.
    figure.savefig(path, bbox_inches=None, metadata={"Creator": "TorClue figure scripts"})
