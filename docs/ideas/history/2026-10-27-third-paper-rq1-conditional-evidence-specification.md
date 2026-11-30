---
type: research-design
status: rq1-gate-not-passed-calibration-boundary
created: "2026-10-27"
updated: "2026-10-27"
title: "第三篇 RQ1：单向条件判别证据学习规格"
scope: "Single-flow, single-direction ToP/Pure evidence under unseen-wrapper evaluation"
---

# 第三篇 RQ1：单向条件判别证据学习规格

## 1. 冻结的问题与边界

RQ1 研究：

> 在未知代理承载下，如何从单条单向外层流中学习能够迁移的 ToP/Pure 判别证据？

冻结约束：

- 推理输入是一条单向流的当前事件前缀；
- 不能读取另一方向、未来事件、完整流长度或流结束统计；
- 训练可使用 ToP/Pure 配对关系，推理不能使用配对对端；
- wrapper、网站、采集批次和会话按分组隔离；
- 当前 Vast 事件顺序是 capture order，不声明真实 arrival order；
- 当前标签是 user-confirmed operational scope，不作为独立 flow 真值。

RQ2 的增量更新规则和 RQ3 的停止决策暂不冻结。

## 2. 输入与输出接口

单向事件表示为：

```text
e_t = (timestamp, direction, frame_length, payload_length)
```

其中 `direction` 只允许当前观察方向的事件；未知方向或缺失字段保留质量标记，不静默填成另一方向。

方法维护单流状态：

```text
state_t = {
  direction,
  observed_event_count,
  observed_payload_count,
  observed_bytes,
  observation_span,
  evidence,
  observation_quality,
  uncertainty,
  calibration_status
}
```

输出不是立即的三分类结果，而是：

- `evidence_t`：当前 ToP 相对 Pure 的证据；
- `observation_quality_t`：事件数量、payload 覆盖、时间跨度和缺失状态；
- `uncertainty_t`：证据不足、承载偏移和校准不稳定；
- `calibration_status_t`：当前分数是否满足留出 wrapper 上的经验 FPR 约束。

RQ3 决定何时把这些状态转成 ToP、Pure Proxy 或未决。

## 3. 训练目标的候选因素

正式设计先固定目标，不固定网络模块。至少比较：

1. **绝对统计基线**：只学习单向事件统计与 ToP/Pure 标签。
2. **配对条件目标**：使用同一 pair 的 ToP/Pure 关系约束证据方向和相对差异；推理只输入单条流。
3. **承载稳定性约束**：检查或惩罚 wrapper、网站和采集批次捷径；只有在不损害困难 wrapper 的情况下保留。
4. **质量与证据解耦**：分别建模“当前证据偏向哪一类”和“当前观测是否足够可靠”。

具体损失形式、编码器结构和是否需要显式校准层，留到上述因素的最小实验比较后确定。

## 4. 评测协议

- 外层：完整留出一个 wrapper；每个 pair 的两种 condition 必须进入同一分组。
- 内层：训练/校准按网站、采集批次和会话隔离。
- 单位：pair-balanced candidate flow；候选流数量不平衡单列敏感性分析。
- 输入视图：上行、下行、双向参考；双向只作信息充分参考。
- 前缀预算：16、32、64、128、256 个 capture-order 事件和 full。
- 主要指标：每 wrapper 的经验 Recall@固定 FPR、最差 wrapper、经验 FPR 是否实际满足目标。
- 辅助指标：校准阈值跨 wrapper 的稳定性、证据随前缀的变化、wrapper-only 探针、网站/采集元数据探针、每流状态成本。

经验 FPR 未达到目标时，该工作点标记为 `calibration_invalid`，不能只报告名义 Recall。

## 5. RQ1 通过条件

进入 RQ2 前必须满足：

- 至少一个单向方向在困难 wrapper 上保持有效经验 FPR；
- 证据方向在多个 wrapper 上具有稳定统计解释；
- Trojan 失败可以区分为信息不足、证据幅度偏移、候选流混入或校准失效；
- 配对训练目标相对绝对基线的收益可以单独测量；
- 推理路径不依赖配对对端、未来事件或完整流统计。

当前机制分析表明：单向信号存在，但绝对基线的跨 wrapper 校准尚不稳定；配对条件目标和质量/不确定性状态进入正式设计。

最小比较已经完成。训练时配对排序没有修复 Trojan 上行的经验 FPR 失效；质量状态改善了 Trojan 排序，但仍未达到固定 FPR 约束。因此本规格暂不推进 RQ2/RQ3，下一轮聚焦跨 wrapper 校准、证据幅度归一化和稳定性边界。

## 6. 当前不做的事

- 不提前设计 residual encoder、incremental updater 和 online detector 三个网络模块；
- 不把 pair-centered 推理结果当作可部署算法；
- 不把 capture order 写成真实 arrival order；
- 不把当前条件性 flow 标签写成独立真值；
- 不在 RQ1 关口未通过前设计最终停止规则或在线部署结论。

## 依据

- [RQ1 机制分析与设计关口](../../../code-results/results/diagnostics/paper3-rq1-mechanism-analysis-003/rq1-mechanism-report-20261027.md)
- [阶段一单向可辨识性基线](../../../code-results/results/diagnostics/paper3-stage1-single-direction-baseline-result-20261027.md)
- [第三篇方向探索](2026-10-26-third-paper-direction-exploration.md)
