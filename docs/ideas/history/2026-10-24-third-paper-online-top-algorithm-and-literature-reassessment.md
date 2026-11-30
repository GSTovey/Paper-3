---
type: research-design
status: candidate-algorithm
created: "2026-10-24"
title: "第三篇小论文算法重审：不完整乱序观测下的流级误报受控 ToP 序贯检测"
scope: "Wrapper-conditioned online Tor-over-Proxy detection with reorder-aware evidence and flow-level false-alarm control"
based_on:
  - "docs/ideas/history/2026-10-23-third-paper-early-online-top-exploration-plan.md"
  - "docs/ideas/history/2026-10-23-third-paper-three-rq-exploration-plan.md"
  - "docs/ideas/history/2026-10-23-third-paper-innovation-reassessment.md"
knowledge_base_scope: "Traffic_Papers comparison notes and paper cards, 2024-2026"
rq_count: 3
---

# 第三篇小论文算法重审：不完整乱序观测下的流级误报受控 ToP 序贯检测

## 1. 最终收敛判断

这个方向值得继续，但“早期识别”本身不是创新，“每来一个包重新预测一次”也不是算法问题。真正可以立项的候选问题是：

> 对同一 wrapper 下的 ToP 与 Pure Proxy，观测事件以可能乱序、丢失或提前终止的方式逐步到达时，如何维护不依赖未来信息的增量证据，并在连续查看同一条流的情况下控制流级误报，尽量以更少的观测成本触发可靠 ToP 告警？

因此，第三篇的候选算法主线应收敛为：

**wrapper-conditioned + reorder-aware incremental evidence + anytime-valid flow-level stopping**

这三个部分必须形成一个不可拆开的机制关系：

- wrapper-conditioned 规定证据比较的反事实条件；
- reorder-aware 处理当前观测顺序不确定时的证据更新；
- anytime-valid stopping 处理连续查看同一条流造成的流级误报累积。

如果最后只是普通前缀分类器、ECHO 式置信度级联或现成序贯检验的直接套用，算法创新不成立，应转为测量和评估论文。

可解释性不再作为独立 RQ。它只保留为证据轨迹记录和决策审计要求。吞吐量、内存和每事件更新开销是部署指标，只有在增量更新明显优于重复前缀重算时才上升为次要贡献。

## 2. 与知识库中近年工作的对照

以下比较来自当前 Traffic_Papers 知识库，属于已整理论文卡和方法比较，不是完整的外部系统性检索。它用于确定重叠和差异，不能单独证明全领域 novelty。

| 工作 | 已经解决的部分 | 没有覆盖的关键部分 | 对第三篇的影响 |
|---|---|---|---|
| NestTor（TNSM 2026） | 完整双向流上的 ToP 因子化检测；Pure Proxy、Direct Tor 和普通背景分开；有离线前缀敏感性实验 | 没有逐事件在线更新、首次告警、连续查看下的流级 FPR 控制；前缀实验是完整 PCAP 离线重算 | 作为完整流上界和自有基线；不能把其前缀结果改称在线检测 |
| TorVerse（WWW 2027 版本） | 开放世界和低误报告警；揭示局部 Tor/Pure 排序不能直接变成全局阈值告警 | 不是逐流序贯决策；没有乱序观测状态或 anytime-valid 停止 | 提供低 FPR 背景尾部和告警校准的评价要求 |
| ECHO（ICNP 2025） | 非均匀表示、可增量更新、多退出时刻、置信度驱动早分类；明确研究采集时延和内存 | 置信度阈值主要是启发式；没有重复查看下的流级误报保证；没有 ToP/Pure 反事实负类、乱序不确定性和未决状态 | 是 RQ3 的最近方法基线。第三篇必须证明自己解决了 ECHO 没有解决的误报控制和观测顺序问题 |
| CountMamba（S&P 2025） | WTCM 粗粒度表示和 SSO 因果增量预测；支持部分流和早期网站指纹攻击 | 目标是网站指纹，不是 ToP/Pure；没有流级 anytime FPR、乱序事件不确定性或预算耗尽未决 | 作为因果增量预测基线；SSM/Mamba 不得作为主创新 |
| Holmes（CCS 2024） | 早期 WF；利用早期流量与完整流量的空间-时间相关性和拒识半径 | 依赖完整流参考和闭世界网站嵌入；没有 ToP/Pure、重复查看的 FPR 控制或在线停止证明 | 说明早期部分流识别已有成熟先例；第三篇必须把问题换成 ToP 在线序贯检测 |
| DawnGuard（TIFS 2026） | 前 20% 流量的早期加密恶意流量检测；自调整截断和多流时序图 | 多流恶意检测，依赖并发上下文；早期窗口和滚动分析没有形成 ToP 流级 anytime FPR 算法 | 作为早期检测和资源预算的近邻，不作为单流 ToP 算法模板 |
| POC-FPC（IWQoS 2026） | 丢包/乱序下的多视图部分观测一致性；重叠集合、顺序放宽集合聚合和一致性门控 | 训练期受控多视图；需要可知重叠映射；没有在线 arrival filtration、停止规则和流级误报控制 | 是 RQ2 的最近机制基线。第三篇不能重复集合聚合，必须研究到达顺序不确定下的证据区间和停止风险 |
| OpenVPN Fingerprinting（USENIX 2024） | 真实 ISP 环境、低 FPR、被动 Filter 加主动 Prober 的部署闭环 | 协议专用并包含主动探测；不是被动 ToP/Pure 序贯证据，也没有乱序/截断的被动在线判决 | 作为现实低误报和部署压力参照，不能作为同任务算法基线 |

