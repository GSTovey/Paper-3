# TorClue LaTeX sources

[Current four-group experiment](../../docs/summaries/2026-12-15-torclue-unknown-proxy.md) covers Tor presence without a proxy prior. The proxy-conditioned manuscript below remains frozen.

**Frozen reference · `torclue_or_20261215`.** The manuscript, figures and measurements here describe the original decision rule. The [research design](../../docs/ideas/2026-12-15-torclue-waiting-value.md) has a [separate identifier](../../docs/ideas/torclue-method-registry.json) and [development results](../../docs/summaries/2026-12-15-torclue-wait-tuning.md).

The [English LaTeX manuscript](paper3.tex) is the source for the current [English PDF](paper3.pdf) and the aligned [Chinese LaTeX edition](paper3-zh.tex). Both editions share the vector artwork and [bibliography](reference.bib). The [Chinese PDF](paper3-zh.pdf) is the archived build from commit [704ae3c](https://github.com/GSTovey/Paper-3/tree/704ae3c6e58719f0405a302cd6c015ae818967d9/paper-writing/latex). The current Chinese text is in the LaTeX sources.

Fig. 1 shows the shared client–proxy link. Table II examines fixed-window representations as observation moves later in a visit. Figs. 7–10 and Tables V, IX, XIII and XIV use the same five methods in the same order. Table V separates identification on 994 visits from processing on 100 visits. Appendix G reports the two source FPR caps in Table XIV. Table VI isolates the three ablations. Table X compares the effect of requiring the prefix to agree at confirmation.

中文审阅入口包括[摘要](paper3-zh.tex)、[引言](paper3-zh-introduction.tex)、[相关工作](paper3-zh-related-work.tex)、[方法](paper3-zh-methodology.tex)、[实验设置](paper3-zh-experiments.tex)、[结果](paper3-zh-results.tex)、[结论](paper3-zh-conclusion.tex)和[附录](paper3-zh-appendix.tex)。中文审阅以各章 LaTeX 源码为准。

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
python3 ../hand-drawn/torclue_communication.py --check-layout --output-dir "$torclue_figure_dir"
python3 ../hand-drawn/torclue_evidence_figures.py --check-layout --output-dir "$torclue_figure_dir"
```

The shared [plot style](../figures-drawing/torclue_plot_style.py) defines the final-size canvases, typography, purple result palette, and embedded PDF fonts. The check reports text overlaps and items outside the canvas. The [analysis figures](../figures-drawing/) and [method figures](../hand-drawn/) are kept with their renderers. The framework, algorithm, and experimental controls use the notation below.

## Terminology
TorClue is the complete method. Section III describes directional encoding, prefix modeling, exchange modeling and early identification. P denotes the prefix and E the exchange pair. The timed comparisons use TorClue, Confidence Cascade, NestTor, ET-BERT and ECHO. The three ablations below are reported separately.
TorClue is the complete identification rule. Fig. 2 and Section III use Directional Encoding, Prefix Modeling, Exchange Modeling, and Early Identification. In equations, P denotes the visit prefix and E denotes the pair of exchanges. The diagrams and tables use the same three control labels as Section IV.

| English | 中文 | Decision |
|---|---|---|
| Prefix only | 仅用前缀 | Wait for the deadline and apply the prefix rule. |
| Exchanges only | 仅用交换 | Decide at the second confirmation or remain unresolved. |
| Prefix check | 前缀检查 | Require agreement of the prefix and the exchanges for an early positive decision. Otherwise use the deadline rule. |

## Evidence for the measurements

- [Timed comparison and baseline roles](../../docs/summaries/torclue-baseline-protocol-review.md). [Experimental review](../../docs/summaries/torclue-experiment-review.md) and [read-only comparison checks](../../code-results/code/evaluation/torclue_comparison_review.py). Tables V, VI and XIV use [TorClue and the same-input comparisons](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/metrics.csv), [deadline classifiers](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/external/metrics.csv), and [scheduled exits](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo/metrics.csv). Window position, time budget, and the training data available to each method determine which results are comparable.

- The [clock summary](../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/anchor-summary.csv) reports the request start relative to the first outer SYN. In the [five-second timing check](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/application-timing-audit.json), sum the ToP counts before bootstrap across the three workloads, counting the one later confirmation in the denominator. The minimum-code rule and fitted decisions are compared in the [rule agreement table](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-state-audit/lower-bin-rule-agreement.csv).
- In [same-visit contrasts](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/contrasts.csv), use site, W4m-E, W4m, LightGBM and 2,000 ms. E5 versus S-min compares two scalar representations. E2 versus E3 uses the 733 visits supporting both the 16-event and ordered exchange inputs. [Classifier-specific results](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/metrics.csv) distinguish the logistic and tree comparisons.
- Fig. 8 uses the paired intervals in [contrasts.csv](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/contrasts.csv). To reproduce the 93-visit comparison, select site, W4m-E, W4m and R1b-frozen from [joint decisions](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/joint-decisions.csv.gz). At 2,000 ms keep local_state = positive and overall_prediction = 0. Match visit_key at 3,000, 4,000 and 5,000 ms, checking pair_key and label. The prefix identifies 72, 78 and 78 of the 78 ToP visits. All 15 Pure Proxy visits have a negative prefix decision at each later deadline.

## Figure 1

The [single-column diagram](../hand-drawn/torclue-communication.pdf) places the observer on the encrypted client–proxy link. For a hand drawing, keep this link common to both routes and show the paths diverging only at the proxy. The introductory timing comparison uses the request-start medians across 497 pairs. The worked example in Section III-D uses one VLESS+REALITY pair. Section III-E applies the decision rules to the same pair.

## Data behind the figures

| Paper figures | Evidence |
| --- | --- |
| Connection counts in RQ1 | [Matched workload comparisons](../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/evidence-comparisons.csv) |
| [Communication paths and observation point](../hand-drawn/torclue-communication.pdf) · [Fig. 1 source](../hand-drawn/torclue_communication.py) | [Observation model](paper3-methodology.tex) |
| [Framework](../hand-drawn/torclue-pipeline.pdf) and worked example in Section III | [Exchange definition](../../code-results/code/data-processing/paper3_torclue_behavior_units.py) and [the archived two-second event extract](../figures-drawing/torclue-matched-example.json) |
| [Condition changes](../figures-drawing/torclue-condition-dependence.pdf) and [observation alignment and position](../figures-drawing/torclue-alignment.pdf) | [Mechanism metrics](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv), [paired contrasts](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-contrasts.csv), and [length feature substitutions](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/length-frozen-sensitivity.csv) |
| [Exchange ordering](../figures-drawing/torclue-two-unit-states.pdf), [joint exchange codes](../figures-drawing/torclue-joint-local-states.pdf), and [directional composition](../figures-drawing/torclue-local-composition.pdf) | [Joint code frequencies](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/view-state-distribution.csv), [paired ordering](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-paired-order.csv), and [directional composition](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-minimum-components.csv) |
| [Observation budgets](../figures-drawing/torclue-decision-performance.pdf), [transfers](../figures-drawing/torclue-transfer.pdf), and [cumulative decisions](../figures-drawing/torclue-cumulative-decisions.pdf) | [Timed replay and calibrated comparison results](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/) |
| Fixed 10 s windows (Table II) and late-window BER by carrier (Appendix H) | [Prefix only](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/ten-second-global.csv), [external overall results](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/metrics.csv), and [external carrier strata](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/by-carrier.csv) |
| [Processing and state](../figures-drawing/torclue-efficiency.pdf) | [Single-thread benchmark](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/efficiency/metrics.csv) |

The [decision implementation](../../code-results/code/evaluation/paper3_torclue_complementary.py) and [evaluation record](../../docs/summaries/2026-12-04-torclue-complementary-evidence-finalization-report.md) retain the original run identifiers.

## Archived manuscripts

Commit [704ae3c](https://github.com/GSTovey/Paper-3/tree/704ae3c6e58719f0405a302cd6c015ae818967d9/paper-writing) preserves both PDFs and sources before the December 11 restructuring. Both standalone Discussion source files are retained for reference.

Commit [4b05d65](https://github.com/GSTovey/Paper-3/tree/4b05d65068dbdd0e89e92224d55af87549241b5d/paper-writing) preserves the manuscript, PDF, and figure sources before the final figure and notation revision. Its [redesign record](https://github.com/GSTovey/Paper-3/blob/4b05d65068dbdd0e89e92224d55af87549241b5d/docs/summaries/2026-12-09-torclue-figure-redesign.md) documents the corresponding artwork.

Commit [4a05a25](https://github.com/GSTovey/Paper-3/tree/4a05a2572ab93e96ab0494a6a3748f3ffecc275f/paper-writing) preserves the sources, PDF, and figures before the final manuscript revision. Commit [77b0997](https://github.com/GSTovey/Paper-3/tree/77b09972effdc67b8bb6b182d1954e189db97aae/paper-writing) preserves the version before the scientific strengthening. Commit [12d7c52](https://github.com/GSTovey/Paper-3/tree/12d7c528144f04cc9371ef272e394ce9b8caf478/paper-writing) preserves the publication-layout baseline. See the [final revision summary](../../docs/summaries/2026-12-09-torclue-manuscript-finalization.md) and the [research archive](../../docs/history/README.md).
