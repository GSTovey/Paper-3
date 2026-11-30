---
type: research-planning
status: exploratory-plan
created: "2026-10-23"
title: "第三篇小论文早期在线 ToP 识别：三条 RQ 探索规划"
scope: "Early Tor-over-Proxy identification under incomplete online observation"
based_on:
  - "docs/ideas/history/2026-10-23-third-paper-innovation-reassessment.md"
  - "docs/ideas/history/2026-10-23-third-paper-three-rq-exploration-plan.md"
  - "docs/ideas/history/2026-10-13-Tor第三篇论文重构版-嵌套观测推理.md"
rq_count: 3
---

# 第三篇小论文早期在线 ToP 识别：三条 RQ 探索规划

## 1. 主问题

第三篇进一步收敛为：

> 在流尚未结束、观测可能存在乱序与截断的条件下，如何利用有限的在线流量证据，尽早且可靠地识别 Tor-over-Proxy？

研究对象从“完整流上的 ToP 分类”转为“未完成流上的在线决策”。核心不是重新证明 ToP 可以被检测，而是研究：

- 哪些前缀证据足以支持 ToP 告警；
- 在多少包、多少字节或多长时间后可以作出判断；
- 乱序、丢失和提前终止如何改变证据可靠性；
- 何时应当告警，何时应当继续观察，何时应当在预算耗尽后保持不告警；
- 每次决策能否给出可审计的证据轨迹。

早期识别、乱序和截断不是三个并列创新点。它们共同服务于一个问题：**不完整在线观测下的 ToP sequential decision**。

## 2. 与前两篇的边界

| 论文 | 主要对象 | 已有结论 | 第三篇的变化 |
|---|---|---|---|
| NestTor | 完整双向 TCP flow 上的 ToP | 复合决策结构和行为特征能够检测完整流；前缀结果低于完整流 | 从完成后分类改为到达过程中的决策 |
| TorVerse | bag-level、开放世界、低 FPR 告警 | 局部排序不能直接转化为稳定的全局告警 | 从最终分数校准改为随观测推进的证据和停止规则 |
| 第三篇 | 未完成的单流在线观测 | 待验证 | 研究证据量、决策时刻、不完整观测和可靠决策 |

单流检测本身不构成创新。前两篇已经提供 ToP 单流检测基础。第三篇的独立性来自三个同时成立的条件：

1. 决策只能使用当前已经到达的观测，不得使用未来包；
2. 评估对象是 sequential decision，而不是固定前缀上的离线分类；
3. 不完整观测机制进入决策和校准，而不是只作为数据增强。

## 3. 三条研究问题

### RQ1：流尚未完成时，哪些行为证据能够支持可靠的 ToP 早期识别？

RQ1 研究证据形成过程，而不是只比较完整流最终分数。

需要回答：

- ToP 与同 wrapper Pure Proxy 的差异在多早的前缀中开始出现；
- 哪些证据在不同包数、字节数和时间预算下保持方向；
- 早期告警的 Recall@固定 FPR 如何随观测预算变化；
- 早报、晚报和始终不告警之间的代价如何权衡；
- 不同 wrapper、会话和采集批次下，最早可判定时刻是否稳定。

最小实验视图：

1. 完整流离线结果，作为上界；
2. 按 payload packet 数的前缀；
3. 按累计字节数的前缀；
4. 按真实相对时间的前缀；
5. 到达事件流上的逐事件更新。

RQ1 的主产物是 evidence-versus-budget 曲线，以及固定 FPR 下的 earliest valid decision。它不能只报告每个前缀重新训练后的 macro-F1。

### RQ2：乱序、截断及不完整包序列如何破坏早期识别所依赖的证据？

RQ2 将不完整观测拆成不同机制，不能把所有扰动合并为一个 robustness score。

至少区分：

- **暂时未到达**：事件仍可能在后续到达；
- **乱序到达**：事件存在，但 arrival order 与 event order 不同；
- **丢失**：事件永久不可见；
- **观测截断**：监测窗口提前结束，后续事件不再进入观测；
- **流自然结束**：没有更多事件，检测器需要区分结束与暂时沉默。

需要回答：

- 哪些证据在乱序下只是延迟出现，哪些证据会改变方向；
- 截断造成的性能下降是否来自信息量不足，还是来自错误的停止判断；
- 观测质量变化能否被当前证据轨迹识别；
- 有界重排缓冲、延迟容忍或可靠性加权是否真正改善在线决策；
- 模型在未见损伤机制下是否仍然保持误报控制。

RQ2 的主产物是 evidence degradation map，而不是平均增强后分数。每种观测机制需要记录它改变的是信息、时间顺序、样本覆盖还是决策机会。

### RQ3：在严格误报约束下，如何权衡早期识别率、决策延迟、观测成本和解释性？

RQ3 研究可靠决策策略。评价对象是：

- 是否告警；
- 何时告警；
- 是否继续观察；
- 预算耗尽后如何处理；
- 告警或暂缓判断由哪些可观测证据支持。

