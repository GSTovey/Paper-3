# Paper#3 对比方法盘点与迁移

2026-12-01

## 论文骨架

入口为 `paper3.tex`，沿用 IEEEtran 与双语写作模板。六个独立章节依次为 Introduction、Related Work、Methodology、Experiments、Results and Analysis 和 Conclusion。任务定义位于 Methodology 的首小节，Discussion 位于 Results and Analysis。工作标题暂用 TorClue，正文和正式结果待比较完成后补入。[LaTeX 入口](../../paper-writing/latex/paper3.tex) · [方法开发阶段总结](history/2026-12-01-paper3-method-development-milestone.md)

## 盘点与迁移

本轮查阅 `Traffic_Papers` 的 `08-comparisons/open-source-registry.md` 和论文卡、NestTor 归档的 `research/results/provenance/remote_runs.csv`，以及 `/mnt/data/zcx` 下 TorVerse 的源码和运行记录。可复用代码已按来源复制到 Linux 的 `/mnt/data/zcx/paper3/code/evaluation/comparative-baselines/`。

| 方法 | 迁入的实现 | 原生输入 |
| --- | --- | --- |
| NestTor | `nesttor/` 下的确认批次源码与 v8 冻结配置，包含 `PAST-Extended-HGB` 的特征计算和代理条件下的 T 分支 | 单条双向 TCP 流。99 维 PAST 特征使用载荷、帧长、方向、时间和相对阶段 |
| ET-BERT | `torverse/` 下的 UER 分类器、字节输入导出和微调评分适配器，模型库版本 `206fab366eb4` | 载荷字节 bigram |
| YaTC | `torverse/` 下的模型、MFR 导出和微调评分适配器，模型库版本 `1703e143b004` | 清理标识符后的头部与载荷组成的 40×40 MFR |
| NetMamba | `torverse/` 下的 ICNP 2024 模型、Mamba 源码及微调评分适配器，模型库版本 `fec05177bf45` | TorVerse 适配器使用 40×40 MFR |
| Random Forest | `torverse/src/vastbench/traditional.py`，同入口也包含 LR 和 LightGBM | 样本级数值特征。Paper#3 已有 LR 与 LightGBM 读出 |

TorVerse 的远程工程位于 `/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/openworld_tor_flow_v1/`。三个深度基线各有种子 13、37、73 的 `common_full_<method>_lr05_seed<seed>_002` 记录，均使用载入预训练权重的二分类适配。迁入的是工作树中的训练与评分入口，其中两份适配器采用源验证 AUPRC 选模，历史三种子批次使用固定误报点的 TPR。`torverse/origins.json` 记录工作树差异、模型提交、旧运行和原位预训练权重的 SHA-256。

NestTor 采用作者本地 `remote_results_20260716_confirmatory_v2` 源码快照及 `residual_probe/v8` 的存档配置。运行索引将该历史批次指向 `/data1/zcx/ja4tor`。两份 `sources.sha256` 已逐文件核对，共含 NestTor 的 11 个文件和 TorVerse 的 175 个源码与环境文件。

SETTDM、DecETT、FG-SAT、Tracegram 和 NetMamba+ 已定位到文献或实现入口。本轮盘点范围内未找到可迁入的训练复现。

## Conda 与 tmux 验证

验证在远程 `tmux` 会话中运行，经 `conda run --prefix` 指向各既有隔离环境。下列均为合成输入验证，原始模型代码、预训练权重和运行目录可按记录追溯。

| 方法 | Conda 前缀末级 | 验证结果 |
| --- | --- | --- |
| NestTor | `zcx-etbert` | CPU 提取 99 维特征、拟合 T 分支并完成评分。初次使用的 `zcx-baselines` 缺少历史入口导入的 PyTorch，切换后通过 |
| ET-BERT | `zcx-etbert` | CPU 完成 bigram 导出、197 个预训练张量载入与评分 |
| YaTC | `zcx-yatc` | CPU 完成 MFR 导出、52 个预训练张量载入与评分 |
| NetMamba | `zcx-netmamba` | RTX 4090 完成 MFR 导出、45 个预训练张量载入与 CUDA 评分 |
| Random Forest | `zcx-baselines` | 样本级训练入口完成拟合，并生成验证与校准预测文件 |

运行脚本、退出状态和日志位于 `/mnt/data/zcx/paper3/data/results/diagnostics/` 下。

- `paper3-baseline-transfer-smoke-20261201T154714Z` 保存三个预训练方法的通过日志和 NestTor 的首次尝试。
- `paper3-baseline-transfer-nesttor-20261201T154920Z` 保存 NestTor 的通过日志。
- `paper3-baseline-transfer-rf-20261201T155135Z` 保存 Random Forest 的通过日志。

## 正式对比口径

Paper#3 的评价单位是同承载的访问或闭合窗口。正式对比仍待锁定共同观测边界、样本 ID、站点划分、源监督与工作点。NestTor 需从域内 TCP 流构建原生 PAST 视图，再按预登记的规则生成访问或窗口分数。字节模型沿用各自输入视图的同时，须在相同外层窗口内取样。访问标签用于访问或窗口级训练与评价，流级监督需要独立标签依据。