### 2.1 重叠最强的两条线

**ECHO 是 RQ3 的直接重叠。**

ECHO 已经具备：

- 多个退出时刻；
- 置信度阈值；
- 不等待固定最大采集时间；
- 表示的增量复用；
- 延迟—精度权衡。

因此，第三篇不能把“提前退出”或“增量特征更新”单独写成创新。真正的差异必须是：

1. ECHO 的置信度阈值没有给出连续查看同一条流时的流级误报保证；
2. ECHO 没有处理同一流事件到达顺序不确定时，证据增量如何保持保守；
3. ECHO 没有 ToP/Pure 的同 wrapper 条件化负类；
4. ECHO 没有“证据不足就继续，预算耗尽则未决”的 ToP 语义。

**POC-FPC 是 RQ2 的直接重叠。**

POC-FPC 已经把丢包和乱序从普通增强重写为部分观测一致性，并使用重叠包集合和顺序放宽聚合。第三篇不能重新提出一个 order-relaxed encoder 作为核心。可保留的差异是：

- POC-FPC 训练多份扰动视图，第三篇在线只看到当前到达过滤；
- POC-FPC 需要训练期对齐映射，第三篇需要在无法知道未来和完整重排结果时作保守更新；
- POC-FPC 评价跨视图一致性，第三篇要控制连续多次检查的流级误报；
- POC-FPC 没有 ToP/Pure 的条件证据和停止语义。

### 2.2 早期检测论文带来的反例

Holmes、CountMamba 和 DawnGuard 说明“部分流上的早期识别”已经有方法和实验先例。它们共同提醒：

- 不能把前 20% 或前 N 个包直接当成科学上的早期决策；
- 早期百分比、包数、时间窗口必须区分；
- 早期性能曲线不能替代实际停止规则；
- 任务对象、是否需要完整流参考、是否使用多流上下文必须写清楚；
- 低误报应按实际部署分母评估，不能只报告 F1。

第三篇的独立性必须来自 ToP/Pure 反事实语义和流级序贯误报控制，而不是来自“更早”。

## 3. 主问题和三个 RQ

### RQ1：随着流量逐步到达，ToP 证据何时开始足够，达到要求需要多少观测预算？

**英文表述**

How does observable ToP evidence emerge as a flow progresses, and how much observation is required for early identification?

**研究对象**

- 单流；
- 主正类：ToP；
- 主困难负类：同一 wrapper 下的 Pure Proxy；
- 辅助负类：Direct Tor、Ordinary 和异质背景；
- 观测预算：packet、byte、elapsed-time 三种尺度。

**核心产出**

- fixed-FPR Recall 随预算变化的 evidence-budget curve；
- earliest valid alert 的分布；
- 流达到预算与未达到预算的 coverage；
- ToP 与 Pure Proxy 的证据轨迹；
- 完整流 NestTor 作为离线性能上界。

RQ1 主要验证问题是否成立，不承担主要算法创新。它必须使用真实或明确模拟的到达过程，而不是对每个离线前缀独立重训后画 macro-F1。

### RQ2：在乱序、迟到、丢失和截断下，如何可靠地增量更新 ToP 证据？

