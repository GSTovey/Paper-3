"""Single-column vector drawing of the observation point and proxy routes."""
import argparse
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Arc, Circle, FancyArrowPatch, FancyBboxPatch, PathPatch, Polygon
from matplotlib.path import Path as Curve

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "figures-drawing"))
from torclue_plot_style import COLUMN, configure, save

INK, BLUE, VIOLET = "#18354a", "#166f7c", "#693f91"
ICE, LILAC = "#e1f2f4", "#f0e8f8"


def draw():
    width, height = COLUMN * 72, 105
    fig = plt.figure(figsize=(COLUMN, height / 72))
    ax = fig.add_axes((0, 0, 1, 1), xlim=(0, width), ylim=(height, 0))
    ax.set_axis_off()

    def label(x, y, words, color=INK, size=9.4):
        ax.text(x, y, words, ha="center", va="center", color=color, weight="bold", fontsize=size)

    def line(x, y, u, v, color=INK, lw=1):
        ax.plot((x, u), (y, v), color=color, lw=lw, solid_capstyle="round")

    def box(x, y, w, h, fill, stroke=INK, r=1.6, lw=1):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                                    fc=fill, ec=stroke, lw=lw))

    def dot(x, y, radius, fill, stroke="none", lw=1):
        ax.add_patch(Circle((x, y), radius, fc=fill, ec=stroke, lw=lw))

    def route(vertices, color):
        arc = Curve(vertices, [Curve.MOVETO, Curve.CURVE4, Curve.CURVE4, Curve.CURVE4])
        ax.add_patch(FancyArrowPatch(path=arc, arrowstyle="-|>", mutation_scale=8,
                                     color=color, lw=1.5, zorder=.7))

    # One observable TCP hop. The eye terminates on this hop, before the split.
    ax.add_patch(Polygon([(67, 24), (44, 47), (93, 47)], fc="#f7ecd4", ec="none"))
    for x in (44, 93):
        ax.plot((67, x), (24, 47), color="#b68239", ls=(0, (2, 2)), lw=.8, zorder=.9)
    label(67, 8, "Observer")
    eye = Curve([(55, 21), (61, 13), (73, 13), (79, 21), (73, 29), (61, 29), (55, 21)],
                [Curve.MOVETO] + [Curve.CURVE4]*6)
    ax.add_patch(PathPatch(eye, fc="white", ec=INK, lw=1.1))
    dot(67, 21, 4.5, INK)
    dot(68.4, 19.5, 1.15, "white")

    # Client, encrypted channel, and proxy.
    box(3, 43, 24, 16, ICE, lw=1.25)
    line(15, 59, 15, 63, lw=1.7)
    line(8, 63, 22, 63, lw=1.5)
    label(15, 74, "Client")
    box(32, 45, 72, 16, "#edf3f8", "#91a5b4", 8, .8)
    for a, b, y in [(37, 94, 50), (99, 42, 56)]:
        ax.add_patch(FancyArrowPatch((a, y), (b, y), arrowstyle="-|>", lw=1.1,
                                     mutation_scale=7, color=INK, shrinkA=0, shrinkB=0, zorder=1))
    box(60, 46, 16, 14, "#edf3f8", "none", 0, 0)
    ax.add_patch(Arc((68, 52), 6, 8, theta1=180, theta2=360, lw=1.4, color=INK))
    box(63, 51, 10, 7, INK, "none", 1, 0)
    dot(68, 54, 1, "white")
    label(68, 71, "Encrypted link", size=8.9)
    box(109, 47, 25, 12, ICE, lw=1.2)
    for x in (114, 119, 124):
        dot(x, 53, 1.1, INK)
    for x in (112, 131):
        line(x, 46, x, 40, lw=1.4)
    label(121.5, 70, "Proxy")

    # Forward paths to the same destination. The lower path traverses three relays.
    route([(136, 46), (162, 12), (198, 12), (220, 44)], BLUE)
    label(179, 11, "Pure Proxy", BLUE)
    route([(136, 60), (157, 93), (201, 93), (220, 60)], VIOLET)
    for x, y in ((153, 76.25), (177.5, 84.75), (202, 77.8)):
        dot(x, y, 5, LILAC, VIOLET, 1.15)
        dot(x, y, 1.8, VIOLET)
    label(178, 66, "Tor relays", VIOLET, size=8.4)
    label(178, 98, "Tor-over-Proxy", VIOLET)
    for y in (40, 49, 58):
        box(224, y, 24, 7, "#e7eff4", lw=1.05)
        dot(228, y+3.5, 1.05, BLUE)
        line(237, y+3.5, 244, y+3.5, lw=.85)
    label(236, 75, "Server")
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    parser.add_argument("--check-layout", action="store_true")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    configure(results=True)
    save(draw(), args.output_dir / "torclue-communication.pdf", check_layout=args.check_layout)

