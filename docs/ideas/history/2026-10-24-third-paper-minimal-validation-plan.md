---
type: research-validation-plan
status: pre-algorithm-gate
created: "2026-10-24"
title: "第三篇小论文最小立项验证：序贯误报、乱序证据与在线数据可行性"
scope: "Minimal validation before developing an online Tor-over-Proxy sequential detector"
based_on:
  - "docs/ideas/history/2026-10-24-third-paper-online-top-algorithm-and-literature-reassessment.md"
  - "docs/ideas/history/2026-10-23-third-paper-early-online-top-exploration-plan.md"
validation_count: 3
---

# 第三篇小论文最小立项验证

## 1. 验证目标

当前不开发完整算法，只判断三个前提是否成立：

1. 连续查看同一条流是否真的造成流级误报膨胀；
2. 乱序证据区间是否比简单缓冲或顺序放宽处理提供实际收益；
3. 数据、arrival replay 和序贯统计方法是否足以支撑可信结论。

只有三项都通过，才进入完整算法开发。任意一项失败，都应收窄研究问题或删除对应机制。

## 2. 统一实验设置

### 2.1 最小研究单元

先只选一个最有把握的 wrapper：

- 正类：ToP；
- 主要负类：同一 wrapper 下的 Pure Proxy；
- 辅助压力负类：Direct Tor、Ordinary 或已有异质背景，仅在主协议稳定后加入；
- 观察单位：单流；
- 训练、校准和测试按 session、capture 或 campaign 分组隔离。

如果当前数据不能形成足够的同 wrapper ToP/Pure 独立分组，停止算法验证，先做数据采集或收窄结论。

### 2.2 固定一个最小因果评分器

三组验证都使用同一个冻结评分器，避免把差异归因给模型骨干。

评分器只使用当前已到达的：

- 方向；
- payload length；
- 相对到达时间；
- 当前包数、字节数、方向切换和局部 burst 统计；
- wrapper 条件或已知 wrapper 标识。

不使用：

- 完整流长度；
- 未来包；
- 流结束后的统计量；
- IP、端口、域名、capture ID 等捷径字段；
- 复杂 SSM、Transformer、Mamba 或多流图。

评分器可以是增量统计加线性模型，也可以是一个在 development 数据上冻结的轻量模型。它的作用是提供可重复的证据序列，不承担最终算法贡献。

### 2.3 统一 FPR 工作点

FPR 必须按整条流统计：

- 一条流可以被查看多次；
- 一条流最多产生一次最终 alert；
- 任意一次前缀触发 alert，都算该流产生 false alarm；
- 没有 alert 的流不能被拆成多个独立负样本。

主 FPR 工作点应由负样本数量和目标精度共同决定。若数据量允许，至少报告一个严格工作点和一个较宽工作点；若负样本不足以稳定估计目标 FPR，必须标记为无法验证，而不是用宽松点替代。

所有 FPR、Recall、delay 和 bytes-to-alert 区间都以流为 bootstrap 单位，不能以包或前缀为单位重采样。

## 3. 验证一：连续查看是否造成 FPR 膨胀

### 3.1 目的

验证 RQ3 是否真的有必要。核心比较不是分类准确率，而是：

> 同一个冻结评分器和同一个单次阈值，在只看一次与连续查看整条流时，流级 FPR 是否发生系统性膨胀？

### 3.2 最小协议

对每条 Pure Proxy 流构造可用的观测序列：

- packet prefix；
- byte prefix；
- time prefix，若时间戳可用；
- complete-flow upper bound。

在 development Pure Proxy 上校准单次观察阈值。测试时比较：

1. **single-look**：预先固定一个观察时刻，只判断一次；
2. **naive repeated threshold**：每个事件或预算点都使用同一个阈值，任意一次超过阈值就 alert；
3. **alpha-spending baseline**：将整体 FPR 预算分配给多次查看；
4. **candidate anytime-valid baseline**：使用一个已有的 e-process 或 confidence-sequence 实现，只替换停止层，不改变评分器。

ToP 流只用于评价 Recall、alert delay 和观测成本，不参与 Pure Proxy 阈值校准。

### 3.3 必报指标

- single-look FPR；
- repeated-look flow-level FPR；
- FPR inflation ratio 或差值；
- ToP Recall；
- earliest alert；
- time-to-alert；
- bytes/packets-to-alert；
- budget-expired 或未决比例；
- 每条流的查看次数。

结果必须同时报告“每个前缀的 FPR”和“整条流的累计 FPR”，直接展示二者是否不同。

### 3.4 通过标准

验证一通过需要看到：

