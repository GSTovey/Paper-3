"""Render the manuscript's motivation, alignment, and decision figures from frozen tables."""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Rectangle
from matplotlib.ticker import FixedLocator, FormatStrFormatter, NullLocator, PercentFormatter

from paper3_plot_torclue_complementary_frontier import filter_rows, read


OUT = Path(__file__).resolve().parent
RESULTS = OUT.parents[1] / 'code-results/results'
DIAGNOSTICS = RESULTS / 'diagnostics'
JOINT = DIAGNOSTICS / 'paper3-torclue-complementary-evidence-20261204T072942Z/internal'
OUTER = DIAGNOSTICS / 'paper3-torclue-r1b-mechanism-20261203T082014Z/verification/matched-threshold.csv'
LOCAL = DIAGNOSTICS / 'paper3-torclue-early-identification-20261204T032358Z/early-states/view-state-distribution.csv'
REFINEMENT = DIAGNOSTICS / 'paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv'
INK = '#19252F'
BLUE = '#245D78'
AMBER = '#9A4F24'
MUTED = '#566A75'
GRID = '#D8E0E4'


def rows(path):
    with path.open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def style_axes(axes, title):
    axes.set_title(title, loc='left', fontweight='bold', pad=5)
    axes.set_axisbelow(True)
    axes.grid(axis='y', color=GRID, linewidth=.55)
    axes.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes.tick_params(length=2.5, pad=2)


def route(axes, y, left, right):
    slots = ((.045, .237, left), (.384, .232, 'Encrypted proxy'), (.760, .199, right))
    for start, width, name in slots:
        axes.add_patch(Rectangle((start, y-.115), width, .23, facecolor='white',
                                 edgecolor=MUTED, linewidth=.65))
        axes.text(start+width/2, y, name, ha='center', va='center', fontsize=8.5)
    for start, end, color in ((.282, .382, BLUE), (.621, .757, MUTED)):
        axes.add_patch(FancyArrowPatch((start, y), (end, y), arrowstyle='<|-|>',
                                      linewidth=.85, mutation_scale=7, color=color))


def motivation():
    path = RESULTS / 'main-experiments/paper3-unified-framework-20261201T113020Z/evidence-comparisons.csv'
    item, = [row for row in rows(path) if row['source'] == 'workload/W2/full/tcp'
             and row['target'] == 'workload/W4m/full/tcp' and row['feature'] == 'connections'
             and row['basis'] == 'site_carrier_overlap']
    assert int(item['common_blocks']) == 42 and int(item['common_sites']) == 21
    figure = plt.figure(figsize=(3.45, 2.55))
    graph = figure.add_axes((.02, .60, .96, .37), xlim=(0, 1), ylim=(0, 1))
    graph.set_axis_off()
    graph.text(.02, .93, '(a)  Shared client-to-proxy observation', weight='bold', va='top')
    route(graph, .54, 'Web client', 'Web server')
    route(graph, .22, 'Tor client', 'Tor entry')
    axis = figure.add_axes((.135, .112, .82, .39))
    style_axes(axis, '(b)  ToP connection-count win rate')
    x = [0, 1]
    height = [float(item[f'{side}_order']) for side in ('source', 'target')]
    bounds = [[height[i] - float(item[f'{side}_low']) for i, side in enumerate(('source', 'target'))],
              [float(item[f'{side}_high']) - height[i] for i, side in enumerate(('source', 'target'))]]
    axis.bar(x, height, width=.35, color=[BLUE, AMBER], yerr=bounds,
             error_kw={'elinewidth': .85, 'capsize': 2.6, 'zorder': 4})
    axis.axhline(.5, color=MUTED, linestyle='--', linewidth=.85)
    axis.set(xlim=(-.6, 1.6), ylim=(0, 1.08), yticks=(0, .5, 1), xticks=x,
             xticklabels=('W2', 'W4m'))
    axis.text(0, .145, f'{height[0]:.2%}', ha='center', color=BLUE)
    axis.text(1, .74, f'{height[1]:.2%}', ha='center', color='white', weight='bold')
    return figure


