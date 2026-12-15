---
type: implementation-report
status: development-infrastructure-validated
created: "2026-10-30"
updated: "2026-10-30"
title: "第三篇重抓前基础设施执行报告"
scope: "Data contract, causal prefix replay, baselines, RQ2/RQ3 interfaces, and QA"
---

# 第三篇重抓前基础设施执行报告

## 当前结论

重抓前的通用工程接口已经完成并通过合成数据验证。新数据到位后，可以通过更换 manifest 和事件目录重新运行，不需要为旧流量保留一套正式实验路径。

当前 Vast 没有被写入正式结果，也没有形成旧数据与新数据的比较任务。

## 已完成内容

### 数据契约

[统一数据契约](../../../code-results/code/evaluation/paper3_precapture_contract.py) 已将事件、元数据和标签拆开处理，并支持旧 manifest 的开发诊断读取。

已加入：

- `event_id`、`pcap_id`、`sensor_id`、`capture_block_id`、`outer_connection_id`、`event_index`；
- `timestamp_source`、`capture_quality_status`、`mapping_confidence`；
- 复用连接允许一对多映射，不默认假设 task、session 和 outer connection 一一对应；
- pair split 完整性检查；
- 正式确认要求 `flow_label_status=valid_flow`。

### 单向事件回放

[事件回放器](../../../code-results/code/evaluation/paper3_event_replay.py) 已实现：

- 上行、下行和双向三种视图；
- `packet_direction` 与 `strict_behavior` 两种观测视图接口；
- 预算只按选定方向计数；
- 当前方向独立统计 FIN/RST；
- `capture_order_replay` 与 `arrival_order` 分离；
- 短流的 `budget_reached=false`；
- 时间戳异常、事件解析错误和终止未知状态保留。

### RQ1 基线和校准接口

[基线运行器](../../../code-results/code/evaluation/paper3_precapture_baseline.py) 已拆分：

```text
fit(train)
select(validation)
freeze_model()
calibrate(calibration, target_fpr)
evaluate(confirmation)
```

支持的方法标签为：

- `absolute`；
- `causal_prefix`；
- `pairwise`；
- `quality_separated`。

支持的协议包括：

- wrapper leave-one-out；
- 同传输层 wrapper leave-out；
- 跨传输层 wrapper leave-out；
- website holdout；
- server holdout。

目标 wrapper 只进入 confirmation，不参与模型选择和阈值校准。

### RQ2/RQ3 通用接口

[序贯指标计算器](../../../code-results/code/evaluation/paper3_sequential_metrics.py) 已实现：

- Prefix FPR；
- Terminal FPR；
- Ever-alert FPR；
- Unresolved Rate；
- 首次决策的事件数、字节数和时间成本；
- FP 数、负样本数和 Wilson 95% 区间。

RQ2 当前只实现状态回放接口，RQ3 当前只实现指标计算器，最终算法和停止规则仍等待新数据上的 RQ1 关口。

### 采集前 QA

[采集 QA](../../../code-results/code/evaluation/paper3_capture_qa.py) 已检查：

- manifest 字段和标签状态；
- pair 和 split 完整性；
- 事件与 manifest 的关联；
- D1 中 multiplexed outer connection 的单独标记；
- 事件方向、长度和时间字段；
- formal confirmation 是否具备 `valid_flow` 条件；
- Event/Metadata/Label 三张逻辑表的字段边界。

## 验证

执行：

```text
python3 -m py_compile paper3_precapture_contract.py paper3_event_replay.py paper3_sequential_metrics.py paper3_capture_qa.py paper3_precapture_baseline.py test_paper3_precapture.py
python3 -m unittest -v test_paper3_precapture.py
```

结果：4 个测试通过，0 个失败。

测试覆盖方向隔离、prefix 预算、终止状态、显式事件顺序、不可撤销的 Ever-alert FPR、manifest QA 和基线 smoke run。

## 尚未进入本轮实现的内容

- 新数据上的正式实验；
- 最终神经网络结构；
- 目标 wrapper 无监督适配；
- RQ2 最终乱序证据算法；
- RQ3 最终序贯停止规则；
- 正式论文结果数字和跨 wrapper 结论。

## 依据

- [重抓前方法与评测规格](../../ideas/history/2026-10-30-third-paper-precapture-method-and-evaluation-specification.md)
- [正式流量采集执行指南](2026-10-28-paper3-traffic-capture-execution-guide.md)
- [RQ1 条件证据规格](../../ideas/history/2026-10-27-third-paper-rq1-conditional-evidence-specification.md)
