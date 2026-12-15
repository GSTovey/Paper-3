# Paper 3 工作区

本文件夹用于第三篇论文的研究讨论、远程实验审计、结果分析、论文写作和图表维护。目录规则见 [AGENTS.md](./AGENTS.md)。

## 论文命名

本项目的方法统一命名为 **TorClue**，论文英文题目为 **TorClue: When Can Proxy Traffic Reveal the Presence of Tor?**。正文、图表、代码、实验记录及归档统一使用这一名称。

## 当前阶段 · 代理状态未知的 Tor 存在性识别（2026-12-15）

**当前入口为[四类任务及实验结果](./docs/summaries/2026-12-15-torclue-unknown-proxy.md)。** 以单份受控采集为单位，直连 Tor 和 ToP 同为正类，普通直连与纯代理同为负类。未在该口径上复测外部基线。 建议博士论文章节顺序为 NestTor → TorClue → TorVerse，依次研究代理封装下的识别目标、证据逐步形成时的判决时机、异构背景下的告警可信度。

| [内部标识](./docs/ideas/torclue-method-registry.json) | 用途 | 证据 |
|---|---|---|
| `torclue_wait_20261215` | 代理未知，当前开发实验 | [运行回执](./code-results/results/main-experiments/paper3-torclue-presence-20261215T080744Z/receipt.json) · [四类结果](./code-results/results/main-experiments/paper3-torclue-presence-20261215T080744Z/groups.csv) |
| `torclue_wait_20261215` | 已知代理，历史实验 | [开发实验及调参结果](./docs/summaries/2026-12-15-torclue-wait-tuning.md) · [新旧方法与已有基线](./code-results/results/main-experiments/paper3-torclue-wait-20261215T065111Z/comparison.csv) |
| `torclue_or_20261215` | 冻结参照，交换判正即退出 | [原稿 PDF](./paper-writing/latex/paper3.pdf) · [实验审查](./docs/summaries/torclue-experiment-review.md) |

可运行 `python3 -B code-results/code/evaluation/torclue_frozen_state_audit.py` 核验文件归属与原稿冲突样本。

## 冻结参照 · Scientific Content Frozen

TorClue 从可验证的客户端外层 TCP SYN 开始，用统一的方向长度编码表示访问前缀与双向交换，并依据两种表示可用的时间识别代理承载的 Tor。当前六章稿围绕通信条件、行为组织粒度及有限观察下的识别展开。英文 PDF 与同步后的中文 LaTeX 源码见[论文入口](./paper-writing/latex/README.md)。[12 月 11 日改稿摘要](./docs/summaries/2026-12-11-torclue-manuscript-restructuring.md)

- [投稿前科学补强报告](./docs/summaries/2026-12-08-torclue-scientific-strengthening-report.md) · [分析结果与回执](./code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/)

