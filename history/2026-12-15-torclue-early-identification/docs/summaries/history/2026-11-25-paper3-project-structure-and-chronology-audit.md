---
type: stage-summary
created: "2026-11-25"
scope: "本地项目结构、研究决策顺序与论文证据口径"
---

# Paper#3 项目结构与研究顺序梳理

> **阅读口径。** 下文记录 11 月 25 日的目录及研究状态。11 月 28 日已归档旧方法提案，项目入口已补入全程总结与待审研究计划。[项目入口](../../../README.md)

采集、基线、失效诊断、方法冻结和一次性开封的顺序有交接文件及运行记录支持。会话之间的错序主要出现在文档中。当前入口未收录最新方法提案，引言仍沿用旧草案，方法提案又把部分开发诊断写成了部署结果。

## 研究决策顺序

| 时间 | 已发生的工作与结论 |
|---|---|
| 10 月 13 日至 11 月 6 日 | 从嵌套观测和在线识别构想收敛到单向证据基线，以 Vast 及合成实验做可行性和机制诊断。早期 RQ2 指增量证据，RQ3 指序贯停止，正式数据到位后 Vast 保留诊断用途。见[早期构想](../../ideas/history/2026-10-13-Tor第三篇论文重构版-嵌套观测推理.md)、[阶段启动](2026-10-27-third-paper-stage1-kickoff.md)与[采集交接](2026-11-11-paper3-capture-data-handoff.md)。 |
| 11 月 12 日至 20 日 | M0 暴露了 W1 训练阈值在 W4 上的高误报。采集于 11 月 20 日结项，受控正式库共 209,412 份物理 PCAP。M0′ 多负载训练改善了已见 W4 行为的表现，完全留出 W4 时误报仍为 86.43%／62.18%。见 [M0 诊断](2026-11-12-paper3-workload-shortcut-handoff.md)、[采集交接](2026-11-11-paper3-capture-data-handoff.md)与 [M0′ 结果](2026-11-23-paper3-m0-prime-results-handoff.md)。 |
| 11 月 23 日至 24 日 | M1 和 M1-rel 未达到预登记标准，C1 保留为对照。G3 在允许读取的 212 个 C4 会话上评估中途观察，保护站点相关的 261 个会话未纳入该次读取。G4 完成了开发集预演。当时封存单流仍关闭。见 [G1–G4 交接](2026-11-24-paper3-g1-g4-execution-handoff.md)。 |
| 11 月 24 日至 25 日 | 旧 G2 的 148,608 行可对齐分组结果与全局结果计数相同，分组没有独立生效。G2-A4 先登记承载分组、99% 分位、每组至少 100 条及不足时的源阈值回退规则，再完成开发诊断和预演。北京时间 11 月 25 日 11:12:17 冻结，12:15:57 完成 C6、S0/S1 一次性开封。见 [修正规格](../../ideas/history/2026-11-24-paper3-g2-a4-failure-decomposition-spec.md)及[开封交接](2026-11-25-paper3-g2-a4-execution-handoff.md)。 |
| 11 月 25 日开封后 | 全程总结记录本轮冻结实验的证据。结合作者对方法创新性的质疑，后续交接提出训练用双向、检测用单向及网络扰动增强。该方案处于待核查和验证的阶段，继承单向、单流、低误报的研究目标。见[全程总结](2026-11-25-paper3-overall-status-summary.md)与[方法重构提案](../../ideas/history/2026-11-25-paper3-method-redesign-and-handoff.md)。 |

## 需要区分的项目状态