1. naive repeated threshold 与 single-look 的流级 FPR 存在可重复差异，且流级 bootstrap 区间支持该差异；
2. 至少一种显式多次查看控制方法能够降低 FPR inflation；
3. 控制 FPR 后仍有可评价的 ToP Recall 或告警延迟，而不是通过几乎全部未决来获得低误报。

如果 repeated-look FPR 没有明显膨胀，RQ3 的核心必要性不足。此时保留早期预算曲线，删除“流级 anytime-valid 停止”作为主算法问题。

### 3.5 注意事项

- 不得用每个前缀独立训练的模型来做该验证；
- 不得在测试集上重新选择阈值或预算；
- 不得把多个 wrapper 的负类混在一起后宣称同 wrapper FPR；
- 不得把事后阈值扫描得到的最低点写成冻结的序贯保证。

## 4. 验证二：乱序证据区间是否真的有用

### 4.1 目的

验证 RQ2 的算法机制是否值得保留。核心问题是：

> 在相同流级 FPR 下，保守处理允许的事件顺序，是否比简单 arrival-order 累计、有限缓冲排序或顺序放宽聚合带来实际决策收益？

### 4.2 最小 arrival replay

如果没有真实 arrival timestamp，使用同一原始流生成受控重排版本：

- 保留原始事件集合；
- 只改变到达顺序；
- 设置两个或三个预先固定的 bounded-reorder 等级；
- 记录每个事件的原始位置、模拟到达位置、是否延迟和是否超出缓冲；
- 不模拟永久丢失，除非验证一已确认 replay 管线可用。

同一原始流的 clean 与 reorder 版本必须成对，不能把不同流当作扰动前后样本。

### 4.3 四个最小处理方法

1. **arrival-order accumulation**：按到达顺序直接更新证据；
2. **finite reorder buffer**：在固定窗口内等待并排序，窗口外事件冻结；
3. **order-relaxed aggregation**：用顺序无关或弱顺序聚合，作为 POC-FPC 风格基线；
4. **evidence interval**：在小窗口内计算允许顺序的证据下界和上界，告警只使用下界。

小规模验证可以枚举有限窗口内的允许顺序，用来检查机制是否有收益。枚举只用于机制审计，不代表最终实现方案。

### 4.4 必报指标

- clean 与 reorder 下的 flow-level FPR；
- fixed-FPR ToP Recall；
- earliest alert；
- bytes/packets-to-alert；
- budget-expired 或未决比例；
- 证据区间宽度；
- 证据区间收紧速度；
- 每事件计算时间；
- 缓冲区大小和峰值状态。

不能只比较 Accuracy 或 macro-F1。证据区间即使降低了错误，也可能因为过度保守而始终不告警；这必须通过 Recall、delay 和未决率同时暴露。

### 4.5 通过标准

验证二通过需要看到：

1. 乱序确实改变 arrival-order 证据或停止结果；
2. evidence interval 相比 finite reorder buffer 或 order-relaxed baseline，在相同流级 FPR 下至少改善以下一项：
   - 更早 alert；
   - 更少观测字节；
   - 更低未决率；
   - 更高有效 Recall；
3. 区间计算在最小窗口内可完成，且成本不会随窗口快速失控；
4. 区间下界不会长期贴近无信息状态。

如果简单有限缓冲排序达到相同结果，删除 evidence interval。若 evidence interval 只降低 FPR、但 Recall 和未决率明显恶化，也不保留为核心机制。

## 5. 验证三：数据与统计保证是否成立

### 5.1 目的

验证算法可以在真实数据边界内被评价，并明确区分：

- 理论保证；
- 受假设约束的保证；
- 独立测试集上的经验 FPR。

### 5.2 Arrival replay 审计

建立一个只读 manifest，至少包含：

- flow ID；
- wrapper 和版本；
- ToP/Pure 标签；
- session、capture、campaign；
- packet index；
- event timestamp；
- 可用的 arrival timestamp；
- direction；
- payload length；
- 是否缺失、迟到、重复或重传；
- 是否达到 packet、byte、time budget；
- 是否自然结束或被观测超时截断。

对 replay 做四项检查：

1. **未来信息检查**：在时间 t 的状态不能读取 t 之后的事件；
2. **顺序检查**：event order 与 arrival order 的定义不混用；
3. **截断检查**：人工 timeout 与自然 flow end 分开；
4. **配对检查**：ToP/Pure 的 session、wrapper、capture 和 split 没有交叉泄漏。

如果数据只有 event timestamp，没有真实 arrival timestamp，报告为 controlled replay。不能写真实在线到达已被验证。

