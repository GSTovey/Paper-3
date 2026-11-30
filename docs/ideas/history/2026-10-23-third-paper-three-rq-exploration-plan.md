---
type: research-planning
status: exploratory-plan
created: "2026-10-23"
title: "第三篇小论文三条 RQ 探索规划：嵌套承载下的内层 Tor 可检测性"
scope: "Tor-over-Proxy inner-Tor inference under wrapper-conditioned unilateral degraded observation"
based_on:
  - "docs/ideas/history/2026-10-23-third-paper-innovation-reassessment.md"
  - "docs/ideas/history/2026-10-13-Tor第三篇论文重构版-嵌套观测推理.md"
rq_count: 3
---

# 第三篇小论文三条 RQ 探索规划

## 1. 收敛后的主线

第三篇只保留一条科学主线：

> 外层 wrapper 和观测条件会改变可见流量证据；在给定观测边界和误报预算下，哪些证据仍然能够支持内层 Tor 检测，哪些变化会使检测能力退化或失效？

CNO-Tor 仍然是候选方法名，不是已经成立的算法创新。论文的主要贡献应先定位为：

1. 一个严格的同 wrapper ToP/Pure 配对观测协议；
2. 一套检验内层 Tor 证据是否真实、稳定、可迁移的实验方法；
3. 一张由 wrapper、观测损伤、观测预算和固定 FPR 共同决定的经验可检测性边界。

只有当 Gate 1 和 Gate 2 证明条件化内层证据具有结构必要性，才保留专门的 evidence head、reliability state 和 sequential decision。不能先实现完整架构，再用消融为其寻找必要性。

## 2. 三条研究问题

### RQ1：同一外层承载中，内层 Tor 是否存在可重复且可信的可检测证据？

**问题定义**

在相同 wrapper、版本、客户端、请求脚本、观察点和尽可能匹配的采集条件下，比较 ToP 与 Pure Proxy。研究重点是：

- 单向外层观测中是否存在可重复的 ToP/Pure 区分信号；
- 该信号是否能跨独立会话和采集批次保持；
- 模型依赖的是内层状态差异，还是 wrapper、客户端、批次和采集流程的捷径。

**最小实验**

- 完整双向 clean：检查目标本身是否可检测；
- 单向 clean：隔离观察方向的影响；
- 单向受损：检查现实观察边界下是否仍有信号；
- 预先定义的统计特征分类器；
- 普通序列分类器；
- 条件内层证据模型；
- session-held-out、capture-batch-held-out、client/configuration-held-out；
- metadata-only、wrapper-only 和组内标签置换探针；
- 未匹配结果与严格匹配结果的对照。

**核心指标**

- ToP Recall@预先规定的 FPR；
- Pure Proxy FPR；
- AUROC/AUPRC 作为辅助指标；
- matched-pair ordering；
- 跨会话、跨批次性能变化；
- 负对照与主模型性能的相对关系；
- 置信区间和学习曲线。

**允许的结论**

RQ1 只能支持“在指定配对条件和观测接口下存在可重复的经验信号”，以及“该信号是否明显依赖已检查的混杂因素”。它不能单独支持因果识别、信息论不可辨识或普遍 wrapper-invariant。

---

### RQ2：wrapper 与观测损伤如何改变内层证据，并决定证据能否迁移？

**问题定义**

将 wrapper 变化和 observation damage 作为两类不同干预：

- wrapper 变化改变外层承载机制；
- loss、delay、reorder、resegmentation 改变观测通道；
- 两者都可能改变证据方向、强度、校准和达到判决所需的观测量。

研究重点不是简单报告“鲁棒性下降了多少”，而是判断：

- 哪些证据在 wrapper 变化后仍保持方向和排序；
- 哪些损伤首先破坏证据累积；
- 跨 wrapper 失败是信息已丢失，还是模型只学到了源域捷径；
- reliability state 是否能预测或缓解损伤造成的退化。

**最小实验**

训练和测试至少分为三层：

1. 同 wrapper、不同会话；
2. 同 wrapper、不同批次或配置；
3. 整个 wrapper 或版本留出。

观测损伤采用同一原始样本的配对版本，先做单因素梯度，再做少量组合压力测试：

- loss；
- delay/jitter；
- reorder；
- resegmentation。

比较：

- 直接 ToP classifier；
- 条件化 inner evidence；
- 普通损伤增强；
- domain adaptation 或 domain adversarial 基线；
- 加入和去除 reliability state 的版本；
- source-only threshold 与 Pure-only target calibration。

