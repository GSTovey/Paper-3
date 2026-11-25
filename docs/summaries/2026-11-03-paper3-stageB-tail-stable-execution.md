---
type: experiment-report
status: stageB-dev-seed42-complete
created: "2026-11-03"
updated: "2026-11-03"
title: "Paper#3 Stage B 尾部稳定证据学习执行报告"
scope: "B0-B3 tail objective development on core wrappers with AnyTLS/Hysteria2 boundary tests"
remote_output: "das@192.168.34.15:/mnt/data/zcx/paper3/data/results/stageB-tail-stable-002"
---

# Paper#3 Stage B 尾部稳定证据学习执行报告

## 1. 执行配置

- Backbone：Stage A causal GRU，hidden size 64；
- 核心 wrapper：Shadowsocks、Trojan、VLESS、VMess；
- 边界 wrapper：AnyTLS、Hysteria2；
- B0：GRU + BCE；
- B1：GRU + BCE + worst-case tail；
- B2：GRU + BCE + mean-tail；
- B3：GRU + BCE + causal prefix pooling；
- Tail loss：相同 prefix budget、原始 logit、`lambda=0.1`、`margin=0.2`；
- source calibration：目标 FPR 0.01；
- seed：42；
- prefix budgets：16、32、64、128、256、full。

B4 已按实施修正删除，没有把质量 gate 放入主消融。

## 2. 数值稳定性

Tail loss 的 batch-size 稳定性测试完成：

- batch size 64、128、256 均无 NaN；
- 分位数统计可计算；
- 结果保存在 `tail_stability.json`。

## 3. Full 结果

| Wrapper | B0 up FPR | B1 up FPR | B2 up FPR | B3 up FPR | B0 down FPR | B1 down FPR | B2 down FPR | B3 down FPR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| SS | 0.0000 | 0.0004 | 0.0000 | 0.0100 | 0.0048 | 0.0079 | 0.0092 | 0.0044 |
| Trojan | 0.1138 | 0.0968 | 0.1061 | 0.0055 | 0.0202 | 0.2902 | 0.3942 | 0.0507 |
| VLESS | 0.0078 | 0.0130 | 0.0068 | 0.0000 | 0.0000 | 0.0000 | 0.0010 | 0.0494 |
| VMess | 0.0002 | 0.0002 | 0.0002 | 0.0166 | 0.0518 | 0.0480 | 0.0228 | 0.1138 |
| AnyTLS | 0.9738 | 0.2224 | 0.7904 | 0.4354 | 0.0760 | 0.0798 | 0.0940 | 0.1124 |
| Hysteria2 | 1.0000 | 0.9960 | 0.9906 | 0.9938 | 0.9852 | 0.9994 | 0.9990 | 1.0000 |

所有 full 工作点 coverage 均为 1.0；本轮没有通过 unresolved 或质量 gate 制造 FPR 改善。

## 4. 结论

B1 对 AnyTLS 上行的高分负类尾部有明显改善，但对 Trojan 下行造成严重恶化；B2 没有显示 mean-tail 优于 worst-case tail；B3 的 pooling 改变也没有形成一致核心 wrapper 收益。

因此，当前尾部稳定目标**未通过 Stage B 主创新验收**。这不支持继续增加归一化模块、域对抗模块、质量模块或 wrapper 专用分支。

当前可保留的科学结论是：

> 跨承载 Pure 高分尾部确实是主要失败机制，但本轮固定 worst-case/mean-tail 目标不能在同一 GRU 和统一校准规则下稳定控制该尾部，同时保留核心 wrapper 的跨承载 Recall。

## 5. 输出位置

远程：

```text
/mnt/data/zcx/paper3/data/results/stageB-tail-stable-002/
├── B0/ B1/ B2/ B3/           # checkpoints 与逐流预测
├── stageB_metrics.csv
├── stageB_summary.json
└── tail_stability.json
```

Stage B 首轮 full 预算实现错误的旧结果保留在 `stageB-tail-stable-001`，不进入正式结论。

本轮结果是 seed 42 的开发结果，尚未进入独立确认集和多随机种子验证。