**英文表述**

How can ToP evidence be updated reliably under out-of-order and incomplete observations?

**研究对象**

把事件到达顺序与事件产生顺序区分开：

- 当前事件已经到达；
- 某些事件可能迟到；
- 某些事件可能永久丢失；
- 后续事件可能因为监测窗口终止而不可见；
- 流可能自然结束，也可能只是暂时沉默。

**核心产出**

- 乱序感知的增量证据状态；
- 观测不确定性对证据方向和校准的影响；
- bounded-reorder、packet loss、timeout 和 truncation 的分机制结果；
- 与简单到达顺序累计、POC-FPC 式顺序放宽和固定窗口分类的差异。

RQ2 的算法候选不是“使用集合编码器”，而是维护一个由允许事件顺序诱导的证据范围：

设当前到达事件形成的允许顺序集合为 \(\mathcal{O}_t(w)\)，其中 \(w\) 是有界重排窗口。对每个允许顺序计算累计证据 \(S_t(\pi)\)，得到：

\[
S_t^-=\min_{\pi\in\mathcal{O}_t(w)}S_t(\pi), \qquad
S_t^+=\max_{\pi\in\mathcal{O}_t(w)}S_t(\pi).
\]

告警只能由保守下界或经过校准的下界触发；证据范围过宽时继续观察，不能把一个任意重排结果当作确定事实。这是待验证的候选机制，不是已经成立的理论结论。

### RQ3：如何在连续查看同一条流时控制流级误报，并尽量减少 ToP 检测成本？

**英文表述**

How can an online stopping policy control flow-level false alarms under repeated looks while minimizing the observation cost of ToP detection?

**研究对象**

停止策略输出三种状态：

1. ToP alert；
2. continue observing；
3. budget expired without alert。

第三种是未决或不告警状态，不是 Pure Proxy 类别。

**核心算法候选**

在同 wrapper Pure Proxy 上进行条件校准，构造可重复检查的流级误报控制过程：

- evidence process：由 RQ2 的增量证据状态产生；
- anytime-valid calibration：使用 e-process、confidence sequence 或等价的可重复检验方法；
- stopping rule：只有当当前证据下界跨过预设 FPR 对应阈值时告警；
- censoring rule：时间或字节预算耗尽后停止观察并记录未决；
- no forced negative：证据不足不强制输出 Pure Proxy。

若使用 e-process，可将告警条件写成：

\[
E_t \geq 1/\alpha,
\]

其中 \(E_t\) 需要在 Pure Proxy 条件下保持可校准的非负超鞅或等价的 anytime-valid 性质，\(\alpha\) 是整条流观察期间的流级误报预算。这里的难点不是套用公式，而是证明或验证：

- 增量证据在乱序缓冲和迟到事件下仍符合更新条件；
- 同一流被多次检查不会把 FPR 从 \(\alpha\) 膨胀为多次检验的总和；
- wrapper 条件化 Pure Proxy 校准能够支持目标部署条件；
- 截断和未决样本的分母不会掩盖误报。

RQ3 是主要算法创新落点。若现成 anytime-valid 方法与普通 ToP 分类器组合后已经达到相同结果，第三篇不应把通用序贯检验重新命名为新算法。必要的新增部分必须是“乱序证据范围”和“流级停止控制”的耦合。

## 4. 候选算法结构

暂不确定神经网络或状态空间骨干。先固定在线算法接口：

### 4.1 输入事件

每个到达事件包含：

- 到达时间；
- 若可获得则记录事件时间；
- 方向；
- payload length 或可见记录长度；
- 事件缺失、重复、重传和解析状态；
- 当前流的 wrapper 条件。

输入不能包含未来事件，也不能使用流结束后才知道的完整长度或完整统计量。

### 4.2 在线状态

状态至少包括：

- reorder buffer；
- 当前允许事件顺序或其摘要；
- ToP/Pure 条件证据；
- 证据下界和上界；
- 当前观测质量；
- 已用 packet、byte、time budget；
- 当前 e-process 或 confidence sequence；
- alert、continue、expire 状态。

### 4.3 乱序处理

最小候选方案是 bounded reorder buffer：

1. 新事件进入缓冲区；
2. 在窗口内保留多种可能顺序；
3. 对无法确定的局部顺序计算证据范围或保守增量；
4. 事件超过等待窗口后冻结其贡献；
5. 任何已经输出的 alert 不因迟到事件回溯重写。

