# Paper #3 研究档案

**2026-12-01 归档。** 本轮归档低成本迁移、承载与观测条件论证、A1 及连接组成核查的 10 份文档。归档文档的状态、指标和执行命令沿用原记录时点的含义。尚未入库的运行产物与图表以工作区相对路径标注。[12-01 定位记录](../ideas/history/2026-12-01-paper3-dissertation-positioning-reassessment.md) · [前一轮方向转换记录](../summaries/history/2026-11-30-paper3-direction-transition-record.md)

`completed_evidence` 标记已完成且按原口径保留的证据。`closed` 标记已结项的方法构想或验证任务。`historical_evaluation` 标记沿用旧协议解释的评价结果。

配套文件见 [单向单流旧稿](../../paper-writing/latex/history/single-flow-manuscript/main.tex)、[旧绘图与脚本](../../paper-writing/figures-drawing/history/)、[单向单流原型](../../code-results/code/history/single-flow-prototypes/) 和 [已结项运行](../../code-results/results/history/)。

## 当前研究入口

最新的[代理未知实验](../summaries/2026-12-15-torclue-unknown-proxy.md)按四类采集语义评价。原条件实验只作历史参照。

2026-12-15 以后从[候选方法与博士论文主线](../ideas/2026-12-15-torclue-waiting-value.md)和[方法登记](../ideas/torclue-method-registry.json)进入。下列研究和数值归属冻结参照。

**Scientific Content Frozen（2026-12-07）。** TorClue 的实验、模型、数据划分和方法流程已冻结。英文稿保留三个 RQ，机制汇总表并列展示应用对齐、后段跨度与真实配置的共同支持结果。[定稿英文稿](../../paper-writing/latex/paper3.pdf) · [重构蓝图](../ideas/torclue-manuscript-reconstruction-blueprint.md) · [七章提纲](../ideas/torclue-final-paper-outline.md) · [综合研究报告](../summaries/2026-12-07-torclue-manuscript-refinement-report.md) · [内容定稿前快照](../../paper-writing/latex/history/2026-12-07-torclue-manuscript-before-final-edit/README.md)

| 论文角色 | 对象与现行来源 |
| --- | --- |
| 条件依赖与输入限制 | C0 连接数量、F3 长度统计和 R1c 联合信息恢复。 [C0 条件块](../summaries/history/2026-12-01-paper3-unified-technical-framework-report.md) · [F3 与配置](../summaries/history/2026-12-03-torclue-behavioral-evidence-stability-report.md) · [R1c 受限表示](../summaries/history/2026-12-03-torclue-identifier-restricted-representation-report.md) |
| 整体及局部证据 | 冻结 R1b、两单元最小档位。 [R1b 四视角来源](../summaries/history/2026-12-03-torclue-r1b-mechanism-report.md) · [局部、同事件和时间对齐](../summaries/2026-12-04-torclue-early-identification-finalization-report.md) |
| 决策与比较 | 基础联合、同帧确认、普通置信度级联及 ECHO、NestTor、ET-BERT 原生表示访问适配。 [逐访问及源工作点验证](../summaries/2026-12-04-torclue-complementary-evidence-finalization-report.md) · [联合评价代码](../../code-results/code/evaluation/paper3_torclue_complementary.py) |
| 冻结方法条件与资源实测 | 应用起点、窗口位置和跨度、AnyTLS 实际配置，以及七种方法在 W4m 共同访问上的 CPU 计时。 [机制结果](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv) · [资源开销](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/efficiency/metrics.csv) |
| 历史参照 | A5 等多尺度方法和任意位置行为单元。 [A5 科学对照](../summaries/history/2026-12-03-torclue-final-scientific-controls-report.md) · [任意位置结项](../summaries/2026-12-03-torclue-behavior-unit-learning-report.md) · [阶段综合总结](../summaries/2026-12-03-torclue-research-consolidation.md) |

## 方案归档

