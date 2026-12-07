# TorClue LaTeX sources

The current [IEEEtran manuscript](paper3.tex) incorporates the final scientific content in seven English sections with appendices. Its [compiled PDF](paper3.pdf), bibliography, and section sources share this directory. The [manuscript blueprint](../../docs/ideas/torclue-manuscript-reconstruction-blueprint.md) maps each claim, figure, and table to the frozen evidence.

## Build

From this directory, use XeLaTeX and place its build products outside the source directory.

```sh
torclue_build_dir="$(mktemp -d)"
latexmk -xelatex -halt-on-error -file-line-error -outdir="$torclue_build_dir" paper3.tex
```

The [framework and unit-construction source](../hand-drawn/torclue_evidence_figures.py) renders both method figures. The [evaluation figure source](../figures-drawing/paper3_plot_manuscript_evidence.py) reads the frozen comparison, alignment, and decision tables directly. To rerender figures, run the two Python scripts with Matplotlib installed.

## Evidence and decisions

The framework uses the frozen timed R1b readout and the two-unit local minimum. The basic joint readout and its same-frame confirmation variant map these two evidence supports to visit decisions. The ordinary confidence cascade uses the same quantized inputs at visible scoring times. ECHO, NestTor, and ET-BERT retain their native representations in the visit protocol. [Unit construction](../../code-results/code/data-processing/paper3_torclue_behavior_units.py) · [Decision evaluation](../../code-results/code/evaluation/paper3_torclue_complementary.py) · [Frozen evidence](../../docs/summaries/2026-12-04-torclue-complementary-evidence-finalization-report.md)

## Archived manuscripts

The [snapshot before the final edit](history/2026-12-07-torclue-manuscript-before-final-edit/README.md) preserves the manuscript and figures at `1ede55d`. The [pre-refinement snapshot](history/2026-12-07-torclue-reconstruction-manuscript/README.md) preserves the draft at `04673a3`. The [research archive](../../docs/history/README.md) also indexes the earlier manuscript stages.
