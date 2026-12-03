# 统一测试总体与逐事件时间证据报告

## 结果状态

本报告使用逐事件快照实现：每个预算只读取该事件前缀；短流使用最后可观察前缀并标记 `budget_unreached`。首轮 `paper3-unified-cohort-prefix-001/002` 误用了完整流最终统计，已保留但不作为证据。

## 固定总体和覆盖率

- pair-balanced 固定流：99,710 条；ToP/Pure 各 49,855 条。
- 每个 candidate ID 贯穿 16、32、64、128、256 和 full。
- Trojan 覆盖率：16 为 67.6%，32 为 6.8%，64 为 4.4%，128 为 3.6%，256 为 2.4%，full 为 100%。

## Trojan 下行的 all-cohort / reachable-cohort 分离

| 预算 | 覆盖率 | all Recall@1% | all FPR@1% | reachable Recall@1% | reachable FPR@1% | oracle reachable Recall@1% |
|---|---:|---:|---:|---:|---:|---:|
| 16 | 67.6% | 0.269 | 0.885 | 0.759 | 0.887 | 0.692 |
| 32 | 6.8% | 0.073 | 0.000 | 0.540 | 0.000 | 0.814 |
| 64 | 4.4% | 0.024 | 0.000 | 0.271 | 0.000 | 0.950 |
| 128 | 3.6% | 0.013 | 0.000 | 0.180 | 0.000 | 0.960 |
| 256 | 2.4% | 0.007 | 0.000 | 0.154 | 0.000 | 0.933 |
| full | 100% | 0.096 | 0.0001 | 0.096 | 0.0001 | 0.753 |

这组结果不能简化成“后续事件使证据变差”：

- reachable-cohort 的 oracle Recall 从 16 到 128 events 总体提高；
- all-cohort Recall 同时下降，主要由未达到预算的短流增多造成；
- 16 events 的迁移阈值 FPR 仍然很高，说明阈值迁移和短流覆盖同时影响在线结果。
- 全量 FIN/RST 审计显示 19.6% candidate stream 没有观察到 FIN/RST，不能把这些流视为正常结束；在线评估还必须区分 `termination_unknown`、`budget_unreached` 和 `evidence_insufficient`。

## 分数轨迹

当前轨迹使用逐事件快照和固定 cohort，但评分器仍是诊断性线性评分器。轨迹用于记录首次跨阈值、状态变化和未决状态，不作为最终在线算法性能。

在 Trojan 下行中，ToP 流的状态变化率约为 34.3%，Pure Proxy 约为 99.9%；这反映当前迁移阈值在短流和不同预算上不稳定，不能直接解释为真实 Tor 证据反转。后续必须把阈值尺度、预算覆盖和流终止状态分开。

## 当前判定

1. 不同预算已经使用统一流总体。
2. 短流已经保留，不再作为简单 `insufficient_split` 丢弃。
3. 证据质量和可达到预算必须同时报告。
4. 仍缺少正常终止与观测截断的可靠区分，因此目前不能把短流最后事件自动当作正常结束。
5. 受控采集仍是必要工作：当前远程环境没有找到可复用的 per-capture 配置、连接日志或双侧采集脚本。

## 来源

- 固定总体：[unified_flow_cohort.csv](./unified_flow_cohort.csv)
- 逐事件指标：[unified_cohort_metrics.csv](./unified_cohort_metrics.csv)
- 分数轨迹：[unified_score_trajectories.csv](./unified_score_trajectories.csv)
- 汇总：[unified_cohort_summary.json](./unified_cohort_summary.json)
- 受控观测规格：[controlled observation specification](../../../../docs/ideas/history/2026-10-27-third-paper-controlled-observation-capture-spec.md)
