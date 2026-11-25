---
type: research-design
status: precapture-infrastructure-specified
created: "2026-10-30"
updated: "2026-10-30"
title: "第三篇重抓前方法与评测基础设施规格"
scope: "Data contract, causal prefix replay, RQ1 calibration, RQ2 state replay, and RQ3 sequential metrics"
formal_dataset_policy: "The post-recapture dataset is the sole formal target-flow dataset"
---

# 第三篇重抓前方法与评测基础设施规格

## 1. 数据集替代规则

重抓完成后，新数据集是 Paper#3 唯一正式目标流量来源。当前 Vast 结果不进入正式训练、验证、测试、论文结果或结论，也不与新数据写成对比实验。

旧数据只保留三种用途：

1. 检查代码是否能够运行；
2. 发现前缀统计、标签映射和终止状态处理中的实现问题；
3. 保存历史诊断证据。

正式实验必须从新数据的 manifest、划分、事件特征、模型和指标重新生成。

## 2. 三张逻辑表

### 2.1 Event Table

事件表只保存观测值：

```text
event_id, pcap_id, candidate_id, sensor_id, capture_block_id,
outer_connection_id, stream_id, event_index,
capture_timestamp, arrival_timestamp, timestamp_source,
direction, frame_length, payload_length, transport,
fin_seen, rst_seen
```

事件表不包含可直接作为标签或分组捷径的 `condition`、`wrapper`、`server_id`、`client_id`、`pair_id` 和配置字段。

### 2.2 Metadata Table

元数据表用于分组、审计和解释：

```text
candidate_id, pcap_id, task_id, pair_id, session_id,
capture_block_id, wrapper, transport, server_id, client_id,
capture_point, sensor_id, outer_connection_id, site,
config_profile, config_sha256, split_group,
capture_quality_status, mapping_confidence,
connection_multiplexed, dataset_id, window_id
```

复用连接允许一个 `outer_connection_id` 对应多个逻辑任务。D1 只纳入能够明确映射的独立连接；复杂 mux 情况进入 D2 并单独标注。

### 2.3 Label Table

标签表用于训练和评估：

```text
candidate_id, condition, flow_label_status,
label_source, label_scope, pair_id, split_group
```

`condition`、`wrapper`、`server_id`、`pair_id` 和 `capture_point` 都不进入模型特征。`pair_id` 只用于配对训练和分组隔离。

## 3. 严格单向观测

保留两种观测视图：

1. **包方向视图**：只取选定方向的包，但保留这些包本身可见的字段，包括 TCP ACK 字段（如果事件表提供）；
2. **严格行为视图**：在包方向视图基础上，排除显式反映反方向通信状态的派生字段。

主实验默认使用包方向视图，严格行为视图作为信息泄漏敏感性分析。当前事件特征提取器不从另一方向累计事件、字节、时间跨度或终止状态。

终止状态规则：

- 只使用选定方向已经观察到的 FIN/RST；
- 另一方向的 FIN/RST 不得提前更新当前方向状态；
- UDP/QUIC 不套用 TCP 终止语义；
- PCAP 文件结束不等同于网络连接结束；
- `termination_status=unknown` 保留为合法状态。

事件顺序明确记录为 `capture_order_replay` 或 `arrival_order`。没有真实到达时间时，不报告在线推理延迟。

## 4. RQ1 校准协议

RQ1 的接口分为五步：

```text
fit(train)
select(validation)
freeze_model()
calibrate(calibration, target_fpr=0.01)
evaluate(confirmation)
```

wrapper leave-one-out 中，目标 wrapper 只进入 confirmation。其标签和分数分布不进入模型选择、尺度估计或阈值校准。

候选方案分开报告：

1. 全局绝对阈值；
2. 仅使用源 wrapper 的稳健分数归一化；
3. 无监督目标域适配（后续若实施，单独标记为适配实验）；
4. 分数排序能力（只作为辅助指标，不能代替 FPR 校准）。

主要评测协议：

| 协议 | 目的 |
|---|---|
| randomized grouped split | 基本泛化能力 |
| website holdout | 未见网站泛化 |
| wrapper leave-one-out | 未见代理承载泛化 |
| same-transport wrapper leave-out | 控制传输层混杂 |
| cross-transport wrapper leave-out | 测量传输层变化下的迁移边界 |
| server holdout | 跨服务器泛化 |
| temporal holdout | 跨采集时间泛化 |
| wrapper + website holdout | 更严格的组合压力测试 |

