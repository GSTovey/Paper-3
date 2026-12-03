# 机制发现关口：Trojan oracle/迁移阈值与时间证据

## 一、观测对象判定

当前 Vast 只能确认以下观测层：

- PCAP 记录客户端到本地代理 endpoint 的 TCP 流；
- Hysteria2 的远端 QUIC/UDP 不在当前采集点；
- 没有 per-capture 配置映射和连接日志；
- Trojan ToP/Pure 候选流数量严重不对称。

因此，当前数据继续作为 **user-confirmed operational-scope conditional observation layer** 使用，不能升级为独立 valid-flow 数据集。

## 二、Trojan oracle 与迁移阈值

oracle 阈值只用于机制诊断，不属于正式泛化性能。

| 方向 | 前缀 | AUROC | 迁移 Recall@1% | 迁移经验 FPR | oracle Recall@1% | 诊断 |
|---|---|---:|---:|---:|---:|---|
| 上行 | 16 events | 0.832 | 0.999 | 1.000 | 0.533 | 早期尾部信息不足，且阈值尺度失效 |
| 上行 | full | 0.672 | 0.745 | 0.999 | 0.600 | 低 FPR 排序能力不足与尺度失效并存 |
| 下行 | 16 events | 0.921 | 0.986 | 1.000 | 0.881 | 早期信息存在，但迁移阈值完全失效 |
| 下行 | full | 0.855 | 0.093 | 0.0001 | 0.779 | 分数尺度迁移失效占主导 |

当前三类失败的初步判定：

- **Trojan 上行：A+B 混合。** full 的 oracle 低 FPR Recall 只有 0.600，说明尾部判别信息有限；同时迁移 FPR 接近 1，说明尺度也不稳定。
- **Trojan 下行：B 为主。** oracle Recall 0.779，但迁移 Recall 0.093，说明目标 wrapper 内仍有较强排序能力，源 wrapper 阈值不能直接迁移。
- **时间过程：C 已出现证据。** 下行后续事件会改变既有判断，不能把证据视为单调累加。

## 三、分数轨迹先导

使用固定的单流绝对评分器和 capture-order 前缀，只做轨迹诊断：

| 方向 | 标签 | 有阈值状态反转的比例 | 平均反转次数 | full 最终跨阈值比例 |
|---|---|---:|---:|---:|
| 上行 | Pure Proxy | 2.0% | 0.05 | 0.0% |
| 上行 | ToP | 0.1% | 0.001 | 99.9% |
| 下行 | Pure Proxy | 5.4% | 0.07 | 4.9% |
| 下行 | ToP | 89.4% | 1.69 | 38.3% |

这说明下行的时间证据不是简单的累加分数；ToP 下行流在多个前缀之间频繁跨越迁移阈值。RQ2/RQ3 先导因此有继续价值，但当前结果仍不是停止算法性能结论。

## 四、机制发现关口

| 机制 | 当前判定 | 依据 |
|---|---|---|
| 单向信息完全不存在 | 未支持 | Trojan 下行 oracle 工作点仍有较强 Recall |
| 分数尺度跨 wrapper 失效 | 已确认 | Trojan 下行 oracle 与迁移阈值差异大 |
| 时间过程提供额外信息 | 初步支持 | 下行 ToP 分数反转率 89.4% |
| 当前目标流语义已闭合 | 未通过 | 无连接日志，Trojan 候选流严重失衡 |

## 五、当前决策

保留 RQ1、RQ2、RQ3，不降级研究问题。下一阶段并行推进：

1. 受控补充采集规格，确认观察位置和目标流语义；
2. 跨 wrapper 的保守证据尺度分析；
3. 小规模时间证据和未决状态先导。

暂不设计最终校准算法、在线停止规则或复杂网络结构。

## 来源

- [oracle/迁移阈值原始结果](./oracle_transfer_metrics.csv)
- [Trojan 分数轨迹](./trojan_score_trajectories.csv)
- [轨迹汇总](./trajectory_summary.csv)
- [观测层审计](../../history/paper3-stage1-transport-audit-001/transport-audit-result-20261027.md)
