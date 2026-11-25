# RQ1 最小条件证据学习比较结果

## 方法

三种方法使用相同的 pair-balanced 流、wrapper 留出划分、网站组校准、事件前缀和 2,000 步线性优化：

1. `absolute`：单向统计特征的线性 ToP/Pure 分类。
2. `pairwise`：在同一线性单流评分器上加入 ToP/Pure 配对排序损失；配对对端只在训练损失中使用。
3. `quality_state`：在证据特征之外加入 payload 比例、字节覆盖率、字节速率和事件速率四个观测质量特征。

三种方法的推理都只读取一条单向流，未使用未来事件、完整流统计或配对对端。

## Full 前缀结果

### 上行

| 方法 | Trojan AUROC | Trojan Recall@1% | Trojan 经验 FPR | FPR 是否有效 | Hysteria2 Recall@1% | VLESS Recall@1% |
|---|---:|---:|---:|---|---:|---:|
| absolute | 0.672 | 0.745 | 0.999 | 否 | 0.912 | 0.939 |
| pairwise | 0.674 | 0.727 | 0.999 | 否 | 0.912 | 0.939 |
| quality_state | 0.871 | 0.595 | 0.020 | 否 | 0.895 | 0.909 |

### 下行

| 方法 | Trojan AUROC | Trojan Recall@1% | Trojan 经验 FPR | FPR 是否有效 | 有效 wrapper 数量 |
|---|---:|---:|---:|---|---:|
| absolute | 0.855 | 0.093 | 0.0001 | 是 | 3/5 |
| pairwise | 0.854 | 0.099 | 0.0001 | 是 | 4/5 |
| quality_state | 0.927 | 0.090 | 0.0001 | 是 | 3/5 |

## 机制解释

- 配对排序损失没有修复 Trojan 上行的跨 wrapper 校准失效；它只让 Trojan 下行的 Recall 从 0.093 提升到 0.099，并把下行经验 FPR 有效 wrapper 数量从 3/5 提高到 4/5。
- 质量状态使 Trojan 上行 AUROC 从 0.672 提升到 0.871，经验 FPR 从 0.999 降到 0.020，但仍没有达到 1% 约束；同时质量特征的 wrapper 探针宏 F1 上升到 0.319–0.292，说明质量状态包含更强的承载信息。
- 因此，当前瓶颈是 wrapper 条件下的分数校准和证据幅度迁移，不是简单增加一个配对损失或观测质量特征就能解决的问题。

## 关口判定

本轮**未通过**进入 RQ2/RQ3 的条件：

- 配对监督没有在困难 Trojan 上行保持有效经验 FPR；
- 质量状态虽然改善了排序，但仍不能保证经验 FPR；
- 训练/推理接口满足单流约束，但 wrapper 迁移校准仍不稳定。

第三篇当前应收敛为：**单向 ToP/Pure 证据的稳定性、校准失效和可迁移边界测量**。下一轮优先研究保守的跨 wrapper 校准和证据幅度归一化，暂不设计在线停止规则或更复杂网络。

## 成本

- absolute / pairwise：11 个统计输入特征；
- quality_state：15 个输入特征，其中 4 个质量特征；
- 三种方法都不保存配对对端状态，推理状态成本按单流计算。

## 来源

- 原始比较结果：[minimal_comparison_metrics.csv](./minimal_comparison_metrics.csv)
- 元数据探针：[metadata_probe_metrics.csv](./metadata_probe_metrics.csv)
- 状态成本：[method_state_cost.csv](./method_state_cost.csv)
- 运行摘要：[minimal_comparison_summary.json](./minimal_comparison_summary.json)
- 远程结果目录：`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/paper3_rq1_minimal_comparison_002/`