- [论文重构蓝图](./docs/ideas/torclue-manuscript-reconstruction-blueprint.md) · [原七章提纲](./docs/ideas/torclue-final-paper-outline.md) · [研究索引](./docs/history/README.md#当前研究入口) · [方案归档](./docs/history/README.md#方案归档)
- [投稿前验证计划](./docs/ideas/2026-12-07-torclue-manuscript-refinement-plan.md) · [综合研究报告](./docs/summaries/2026-12-07-torclue-manuscript-refinement-report.md) · [补强前英文稿快照](./paper-writing/latex/history/2026-12-07-torclue-reconstruction-manuscript/README.md)
- [内容定稿前快照](./paper-writing/latex/history/2026-12-07-torclue-manuscript-before-final-edit/README.md)
- [互补行为证据与源工作点](./docs/summaries/2026-12-04-torclue-complementary-evidence-finalization-report.md) · [早期识别、同事件和应用对齐](./docs/summaries/2026-12-04-torclue-early-identification-finalization-report.md)
- [行为单元形成与任意位置结项](./docs/summaries/2026-12-03-torclue-behavior-unit-learning-report.md) · [阶段综合总结](./docs/summaries/2026-12-03-torclue-research-consolidation.md)
- [LaTeX 入口和构建](./paper-writing/latex/README.md) · [多尺度局部视图旧稿快照](./paper-writing/latex/history/2026-12-04-torclue-multiscale-manuscript/README.md)

C0、F3、R1c 分别用于连接组织、绝对长度敏感性和联合信息恢复。R1b 表示冻结整体读出，两单元最小档位表示局部受限证据。基础联合和同帧确认用于决策机制验证，普通置信度级联用于同输入内部技术比较，ECHO、NestTor、ET-BERT 用于原生表示访问级对照。A5 等早期方法沿用归档定义。

## 历史阶段 · 承载变换与通信结构保持（2026-11-30）

承载变换研究已完成 Stage 1–3。Stage 2 按 SS、Trojan、VMess 和 VLESS 分别整类留出，真实 pre/client_outer 配对在四种承载上的条件预测误差均低于同条件置换。Stage 3 的真实配对增强与置换配对增强在 289 次留出访问上的分类决定完全一致，当前增强构造已结项。C4 常驻会话的外层分组复核中，冻结读出漏掉了全部 60 个 ToP 会话。[研究指南](./docs/ideas/history/2026-11-30-paper3-carrier-transformation-research-guideline.md) · [Stage 1 报告](./docs/summaries/history/2026-11-30-paper3-carrier-transformation-stage1-report.md) · [Stage 2 报告](./docs/summaries/history/2026-11-30-paper3-carrier-transformation-stage2-report.md) · [Stage 3 报告](./docs/summaries/history/2026-11-30-paper3-carrier-transformation-stage3-report.md)

通信结构保持在 C5 W4m 的 397 个类别对上完成可行性验证。连接内关系未达到预设去留门槛，跨连接关系的配对支持不足。[通信结构保持结项报告](./docs/summaries/history/2026-11-30-paper3-communication-structure-feasibility-report.md)

## 历史阶段 · 单向单流路线结项（2026-11-30）

**单向、单流、低误报任务的方法搜索于该阶段结项。** 当时的立项讨论优先考虑多视角观测的信息保留与损失，并由此进入承载变换研究。[旧路线证据与历史立项讨论](./docs/history/README.md)

## 历史阶段 · 干扰推断探索（2026-11-30）

本轮完成 Stage 0–2 的匹配复核、结构诊断和数学查新。开发数据支持类别与负载交互及低误报区退化，首次共同干扰投影原型未通过预设筛选。该原型的结果归入旧路线结项证据。[研究计划](./docs/ideas/history/2026-11-28-paper3-nuisance-inference-research-plan.md) · [执行记录](./docs/summaries/history/2026-11-30-paper3-nuisance-inference-execution.md)

## 数据交接入口

[数据构造交接](./docs/summaries/history/2026-11-11-paper3-capture-data-handoff.md) 汇总早期 Vast、`dataset_2610`、受控核心库和三地补采，包含实采数量、来源、标签、配对、方向及流级构造入口。2026-11-20 采集已结项，原始数据与验收清单以 Linux 为准。

[C2 W2、C5 与 C6 实采记录](./docs/summaries/history/2026-11-12-paper3-c5c6-capture-execution.md) 按代理地区和负载列出实际访问、四视角 PCAP、目的地、配对及封存清单。

## 已完成的失效分解（2026-11-25）

本阶段区分工作点偏移与低误报区排序损失，按具体承载、负载和目标变体判断，并明确参考池可归集及样本量条件。M1 训练已结束，M1、M1-rel 和 C1 留作附录证据。旧 G2 的分组行全面回退到全局，实际分组效果以修正后的运行记录为准。[全程总结](./docs/summaries/history/2026-11-25-paper3-overall-status-summary.md) · [研究顺序与证据口径审计](./docs/summaries/history/2026-11-25-paper3-project-structure-and-chronology-audit.md)

[G2-A4 修正登记](./docs/ideas/history/2026-11-24-paper3-g2-a4-failure-decomposition-spec.md) 固定 M0′、承载分组、99%经验分位和 n_min=100；不足组明确沿用源阈值。开发集144个上下文、失效分解、带重校准的预演及336个整数单元回归均已完成。方法于2026-11-25 11:12冻结，C6与S0/S1一次性开封、审计及回传已完成，不能再作为后续方法选择的未见终评。封存W1主参考池全部启用校准；W6/W7目标独占主参考池不足100条，不能据此检验该配置的重校准预测。结果见 [G2-A4 执行交接](./docs/summaries/history/2026-11-25-paper3-g2-a4-execution-handoff.md)。

## 固定工作区

- [`docs/`](./docs/)：构思与阶段总结。
- [`code-results/`](./code-results/)：本地审计代码、远程运行结果及诊断材料。
- [`paper-writing/`](./paper-writing/)：LaTeX 源码、数据绘图和手绘图稿。
- `history/`：归档、废弃和暂时无法归类的文件。

每个工作分支都保留自己的 `history/`，用于隔离退役或无法归类的材料。新文件不得直接散落到根目录。主实验、消融和诊断按用途落盘，同批结果沿用同一个运行标识。确认内容完全相同的数据只保留一个实际文件，已有运行路径用相对符号链接指向该文件。

## 前期构想与历史阶段

2026-11-28 将已收束的嵌套观测、早期序贯检测、条件事件、尾部训练及双向蒸馏方案移入[构思归档](./docs/ideas/history/)，共 17 份。另有 9 份被后续阶段替代的定位讨论、阶段状态与准备交接移入[总结归档](./docs/summaries/history/)。归档后仍可沿旧方案查阅当时的设计和执行记录。

### 第一阶段历史：数据审计与单向可辨识性基线

重抓前基础设施已完成：事件、元数据和标签契约、严格单向 prefix 回放、RQ1 分离式校准接口、RQ2 状态回放接口、RQ3 流级序贯指标和采集前 QA 均已通过合成数据验证。正式新数据到位后，旧 Vast 不再进入正式训练、评估或论文结果。

当时按三条研究问题推进，完成了 Vast 全量传输层覆盖审计、第一轮 wrapper 留出单向基线、RQ1 机制分析、三种最小证据方法比较、Trojan oracle/轨迹先导、逐事件统一 cohort 和 FIN/RST 终止审计。固定 FPR 迁移关口当时未通过，RQ2/RQ3 已开始小规模机制先导。该阶段 Vast 采集点的 Hysteria2 PCAP 记录为客户端到本地代理 endpoint 的 TCP。[阶段启动记录](./docs/summaries/history/2026-10-27-third-paper-stage1-kickoff.md) · [统一 cohort 报告](./code-results/results/history/paper3-unified-cohort-prefix-003/unified-cohort-report-20261028.md)

2026-11-04 完成条件事件证据机制的 NumPy 原型、单向事件接口适配、合成机制实验和独立 PyTorch GRU 目标模块。合成结果用于验证因果性、条件依赖利用和不可辨识时的失效行为，当时尚待正式流量验证。[条件事件证据机制原型执行记录](./docs/summaries/history/2026-11-04-paper3-conditional-event-evidence-execution.md)

1. [单流在线数据可行性复核](./code-results/results/diagnostics/paper3-single-flow-data-feasibility-001/README.md)：记录当时的单流回放可行性与负样本限制。
2. [最小立项验证](./docs/ideas/history/2026-10-24-third-paper-minimal-validation-plan.md)：验证序贯误报、乱序证据和在线数据可行性的实验计划。
3. [在线 ToP 算法与文献重审](./docs/ideas/history/2026-10-24-third-paper-online-top-algorithm-and-literature-reassessment.md)：候选算法主线，聚焦乱序不确定性感知的增量证据和流级误报受控停止。
4. [早期在线 ToP 识别三 RQ 探索规划](./docs/ideas/history/2026-10-23-third-paper-early-online-top-exploration-plan.md)：上一轮规划，聚焦未完成流上的在线决策。
5. [三条 RQ 探索规划](./docs/ideas/history/2026-10-23-third-paper-three-rq-exploration-plan.md)：更早一轮以可检测性边界为主线的规划，保留作调整依据。
6. [嵌套观测推理重构版](./docs/ideas/history/2026-10-13-Tor第三篇论文重构版-嵌套观测推理.md)：前一阶段研究构想。
7. [完整研究构想](./docs/ideas/history/2026-10-13-Tor第三篇论文完整研究构想.md)：已被后续版本替代，保留为研究演化记录。

## 2026-11-17　COSINT 专家报告关联记录

报告关联记录保留当时对 M0′、M1 和邻域候选的讨论，并提供知识库详细报告、54 页提取与原文入口。[COSINT 关联分析](./docs/ideas/history/2026-11-17-paper3-cosint-research-directions.md)