同一 `pair_id`、同一 session 及其所有 prefix 必须处于同一集合。若留出 wrapper 同时改变传输层，结果必须单列为跨传输层压力测试，不能直接解释为 wrapper 记忆失败。

## 5. 观测质量与证据充分性

两类信息分开：

### Capture Integrity

记录抓包丢失、时间戳异常、传感器故障、截断、连接映射不确定和事件解析错误。它决定样本能否作为正式确认样本。

### Evidence Sufficiency

记录已观察事件数、已观察字节数、当前时间跨度、payload 覆盖和预算是否达到。它描述当前检测证据是否充分。

质量字段不进入主要 ToP/Pure 判别分数。质量不足的流可以输出未决或从正式确认集排除，但不能通过质量分数直接提高 ToP 得分。

## 6. RQ2 状态接口

```text
state_t = {
  observed_event_count,
  observed_payload_count,
  observed_bytes,
  observation_span,
  evidence_score,
  uncertainty,
  capture_integrity_status,
  evidence_sufficiency,
  termination_status,
  order_mode
}
```

`observation_span` 只使用当前已观察事件的时间戳。`termination_status` 只有在相应终止事件已经到达或合法超时条件满足后更新。

当前阶段实现事件回放和状态生成接口，不实现最终在线更新算法。后续若研究乱序，需要同时保存 capture timestamp、arrival timestamp 和允许的重排窗口。

## 7. RQ3 流级序贯指标

固定前缀指标不足以描述连续查看同一条流的误报风险。必须同时计算：

| 指标 | 定义 |
|---|---|
| Prefix FPR | 指定前缀位置的误报率 |
| Terminal FPR | 最终决策的误报率 |
| Ever-alert FPR | 整个观察过程中曾经错误告警的 Pure Proxy 流比例 |
| Unresolved Rate | 观察结束仍未决的流比例 |
| Decision Cost | 首次决策所需事件数、字节数和时间 |

一次 Pure Proxy 流在任一时刻触发 ToP 告警后，`ever-alert` 计为误报，即使后续分数回落。

## 8. 当前可运行基线

准备以下四个独立方法标签：

1. `absolute`：当前 prefix 的绝对行为统计；
2. `causal_prefix`：只使用当前方向已经观察到的事件，不使用完整流统计；
3. `pairwise`：训练时加入 ToP/Pure 配对排序，推理时只输入单流；
4. `quality_separated`：质量字段独立记录，不并入主要证据分数。

方法之间先独立比较，不能预先组合成一个最终模型。

## 9. 阶段门槛

### 重抓前门槛

- schema、manifest 和标签映射固定；
- 方向隔离和因果 prefix 测试通过；
- 合成事件回放测试通过；
- 采集前 QA 能检查版本、endpoint、连接映射、失败保留和 split；
- 基线能够读取新 manifest 和事件目录；
- RQ2 状态接口和 RQ3 指标计算器可独立运行。

### 新数据到位后的门槛

- 新数据的正式划分冻结；
- RQ1 零样本 wrapper 留出完成；
- 同传输层和跨传输层结果分开报告；
- FPR 同时报告 FP 数、负样本数、点估计、95% 区间和 wrapper-specific 结果。

RQ1 通过后才进入 RQ2/RQ3 的最终算法研究。

## 10. 空结果表

正式新数据到位后，只填写以下表格。当前阶段不填入旧 Vast 数字。

### RQ1 主表

| protocol | direction | budget | test wrapper | method | target FPR | FP/N | empirical FPR | FPR 95% CI | TP/P | recall | AUROC | AUPRC | status |
|---|---|---:|---|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| TBD | TBD | TBD | TBD | TBD | 0.01 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### RQ2 前缀证据表

| method | direction | prefix events | reached rate | median evidence | uncertainty summary | capture integrity failures | order mode |
|---|---|---:|---:|---:|---|---:|---|
| TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### RQ3 流级序贯表

| method | protocol | terminal FPR | ever-alert FPR | unresolved rate | positive ever-alert recall | median decision events | median bytes | median time | FPR 95% CI |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### 数据质量表

| dataset_id | subset | candidate flows | valid_flow | task_only | ambiguous | multiplexed | event count | UDP/QUIC coverage | split status |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| TBD | D1 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