**核心指标**

- 每个留出 wrapper 的 Recall@固定 FPR；
- 相对于同 wrapper 测试的性能下降；
- 最差 wrapper 与跨 wrapper 平均结果；
- 证据方向和强度的稳定性；
- impairment-conditioned calibration error；
- detection delay 与 bytes/packets-to-decision；
- reliability state 与实际错误率或性能退化的对应关系。

**允许的结论**

RQ2 可以支持“证据在何种 wrapper 和观测损伤下可迁移”以及“退化主要表现为信息损失、条件变化还是模型泛化失败”。若没有真正的 wrapper/version holdout，只能写 same-wrapper robustness 或版本迁移，不能写 wrapper-invariant。

---

### RQ3：在固定误报预算和观测预算下，内层 Tor 的可检测性边界在哪里，哪些机制值得保留？

**问题定义**

把前两个 RQ 的结果转成操作层面的可检测性问题：

> 在指定 wrapper、观测接口、损伤条件和 FPR 预算下，检测器能够达到什么水平，需要观察多少时间或字节，复杂模型是否比简单方法提供额外能力？

这里的 frontier 是经验性能边界，不直接等同于理论最优界限。可定义为：

$$
R_{\mathcal{F}}(c,\alpha,b)
=
\sup_{f\in\mathcal{F}}
\Pr[f(O_{1:b})=1\mid T=\mathrm{ToP},c],
$$

满足：

$$
\Pr[f(O_{1:b})=1\mid T=\mathrm{Pure},c]\leq\alpha,
$$

其中 $c$ 表示 wrapper 与观测条件，$\alpha$ 是预先规定的 FPR，$b$ 是观测预算，$\mathcal{F}$ 是明确列出的检测器集合。

**最小实验**

建立模型能力阶梯：

1. 预先定义统计特征与线性模型；
2. 树模型或梯度提升模型；
3. 固定窗口序列模型；
4. wrapper-conditioned inner evidence；
5. 加入 reliability state；
6. 加入 sequential decision。

每一级使用相同的数据划分、FPR 校准规则、训练预算和测试集。只有前一级已经证明问题存在，才进入后一级。

**核心图表**

- Recall@FPR 随可用字节数或观察时间变化；
- clean、单向、受损单向三类观测曲线；
- 已知 wrapper 与留出 wrapper 对照；
- 不同 FPR 工作点下的 frontier；
- 检测延迟和 bytes-to-decision；
- 模型能力阶梯的性能平台；
- 复杂模块的增量与置信区间。

**允许的结论**

RQ3 可以支持“在给定检测器集合和观测边界下的经验上限”以及“哪些模块带来可重复的操作增益”。它不能把有限模型集合中的最好结果写成 Bayes 最优，也不能把 AUC 接近 0.5 直接写成信息论不可辨识。

## 3. 三条 RQ 的逻辑关系

三条 RQ 不是三个并列卖点，而是一条证据链：

| 顺序 | RQ | 要回答的核心问题 | 若失败 |
|---|---|---|---|
| 1 | RQ1 | 目标信号是否存在且不是明显捷径 | 停止复杂方法研发，先修正数据或收窄为不可检测边界 |
| 2 | RQ2 | 证据如何随 wrapper 和观测通道变化 | 删除 wrapper-invariant 或 reliability 的过强表述 |
| 3 | RQ3 | 在实际 FPR 和观测预算下能达到什么水平 | 删除没有增益的模块，收敛为测量与边界研究 |

因此，RQ1 是可行性门槛，RQ2 是机制与迁移分析，RQ3 是操作边界与方法必要性。三者共同服务于“嵌套承载下的内层 Tor 可检测性”，不再把单向观测、损伤鲁棒性、跨 wrapper 泛化和序贯决策写成四个独立创新点。

## 4. 可证伪假设

### H1：匹配条件下存在可重复的内层证据

在至少一个 wrapper 上，ToP 与 Pure Proxy 的差异在独立会话和采集批次留出后仍能达到预先规定的检测标准。若只在随机切分上成立，H1 不成立。

### H2：内层证据比直接 ToP 分数更少依赖外层条件

在 wrapper 或版本留出、固定 FPR 和相同观测预算下，条件化 evidence 的性能下降小于直接 ToP classifier，且 wrapper-only 探针不能解释其主要结果。若没有这项差异，CNO-Tor 的结构必要性不足。

### H3：观测损伤造成的退化具有可解释结构