需要比较的决策策略至少包括：

1. 完整流等待策略；
2. 固定前缀后一次性分类；
3. 固定观测预算后分类；
4. 逐事件累计证据并达到阈值即告警；
5. 带继续观察和预算终止状态的 sequential policy。

主指标：

- Recall@预先固定的低 FPR；
- false alarms per flow 或 per observation window；
- time-to-alert；
- packets/bytes-to-alert；
- 在预算内未决的比例；
- 每个事件的计算量、吞吐和内存；
- 证据轨迹校准；
- 告警、继续观察和最终不告警的解释一致性。

解释性不是附加的特征重要性图。每次决策至少应保留：

- 当前累计证据；
- 近期证据增量；
- 贡献最大的可观测证据组；
- 当前观测质量与缺失状态；
- 继续观察或暂缓判断的直接原因；
- 达到阈值时触发的证据变化。

## 4. 对 NestTor 既有前缀实验的审计结论

### 4.1 已覆盖的内容

NestTor 正式观测长度实验包含：

- 16、32、64、128、256 个 payload packet 前缀；
- complete flow；
- 固定 seed 42；
- 每个窗口重新训练 gate 和 inner HGB；
- 阈值在 development validation 上选择；
- confirmation 只用于锁定后的评价；
- 10,000 次 bootstrap 比较。

现有结果显示，完整流优于所有有限前缀。当前结果表中的 macro-F1 为：

| 观测窗口 | 16 | 32 | 64 | 128 | 256 | full |
|---|---:|---:|---:|---:|---:|---:|
| macro-F1 | 94.78% | 96.82% | 90.87% | 91.78% | 90.33% | 99.17% |
| ToP TPR | 90.00% | 93.46% | 79.62% | 81.92% | 78.46% | 99.23% |

32 包相对完整流的 macro-F1 差异为 2.35 个百分点，bootstrap 区间为 [1.04, 3.79] 个百分点。既有结果可以支持：

> 有限前缀上的完成后分类低于完整流，且不存在达到预设饱和标准的有限窗口。

它不能支持：

> 已经建立了在线早期告警 operating point。

### 4.2 尚未覆盖的内容

从正式脚本和论文描述看，现有前缀实验存在四个边界：

1. build_observation_length_dataset.py 先读取完整 PCAP，再截取前 N 个 payload packet 重新计算特征；没有模拟事件逐个到达；
2. run_observation_length.py 对每个窗口重新训练并重新校准，不是一个模型随事件更新的 sequential decision；
3. 现有评价没有输出首次告警时间、bytes-to-alert、继续观察比例或预算终止状态；
4. 正式 packet-level perturbation 覆盖 padding、latency、packet loss 和 resegmentation；当前正式结果中没有看到 reorder 作为独立实验因素。

因此，现有 NestTor 结果与第三篇的差异不是“把前缀长度换成更多取值”，而是从离线前缀分类转向在线到达、停止决策和不完整观测机制。

### 4.3 现有前缀 coverage 的解释限制

现有结果记录了 reaches_window，但评价脚本没有用这个字段过滤样本。prefix_packets 对不足 N 个 payload packet 的流会使用其实际可用的更短前缀，因此窗口结果中可能混入未达到目标窗口的样本。

当前 coverage 记录为：

- confirmation：16 包 26.58%；
- 32 包 1.78%；
- 64、128、256 包 0%。

因此，64、128 和 256 的结果不能直接解释为“所有流都观察到 N 个包之后的性能”。第三篇必须预先规定：

- 未达到预算的流是否删失；
- 是否按实际可用观测量评估；
- 是否把未决状态计入 Recall 和 FPR；
- 截断时刻是否由观察预算决定；
- 指标分母是否固定为全部流，还是只包含达到预算的流。

## 5. 第三篇真正的机制对象

方法名称暂不固定。当前只固定三个机制对象：

### 5.1 增量证据状态

模型维护随事件到达更新的状态，而不是每次重新读取完整 flow：

- 当前 ToP evidence；
- 当前 Pure Proxy evidence；
- 观测质量；
- 最近证据增量；
- 是否已经达到告警阈值；
- 是否仍处于可继续观察状态。

状态可以由轻量增量统计、序列编码器或其他模型实现。模型类型不承担主创新。

### 5.2 不完整观测状态

观测过程需要区分：

- event time；
- arrival time；
- missing event；
- bounded reorder；
- observation timeout；
- flow end。

如果没有真实到达时间记录，先使用明确参数化的合成 arrival channel，并把结果称为受控模拟，不称为真实在线验证。

### 5.3 可靠停止规则

停止规则至少包含三种输出：

1. ToP alert；
2. continue observing；
3. budget expired without alert。

如果需要显式负类拒绝，必须证明在暂时沉默、乱序或截断下不会把“证据不足”误写成“Pure Proxy”。默认安全动作应是“不告警并记录未决原因”，而不是强行输出负类。