需要比较：

- 直接按 arrival order；
- 固定窗口排序；
- POC-FPC 式顺序放宽集合聚合；
- 证据区间或保守证据更新。

### 4.4 停止策略

停止策略必须明确：

- alert threshold；
- continue region；
- budget expiry；
- flow end；
- 暂时沉默 timeout。

“继续观察”不是失败，“未决”不是第三个类别。所有策略都必须按照整条流的最终 alert 统计 FPR。

### 4.5 解释输出

不建立独立解释模型，只保留可审计轨迹：

- 每次事件带来的证据增量；
- 乱序范围对证据上下界的影响；
- 当前 FPR 风险状态；
- 触发 alert 的阈值跨越；
- 继续观察或预算终止的原因。

## 5. 最小实验与基线

### Experiment A：证据出现和观测预算

协议：

- 同 wrapper ToP/Pure 配对；
- session、capture、campaign 分组留出；
- packet、byte、time 三种预算；
- complete-flow NestTor upper bound；
- 固定前缀分类；
- ECHO-style confidence cascade；
- causal incremental baseline。

指标：

- flow-level Recall@FPR；
- earliest alert；
- time-to-alert；
- bytes-to-alert；
- budget coverage；
- expire/undecided rate。

### Experiment B：不完整和乱序证据更新

同一原始流生成配对观测：

- clean arrival；
- bounded reorder；
- packet loss；
- delayed arrival；
- observation timeout；
- prefix truncation；
- 少量组合条件。

比较：

- arrival-order accumulation；
- fixed reorder buffer；
- order-relaxed set aggregation；
- candidate evidence interval；
- 无可靠性状态的版本。

指标：

- evidence ordering stability；
- alert FPR change；
- Recall change；
- false alert before sufficient evidence；
- calibration error；
- late-event sensitivity。

### Experiment C：流级序贯误报控制

比较：

1. 每个预算独立阈值；
2. ECHO-style cascade；
3. naive sequential threshold；
4. alpha-spending 或类似的显式多次检验控制；
5. candidate anytime-valid e-process/confidence-sequence policy。

必须报告：

- 单次前缀 FPR；
- 整条流累计 alert FPR；
- 目标 \(\alpha\) 与实际 FPR 的差距；
- Recall；
- alert delay；
- bytes-to-alert；
- expire/undecided rate；
- wrapper、capture 和 campaign 分组结果。

关键对照是：某方法可以在每个前缀单独满足 FPR，但整条流连续查看后实际 FPR 变高。RQ3 必须直接展示这一差异。

### Experiment D：增量计算收益

只有当算法主线通过前面三项后才测：

- 逐事件增量更新；
- 重算完整前缀；
- 固定窗口批处理；
- CPU 时间、内存、每流状态大小和吞吐。

吞吐量不承担科学主张，只验证在线实现没有把增量决策变成重复完整计算。

## 6. 关键评价规则

### 6.1 FPR 必须按流级统计

同一流被查看 \(t=1,\ldots,T\) 次，只能产生一次最终 alert 结果。不能把每个前缀当成独立测试样本，也不能把各窗口 FPR 的平均值当作流级 FPR。

### 6.2 Pure Proxy 是主要校准负类

主要阈值和 anytime-valid 过程使用同一 wrapper 下的 Pure Proxy。Direct Tor、Ordinary 和异质背景用于压力测试，不能替代反事实负类。

### 6.3 未决必须进入分母和报告

预算耗尽未告警的流需要同时报告：

- 是否包含在 Recall 分母；
- 是否计为未检出；
- 是否与自然结束分开；
- 未决率；
- 不同观测条件下的覆盖变化。

不能通过只评价达到预算的样本制造早期性能。

### 6.4 真实到达数据优先

如果没有真实 arrival timestamp：

- 使用公开参数的 bounded-delay/bounded-reorder replay；
- 明确模拟参数；
- 不称为真实在线部署验证；
- 将真实在线作为后续验证，而不是当前已完成证据。

## 7. 三个 Gate

### Gate 1：在线观测协议成立

必须能够从原始流构造不泄漏未来信息的 arrival stream，并区分：

- 暂时没有新包；
- 迟到包；
- 永久丢失；
- 监测超时；
- 自然结束。

否则只能研究离线前缀，不得进入算法主张。

