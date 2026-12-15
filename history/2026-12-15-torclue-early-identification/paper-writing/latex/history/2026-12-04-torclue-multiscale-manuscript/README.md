# TorClue 多尺度局部视图稿件快照

2026-12-04 归档。基线提交 `bd27440e465723e653706264d615a3dd3db34534`。

快照包含重构前的 LaTeX 工作稿、参考文献、样式、已编译 PDF、旧稿直接引用的观察预算图、绘图程序和输入。`latex/paper3.pdf` 是重构前工作区保存的编译产物。附带的 `latex/README.md` 保留为当时的记录，其中的工作区链接沿用归档前地址。

从 `latex/` 运行 `latexmk -xelatex -outdir=<build-directory> paper3.tex` 可独立重建正文。构建环境需有 TeX Live 的 IEEEtran BibTeX 样式。旧图的重建入口为 `python3 figures-drawing/paper3_plot_torclue_observation_budget.py figures-drawing/observation-budget-metrics.csv <output.pdf>`。在本快照目录运行 `shasum -a 256 -c SHA256SUMS` 可检查归档文件。