2026-12-04 补归档五份已结束的方案和论证。博士论文候选定位及 A/B/C 评价路线保留为立项历史。任意位置、已知起点早期识别和互补证据的执行方案各有结果报告，见下方[文档目录](#文档目录)。

## 2026-12-03 · 固定时间窗阶段归档

本轮将已结束的方案和执行报告移入各自的历史目录，原口径沿用各文档当时的定义。行为单元阶段见[原计划](../ideas/history/2026-12-03-torclue-behavior-unit-learning-plan.md)及[阶段综合总结](../summaries/2026-12-03-torclue-research-consolidation.md)。原始证据、运行路径和代码仍可通过原报告查阅。

## 已归档的研究证据

| 研究路线 | 可保留的观察与适用边界 | 来源 |
| --- | --- | --- |
| 生成式条件似然比 | 证据在不同观测方向下的表现和迁移不同，生成式原型仍有概率拟合与校准问题。 | [A/B 执行报告](../summaries/history/2026-11-05-paper3-llr-mechanism-ab-report.md) |
| 多负载训练 | 已见负载的改善与完全留出 W4 时的结果须分开解释。 | [M0′ 实测交接](../summaries/history/2026-11-23-paper3-m0-prime-results-handoff.md) |
| 尾部风险优化 | M1 等实验未稳定同时达到召回与低误报要求，其结果保留为旧任务开发对照。 | [Stage B 报告](../summaries/history/2026-11-03-paper3-stageB-tail-stable-execution.md) · [G1–G4 交接](../summaries/history/2026-11-24-paper3-g1-g4-execution-handoff.md) |
| 无标签校准 | 调整经验工作点与改善同误报预算下的排序是两个问题。分组启用依赖实际参考量。 | [G2-A4 执行交接](../summaries/history/2026-11-25-paper3-g2-a4-execution-handoff.md) |
| 干扰推断 | 匹配开发条件下观察到类别与负载交互，共同干扰秩一投影未通过。 | [干扰推断执行记录](../summaries/history/2026-11-30-paper3-nuisance-inference-execution.md) |
| 分布归因 | W2 的召回损失主要集中在严格误报区，跨模型类别归因受共同参考尺度限制。W4 的经验分解受重合样本和尾部支持限制。 | [Stage 3B 结项](../summaries/history/2026-11-30-paper3-stage3b-distribution-attribution.md) |
| 序贯证据 | 在冻结 M0′ 的首 16 事件分数轨迹上，重复支持和正向顺序贡献均未通过立项门槛。全候选与共同可达分母采用各自的整数误报预算。 | [E1 执行报告](../summaries/history/2026-11-30-paper3-e1-trajectory-evidence.md) |
| 二阶路径表示 | 归一化二阶反对称项未显示相对一阶端点的增量。与线性读出组合时，W2 和 W4 复核折等 1% FPR 召回分别为 10.16% 和 0.09%，同期冻结 M0′ 为 72.95% 和 28.43%。W2 固定源阈值下较低的 FPR 伴随大量召回损失。 | [表示实验结项](../summaries/history/2026-11-30-paper3-path-representation-closeout.md) |
| 承载变换 Stage 1–2 | `completed_evidence`。芝加哥 W1 受控访问中，真实配对改善了四种整类留承载的条件预测。 | [Stage 1](../summaries/history/2026-11-30-paper3-carrier-transformation-stage1-report.md) · [Stage 2](../summaries/history/2026-11-30-paper3-carrier-transformation-stage2-report.md) |
| 真实配对增强 Stage 3 | `closed`。真实配对增强相对同条件置换未建立独立分类收益。 | [增强原型结项](../summaries/history/2026-11-30-paper3-carrier-transformation-stage3-report.md) |
| 通信结构保持 | `closed`。主窗口的连接内变向贡献减少 52.7%，排序差值未达到门槛。跨连接关系支持不足，运行状态对照按条件跳过。 | [可行性验证结项](../summaries/history/2026-11-30-paper3-communication-structure-feasibility-report.md) |
| 常驻会话 | `historical_evaluation`。G3 与 Stage 3 的评分单位和规则不同，各自在历史协议下解释。 | [G3 会话评价](../summaries/history/2026-11-24-paper3-g1-g4-execution-handoff.md#g3中途观察与首次告警) · [Stage 3 C4 复核](../summaries/history/2026-11-30-paper3-carrier-transformation-stage3-report.md) |
| 低成本迁移 | `closed`。十个明显源工作点缺口均能以 2–4 个目标类别对通过常规联合训练达到预设容差。候选方法缺口未通过立项判据。 | [RQ1 验证报告](../summaries/history/2026-12-01-paper3-budgeted-transfer-rq1-report.md) |
| 承载与观测条件 | 实采机制属性、C1 干预和样本支持可供复核。观测条件论证保留 A1 形成时的立项背景。 | [承载范围](../ideas/history/2026-12-01-paper3-carrier-scope-reassessment.md) · [观测条件](../ideas/history/2026-12-01-paper3-observation-condition-reassessment.md) |
| A1 观测阶段 | `completed_evidence`。后续窗口具有条件内判别性，固定起始窗规则存在阶段迁移损失。常规联合训练在三类 TCP 机制上达到容差。 | [A1 执行报告](../summaries/history/2026-12-01-paper3-A1-stage-dependence-report.md) |
| 连接计数与组成 | `completed_evidence`。连接计数可在 W4m 的五种 TCP 配置中单独取得高 AUROC。路径核查支持其在 W4m 的来源，W2 与 W4m 的类别方向翻转。 | [判别证据复盘](../summaries/history/2026-12-01-paper3-A1-discriminative-evidence-review.md) · [连接组成核查](../summaries/history/2026-12-01-paper3-connection-composition-review.md) |

## 可复用数据资产与评价边界

- **受控关系。** 正式受控库实际入库 209,412 份物理 PCAP。优先沿 attempt_id 核对同次访问的四视角，沿 pair_id 核对真实对照，常驻流量按会话和访问层级处理。文件、访问、配对和会话是不同统计单位。 [数据构造交接](../summaries/history/2026-11-11-paper3-capture-data-handoff.md) · [四视角与补采实录](../summaries/history/2026-11-12-paper3-c5c6-capture-execution.md)
- **来源与用途。** Linux 保留原始 PCAP、清单和正式运行来源，GitHub 归档的是研究文档、分析代码与小型诊断证据。Vast 库沿用历史开发诊断用途。 [数据构造交接](../summaries/history/2026-11-11-paper3-capture-data-handoff.md) · [重抓库审计](../summaries/history/2026-11-01-paper3-recapture-dataset-audit.md)
- **保护与独立终评。** C6 与 S0/S1 已按旧协议在方法冻结后一次性开封，保留原评价用途。其余保护数据继续封存。C4 的 261 个受保护会话的独立评价资格仍待核实。已多轮复用的开发折归为开发证据。 [开封记录](../summaries/history/2026-11-25-paper3-g2-a4-execution-handoff.md) · [C4 使用记录](../summaries/history/2026-11-24-paper3-g1-g4-execution-handoff.md#g3中途观察与首次告警)

## 前次重新立项讨论（历史记录）

当时保留 ToP 存在性和复杂承载环境，解除严格物理单向的硬限制，允许重新选择连接或会话作为分析单位。有限前缀作为研究变量，低误报和未见环境泛化保留为评价目标。

讨论优先论证多视角观测中的信息保留与损失，其余候选包括复杂承载下的结构变换和会话级通信结构。后续承载变换与通信结构保持的实测进展见上表。原讨论涉及采集关系、专项查新、论文递进及独立终评来源。[与 NestTor、TorVerse 的历史关系](../summaries/history/2026-10-26-third-paper-relation-to-nesttor-torverse.md)

## 文档目录

### 构想与协议（52 份）

| 日期 | 档案 | 用途标记 |
| --- | --- | --- |
| 2026-10-13 | [从完整双向证据到单向受损观测：Tor 第三篇论文完整研究构想](../ideas/history/2026-10-13-Tor第三篇论文完整研究构想.md) | 旧任务构想或协议 |
| 2026-10-13 | [第三篇论文重构版：嵌套观测下的 Tor 内层条件推断](../ideas/history/2026-10-13-Tor第三篇论文重构版-嵌套观测推理.md) | 旧任务构想或协议 |
| 2026-10-23 | [第三篇小论文早期在线 ToP 识别：三条 RQ 探索规划](../ideas/history/2026-10-23-third-paper-early-online-top-exploration-plan.md) | 旧任务构想或协议 |
| 2026-10-23 | [第三篇小论文创新重审：从 ToP 检测转向嵌套承载下的内层 Tor 可推断性](../ideas/history/2026-10-23-third-paper-innovation-reassessment.md) | 旧任务构想或协议 |
| 2026-10-23 | [第三篇小论文三条 RQ 探索规划：嵌套承载下的内层 Tor 可检测性](../ideas/history/2026-10-23-third-paper-three-rq-exploration-plan.md) | 旧任务构想或协议 |
| 2026-10-24 | [第三篇小论文最小立项验证：序贯误报、乱序证据与在线数据可行性](../ideas/history/2026-10-24-third-paper-minimal-validation-plan.md) | 旧任务构想或协议 |
| 2026-10-24 | [第三篇小论文算法重审：不完整乱序观测下的流级误报受控 ToP 序贯检测](../ideas/history/2026-10-24-third-paper-online-top-algorithm-and-literature-reassessment.md) | 旧任务构想或协议 |
| 2026-10-26 | [第三篇小论文方向探索：未知代理承载下的单向逐步 ToP 在线检测](../ideas/history/2026-10-26-third-paper-direction-exploration.md) | 旧任务构想或协议 |
| 2026-10-27 | [第三篇受控观测与目标流 provenance 规格](../ideas/history/2026-10-27-third-paper-controlled-observation-capture-spec.md) | 可复用数据资产／来源 |
| 2026-10-27 | [第三篇 RQ1：单向条件判别证据学习规格](../ideas/history/2026-10-27-third-paper-rq1-conditional-evidence-specification.md) | 旧任务构想或协议 |
| 2026-10-30 | [第三篇重抓前方法与评测基础设施规格](../ideas/history/2026-10-30-third-paper-precapture-method-and-evaluation-specification.md) | 历史采集记录／口径 |
| 2026-11-04 | [Paper#3 条件事件证据机制原型](../ideas/history/2026-11-04-paper3-conditional-event-evidence-prototype.md) | 旧任务构想或协议 |
| 2026-11-05 | [Paper#3 跨承载扰动下的因果条件证据：阶段路线](../ideas/history/2026-11-05-paper3-carrier-variation-conditional-evidence-plan.md) | 旧任务构想或协议 |
| 2026-11-06 | [Paper#3 补采执行指南（v3）](../ideas/history/2026-11-06-paper3-supplementary-capture-guide.md) | 历史采集记录／口径 |
| 2026-11-12 | [M0 全量开发数据基线重训与研究方向调整](../ideas/history/2026-11-12-paper3-m0-baseline-development-plan.md) | 旧任务构想或协议 |
| 2026-11-12 | [Paper#3 负载补采规格（C5/C6）](../ideas/history/2026-11-12-paper3-workload-capture-spec.md) | 历史采集记录／口径 |
| 2026-11-12 | [承载与负载偏移下的序贯工作点稳定性](../ideas/history/2026-11-12-paper3-workload-generalization-development-plan.md) | 旧任务构想或协议 |
| 2026-11-17 | [COSINT 2026 对 Paper#3 后续研究的启发](../ideas/history/2026-11-17-paper3-cosint-research-directions.md) | 历史研究定位／参考 |
| 2026-11-20 | [M0′ 执行规格](../ideas/history/2026-11-20-paper3-m0-prime-execution-spec.md) | 旧任务构想或协议 |
| 2026-11-23 | [Paper#3 方向微调与下一步实验计划](../ideas/history/2026-11-23-paper3-direction-adjustment-and-next-experiments.md) | 旧任务构想或协议 |
| 2026-11-23 | [Paper#3 M1 与并行工作执行指南](../ideas/history/2026-11-23-paper3-m1-and-parallel-workstreams-guide.md) | 旧任务构想或协议 |
| 2026-11-24 | [G2-A4：分组校准修正与失效分解](../ideas/history/2026-11-24-paper3-g2-a4-failure-decomposition-spec.md) | 旧任务构想或协议 |
| 2026-11-25 | [Paper#3 方法重构方案与新会话交接](../ideas/history/2026-11-25-paper3-method-redesign-and-handoff.md) | 旧任务构想或协议 |
| 2026-11-28 | [Paper#3 下一阶段研究计划](../ideas/history/2026-11-28-paper3-nuisance-inference-research-plan.md) | 旧任务构想或协议 |
| 2026-11-30 | [Paper #3 二阶路径表示可行性登记](../ideas/history/2026-11-30-paper3-path-representation-registration.md) | 旧任务构想或协议 |
| 2026-11-30 | [Paper #3 序贯局部证据实验登记](../ideas/history/2026-11-30-paper3-sequential-local-evidence-registration.md) | 旧任务构想或协议 |
| 2026-11-30 | [Paper #3 Stage 3B 事前登记](../ideas/history/2026-11-30-paper3-stage3b-preregistration.md) | 旧任务构想或协议 |
| 2026-11-30 | [承载变换研究指南](../ideas/history/2026-11-30-paper3-carrier-transformation-research-guideline.md) | `closed` |
| 2026-11-30 | [承载变换 Stage 1 计划](../ideas/history/2026-11-30-paper3-carrier-transformation-stage1-plan.md) | 已执行协议 |
| 2026-11-30 | [通信结构保持可行性验证计划](../ideas/history/2026-11-30-paper3-communication-structure-feasibility-plan.md) | `closed`，按批准方案和冻结协议补档 |
| 2026-11-30 | [低成本迁移研究方向指南](../ideas/history/2026-11-30-paper3-budgeted-transfer-research-guideline.md) | `closed`，上一轮候选定位 |
| 2026-11-30 | [低成本迁移 RQ1 可行性验证](../ideas/history/2026-11-30-paper3-budgeted-transfer-feasibility-plan.md) | 已执行协议 |
| 2026-12-01 | [代表性承载机制重审](../ideas/history/2026-12-01-paper3-carrier-scope-reassessment.md) | 实采配置核验与数据适用范围 |
| 2026-12-01 | [观测条件与 ToP 可识别性研究论证](../ideas/history/2026-12-01-paper3-observation-condition-reassessment.md) | 历史候选论证 |
| 2026-12-01 | [A1 观测阶段依赖性验证](../ideas/history/2026-12-01-paper3-A1-stage-dependence-plan.md) | 已执行协议 |
| 2026-12-01 | [Paper#3 方向 A · 候选方法冻结与机制验证](../ideas/history/2026-12-01-paper3-direction-A-mechanism-validation-plan.md) | 历史方案或规程 |
| 2026-12-01 | [Paper#3 方向 A 延伸与技术研究策略调整](../ideas/history/2026-12-01-paper3-direction-A-methodology-design.md) | 历史方案或规程 |
| 2026-12-01 | [Paper#3 方向 A · 结构化行为表示与条件判别原型开发](../ideas/history/2026-12-01-paper3-direction-A-prototype-plan.md) | 历史方案或规程 |
| 2026-12-01 | [Paper#3 方向 A · 原型迭代与增强型行为表示](../ideas/history/2026-12-01-paper3-direction-A-prototype-refinement.md) | 历史方案或规程 |
| 2026-12-01 | [Paper#3 · 证据驱动技术闭环验证协议](../ideas/history/2026-12-01-paper3-evidence-driven-closure-plan.md) | 历史方案或规程 |
| 2026-12-01 | [Paper#3 · 统一技术框架构建](../ideas/history/2026-12-01-paper3-unified-technical-framework.md) | 历史方案或规程 |
| 2026-12-01 | [博士论文候选定位重审](../ideas/history/2026-12-01-paper3-dissertation-positioning-reassessment.md) | 已由正式论文蓝图接替，保留立项时的三篇工作关系 |
| 2026-12-01 | [判别证据有效性专项查新与立项论证](../ideas/history/2026-12-01-paper3-evidence-validity-literature-review.md) | A/B/C 评价路线未立项，保留论证和文献记录 |
| 2026-12-02 | [TorClue 短时局部观察与识别改进计划](../ideas/history/2026-12-02-torclue-short-observation-refinement-plan.md) | 历史方案或规程 |
| 2026-12-03 | [TorClue · 行为判别依据的稳定性与机制溯源计划](../ideas/history/2026-12-03-torclue-behavioral-evidence-stability-plan.md) | 历史方案或规程 |
| 2026-12-03 | [TorClue · 强标识受限的行为表示学习计划](../ideas/history/2026-12-03-torclue-identifier-restricted-representation-plan.md) | 历史方案或规程 |
| 2026-12-03 | [TorClue · R1b 溯源执行补充](../ideas/history/2026-12-03-torclue-r1b-mechanism-execution-addendum.md) | 历史方案或规程 |
| 2026-12-03 | [TorClue 结构条件化行为证据学习计划](../ideas/history/2026-12-03-torclue-structure-conditioned-behavior-plan.md) | 历史方案或规程 |
| 2026-12-03 | [双向通信行为单元研究计划](../ideas/history/2026-12-03-torclue-behavior-unit-learning-plan.md) | 任意位置路线结项。[执行报告](../summaries/2026-12-03-torclue-behavior-unit-learning-report.md) |
| 2026-12-04 | [受限早期识别验证方案](../ideas/history/2026-12-04-torclue-early-identification-finalization-plan.md) | 已完成已知起点验证。[执行报告](../summaries/2026-12-04-torclue-early-identification-finalization-report.md) |
| 2026-12-04 | [互补行为证据验证方案](../ideas/history/2026-12-04-torclue-complementary-evidence-finalization-plan.md) | 已完成逐访问验证和论文定型。[执行报告](../summaries/2026-12-04-torclue-complementary-evidence-finalization-report.md) |
| 2026-12-07 | [TorClue 投稿前科学验证与论文修改计划](../ideas/2026-12-07-torclue-manuscript-refinement-plan.md) | 冻结比较、效率测量与七章稿完善 |

### 总结与证据（77 份）

| 日期 | 档案 | 用途标记 |
| --- | --- | --- |
| 2026-10-23 | [三篇工作的大论文故事主线：复杂承载机制下 Tor 流量的分解、告警与内层可推断性](../summaries/history/2026-10-23-dissertation-storyline-exploration.md) | 历史研究定位／参考 |
| 2026-10-23 | [Tor/ToP 研究创新点挖掘方法与证据闸门](../summaries/history/2026-10-23-innovation-discovery-and-evidence-gates.md) | 历史研究定位／参考 |
| 2026-10-26 | [第三篇与 NestTor、TorVerse 的关联分析：从完整双向检测到单向在线 ToP 检测](../summaries/history/2026-10-26-third-paper-relation-to-nesttor-torverse.md) | 历史研究定位／参考 |
| 2026-10-27 | [第三篇论文研究工作阶段性行政汇报](../summaries/history/2026-10-27-third-paper-administrative-status-report.md) | 历史状态与交接 |
| 2026-10-27 | [第三篇正式启动：数据审计与单向可辨识性基线](../summaries/history/2026-10-27-third-paper-stage1-kickoff.md) | 历史状态与交接 |
| 2026-10-28 | [Paper#3 正式 ToP/Pure 流量采集执行指南](../summaries/history/2026-10-28-paper3-traffic-capture-execution-guide.md) | 历史采集记录／口径 |
| 2026-10-30 | [第三篇重抓前基础设施执行报告](../summaries/history/2026-10-30-paper3-precapture-implementation-report.md) | 历史采集记录／口径 |
| 2026-11-01 | [第三篇论文重抓数据审计报告：dataset_2610](../summaries/history/2026-11-01-paper3-recapture-dataset-audit.md) | 可复用数据资产／来源 |
| 2026-11-02 | [Paper#3 Darkflow 流提取与正式数据派生报告](../summaries/history/2026-11-02-paper3-darkflow-flow-extraction.md) | 可复用数据资产／来源 |
| 2026-11-02 | [Paper#3 正式 RQ1 基线执行报告](../summaries/history/2026-11-02-paper3-rq1-formal-baseline-execution.md) | 旧任务实验／诊断证据 |
| 2026-11-02 | [Paper#3 RQ1 机制诊断与 Stage A 因果 GRU 执行报告](../summaries/history/2026-11-02-paper3-rq1-mechanism-stageA-execution.md) | 旧任务实验／诊断证据 |
| 2026-11-03 | [Paper#3 Stage B 尾部稳定证据学习执行报告](../summaries/history/2026-11-03-paper3-stageB-tail-stable-execution.md) | 旧任务实验／诊断证据 |
| 2026-11-03 | [Paper#3 RQ1 拓扑与采集阶段混杂核验](../summaries/history/2026-11-03-paper3-topology-confounding-audit.md) | 旧任务实验／诊断证据 |
| 2026-11-03 | [Paper#3 VPS 受控 ToP/Pure 重抓执行文档](../summaries/history/2026-11-03-paper3-vps-controlled-recapture-execution-guide.md) | 历史采集记录／口径 |
| 2026-11-04 | [Paper#3 条件事件证据机制原型执行记录](../summaries/history/2026-11-04-paper3-conditional-event-evidence-execution.md) | 旧任务实验／诊断证据 |
| 2026-11-04 | [正式采集启动记录](../summaries/history/2026-11-04-paper3-formal-capture-start.md) | 历史采集记录／口径 |
| 2026-11-04 | [Paper#3 VPS wrapper、Linux 存储与多观测点 pilot 部署报告](../summaries/history/2026-11-04-paper3-vps-linux-pilot-deployment.md) | 历史采集记录／口径 |
| 2026-11-05 | [Paper#3 当前工作交接文档](../summaries/history/2026-11-05-paper3-handoff.md) | 历史状态与交接 |
| 2026-11-05 | [Paper#3 条件事件证据：贡献分解与排序/尺度诊断](../summaries/history/2026-11-05-paper3-llr-mechanism-ab-report.md) | 旧任务实验／诊断证据 |
| 2026-11-05 | [Paper#3 单向中段可观测性、条件 LLR 与增量数据快照](../summaries/history/2026-11-05-paper3-outer-gate-execution-report.md) | 旧任务实验／诊断证据 |
| 2026-11-06 | [Paper#3 承载校准与无对齐观察执行报告](../summaries/history/2026-11-06-paper3-calibration-diagnostics.md) | 旧任务实验／诊断证据 |
| 2026-11-06 | [Paper#3 最终 3,000 合格任务重跑与 S0 对照](../summaries/history/2026-11-06-paper3-final-data-rerun-report.md) | 旧任务实验／诊断证据 |
| 2026-11-06 | [最终全量事件方向勘误](../summaries/history/2026-11-06-paper3-final-direction-erratum.md) | 可复用数据资产／来源 |
| 2026-11-06 | [四台 VPS 补采执行记录](../summaries/history/2026-11-06-paper3-four-vps-capture-execution.md) | 历史采集记录／口径 |
| 2026-11-06 | [补采执行记录](../summaries/history/2026-11-06-paper3-supplementary-capture-execution.md) | 历史采集记录／口径 |
| 2026-11-06 | [Paper#3 目标承载输入统计适配探针](../summaries/history/2026-11-06-paper3-target-input-adaptation-probe.md) | 旧任务实验／诊断证据 |
| 2026-11-11 | [Paper#3 数据构造交接](../summaries/history/2026-11-11-paper3-capture-data-handoff.md) | 可复用数据资产／来源 |
| 2026-11-12 | [C2 W2、C5 与 C6 实采记录](../summaries/history/2026-11-12-paper3-c5c6-capture-execution.md) | 可复用数据资产／来源 |
| 2026-11-12 | [M0 全量开发数据基线重训交接](../summaries/history/2026-11-12-paper3-m0-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-12 | [Pure 站点多样性学习曲线交接](../summaries/history/2026-11-12-paper3-m0-pure-site-curve-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-12 | [M1 多环境尾部风险目标代码交接](../summaries/history/2026-11-12-paper3-m1-preparation-handoff.md) | 历史状态与交接 |
| 2026-11-12 | [W4 排序、阈值与连接形态诊断交接](../summaries/history/2026-11-12-paper3-workload-shortcut-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-12 | [Paper#3 并行工作流执行记录](../summaries/history/2026-11-12-paper3-workstreams-execution.md) | 历史状态与交接 |
| 2026-11-12 | [WS0 统一数据底座交接](../summaries/history/2026-11-12-paper3-ws0-handoff.md) | 可复用数据资产／来源 |
| 2026-11-12 | [WS1 C1 误报机制交接](../summaries/history/2026-11-12-paper3-ws1-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-12 | [WS2 工作点验证与低基率校准交接](../summaries/history/2026-11-12-paper3-ws2-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-12 | [WS3 跨地区泛化交接](../summaries/history/2026-11-12-paper3-ws3-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-12 | [WS4 方法主线交接](../summaries/history/2026-11-12-paper3-ws4-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-12 | [WS5 承载族泛化交接](../summaries/history/2026-11-12-paper3-ws5-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-12 | [WS6 现实性压力测试交接](../summaries/history/2026-11-12-paper3-ws6-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-20 | [C5/C6 负载补采执行记录](../summaries/history/2026-11-20-paper3-c5c6-operational-chronology.md) | 历史采集记录／口径 |
| 2026-11-20 | [M0′ 交接：本地准备完成，远程未启动](../summaries/history/2026-11-20-paper3-m0-prime-handoff.md) | 历史状态与交接 |
| 2026-11-20 | [M0′ 远程运行交接](../summaries/history/2026-11-20-paper3-m0-prime-run-handoff.md) | 历史状态与交接 |
| 2026-11-20 | [Paper#3 全部采集数据交接文档](../summaries/history/2026-11-20-paper3-preclosure-data-inventory.md) | 历史采集记录／口径 |
| 2026-11-23 | [Paper#3 M0′ 实测结果与交接](../summaries/history/2026-11-23-paper3-m0-prime-results-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-24 | [G1–G4 远程执行交接](../summaries/history/2026-11-24-paper3-g1-g4-execution-handoff.md) | 旧任务实验／诊断证据 |
| 2026-11-25 | [G2-A4 与失效分解执行交接](../summaries/history/2026-11-25-paper3-g2-a4-execution-handoff.md) | 旧协议开封、校准与评价记录 |
| 2026-11-25 | [Paper#3 全程总结：做了什么、得到什么、还差什么](../summaries/history/2026-11-25-paper3-overall-status-summary.md) | 历史状态与交接 |
| 2026-11-25 | [Paper#3 项目结构与研究顺序梳理](../summaries/history/2026-11-25-paper3-project-structure-and-chronology-audit.md) | 历史状态与交接 |
| 2026-11-30 | [Paper #3 E1 冻结轨迹验证](../summaries/history/2026-11-30-paper3-e1-trajectory-evidence.md) | 旧路线结项证据 |
| 2026-11-30 | [Paper#3 干扰推断探索执行记录](../summaries/history/2026-11-30-paper3-nuisance-inference-execution.md) | 旧路线结项证据 |
| 2026-11-30 | [Paper #3 二阶路径表示实验结项](../summaries/history/2026-11-30-paper3-path-representation-closeout.md) | 旧路线结项证据 |
| 2026-11-30 | [Paper #3 Stage 3B 执行与去留](../summaries/history/2026-11-30-paper3-stage3b-distribution-attribution.md) | 旧路线结项证据 |
| 2026-11-30 | [承载变换 Stage 1 研究报告](../summaries/history/2026-11-30-paper3-carrier-transformation-stage1-report.md) | `completed_evidence` |
| 2026-11-30 | [承载变换 Stage 2 研究报告](../summaries/history/2026-11-30-paper3-carrier-transformation-stage2-report.md) | `completed_evidence` |
| 2026-11-30 | [真实配对增强 Stage 3 结项报告](../summaries/history/2026-11-30-paper3-carrier-transformation-stage3-report.md) | `closed`，含 C4 历史复核 |
| 2026-11-30 | [通信结构保持可行性验证报告](../summaries/history/2026-11-30-paper3-communication-structure-feasibility-report.md) | `closed`，含样本支持记录 |
| 2026-11-30 | [研究方向转换记录](../summaries/history/2026-11-30-paper3-direction-transition-record.md) | 历史方向变更 |
| 2026-12-01 | [低成本迁移 RQ1 验证报告](../summaries/history/2026-12-01-paper3-budgeted-transfer-rq1-report.md) | `completed_evidence`，含方案去留 |
| 2026-12-01 | [A1 观测阶段依赖性执行报告](../summaries/history/2026-12-01-paper3-A1-stage-dependence-report.md) | `completed_evidence` |
| 2026-12-01 | [A1 判别证据结项复盘](../summaries/history/2026-12-01-paper3-A1-discriminative-evidence-review.md) | `completed_evidence` |
| 2026-12-01 | [ToP/Pure 通信连接组成核查](../summaries/history/2026-12-01-paper3-connection-composition-review.md) | `completed_evidence`，含 A1 结项 |
| 2026-12-01 | [Paper#3 方向 A · 冻结候选的价值与 C1 机制验证](../summaries/history/2026-12-01-paper3-direction-A-mechanism-validation-report.md) | 历史实验与科学证据 |
| 2026-12-01 | [Paper#3 方向 A · 增强型行为表示开发评价](../summaries/history/2026-12-01-paper3-direction-A-prototype-refinement-report.md) | 历史实验与科学证据 |
| 2026-12-01 | [Paper#3 方向 A · 统一原型开发评价](../summaries/history/2026-12-01-paper3-direction-A-prototype-report.md) | 历史实验与科学证据 |
| 2026-12-01 | [Paper#3 · 证据驱动技术闭环与论文定型](../summaries/history/2026-12-01-paper3-evidence-driven-closure-and-paper-positioning.md) | 历史实验与科学证据 |
| 2026-12-01 | [Paper#3 阶段性研究总结：方法开发完成与正式主实验启动前基线](../summaries/history/2026-12-01-paper3-method-development-milestone.md) | 历史实验与科学证据 |
| 2026-12-01 | [Paper#3 · 统一技术框架执行报告](../summaries/history/2026-12-01-paper3-unified-technical-framework-report.md) | 历史实验与科学证据 |
| 2026-12-02 | [Paper#3 W4m TCP 横向对比结果](../summaries/history/2026-12-02-paper3-w4m-horizontal-comparison.md) | 历史实验与科学证据 |
| 2026-12-02 | [TorClue 主方法收敛与论文实验总结](../summaries/history/2026-12-02-torclue-method-finalization-report.md) | 历史实验与科学证据 |
| 2026-12-02 | [TorClue 短时局部观察与识别改进总结](../summaries/history/2026-12-02-torclue-short-observation-refinement-report.md) | 历史实验与科学证据 |
| 2026-12-03 | [TorClue · 行为判别依据的稳定性与机制溯源](../summaries/history/2026-12-03-torclue-behavioral-evidence-stability-report.md) | 历史实验与科学证据 |
| 2026-12-03 | [TorClue 最终科学对照实验](../summaries/history/2026-12-03-torclue-final-scientific-controls-report.md) | 历史实验与科学证据 |
| 2026-12-03 | [TorClue · 强标识受限的行为表示学习](../summaries/history/2026-12-03-torclue-identifier-restricted-representation-report.md) | 历史实验与科学证据 |
| 2026-12-03 | [TorClue · R1b 的形成机制与有效时间范围](../summaries/history/2026-12-03-torclue-r1b-mechanism-report.md) | 历史实验与科学证据 |
| 2026-12-03 | [TorClue 结构条件化行为证据学习总结](../summaries/history/2026-12-03-torclue-structure-conditioned-behavior-report.md) | 历史实验与科学证据 |
| 2026-12-07 | [TorClue 投稿前科学验证与论文完善](../summaries/2026-12-07-torclue-manuscript-refinement-report.md) | 本轮机制、效率、正式稿件和核对 |