不同损伤对证据方向、校准、延迟和字节预算的影响存在可重复差异；reliability state 只有在能够预测或改善实际决策时才保留。若它只改变训练过程而不改善决策，删除该模块。

### H4：可检测性存在观测条件相关的经验边界

Recall@固定 FPR 会随观测方向、损伤强度、wrapper 留出和观测预算发生系统变化，并在某些条件下进入性能平台。平台只能作为经验边界，不能直接升级为理论不可辨识。

## 5. 探索阶段与交付物

### 阶段 0：数据与标签审计

只确认研究单元，不训练完整模型：

- wrapper、版本、客户端、站点、脚本、campaign、session、capture 的字段是否齐全；
- ToP/Pure 是否能形成同 wrapper 配对；
- 同一连接、会话、请求实例或高度相关片段是否被错误地跨 split；
- 单向观测字段是否完成 SII 清洗；
- 人工损伤版本是否保留原始样本映射；
- 每个结果是否能记录远程运行标识、代码版本、划分、种子、配置、生成时间和状态。

交付物：配对审计表、split manifest、观测条件 manifest、数据泄漏检查记录。

### 阶段 1：Gate 1 / RQ1 小规模验证

只选一个最有把握的 wrapper，完成三种观测视图和最小模型能力阶梯。先回答“有没有可信信号”，不实现完整 CNO-Tor。

Gate 1 通过需要同时满足：

- 信号在独立会话或批次上重复出现；
- 严格匹配后仍保留；
- metadata-only、wrapper-only 和标签置换没有暴露主要捷径；
- 双向 clean 的结果能够作为单向结果的解释基线。

### 阶段 2：Gate 2 / RQ1 证据可信度

在通过 Gate 1 后，扩展到客户端、批次和配置留出，加入匹配前后对照和困难负类。此阶段决定论文是否可以使用“inner evidence”而不只是“条件分类”。

Gate 2 通过需要证明：去掉条件化或匹配约束后，至少一个关键外推协议或固定 FPR 指标出现可重复退化；若没有退化，论文应收窄为测量协议或普通单向检测。

### 阶段 3：RQ2 wrapper 与损伤矩阵

只有 Gate 1 和 Gate 2 通过后，才建立 wrapper/version holdout 和单因素损伤梯度。先分析证据变化，再决定是否需要 reliability state、损伤边缘化或其他机制。

若真实未见 wrapper 不可获得，RQ2 只保留 same-wrapper 条件变化和受控损伤，不使用 wrapper-invariant 叙事。

### 阶段 4：RQ3 frontier 与方法收敛

最后固定：

- FPR 工作点；
- 观测预算；
- 训练和校准协议；
- 模型集合；
- 置信区间方法；
- 是否报告理论升级。

如果简单模型已经达到与复杂模型相同的 frontier，论文的主要产物应改为可检测性测量与经验边界。只有在复杂模型带来稳定的跨条件或低延迟增益时，才保留其架构贡献。

## 6. 预先固定的主指标

主指标只保留能直接回答三条 RQ 的量：

- Recall@固定 FPR；
- Pure Proxy FPR；
- wrapper-held-out performance drop；
- detection delay；
- bytes/packets-to-decision；
- matched-pair ordering；
- impairment-conditioned calibration error；
- evidence direction/strength stability；
- 不同模型能力层级的 frontier。

Accuracy、macro-F1 和总体平均分只能作为补充，不能承担论文主结论。

## 7. 结论边界

在探索阶段暂不使用以下表述：

- “证明了内层 Tor 的因果证据”；
- “证明了信息论意义上的不可辨识”；
- “实现了 wrapper-invariant detection”；
- “可靠性状态普遍提高了鲁棒性”；
- “序贯模型必然优于固定窗口”；
- “CNO-Tor 已经构成新的算法范式”。

可以使用的表述是：

- “在指定配对条件下检验内层 Tor 的经验可检测性”；
- “分析 wrapper 与观测损伤对证据可迁移性的影响”；
- “报告固定 FPR 和观测预算下的经验性能边界”；
- “根据结构消融判断条件化证据和序贯机制是否必要”。

## 8. 当前下一步

当前只推进阶段 0 和 Gate 1 设计：先确认是否存在可审计的同 wrapper ToP/Pure 配对单元，再在一个 wrapper 上验证三种观测视图和最小模型能力阶梯。完整 CNO-Tor 架构、可靠性状态和序贯阈值都暂不固定。