### 5.3 样本量与 FPR 可估计性

在正式运行前，根据 Pure Proxy 测试流数检查：

- 目标 FPR 下预期允许的 false alarms 数；
- bootstrap 区间是否会宽到无法区分不同策略；
- 每个 wrapper 是否有足够独立 session/capture；
- 是否能够按流而非按前缀统计。

如果严格 FPR 工作点没有足够负类支持，输出“当前数据无法验证该 FPR”，不要把较宽 FPR 的结果替代为严格结论。

### 5.4 序贯方法性质审计

对候选 anytime-valid 方法只做最小性质核对：

1. 写清 Pure Proxy 条件下的 null；
2. 写清证据增量使用的 filtration；
3. 写清是否需要独立性、条件交换性、可预测性或其他假设；
4. 写清乱序缓冲和迟到事件是否仍保持可预测更新；
5. 用已知 null 的小型模拟验证实现不会因重复查看而超出目标 FPR；
6. 在真实流量测试集上只报告 empirical FPR，除非理论条件和证明都已完成。

如果只能通过测试集阈值选择得到低 FPR，结论写成 empirical control。不能写 anytime-valid guarantee。

### 5.5 通过标准

验证三通过需要同时满足：

- arrival replay 不泄漏未来；
- 同 wrapper ToP/Pure 的独立分组可审计；
- 目标 FPR 至少有可解释的样本量支持；
- 序贯方法的假设、更新过程和统计性质能够写清；
- 代码实现通过已知 null 的重复查看模拟；
- 真实测试结果与模拟结果没有明显矛盾。

若数据不能支持流级 FPR，停止算法验证。若统计保证依赖无法成立的假设，删除理论保证，只保留经验评价。

## 6. 最小实验顺序

三项验证必须按以下顺序进行：

### Step 0：数据可行性清单

只读审计：

- 是否有完整 packet-level event records；
- 是否有 wrapper、session、capture 和 campaign；
- ToP/Pure 是否能按组独立切分；
- 是否能构造至少一种不泄漏未来的 replay；
- Pure Proxy 数量是否支持目标 FPR。

如果 Step 0 不通过，不进行后续算法实验。

### Step 1：FPR inflation

使用冻结评分器和固定阈值，先比较 single-look 与 naive repeated threshold。只有观察到 FPR 膨胀，才继续比较 alpha-spending、e-process 或 confidence sequence。

### Step 2：reorder mechanism

只在 Step 1 显示序贯误报问题成立后，比较有限缓冲和 evidence interval。只使用小窗口和小规模样本，先判断机制方向，不做完整调参。

### Step 3：统计与数据结论

最后冻结 replay、分组、FPR 分母和统计方法，形成 Go / Narrow / Stop 判定。

## 7. Go / Narrow / Stop

| 结果 | 决策 |
|---|---|
| FPR inflation 成立；evidence interval 有增益；arrival replay 和统计条件成立 | 进入完整算法开发 |
| FPR inflation 成立；简单 buffer 已达到 evidence interval 效果 | 保留序贯停止，删除复杂证据区间 |
| FPR inflation 成立；没有理论条件但经验控制有效 | 可以做算法探索，但只写 empirical flow-level FPR control |
| FPR inflation 不成立 | 删除 RQ3 的核心算法主张，转为早期 ToP 可检测性评估 |
| evidence interval 无增益或过度保守 | 删除 RQ2 的复杂区间机制，保留简单乱序处理或仅做诊断 |
| arrival replay 或 ToP/Pure 分组不可审计 | 停止算法开发，先补数据或收窄研究范围 |
| 严格 FPR 样本量不足 | 不报告严格 FPR 结论，不用宽松工作点冒充验证 |

## 8. 最小验证的禁止事项

- 不实现完整 CNO-Tor；
- 不更换多个神经网络骨干；
- 不同时加入 wrapper recognition、reliability state 和多流图；
- 不把模拟 reorder 写成真实网络乱序；
- 不把低经验 FPR 写成理论保证；
- 不把未决状态当作 Pure Proxy；
- 不把每个前缀当成独立测试样本；
- 不在验证阶段反复调阈值、预算和重排窗口直到结果最好。

## 9. 验证完成后的唯一决策

验证完成后只回答一个问题：

> 在可审计的同 wrapper ToP/Pure 数据和不泄漏未来的观测协议下，是否存在一个比简单前缀/早退出/有限缓冲基线更有价值的“乱序证据更新 + 流级误报受控停止”机制？

如果答案是否定的，第三篇仍可保留为早期可检测性与误报边界研究，但不再继续扩展算法模块。