def global_alignment():
    matched = [row for row in rows(OUTER) if row['scope'] == 'same_pairs_four_views']
    table = {}
    views = ('pre', 'client_outer', 'vps_ingress', 'vps_egress')
    for origin in ('outer_E5', 'application_5'):
        table[origin] = []
        for view in views:
            row, = [row for row in matched if row['view'] == view and row['alignment'] == origin]
            assert int(row['pairs']) == 495
            table[origin].append(float(row['ber']))
    return list(table.values())


def local_alignment():
    matched = [row for row in rows(LOCAL) if row['scope'] == 'same_true_pairs_both_origins']
    table = {}
    for origin in ('E', 'AP0'):
        table[origin] = []
        for view in ('pre', 'client_outer'):
            for label in ('top', 'pure'):
                group = [row for row in matched if row['view'] == view
                         and row['alignment'] == origin and row['condition'] == label]
                total = sum(int(row['count']) for row in group)
                assert total == 237 and all(int(row['total']) == total for row in group)
                zeros = sum(int(row['count']) for row in group if float(row['lo']) == 0)
                table[origin].append(zeros / total)
    return list(table.values())


def grouped_bars(axes, values, labels):
    for shift, heights, color in zip((-.18, .18), values, (BLUE, AMBER)):
        bars = axes.bar([i + shift for i in range(len(labels))], heights, width=.33, color=color)
        for bar, height in zip(bars, heights):
            if height == 0:
                x = bar.get_x() + bar.get_width()/2
                axes.plot([x-.10, x+.10], [0, 0], color=color, linewidth=1.1, zorder=4)
    axes.set_xticks(range(len(labels)), labels)


def echo_terminal_alignment():
    common = [row for row in rows(REFINEMENT) if row['study'] == 'alignment' and row['cohort'] == 'global'
              and row['support'] == 'common' and row['profile'] == 'as-frozen' and row['method'] == 'ECHO-dist-LR']
    results = []
    for origin in ('E', 'AP'):
        by_budget = []
        for budget, pairs in ((2000, 489), (5000, 495)):
            row, = [row for row in common if row['position'] == origin and int(float(row['budget_ms'])) == budget]
            assert int(float(row['n'])) == 2 * pairs and float(row['balanced_pending']) == 0
            by_budget.append(float(row['within_fold_auroc']))
        results.append(by_budget)
    return results


def alignment():
    figure, (global_ax, local_ax, native_ax) = plt.subplots(1, 3, figsize=(7.06, 2.21))
    figure.subplots_adjust(left=.071, right=.986, bottom=.215, top=.756, wspace=.32)
    style_axes(global_ax, '(a)  Global R1b BER')
    style_axes(local_ax, '(b)  Local zero-bin rate')
    style_axes(native_ax, '(c)  ECHO terminal AUROC')
    grouped_bars(global_ax, global_alignment(), ('Pre', 'Client\nouter', 'VPS\nin', 'VPS\nout'))
    grouped_bars(local_ax, local_alignment(), ('Pre\nToP', 'Pre\nPure', 'Outer\nToP', 'Outer\nPure'))
    grouped_bars(native_ax, echo_terminal_alignment(), ('2 s', '5 s'))
    global_ax.set(ylim=(0, .16), yticks=(0, .05, .10, .15))
    local_ax.set(ylim=(0, 1.03), yticks=(0, .25, .50, .75, 1))
    native_ax.set(ylim=(0, 1.03), yticks=(0, .25, .50, .75, 1))
    native_ax.yaxis.set_major_formatter(FormatStrFormatter('%.2f'))
    figure.legend([Rectangle((0, 0), 1, 1, color=c) for c in (BLUE, AMBER)],
                  ['Outer SYN alignment', 'Application-start alignment'], loc='upper center',
                  ncol=2, frameon=False, bbox_to_anchor=(.53, .997), handlelength=1.5)
    return figure


