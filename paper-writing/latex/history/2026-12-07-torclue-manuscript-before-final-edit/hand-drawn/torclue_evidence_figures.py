"""Draw TorClue's framework and a schematic of its frozen confirmation rule."""

from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle


INK = '#19252F'
MUTED = '#4A5B65'
LINE = '#667C87'
BLUE = '#245D78'
BLUE_LIGHT = '#EAF3F7'
AMBER = '#8B4C24'
AMBER_LIGHT = '#FCF0E6'
GRAY_LIGHT = '#F1F4F4'


def canvas(width, height):
    plt.rcParams.update({
        'font.family': 'serif', 'font.serif': ['Times New Roman', 'Liberation Serif'],
        'mathtext.fontset': 'stix', 'pdf.fonttype': 42, 'text.color': INK,
    })
    figure = plt.figure(figsize=(width, height))
    axes = figure.add_axes((0, 0, 1, 1), xlim=(0, width), ylim=(0, height))
    axes.set_axis_off()
    return figure, axes


def panel(axes, bounds, fill, edge=LINE):
    x, y, width, height = bounds
    axes.add_patch(Rectangle((x, y), width, height, facecolor=fill, edgecolor=edge, linewidth=.8))


def label(axes, x, y, text, *, size=10, bold=False, color=INK, align='left'):
    axes.text(x, y, text, fontsize=size, weight='bold' if bold else 'normal',
              color=color, ha=align, va='center', linespacing=1.06)


def arrow(axes, start, end, *, color=LINE, scale=8):
    axes.add_patch(FancyArrowPatch(start, end, arrowstyle='-|>', mutation_scale=scale,
                                  linewidth=.9, color=color, shrinkA=0, shrinkB=0))


def draw_pipeline():
    figure, axes = canvas(7.06, 2.31)
    panel(axes, (.10, .16, 1.70, 2.00), GRAY_LIGHT)
    panel(axes, (2.17, 1.26, 2.07, .90), BLUE_LIGHT, BLUE)
    panel(axes, (2.17, .16, 2.07, .90), AMBER_LIGHT, AMBER)
    panel(axes, (4.60, .16, 2.36, 2.00), '#F7F9F9')
    panel(axes, (4.79, 1.30, 1.96, .48), 'white', BLUE)
    panel(axes, (4.79, .52, 1.96, .48), 'white', AMBER)

    label(axes, .23, 1.92, 'Identifier-restricted\nrepresentation', size=11, bold=True)
    label(axes, .23, 1.54, 'Verified outer SYN', size=9.5)
    arrow(axes, (.25, 1.30), (1.63, 1.30), scale=7)
    for x, height, tint in ((.36, .10, BLUE), (.52, -.11, AMBER), (.65, -.08, AMBER),
                            (.86, .15, BLUE), (1.03, -.13, AMBER), (1.17, .09, BLUE),
                            (1.34, .14, BLUE), (1.51, -.09, AMBER)):
        axes.plot((x, x), (1.30, 1.30 + height), color=tint, linewidth=2)
    label(axes, .23, 1.04, 'Outer payload events', size=9.4)
    axes.plot((.22, 1.67), (.87, .87), color=LINE, linewidth=.5)
    label(axes, .23, .69, 'Shared encoder on support $S$', size=9.3)
    label(axes, .23, .41, r'$p(S)\;\longmapsto\;Q(p(S))$', size=11)

    axes.plot((1.80, 1.97, 1.97), (1.28, 1.28, 1.65), color=LINE, linewidth=.9)
    axes.plot((1.97, 1.97), (.62, 1.28), color=LINE, linewidth=.9)
    arrow(axes, (1.97, 1.65), (2.17, 1.65), color=BLUE)
    arrow(axes, (1.97, .62), (2.17, .62), color=AMBER)
    label(axes, 2.31, 1.99, 'Global evidence', size=11, bold=True, color=BLUE)
    label(axes, 2.31, 1.73, r'All outer events before $T$', size=9.6)
    label(axes, 2.31, 1.45, r'$G_T=\mathbf{1}[z_G(T)\geq 3]$', size=11)
    label(axes, 2.31, .90, 'Local evidence', size=11, bold=True, color=AMBER)
    label(axes, 2.31, .65, 'Two complete units on the first', size=9.4)
    label(axes, 2.31, .50, 'confirmed connection', size=9.4)
    label(axes, 2.31, .32, r'$z_L=\min\{z(U_1),z(U_2)\}$', size=10.8)

    arrow(axes, (4.24, 1.54), (4.79, 1.54), color=BLUE)
    arrow(axes, (4.24, .76), (4.79, .76), color=AMBER)
    label(axes, 4.76, 2.00, 'Evidence-to-decision', size=11, bold=True)
    label(axes, 4.93, 1.62, 'Timed readout', size=9.6, bold=True)
    label(axes, 4.93, 1.44, r'At $T$: ToP, Pure, or pending', size=9.4)
    label(axes, 4.93, .84, 'Early positive decision', size=9.6, bold=True)
    label(axes, 4.93, .66, r'ToP at $\tau_L$ if $z_L=0$', size=9.5)
    arrow(axes, (5.02, 1.01), (5.02, 1.28), scale=7)
    label(axes, 5.15, 1.14, 'No early exit', color=MUTED, size=9)
    label(axes, 4.79, .35, r'Same-frame check $G^*(\tau_L)=1$', size=9.0)
    return figure


