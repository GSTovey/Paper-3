# Paper 3 工作区

本文件夹用于第三篇论文的研究讨论、远程实验审计、结果分析、论文写作和图表维护。目录规则见 [AGENTS.md](./AGENTS.md)。

## 数据交接入口

[数据构造交接](./docs/summaries/2026-11-11-paper3-capture-data-handoff.md) 汇总早期 Vast、`dataset_2610`、受控核心库和三地补采，包含实采数量、来源、标签、配对、方向及流级构造入口。2026-11-20 采集已结项，原始数据与验收清单以 Linux 为准。

[C2 W2、C5 与 C6 实采记录](./docs/summaries/2026-11-12-paper3-c5c6-capture-execution.md) 按代理地区和负载列出实际访问、四视角 PCAP、目的地、配对及封存清单。

## 当前主线：失效分解（2026-11-25）

研究重点是区分工作点偏移与低误报区排序损失，按具体承载、负载和目标变体判断，并明确参考池可归集及样本量条件。停止 M1 新训练，M1、M1-rel 和 C1 留作附录证据。旧 G2 全面回退到全局的分组行不构成分组校准的负结果。

[G2-A4 修正登记](./docs/ideas/2026-11-24-paper3-g2-a4-failure-decomposition-spec.md) 固定 M0′、承载分组、99%经验分位和 n_min=100；不足组明确沿用源阈值。开发集144个上下文、失效分解、带重校准的预演及336个整数单元回归均已完成。方法于2026-11-25 11:12冻结，C6与S0/S1一次性开封、审计及回传已完成，不能再作为后续方法选择的未见终评。封存W1主参考池全部启用校准；W6/W7目标独占主参考池不足100条，不能据此检验该配置的重校准预测。结果见 [G2-A4 执行交接](./docs/summaries/2026-11-25-paper3-g2-a4-execution-handoff.md)。

## 固定工作区

- [`docs/`](./docs/)：构思与阶段总结。
- [`code-results/`](./code-results/)：本地审计代码、远程运行结果及诊断材料。
- [`paper-writing/`](./paper-writing/)：LaTeX 源码、数据绘图和手绘图稿。
- [`history/`](./history/)：归档、废弃和暂时无法归类的文件。

每个工作分支都保留自己的 `history/`，用于隔离退役或无法归类的材料。新文件不得直接散落到根目录。

## 前期构想与历史阶段

### 第一阶段历史：数据审计与单向可辨识性基线

重抓前基础设施已完成：事件、元数据和标签契约、严格单向 prefix 回放、RQ1 分离式校准接口、RQ2 状态回放接口、RQ3 流级序贯指标和采集前 QA 均已通过合成数据验证。正式新数据到位后，旧 Vast 不再进入正式训练、评估或论文结果。

研究定位和三个 RQ 已冻结。Vast 全量传输层覆盖审计、第一轮 wrapper 留出单向基线、RQ1 机制分析、三种最小证据方法比较、Trojan oracle/轨迹先导、逐事件统一 cohort 和 FIN/RST 终止审计已完成；RQ1 的固定 FPR 迁移关口仍未通过，但 RQ2/RQ3 已开始小规模机制先导。该阶段 Vast 采集点的 Hysteria2 PCAP 记录为客户端到本地代理 endpoint 的 TCP。阶段记录见[第三篇正式启动：数据审计与单向可辨识性基线](./docs/summaries/2026-10-27-third-paper-stage1-kickoff.md)，逐事件结果见[统一 cohort 报告](./code-results/results/diagnostics/paper3-unified-cohort-prefix-003/unified-cohort-report-20261028.md)。

2026-11-04 已完成条件事件证据机制的 NumPy 原型、单向事件接口适配、合成机制实验和独立 PyTorch GRU 目标模块。合成结果只用于验证因果性、条件依赖利用和不可辨识时的失效行为；正式流量验证仍等待可用训练环境与正式数据开发集。执行记录见[条件事件证据机制原型执行记录](./docs/summaries/2026-11-04-paper3-conditional-event-evidence-execution.md)。

1. [单流在线数据可行性复核](./code-results/results/diagnostics/paper3-single-flow-data-feasibility-001/README.md)：当前审计结论，NestTor 可进入单流 replay，严格低 FPR 仍需补充负样本。
2. [最小立项验证](./docs/ideas/2026-10-24-third-paper-minimal-validation-plan.md)：验证序贯误报、乱序证据和在线数据可行性的实验计划。
3. [在线 ToP 算法与文献重审](./docs/ideas/2026-10-24-third-paper-online-top-algorithm-and-literature-reassessment.md)：候选算法主线，聚焦乱序不确定性感知的增量证据和流级误报受控停止。
4. [早期在线 ToP 识别三 RQ 探索规划](./docs/ideas/2026-10-23-third-paper-early-online-top-exploration-plan.md)：上一轮规划，聚焦未完成流上的在线决策。
5. [三条 RQ 探索规划](./docs/ideas/2026-10-23-third-paper-three-rq-exploration-plan.md)：更早一轮以可检测性边界为主线的规划，保留作调整依据。
6. [嵌套观测推理重构版](./docs/ideas/2026-10-13-Tor第三篇论文重构版-嵌套观测推理.md)：前一阶段研究构想。
7. [完整研究构想](./docs/ideas/history/2026-10-13-Tor第三篇论文完整研究构想.md)：已被后续版本替代，保留为研究演化记录。

## 2026-11-17　COSINT 专家报告与后续构思

[2026-COSINT-北邮时金桥的 Paper#3 关联分析](./docs/ideas/2026-11-17-paper3-cosint-research-directions.md) 已结合本地 M0/W4/WS1/M1 及最新 C5/C6 数据用途记录整理。建议优先用 W1-only/M0′ 的同协议比较区分排序、Pure 尾部及负载覆盖，再判断 M1 和邻域候选的收益。文档标为 proposal，内含知识库详细报告、54 页提取与原文入口。