## 6. 最小实验包

### Experiment A：在线证据曲线

数据单位固定为单流，主正负类为同 wrapper 的 ToP/Pure Proxy。每条流构造：

- packet-count prefix；
- byte-budget prefix；
- time-budget prefix；
- complete-flow upper bound。

训练和测试必须按 session、capture 或 campaign 隔离。每个前缀只允许使用当时已经到达的字段。

输出：

- Recall@FPR 随预算变化；
- earliest valid alert；
- 未决比例；
- ToP 与 Pure Proxy 的 evidence trajectory。

### Experiment B：不完整观测干预

在同一原始流上生成配对的观测版本：

- clean arrival；
- bounded reorder；
- packet loss；
- observation timeout；
- prefix truncation；
- 少量组合条件。

每个版本保留原始流映射、变换参数和实际可见事件数。训练增强和测试压力条件分开，至少留出一种未见观测机制。

输出：

- evidence direction change；
- calibration change；
- false alarm change；
- delay and bytes-to-alert change；
- 继续观察与预算终止的变化。

### Experiment C：可靠决策比较

在相同输入、训练划分和 FPR 校准规则下，比较：

- full-flow NestTor upper bound；
- fixed-window classifier；
- fixed-budget classifier；
- naive sequential threshold；
- reliability-aware sequential policy。

只有当 sequential policy 在固定 FPR 下减少 time-to-alert 或 bytes-to-alert，同时不牺牲有效 Recall，才保留复杂停止机制。

### Experiment D：决策解释审计

每次告警和未告警样本都保存证据轨迹。至少做三类检查：

1. 时间一致性：未来事件不能改变过去已经输出的决策；
2. 证据一致性：删除或遮蔽被报告为关键的证据后，决策应按预期变化；
3. 观测机制一致性：乱序、缺失或截断造成的解释变化应与实际观测变化一致。

如果只能生成事后特征排名，不能解释决策过程，就删除“可解释在线决策”的强表述。

## 7. 预先固定的评价协议

### 7.1 FPR 协议

FPR 必须按流级 alert 统计，不能把每次前缀检查当作独立样本。否则多次查看同一流会产生 sequential testing 的误报累积。

校准只使用 development Pure Proxy 和预先指定的困难负类。confirmation 不参与阈值、预算或停止规则选择。

### 7.2 预算协议

至少预先固定三类预算：

- packet budget；
- byte budget；
- time budget。

同一流的不同预算视图必须来自同一原始流，不得重新随机采样为独立样本。对未达到预算的流，报告 coverage 和未决状态，不把其较短观测冒充为达到预算的样本。

### 7.3 到达协议

如有真实 arrival timestamp：

- 以 arrival order 驱动在线推理；
- event time 只用于审计；
- 明确允许的重排缓冲；
- 记录迟到事件是否会修正已经输出的结果。

如无真实 arrival timestamp：

- 先构造 bounded-delay / bounded-reorder 模拟器；
- 公开模拟参数；
- 单独标记为受控观测通道实验；
- 不宣称真实在线部署验证。

## 8. 三个 Gate

### Gate 1：在线协议有效

能够从同一原始流构造不泄漏未来信息的 arrival stream，并明确处理未达到预算、自然结束和观测超时。若做不到，论文只能研究离线前缀性能。

### Gate 2：早期决策有实际增量

相对于完整流上界和固定前缀基线，存在一个固定 FPR 工作点，使在线策略在 Recall 可接受的条件下减少检测时间或观测字节。若只能得到最终分类下降曲线，主线不成立。

### Gate 3：不完整观测处理有必要性

乱序、截断或丢失条件下，可靠性或停止机制必须带来可重复的误报、延迟或未决率改善。若复杂模块没有决策增益，删除该模块，只保留观测影响分析。

## 9. 结论边界

探索阶段不使用以下表述：

- “把完整流改成前缀就是创新”；
- “NestTor 的前缀实验已经证明在线早期检测”；
- “乱序增强等于真实在线乱序”；
- “AUC 或前缀 macro-F1 直接代表最早告警时间”；
- “证据轨迹自动构成因果解释”；
- “未告警等于确认 Pure Proxy”。

当前可使用的表述：

- “未完成流上的在线 ToP sequential decision”；
- “有限观测预算下的早期证据形成”；
- “乱序、丢失和观测截断对证据可靠性的影响”；
- “固定流级 FPR 下的告警延迟和观测成本”；
- “具有时间一致性和证据轨迹的可审计决策”。

## 10. 当前下一步

当前只做两件事：

1. 固定在线 replay 协议：事件时间、到达时间、乱序窗口、观测超时、自然结束和预算分母；
2. 重新审计 NestTor 观测长度数据，分别报告达到预算与未达到预算的流，禁止直接复用现有前缀表作为在线证据。

在这两步完成前，不命名模型、不实现复杂 reliability module、不宣称 early online detection。