### Gate 2：算法增量超过简单早退出

候选算法必须在固定流级 FPR 下，相比固定前缀和 ECHO-style cascade 至少在以下一项有稳定收益：

- 更早 alert；
- 更少 bytes-to-alert；
- 更低 expire rate；
- 在同一告警成本下更高 Recall；
- 对 bounded reorder 和 truncation 更稳定。

如果只在最终 F1 上提升，不能支持 sequential algorithm novelty。

### Gate 3：连续查看的误报控制成立

候选停止策略必须把实际整流 FPR 控制在预设预算附近，并且比 naive repeated threshold 更稳定。若只能依靠事后扫阈值获得低 FPR，RQ3 不成立。

## 8. 必须主动承认的创新风险

1. **ECHO 风险**：多出口、置信度阈值和增量更新已经有直接近邻。第三篇必须把主结果从“提前退出”移到“连续查看下的流级误报控制”。
2. **POC-FPC 风险**：乱序和部分观测的一致性建模已有近邻。第三篇必须研究在线到达过滤和停止风险，而不是重复集合编码。
3. **CountMamba 风险**：因果增量预测已有先例。第三篇不能把 Mamba/SSM 或前缀预测写成创新。
4. **Holmes/DawnGuard 风险**：早期部分流检测已有成熟论文。第三篇不能以“前 20% 也能识别”作为主贡献。
5. **序贯检验风险**：e-process、confidence sequence、alpha-spending 等本身不是新贡献。需要证明 ToP/Pure 条件证据和乱序区间更新之间存在新的必要耦合。
6. **数据风险**：没有真实到达记录时，乱序和截断只能是受控模拟；没有同 wrapper ToP/Pure 配对时，流级 FPR 解释会退化为普通分类。

## 9. 当前推荐的论文贡献形态

在证据尚未产生前，暂不把论文定位为“提出一个新序贯检验”。最稳妥的候选贡献顺序是：

1. **新问题设置**：未完成、乱序到达的 ToP/Pure 在线检测；
2. **新机制候选**：乱序不确定性感知的增量证据状态；
3. **核心算法候选**：对连续查看保持流级误报控制的停止策略；
4. **评价贡献**：统一报告 Recall、整流 FPR、alert delay、bytes-to-alert 和未决率。

如果第 2 或第 3 项无法显著超过 ECHO-style cascade、POC-FPC-style aggregation 和普通 anytime-valid baseline，论文应收敛为“早期 ToP 可检测性与误报边界测量”，而不是算法论文。

## 10. 当前下一步

当前只做两项前置工作：

1. 从现有数据确认是否有每个包的时间、方向、长度、capture 和 session 信息，能否构造不泄漏未来的 arrival replay；
2. 固定一个最小协议，对比 ECHO-style cascade、naive repeated threshold 和候选流级误报控制策略，先测整流 FPR 是否发生膨胀。

在这两项工作完成前，不固定网络骨干，不实现复杂的 Mamba/SSM，不声称 anytime-valid 理论保证，也不把可解释性扩展成独立贡献。

## 11. 知识库证据位置

本轮判断主要依据以下知识库材料：

- Traffic_Papers/03-paper-notes/2025-ICNP-Non-uniformity_is_All_You_Need__Efficient_and_Timely_Encrypted_Traffic_Classification_With_ECHO.md
- Traffic_Papers/03-paper-notes/2026-IWQoS-Few-Packet_Traffic_Classification_under_Dynamic_Network_Conditions.md
- Traffic_Papers/03-paper-notes/2025-S&P-Countmamba__A_Generalized_Website_Fingerprinting_Attack_via_Coarse-Grained_Representation_and_Fine-Grained_Prediction.md
- Traffic_Papers/03-paper-notes/2024-CCS-Robust_and_reliable_early-stage_website_fingerprinting_attacks_via_spatial-temporal_distribution_analysis.md
- Traffic_Papers/03-paper-notes/2026-TIFS-Early-Stage_Detection_of_Encrypted_Malware_Traffic_via_Multi-Flow_Temporal_Graph_Learning.md
- Traffic_Papers/03-paper-notes/2024-USENIX-OpenVPN_is_Open_to_VPN_Fingerprinting.md
- Traffic_Papers/08-comparisons/method-comparison-table.md
- Traffic_Papers/12-research-fronts/tor-over-proxy-low-fpr-detection.md

