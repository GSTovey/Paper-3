---
type: paper3-workstream-handoff
workstream: WS5
created: "2026-11-12"
status: completed_m0_family_evaluation
remote_root: "/mnt/data/zcx/paper3"
permitted_use: family-generalization-preparation
---

# WS5 承载族泛化交接

## 目标

从 `client_outer` 的逐连接实际证据推导 `observable_family`，执行族内留一泛化，并对未见族输出未决。

## 已完成

- `/mnt/data/zcx/paper3/code/evaluation/prepare_family_generalization.py` 已实现 family 推导和留一折分。
- 已知族为 `tcp_opaque`、`tcp_tls_visible`、`udp_quic_visible`；依据实际 transport、该连接 TLS ClientHello 和 QUIC 长头证据推导。
- `unknown`/`unsupported` 标记为 undecided，排除训练和 scored output；不使用配置名替代观测证据。
- 准备输出位于 `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws5-family-physical`。
- family fold 测试和 `py_compile` 已通过；没有训练 WS4 方法，也未打开 S0/S1。

## 限制

当前输出是折分与协议准备，不是正式 family LOO 训练结果。未见族只能输出未决，不能补成负类或强行归入已知族。

## 下一接手动作

M0 家族分层入口为 `/mnt/data/zcx/paper3/code/evaluation/report_m0_supplement.py`。它读取 M0 的逐流预测和训练/校准划分，区分已见族内新承载、训练未见但校准已见族、严格未见族。对应结果保存在 M0 结果根目录的 `ws5_family/`。

严格留一族入口为 `/mnt/data/zcx/paper3/code/evaluation/run_ws5_m0_strict_family.py`。训练与校准共同排除目标 observable_family，并沿用 M0 的三类神经基线、统计 LR、容量网格、种子和站点折。运行结果位于 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112/ws5_strict_family/`。

严格未见族的部署输出为未决，门控之前的分数指标作为诊断结果单列。该阶段对当前 M0 有效输入中实际出现的三类族执行，最后按覆盖率、原始 Recall/FPR 与未决比例交接。

## M0 接续完成结果

已完成 M0 的全部 100 个上下文的族支持标记。10 个上下文的目标族在训练和校准侧均未出现。分层结果单列 seen_family_new_carrier 和 strict_unseen_family，机器结果保存于 [族分层 summary.json](../../../code-results/results/main-experiments/paper3-m0-20261112/ws5_family/summary.json)。

严格族留出已完成 30/30 个上下文，包含 810 个神经配置、30 个统计 LR 和 300 行所选模型指标。每个族、方向和站点折独立在校准侧选择容量，训练和校准共同排除目标族。三个族为 tcp_opaque、tcp_tls_visible、udp_quic_visible。

以下为 BCE 门控之前的诊断分数，先汇总站点折，再平均种子。

| 留出族 | 方向 | 原始 Recall | 原始 FPR |
|---|---|---:|---:|
| tcp_opaque | up | 57.76% | 0.00% |
| tcp_opaque | down | 54.43% | 0.03% |
| tcp_tls_visible | up | 36.98% | 1.70% |
| tcp_tls_visible | down | 45.92% | 0.64% |
| udp_quic_visible | up | 56.42% | 8.23% |
| udp_quic_visible | down | 90.06% | 3.11% |

严格未见族门控输出均为未决，已决定覆盖率为 0。完整方法结果和逐种子整数计数见 [严格族留出 summary.json](../../../code-results/results/main-experiments/paper3-m0-20261112/ws5_strict_family/summary.json)。后续由用户结合这些结果决定方法设计。

