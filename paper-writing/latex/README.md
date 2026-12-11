# TorClue LaTeX sources

The [English LaTeX manuscript](paper3.tex) is the source for the current [English PDF](paper3.pdf) and the aligned [Chinese LaTeX edition](paper3-zh.tex). Both editions share the vector artwork and [bibliography](reference.bib). The [Chinese PDF](paper3-zh.pdf) is the archived build from commit [704ae3c](https://github.com/GSTovey/Paper-3/tree/704ae3c6e58719f0405a302cd6c015ae818967d9/paper-writing/latex). The current Chinese text is in the LaTeX sources.

The [P0–P2 refinement summary](../../docs/summaries/2026-12-11-torclue-final-p0-p1-p2.md) describes the current figures and manuscript checks. The [restructuring summary](../../docs/summaries/2026-12-11-torclue-manuscript-restructuring.md) records the six-section structure and terminology. The [manuscript blueprint](../../docs/ideas/torclue-manuscript-reconstruction-blueprint.md) records the scientific design and evidence.

## Build

From this directory, build the English manuscript with XeLaTeX and keep its intermediate files in a separate build directory. The current Chinese edition is delivered as LaTeX and has been checked statically.

```sh
torclue_build_dir="$(mktemp -d)"
latexmk -xelatex -halt-on-error -file-line-error -outdir="$torclue_build_dir" paper3.tex
```

To regenerate vector figures, run the renderers with Python 3, Matplotlib, and NumPy. Use a separate output directory to preview the results and copy over the plots you intend to update.

```sh
torclue_figure_dir="$(mktemp -d)"
python3 ../figures-drawing/paper3_plot_manuscript_evidence.py --check-layout --output-dir "$torclue_figure_dir"
python3 ../hand-drawn/torclue_evidence_figures.py --check-layout --output-dir "$torclue_figure_dir"
```

The shared [plot style](../figures-drawing/torclue_plot_style.py) defines the final-size canvases, typography, purple result palette, and embedded PDF fonts. The check reports text overlaps and items outside the canvas. The [analysis figures](../figures-drawing/) and [method figures](../hand-drawn/) are kept with their renderers. Figures 1 and 2 use the existing artwork pending the author's drawings. The revision summary lists the labels for those drawings.

## Data behind the figures

| Paper figures | Evidence |
| --- | --- |
| [Observation path](../figures-drawing/torclue-motivation.pdf) and connection counts reported in RQ1 | [Matched workload comparisons](../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/evidence-comparisons.csv) |
| [Framework](../hand-drawn/torclue-pipeline.pdf) and [exchange construction and paired DLCs](../hand-drawn/torclue-evidence-construction.pdf) | [Behavior-unit definition](../../code-results/code/data-processing/paper3_torclue_behavior_units.py) and [the archived two-second event extract](../figures-drawing/torclue-matched-example.json) |
| [Condition changes](../figures-drawing/torclue-condition-dependence.pdf) and [observation alignment and position](../figures-drawing/torclue-alignment.pdf) | [Mechanism metrics](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv), [paired contrasts](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-contrasts.csv), and [length feature substitutions](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/length-frozen-sensitivity.csv) |
| [Exchange ordering](../figures-drawing/torclue-two-unit-states.pdf), [joint exchange codes](../figures-drawing/torclue-joint-local-states.pdf), and [directional composition](../figures-drawing/torclue-local-composition.pdf) | [Joint code frequencies](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/view-state-distribution.csv), [paired ordering](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-paired-order.csv), and [directional composition](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-minimum-components.csv) |
| [Observation budgets](../figures-drawing/torclue-decision-performance.pdf), [transfers](../figures-drawing/torclue-transfer.pdf), and [cumulative decisions](../figures-drawing/torclue-cumulative-decisions.pdf) | [Timed replay and calibrated comparison results](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/) |
| Comparison over fixed windows of 10 s in the main text and [late BER by carrier](../figures-drawing/torclue-window-comparison.pdf) in the appendix | [TorClue-Global](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/ten-second-global.csv), [external overall results](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/metrics.csv), and [external carrier strata](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/by-carrier.csv) |
| [Processing and state](../figures-drawing/torclue-efficiency.pdf) | [Single-thread benchmark](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/efficiency/metrics.csv) |

The Directional Length Code (DLC) is shared by Prefix Modeling and Exchange Modeling. The names TorClue-Global, TorClue-Local, and TorClue-Confirm refer to the standalone prefix rule, standalone exchange rule, and early decision with a prefix check. The [decision implementation](../../code-results/code/evaluation/paper3_torclue_complementary.py) and [evaluation record](../../docs/summaries/2026-12-04-torclue-complementary-evidence-finalization-report.md) retain the original run identifiers.

## Archived manuscripts

Commit [704ae3c](https://github.com/GSTovey/Paper-3/tree/704ae3c6e58719f0405a302cd6c015ae818967d9/paper-writing) preserves both PDFs and sources before the December 11 restructuring. Both standalone Discussion source files are retained for reference.

Commit [4b05d65](https://github.com/GSTovey/Paper-3/tree/4b05d65068dbdd0e89e92224d55af87549241b5d/paper-writing) preserves the manuscript, PDF, and figure sources before the final figure and notation revision. Its [redesign record](https://github.com/GSTovey/Paper-3/blob/4b05d65068dbdd0e89e92224d55af87549241b5d/docs/summaries/2026-12-09-torclue-figure-redesign.md) documents the corresponding artwork.

Commit [4a05a25](https://github.com/GSTovey/Paper-3/tree/4a05a2572ab93e96ab0494a6a3748f3ffecc275f/paper-writing) preserves the sources, PDF, and figures before the final manuscript revision. Commit [77b0997](https://github.com/GSTovey/Paper-3/tree/77b09972effdc67b8bb6b182d1954e189db97aae/paper-writing) preserves the version before the scientific strengthening. Commit [12d7c52](https://github.com/GSTovey/Paper-3/tree/12d7c528144f04cc9371ef272e394ce9b8caf478/paper-writing) preserves the publication-layout baseline. See the [final revision summary](../../docs/summaries/2026-12-09-torclue-manuscript-finalization.md) and the [research archive](../../docs/history/README.md).
