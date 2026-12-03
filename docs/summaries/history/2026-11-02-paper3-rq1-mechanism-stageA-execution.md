---
type: experiment-report
status: stage1-mechanism-and-stageA-complete
created: "2026-11-02"
updated: "2026-11-02"
title: "Paper#3 RQ1 机制诊断与 Stage A 因果 GRU 执行报告"
scope: "Baseline mechanism diagnostics, per-flow prediction records, and causal GRU Stage A"
remote_root: "das@192.168.34.15:/mnt/data/zcx/paper3"
---

# Paper#3 RQ1 机制诊断与 Stage A 执行报告

## 1. 已完成内容

### 机制诊断

基于正式 RQ1 baseline 的 816 行结果，完成：

- wrapper、transport、direction、budget、method 分层汇总；
- FPR/Recall 同时分析；
- prefix-to-full trajectory；
- `absolute`、`causal_prefix`、`pairwise`、`quality_separated` 方法差异；
- 网站、服务器、condition 和测试 wrapper 错误聚集；
- 4,335,408 条逐流预测记录。

### Stage A

完成 12 个 causal GRU 模型：6 个 held-out wrapper × 2 个单向方向。

- hidden size：64；
- 8 epochs；
- GPU：CUDA；
- 每条流每个 epoch 采样一个 prefix；
- 没有把长流的全部 prefix 当成独立训练样本；
- 输出每流、每 wrapper、每方向、每预算的预测记录。

## 2. 机制诊断结果

### 主要失败模式

当前结果支持两个优先机制问题：

1. **跨传输/跨承载的分数尺度明显漂移**。TCP wrapper 和 Hysteria2 UDP 的严格跨传输留出结果差异很大；Hysteria2 的跨 wrapper 结果通常表现为极低 FPR 但 Recall 很低，而 AnyTLS、VLESS、Trojan、VMess 在部分跨传输或 full 工作点出现高 FPR 尾部。
2. **完整前缀并不稳定地改善误报**。AnyTLS 上行的 wrapper LOO 平均 FPR 从早期预算逐渐升高，full 工作点达到约 0.51；这说明完整流统计可能引入承载特有尺度，而不是持续增加可迁移证据。

这两个现象将 Stage B 的候选问题收敛为：**跨承载条件下，如何保持单向证据的可比性并控制承载特有的高分尾部。**

### 方法差异

在现有 baseline 上，平均方法差异为：

- `causal_prefix` 相对 `absolute`：平均 FPR 下降约 0.0078，Recall 下降约 0.0711；
- `pairwise` 相对 `absolute`：平均 FPR 上升约 0.0035，Recall 下降约 0.0157；
- `quality_separated` 相对 `absolute`：平均 FPR 下降约 0.0140，Recall 下降约 0.1920，同时有大量前缀被质量 gate 判为不可用。

因此，不能把 `quality_separated` 的误报下降直接解释为判别证据变好；coverage 和 unresolved 必须同时报告。Pairwise 也没有显示出足以成为主机制的稳定收益。

### 错误聚集

逐流记录显示，错误并非均匀分布。高误报簇集中出现在部分网站和采集条件组合，尤其是严格跨传输留出中的 Pure 流。后续 Stage B 需要把网站、服务器和采集窗口作为分组诊断维度，不能只使用 wrapper 总体平均。

## 3. Stage A 结果

Stage A 是统一 causal GRU 强基线，不作为最终算法创新。

完整流 wrapper LOO 的代表性结果：

| test wrapper | up FPR | up Recall | down FPR | down Recall |
|---|---:|---:|---:|---:|
| AnyTLS | 0.1288 | 0.9954 | 0.0556 | 0.7836 |
| Hysteria2 | 0.9744 | 0.9346 | 0.5420 | 0.6776 |
| SS | 0.0004 | 1.0000 | 0.0000 | 0.9945 |
| Trojan | 0.0019 | 1.0000 | 0.0425 | 0.9872 |
| VLESS | 0.0000 | 1.0000 | 0.0000 | 0.9194 |
| VMess | 0.0000 | 0.9854 | 0.0000 | 0.9051 |

Stage A 复现并强化了 baseline 的主要现象：Hysteria2 和 AnyTLS 是最明显的跨承载/跨 wrapper 失败对象，普通因果 GRU 没有消除这种漂移。

## 4. 输出位置

远程机制诊断：

```text
/mnt/data/zcx/paper3/data/results/rq1-mechanism-001/
├── group_summary.csv
├── method_deltas.csv
├── prefix_trajectory.csv
├── diagnostic_summary.json
└── prediction_records/
    ├── prediction_group_summary.csv
    ├── prediction_error_clusters.csv
    └── prediction_diagnostic_summary.json
```

远程 Stage A：

```text
/mnt/data/zcx/paper3/data/results/stageA-gru-001/
├── stageA_metrics.csv
├── stageA_predictions.jsonl.gz
├── stageA_summary.json
└── checkpoints/
```

本地执行代码：

- `code-results/code/history/single-flow-prototypes/analysis/diagnose_rq1_baseline.py`
- `code-results/code/history/single-flow-prototypes/analysis/diagnose_prediction_records.py`
- `code-results/code/history/single-flow-prototypes/models/stageA_causal_gru.py`

## 5. Stage B 进入条件

Stage B 现在可以围绕一个明确问题开始：

> 如何学习跨 wrapper/transport 仍具有可比判别意义的单向 ToP 证据，并降低承载特有的分数尺度漂移？

第一版创新目标必须与普通 GRU 的失败机制直接对应，并通过以下消融验证：

1. 普通 causal GRU + BCE；
2. 加入跨承载证据稳定性目标；
3. 去掉证据稳定性目标；
4. 去掉逐事件状态更新或改为最终 pooling。

当前不增加新 wrapper、新数据或新的模型家族，也不把递推公式本身当作创新。