1. **已冻结实验与下一轮提案。** 两份 11 月 25 日文档都标为 `current`。全程总结第 7 节的「方法到此为止」适用于既有冻结方法及其一次性开封记录。当天稍后的重构文档是新一轮开发候选。根 README 更新到 G2-A4 开封，缺少全程总结和重构提案的入口。建议以「已完成实验」和「待验证提案」标清适用范围。[README](../../../README.md) · [全程总结](2026-11-25-paper3-overall-status-summary.md#7-主实验做完了吗还剩什么) · [重构提案](../../ideas/history/2026-11-25-paper3-method-redesign-and-handoff.md)

2. **论文仍在讲旧方法。** 引言把「排序能够迁移，工作点不能」写成一致模式，并承诺按连接形态和观察状态来校准。开发分解显示 W4 多站点上行在相同 1% FPR 预算下少检出 30.13 个百分点，固定目标 W4 未出现同样的下降。G2-A4 实际冻结的是承载分组、99% 经验分位及样本不足回退。旧文档另有多套 RQ 编号，11 月 23 日草案里的 RQ2 是观察状态，当前引言的第二问是工作点与排序的失效分解。跨阶段引用用问题名和批次定位。[引言](../../../paper-writing/latex/history/single-flow-manuscript/Sections/01-introduction.tex) · [11 月 23 日草案](../../ideas/history/2026-11-23-paper3-direction-adjustment-and-next-experiments.md) · [开发失效分解表](../../../code-results/results/diagnostics/paper3-g2-a4-20261124T083506Z/development/failure_decomposition_table.md)

3. **开发诊断与正式部署口径有混用。** 重构提案第 1.4 节的「现场重新划线」实际指目标独占池级诊断，未施加每组 100 条门槛。W4 多站点的 84.25%／60.27% 降至 1.38%／0.83% 属于这项诊断，其承载分组主规则因样本不足沿用源阈值。正式开封中，W1 合计为 0.86%／0.60%，包含 S0、S1 及另列的历史确认小池，最差承载为 1.30%／1.83%。W6/W7 的主配置也沿用源阈值。两份 11 月 25 日概要将 W1 合计简写为 S0+S1，引用时应使用正式汇总的分区口径。[重构提案](../../ideas/history/2026-11-25-paper3-method-redesign-and-handoff.md) · [开发失效分解表](../../../code-results/results/diagnostics/paper3-g2-a4-20261124T083506Z/development/failure_decomposition_table.md) · [开封交接](2026-11-25-paper3-g2-a4-execution-handoff.md)

4. **下一轮有两处执行顺序需要明确。** 提案第 6.2 节写老师用 W1+W2+W4 训练，第 7 节又要求在分别留出 W1、W2 和 W4 的场景中检验老师上限。每个场景的老师、学生和 M0′ 应使用同一套训练／校准／留出边界。先验证相同观察截点下的老师优势与不加扰动的蒸馏收益，再决定扰动模块是否进入实现和比较。S0/S1、W6/W7 已用过，后续复用属于开封后分析。261 个 C4 会话的未读记录只覆盖既有 G3 运行，且观测单位是长会话。若用作新方法终评，须先核实其他运行的读取情况、与已开封站点的重叠及其能回答的研究问题。[提案执行顺序](../../ideas/history/2026-11-25-paper3-method-redesign-and-handoff.md#7-执行顺序与通过标准) · [G3 记录](2026-11-24-paper3-g1-g4-execution-handoff.md#g3中途观察与首次告警)

5. **数据总数、配对数与观察顺序各有来源。** 全程总结和重构提案均把 ToP/Pure 配对写成覆盖所有访问，但采集交接记录核心库有 1,342 次 ToP 和 1,287 个实际类别配对，配对实验应以验收清单的配对键为准。引言可用「到达顺序」定义观察者，实验描述则应根据正式结果使用的事件来源区分抓包顺序回放与实际到达顺序，延迟结论也应使用对应的时间口径。[采集交接](2026-11-11-paper3-capture-data-handoff.md) · [观测与评估规格](../../ideas/history/2026-10-30-third-paper-precapture-method-and-evaluation-specification.md)

## 目录与复核入口

| 发现 | 影响 |
|---|---|
| `code-results/code/history/single-flow-prototypes/models/` 和 `analysis/` 在固定骨架之外。M1 准备版源码放在 `main-model/`，同名远程运行源码放在 `evaluation/paper3-m1-workstreams/source/models/`，两者内容不同。 | 本地准备测试加入的是 `models/`，其中没有它导入的 `m1_environment_tail.py`。这是从当前目录结构直接发现的独立入口问题，正式实验复核应按运行收据指定的源码和入口。见 [准备测试](../../../code-results/code/evaluation/test_m1_environment_tail.py)。 |
| M1 全量运行目录仍位于 `main-experiments/`，新交接将 M1、M1-rel 和 C1 用作附录证据。G2-A4 在开发诊断和主实验下使用同一运行标识。 | M1 的结果用途应以新交接为准。G2-A4 两处的分工有据可查，前者保存开发与预演，后者保存冻结与正式开封。见 [映射及结果归属](2026-11-25-paper3-g2-a4-execution-handoff.md#回传与生命周期)。 |
| LaTeX 已有 `Sections/`、`Figures/`、`Tables/` 和 `Biography/`，与 AGENTS 的扁平要求不一致。两份章节文件同用 `02-` 前缀。 | 主文件通过显式 `\input` 指定相关工作在前、背景在后，重号影响浏览顺序。模板组织与目录规则的取舍属于后续整理。见 [模板说明](../../../paper-writing/latex/README.md)与 [LaTeX 入口](../../../paper-writing/latex/history/single-flow-manuscript/main.tex)。 |
| 部分交接链接使用本机绝对路径。10 月 27 日 RQ1 规格的基线链接还少上溯一级目录。 | 从 GitHub 浏览时，相对链接可达的本地证据应使用仓库相对路径。见 [RQ1 规格](../../ideas/history/2026-10-27-third-paper-rq1-conditional-evidence-specification.md)和[实际基线报告](../../../code-results/results/diagnostics/paper3-stage1-single-direction-baseline-result-20261027.md)。 |
| 本地保存了可从源取得的大型明细，例如 37.7 MB 的 Vast 路径候选及 36.7 MB 的传输审计 CSV。统一队列 002 与 003 的队列表 SHA-256 一致。 | 初次同步保留各次运行已有文件。后续整理宜以运行清单和来源可找回性核定大型明细的归属，避免纯粹依文件名判断冗余。 |

这次梳理基于本地文档、代码静态检查、结果表和回传收据。正式数据及运行的权威副本仍以 Linux 端为准。
