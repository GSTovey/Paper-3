# 统一测试总体与时间证据先导结果

## 1. 统一总体

本轮固定 pair-balanced cohort：99,710 条 candidate flow，ToP/Pure 各 49,855。每条 `candidate_id` 在 16、32、64、128、256 和 full 六个预算中保持不变。

短流不再删除，而是使用其最后可观察前缀并标记 `budget_unreached`。结果同时报告：

- `all_cohort`：所有固定流都保留，未达到预算的流记为未决；
- `reachable_cohort`：只分析达到预算的流，作为条件性能。

## 2. 前缀覆盖率

| wrapper | 16 | 32 | 64 | 128 | 256 | full |
|---|---:|---:|---:|---:|---:|---:|
| Trojan | 67.6% | 6.8% | 4.4% | 3.6% | 2.4% | 100% |
| Hysteria2 | 86.3% | 47.8% | 28.5% | 21.7% | 13.7% | 100% |
| VLESS | 87.8% | 49.0% | 29.6% | 23.2% | 15.3% | 100% |
| AnyTLS | 79.3% | 42.7% | 25.9% | 20.0% | 11.6% | 100% |
| Mieru | 71.4% | 40.7% | 23.8% | 18.4% | 10.7% | 100% |

这确认了原先 Trojan 16 events 和 full 实验之间的样本群体差异。Trojan 的 32–256 events 不是“模型无法评估”，而是固定总体中只有很少流达到这些预算；因此主要结果应使用 all-cohort 的覆盖率和未决率解释。

## 3. Trojan 下行 all-cohort 结果

使用同一个 prefix-aware 线性评分器和源 wrapper 校准阈值：

| 预算 | 覆盖率 | all-cohort Recall@1% | all-cohort FPR@1% | 未决率 |
|---|---:|---:|---:|---:|
| 16 | 67.6% | 3.9% | 0.0% | 32.4% |
| 32 | 6.8% | 3.1% | 0.0% | 93.2% |
| 64 | 4.4% | 1.9% | 0.0% | 95.6% |
| 128 | 3.6% | 1.6% | 0.0% | 96.4% |
| 256 | 2.4% | 0.7% | 0.0% | 97.6% |
| full | 100% | 8.8% | 0.01% | 0.0% |

这些数字不能解释为“后续事件让判别性能下降”。随着预算增加，进入可判断状态的流急剧减少，all-cohort Recall 主要反映短流未决比例。reachable-cohort 结果也只能回答“已经达到该预算的流”的条件问题。

## 4. 时间证据先导

当前轨迹使用固定 cohort，但评分器和迁移阈值仍是诊断级实现。它用于记录：

- 同一 candidate flow 的分数跨预算变化；
- 首次跨阈值预算；
- 状态反转次数；
- 是否达到全部预算。

轨迹结果不直接作为 RQ2/RQ3 的算法性能结论。尤其是短流没有达到后续预算，不能被解释为“后续证据使判断反转”。

## 5. 受控采集状态

在远程主机现有目录中没有找到可复用的 per-capture 配置、连接日志或受控采集脚本。受控观测规格已建立，但补充采集尚未执行。当前结果仍限定为客户端到本地代理入口的 capture-order conditional observation。

## 6. 当前判定

- 样本选择偏差已经被显式记录并从主估计量中移除；
- Trojan 32–256 events 的低覆盖率本身是数据可用性结果，不是完整前缀性能结论；
- RQ2/RQ3 仍可继续做机制先导，但必须使用固定 cohort、覆盖率和未决状态；
- 在受控外层观测数据到来前，不把当前客户端入口结果写成真实远端代理隧道算法结果。

## 来源

- 固定总体：[unified_flow_cohort.csv](./unified_flow_cohort.csv)
- 统一指标：[unified_cohort_metrics.csv](./unified_cohort_metrics.csv)
- 同流轨迹：[unified_score_trajectories.csv](./unified_score_trajectories.csv)
- 汇总：[unified_cohort_summary.json](./unified_cohort_summary.json)
- 受控采集规格：[controlled observation specification](../../../../docs/ideas/history/2026-10-27-third-paper-controlled-observation-capture-spec.md)
