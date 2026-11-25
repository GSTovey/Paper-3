# 阶段一单向可辨识性基线结果

## 协议

- 数据：Vast user-confirmed operational-scope candidate flow manifest 与完整 capture-order event sidecar。
- 选择：每个 `pair_key × condition` 用稳定候选 ID 选 1 条流，ToP/Pure 各 49,855 条，共 99,710 条。
- 训练与测试：每次完全留出一个 wrapper；训练/校准在网站组内划分。
- 输入：客户端上行、代理服务器下行、双向参考。
- 模型：简单统计特征 + 标准化逻辑回归。
- 阈值：只在校准负类上选择固定 FPR 工作点，再在留出 wrapper 上评估。

## 结果

表中每项为 `AUROC / Recall@1% FPR / Recall@0.1% FPR`。

| 留出 wrapper | 上行 | 下行 | 双向参考 |
|---|---|---|---|
| AnyTLS | 0.9911 / 0.9300 / 0.9293 | 0.9488 / 0.7385 / 0.1692 | 0.9905 / 0.9226 / 0.1364 |
| Hysteria2 | 0.9994 / 0.9134 / 0.9005 | 0.9583 / 0.4617 / 0.1072 | 0.9866 / 0.8194 / 0.1072 |
| Mieru | 0.9753 / 0.9097 / 0.8895 | 0.8962 / 0.4957 / 0.1291 | 0.9637 / 0.8818 / 0.1211 |
| Trojan | 0.6811 / 0.7207 / 0.7207 | 0.8740 / 0.4682 / 0.1728 | 0.8850 / 0.5883 / 0.2159 |
| VLESS | 0.9993 / 0.9407 / 0.9134 | 0.9755 / 0.6925 / 0.0948 | 0.9743 / 0.8203 / 0.0915 |
| Shadowsocks | 不足以形成独立训练/测试两类 | 不足以形成独立训练/测试两类 | 不足以形成独立训练/测试两类 |

## 第一阶段解释

这轮结果支持一个有限的可行性判断：在当前采集点的客户端到本地代理 TCP 观测上，上行单向统计在 AnyTLS、Hysteria2、Mieru 和 VLESS 的 wrapper 留出条件下保留了较强的 ToP/Pure 判别信号；下行总体较弱。Trojan 是明显困难 wrapper，上行 AUROC 降至 0.6811，说明跨 wrapper 迁移不能由平均性能代表。

这轮结果还不能回答在线检测问题，也不能证明独立 flow 低 FPR。标签是 operational-scope 条件标签，统计单位是每对选出的候选流，事件顺序是 capture order。它只说明 RQ1 值得继续做，并把 Trojan、方向差异和候选流标签纯度列为下一轮机制分析重点。

后续 RQ1 机制审计进一步检查了留出 wrapper 上的经验 FPR。部分名义 Recall 工作点没有满足对应 FPR 约束，例如 Trojan 上行的名义 Recall 为 0.721，但经验 FPR 约为 0.999。因此本表中的 Recall 必须与机制审计中的经验 FPR 联合解释；固定 FPR 可迁移性仍是未通过的设计关口。

## 来源与哈希

- 远程主机：`das@192.168.34.15`
- 远程结果：`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/paper3_stage1_single_direction_baseline_all_wrappers_001/baseline_results.json`
- 结果 SHA-256：`60e379197bdf84a8a23df5e9b04b67c482fe49ad14df738270678ae742e52706`
- 基线脚本 SHA-256：`bc0830620e165e22c46490524289c026047513193868fb0f26e9806598945d63`
- 本地原始结果副本：[baseline_results.json](./paper3-stage1-single-direction-baseline-all-wrappers-results.json)

