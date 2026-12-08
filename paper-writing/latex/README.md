# TorClue LaTeX sources

The [IEEEtran manuscript](paper3.tex), [compiled PDF](paper3.pdf), and [bibliography](reference.bib) are the current English paper. The [manuscript blueprint](../../docs/ideas/torclue-manuscript-reconstruction-blueprint.md) records the scientific design and evidence used as the basis for the revision.

## Build

From this directory, use XeLaTeX and keep its intermediate files in a separate build directory.

```sh
torclue_build_dir="$(mktemp -d)"
latexmk -xelatex -halt-on-error -file-line-error -outdir="$torclue_build_dir" paper3.tex
```

To regenerate the vector figures, run both renderers with Python 3, Matplotlib, and NumPy. Each also accepts an output directory for previews.

```sh
python3 ../figures-drawing/paper3_plot_manuscript_evidence.py
python3 ../hand-drawn/torclue_evidence_figures.py
```

The shared [plot style](../figures-drawing/torclue_plot_style.py) defines the final-size canvases, Times-compatible typography, class and method colors, markers, and embedded PDF fonts. The [analysis figures](../figures-drawing/) and [method figures](../hand-drawn/) are kept with their renderers.

## Data behind the figures

| Paper figures | Evidence |
| --- | --- |
| [Observation path and connection counts](../figures-drawing/torclue-motivation.pdf) | [Matched workload comparisons](../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/evidence-comparisons.csv) |
| [Framework](../hand-drawn/torclue-pipeline.pdf) and [matched visit example](../hand-drawn/torclue-evidence-construction.pdf) | [Behavior-unit definition](../../code-results/code/data-processing/paper3_torclue_behavior_units.py) and [the archived two-second event extract](../figures-drawing/torclue-matched-example.json) |
| [Condition changes](../figures-drawing/torclue-condition-dependence.pdf) and [observation alignment and position](../figures-drawing/torclue-alignment.pdf) | [Mechanism metrics](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv) and [paired contrasts](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-contrasts.csv) |
| [Two-unit states](../figures-drawing/torclue-two-unit-states.pdf) | [Class frequencies at both origins on the same matched pairs](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/view-state-distribution.csv) |
| [Observation budgets](../figures-drawing/torclue-decision-performance.pdf), [transfers](../figures-drawing/torclue-transfer.pdf), and [cumulative decisions](../figures-drawing/torclue-cumulative-decisions.pdf) | [Timed replay and calibrated comparison results](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/) |
| [External methods on ten-second windows](../figures-drawing/torclue-window-comparison.pdf), with exact rates in the main text | [Overall results](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/metrics.csv) and [carrier strata](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/by-carrier.csv) |
| [Processing and state](../figures-drawing/torclue-efficiency.pdf) | [Single-thread benchmark](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/efficiency/metrics.csv) |

The paper uses TorClue for the framework and for its basic joint decision rule in comparisons. TorClue-Global and TorClue-Local name the two standalone rules, and TorClue-Confirm names the rule with the extra confirmation check. The [decision implementation](../../code-results/code/evaluation/paper3_torclue_complementary.py) and [evaluation record](../../docs/summaries/2026-12-04-torclue-complementary-evidence-finalization-report.md) retain the original run identifiers.

## Archived manuscripts

Commit [12d7c52](https://github.com/GSTovey/Paper-3/tree/12d7c528144f04cc9371ef272e394ce9b8caf478/paper-writing) preserves the manuscript, PDF, and figures before this revision. The [snapshot before the final scientific edit](history/2026-12-07-torclue-manuscript-before-final-edit/README.md) preserves the manuscript at `1ede55d`. The [pre-refinement snapshot](history/2026-12-07-torclue-reconstruction-manuscript/README.md) preserves the draft at `04673a3`. The [research archive](../../docs/history/README.md) indexes the earlier stages.