def decision():
    clocks = (1, 1.5, 2, 3, 4, 5, 10)
    methods = {
        'R1b-frozen': ('Global (R1b)', BLUE, '-', 'o'),
        'two-units-minimum': ('Local minimum', '#716B62', ':', 'v'),
        'TorClue-basic': ('Basic joint', AMBER, '-', '^'),
        'TorClue-confirmed': ('Same-frame confirmation', '#655487', '--', 's'),
    }
    metrics = read(JOINT / 'metrics.csv')
    cdf = read(JOINT / 'decision-cdf.csv')
    figure, axes = plt.subplots(1, 3, figsize=(7.06, 2.23))
    figure.subplots_adjust(left=.087, right=.988, bottom=.219, top=.735, wspace=.43)
    for axis, field, title in zip(axes[:2], ('balanced_correct', 'fpr_full'),
                                  ('(a)  Correct coverage', '(b)  Pure false-positive rate')):
        style_axes(axis, title)
        for method, (_, color, line, marker) in methods.items():
            data = filter_rows(metrics, method, 'as-frozen')
            assert tuple(int(row['budget_ms'])/1000 for row in data) == clocks
            assert all((int(row['n_pure']), int(row['n_top'])) == (497, 497) for row in data)
            axis.plot(clocks, [float(row[field]) for row in data], color=color, lw=1.1,
                      ls=line, marker=marker, markersize=3.1, markerfacecolor='white')
        axis.set_xscale('log', base=2)
        axis.xaxis.set_major_locator(FixedLocator(clocks))
        axis.xaxis.set_minor_locator(NullLocator())
        axis.set_xticklabels([f'{clock:g}' for clock in clocks])
        axis.set(xlim=(.94, 10.65), xlabel='Budget (s)')
    axes[0].set(ylim=(0, 1.025), yticks=(0, .25, .5, .75, 1))
    axes[1].set(ylim=(0, .117), yticks=(0, .025, .05, .075, .1))
    axes[1].yaxis.set_major_formatter(PercentFormatter(1, decimals=1))

    axis = axes[2]
    style_axes(axis, '(c)  Correct ToP by time')
    for method, (_, color, line, _) in methods.items():
        data = filter_rows(cdf, method, 'as-frozen', 2000)
        end, = filter_rows(metrics, method, 'as-frozen', 2000)
        assert int(data[-1]['through_ms']) == 2000
        assert float(data[-1]['tpr_full']) == float(end['tpr_full'])
        time = [int(row['through_ms'])/1000 for row in data]
        recall = [float(row['tpr_full']) for row in data]
        axis.step(time, recall, where='post', color=color, lw=1.15, ls=line)
        axis.plot(time[-1], recall[-1], color=color, marker='.', ms=3)
    axis.set(xlim=(0, 2.06), ylim=(0, 1.025), xticks=(0, .5, 1, 1.5, 2),
             yticks=(0, .25, .5, .75, 1), xlabel='Decision time within 2 s (s)')
    handles = [Line2D([], [], label=label, color=color, ls=line, marker=marker, lw=1.1,
                      ms=3.2, markerfacecolor='white') for label, color, line, marker in methods.values()]
    figure.legend(handles=handles, loc='upper center', bbox_to_anchor=(.53, .997),
                  ncol=4, frameon=False, handlelength=1.8, columnspacing=1.45)
    return figure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--alignment-only', action='store_true')
    args = parser.parse_args()
    plt.rcParams.update({
        'font.family': 'serif', 'font.serif': ['Times New Roman', 'Liberation Serif'],
        'pdf.fonttype': 42, 'font.size': 9, 'axes.titlesize': 9, 'axes.labelsize': 8.6,
        'legend.fontsize': 9, 'axes.spines.top': False, 'axes.spines.right': False,
        'axes.linewidth': .63, 'text.color': INK, 'axes.labelcolor': INK,
        'xtick.color': INK, 'ytick.color': INK,
    })
    figures = ((alignment, 'torclue-alignment'),) if args.alignment_only else (
        (motivation, 'torclue-motivation'), (alignment, 'torclue-alignment'), (decision, 'torclue-decision-performance'))
    for function, name in figures:
        figure = function()
        figure.savefig(OUT / f'{name}.pdf', metadata={'Creator': 'TorClue paper figures'})
        plt.close(figure)


if __name__ == '__main__':
    main()
