# Paper#3 研究方向转换记录

2026-11-30。**Paper#3 将复杂承载环境下的低成本识别知识迁移确立为唯一的当前候选主线。** 当前任务是验证迁移问题是否成立。沿用外层双向观测下的 ToP/Pure Proxy 判别，通过源模型、有限监督对照和目标充分监督经验参考，测量环境变化后的性能缺口与目标标签需求。[低成本迁移研究方向指南](../ideas/2026-11-30-paper3-budgeted-transfer-research-guideline.md)

## 转换依据

- **跨环境适应构成待复核的技术问题。** 旧协议的 W4 留出及 G2-A4 表明，工作点失稳和严格误报区排序变化会随承载、负载及目标变体而变。新方向在统一外层双向观测和统一数据划分下重新度量迁移缺口，区分源端知识可复用程度和目标监督带来的改善。[M0′ 实测交接](history/2026-11-23-paper3-m0-prime-results-handoff.md) · [G2-A4 执行交接](history/2026-11-25-paper3-g2-a4-execution-handoff.md)
- **承载条件预测已有实证支持。** Stage 1 确认真实跨视角配对及阶段测量可用。Stage 2 在芝加哥 W1 受控访问中对 SS、Trojan、VMess 和 VLESS 分别整类留出，真实 pre/client_outer 配对相对同条件置换的完整捕获 MAE 改善为 0.0161–0.0379。该结论对应已知类别条件下外层字节的预测。[Stage 1](history/2026-11-30-paper3-carrier-transformation-stage1-report.md) · [Stage 2](history/2026-11-30-paper3-carrier-transformation-stage2-report.md)
- **真实配对增强构造已结项。** Stage 3 中真实配对与置换配对增强在 289 次留出访问上的分类决定一致，四种承载通过数为 0。C4 的同轮复核中，冻结的完整捕获读出漏掉全部 60 个 ToP 会话。旧 G3 与这轮复核采用不同的观测单位、表示与会话评分，结果保留各自的解释口径。[Stage 3](history/2026-11-30-paper3-carrier-transformation-stage3-report.md) · [旧 G3](history/2026-11-24-paper3-g1-g4-execution-handoff.md#g3中途观察与首次告警)
- **通信结构保持完成开发可行性验证。** 796 次 C5 W4m 候选均覆盖两个窗口，397 个类别对纳入。固定整窗分母后，切分移除 52.7% 的主窗连接内变向，完整关系的 AUROC 增益为 0.00194，截断损失为 0.00076，均低于 0.02。跨连接关系有 8 个合格配对，样本支持不足。796 次均为新启记录，状态对照按条件跳过。[通信结构保持报告](history/2026-11-30-paper3-communication-structure-feasibility-report.md)

## 研究状态

| 研究内容 | 状态 | 来源 |
| --- | --- | --- |
| 单向单流序贯检测 | `closed` | [阶段证据与历史入口](../history/README.md) |
| 干扰推断与分布归因 | `closed` | [干扰推断](history/2026-11-30-paper3-nuisance-inference-execution.md) · [分布归因](history/2026-11-30-paper3-stage3b-distribution-attribution.md) |
| 路径表示与序贯证据 | `closed` | [路径表示](history/2026-11-30-paper3-path-representation-closeout.md) · [序贯证据](history/2026-11-30-paper3-e1-trajectory-evidence.md) |
| 承载变换 Stage 1–2 | `completed_evidence` | [Stage 1](history/2026-11-30-paper3-carrier-transformation-stage1-report.md) · [Stage 2](history/2026-11-30-paper3-carrier-transformation-stage2-report.md) |
| 真实配对增强 Stage 3 | `closed` | [Stage 3 结项](history/2026-11-30-paper3-carrier-transformation-stage3-report.md) |
| 通信结构保持可行性验证 | `closed` | [执行前计划归档](../ideas/history/2026-11-30-paper3-communication-structure-feasibility-plan.md) · [结项报告](history/2026-11-30-paper3-communication-structure-feasibility-report.md) |
| 常驻会话历史评价 | `historical_evaluation` | [G3 执行交接](history/2026-11-24-paper3-g1-g4-execution-handoff.md#g3中途观察与首次告警) |
| 低成本模型迁移 | `active_candidate` | [当前研究方向指南](../ideas/2026-11-30-paper3-budgeted-transfer-research-guideline.md) |

`completed_evidence` 表示验证阶段已经完成，其结论按原协议与适用范围继续引用。`closed` 表示具体方法构想或验证任务已经结项，档案记录通过、未通过或样本不足的实际原因。`historical_evaluation` 表示旧评价按既定协议解释。`active_candidate` 表示当前需要验证成立性的候选主线。

## 本次交接与后续入口

构思、执行计划与阶段报告按历史归属入档。通信结构保持结果随本地的代码、结果和运行收据归入仓库证据。旧 LaTeX 草稿中的严格单向单流、因果前缀和低误报告警主张已标记停用，供回查原协议和文献笔记。[档案索引](../history/README.md) · [LaTeX 状态](../../paper-writing/latex/README.md) · [通信结构保持运行收据](../../code-results/results/diagnostics/paper3-structure-w4m-20261130T133031Z/complete.json)

数据采集已结项。已开封的 C6 与 S0/S1 结果继续用于旧协议历史评价。C4 已评估会话沿用评价用途，其余保护数据维持封存。已复用的开发折继续按开发证据处理。[数据构造交接](history/2026-11-11-paper3-capture-data-handoff.md) · [旧协议开封记录](history/2026-11-25-paper3-g2-a4-execution-handoff.md)

下一份研究文档为 `2026-11-30-paper3-budgeted-transfer-feasibility-plan.md`。首先核实可用的源端训练和目标适应数据、迁移场景、监督预算及独立评价身份，再登记 Source-only、少样本 Target-only、常规联合训练与微调、冻结编码器与线性探测及充分目标监督参考。方法设计以该轮效果和专项查新为依据。
