---
type: experiment-report
status: formal-rq1-baseline-complete
created: "2026-11-02"
updated: "2026-11-02"
title: "Paper#3 正式 RQ1 基线执行报告"
scope: "Target-outer ToP/Pure single-direction baseline under capture-order replay"
remote_source: "das@192.168.34.15:/mnt/data/zcx/dataset_2610"
remote_output: "das@192.168.34.15:/mnt/data/zcx/paper3/data/results/rq1-baseline-002"
---

# Paper#3 正式 RQ1 基线执行报告

## 1. 执行状态

RQ1 正式基线已完成。结果状态标记为 `formal_rq1_baseline`，没有消耗独立最终算法确认集。

执行配置已冻结：

- 输入：`target_outer`；
- 条件：`pure` / `top`；
- payload：逐包 PCAP 精确对齐；
- direction：`up`、`down`；
- budgets：16、32、64、128、256、full；
- methods：`absolute`、`causal_prefix`、`pairwise`、`quality_separated`；
- protocols：`wrapper_loo`、`same_transport_wrapper_loo`、`cross_transport_wrapper_loo`；
- target FPR：0.01；
- order mode：`capture_order_replay`；
- seed：42。

## 2. 实施前审计结果

### 标签与连接角色

- `flow_role_source=allowed_endpoint`；
- `condition_label_source=task_manifest+route_config`；
- `connection_mapping_source=flow_key+allowed_endpoint`；
- 31,845 条 target-outer flow 全部通过标签和 payload 对齐检查；
- ToP/Pure 条件不是由 allowed endpoint 单独推断，而是由采集任务 condition、节点/runtime 配置和 endpoint 映射共同记录。

### Pair 键审计

使用 `rq1|wrapper|domain|index` 作为复合键后：

| 项目 | 数量 |
|---|---:|
| RQ1 flow | 31,845 |
| 复合键 | 30,705 |
| ToP/Pure 双侧键 | 1,140 |
| 单侧键 | 29,565 |
| 同条件重复键 | 0 |
| 键超过两条记录 | 0 |

因此，缺失一侧的 pair 被显式标记为 `single_side`，没有静默补齐或伪造配对。

### Payload 对齐

| 项目 | 数量 |
|---|---:|
| Darkflow flow | 140,848 |
| 精确对齐 flow | 140,846 |
| 歧义 flow | 2 |
| 精确对齐事件 | 18,483,835 |

2 条歧义 flow 都是 `parallel_wrapper` 的单包 RST 流，不属于 RQ1 的 `target_outer` 主集。RQ1 主集因此 100% 通过逐包 payload 对齐。

### 协议支持矩阵

- `same_transport_wrapper_loo`：AnyTLS、SS、Trojan、VLESS、VMess 可运行；Hysteria2 没有其他 UDP wrapper，标记为 `not_applicable`。
- `cross_transport_wrapper_loo`：六个 wrapper 均有可用的另一传输训练集；Hysteria2 的训练集为 TCP wrapper，TCP wrapper 的严格跨传输训练集为 Hysteria2。

## 3. 运行结果规模

| 项目 | 数量 |
|---|---:|
| 结果行 | 816 |
| wrapper LOO 结果 | 288 |
| same-transport LOO 结果 | 240 |
| cross-transport LOO 结果 | 288 |
| direction | up / down 各 408 |
| method | 每种 204 行 |

`same_transport_wrapper_loo:Hysteria2` 没有生成数字，按支持矩阵标记为不适用。

经验 FPR 在全部已运行工作点的范围为 **0–0.995**，Recall 范围为 **0–1.0**。这批结果用于冻结协议后的基线比较和机制分析，不能压缩成单一总体性能数字。

## 4. 四种方法的实现边界

- `absolute`：使用完整当前前缀统计特征；
- `causal_prefix`：只使用当前已观察事件的计数、长度、payload、IAT 和时间跨度特征；
- `pairwise`：训练阶段使用 pairwise 排序目标，推理阶段仍只输入单流；
- `quality_separated`：分类模型不把质量字段作为输入；质量状态通过独立 gate 影响是否允许告警。

`quality_separated` 本轮共标记 423,249 个低质量/未达到预算的测试前缀为质量无效状态，未把这些字段直接当作 ToP/Pure 分类特征。

## 5. 输出位置

远程结果：

```text
/mnt/data/zcx/paper3/data/results/rq1-baseline-002/
├── baseline_metrics.csv
└── baseline_summary.json
```

正式 RQ1 输入：

```text
/mnt/data/zcx/paper3/data/manifests/rq1_target_outer/
├── rq1_target_outer_manifest.csv
├── rq1_pair_audit.json
├── rq1_support_matrix.json
├── rq1_input_summary.json
└── events/
```

## 6. 当前结论边界

这轮已完成正式 RQ1 baseline execution，保留了 ToP/Pure 单侧 pair、wrapper 留出、传输留出和 capture-order 约束。结果下一步应按 wrapper、direction、budget、method 和 protocol 分层分析；不应把 `formal_rq1_baseline` 结果写成最终算法确认或 arrival-order 在线性能。