def bracket(axes, first, last, y, text):
    axes.plot((first, first, last, last), (y-.05, y, y, y-.05), color=MUTED, linewidth=.75)
    label(axes, (first+last)/2, y+.10, text, size=9.0, align='center')


def draw_construction():
    figure, axes = canvas(3.45, 1.93)
    left, budget, first_confirm, second_confirm = .32, 3.14, 1.62, 2.43
    axes.add_patch(Rectangle((left, .36), budget-left, .98, facecolor=BLUE_LIGHT, edgecolor='none'))
    arrow(axes, (left, .34), (3.34, .34), scale=7)
    axes.plot((left, budget), (1.13, 1.13), color=LINE, linewidth=.7)
    axes.plot((left, budget), (.59, .59), color=LINE, linewidth=.7)
    for x, y, high in ((first_confirm, 1.07, 1.72), (second_confirm, .35, 1.72), (budget, .32, 1.40)):
        axes.plot((x, x), (y, high), color=LINE, linestyle=(0, (2, 2)), linewidth=.75)
    runs = [(.47, .78, '#DCE2E3', r'$b_1$'), (.83, 1.10, '#B4D2E0', r'$b_2$'),
            (1.22, 1.47, '#EECCAD', r'$b_3$'), (1.62, 1.88, '#B4D2E0', r'$b_4$'),
            (2.00, 2.29, '#EECCAD', r'$b_5$')]
    for start, end, fill, name in runs:
        axes.add_patch(Rectangle((start, 1.00), end-start, .26, facecolor=fill, edgecolor=LINE, linewidth=.55))
        label(axes, (start+end)/2, 1.13, name, size=9.2, align='center')
    axes.plot((.52, 1.11, 1.74, 2.08, 2.71, 2.89), [.59]*6,
              linestyle='', marker='o', markersize=2.8, color=BLUE)
    axes.plot((first_confirm, second_confirm), [1.13, 1.13], linestyle='',
              marker='D', markersize=3.4, color=INK)
    bracket(axes, .83, 1.47, 1.40, r'$U_1$')
    bracket(axes, 1.62, 2.29, 1.40, r'$U_2$')

    label(axes, first_confirm, 1.81, r'$U_1$ confirmed', align='center', size=8.7)
    label(axes, second_confirm+.06, 1.81, r'$U_2$ confirmed', align='center', size=8.7)
    label(axes, .17, 1.13, 'A', size=8.5, bold=True)
    label(axes, .17, .59, 'B', size=8.5, bold=True)
    label(axes, 2.52, 1.13, r'$b_6$', size=8.6)
    label(axes, .57, .86, 'Skipped', size=8.4, color=MUTED, align='center')
    label(axes, 1.68, .78, 'Global prefix includes A and B', size=8.4, color=BLUE, align='center')
    label(axes, left, .16, 'SYN', size=8.5, align='center')
    label(axes, second_confirm-.04, .16, r'$\tau_L$', size=9.0, align='center')
    label(axes, budget, .16, r'$T$', size=9.0, align='center')
    return figure


def main():
    destination = Path(__file__).resolve().parent
    for figure, name in ((draw_pipeline(), 'torclue-pipeline'),
                         (draw_construction(), 'torclue-evidence-construction')):
        figure.savefig(destination / f'{name}.pdf', metadata={'Creator': 'TorClue paper figures'})
        plt.close(figure)


if __name__ == '__main__':
    main()
