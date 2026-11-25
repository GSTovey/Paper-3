# RQ1 机制分析与设计关口

## 结论

RQ1 的单向判别信号确实存在，但当前简单统计基线还没有通过“未知 wrapper 下固定 FPR 阈值可迁移”的完整关口。主要问题不是单纯的 AUROC 不足，而是校准阈值在留出 wrapper 上失效。

## 1. 固定 FPR 的经验有效性

以下是完整 capture-order、pair-balanced 候选流上的绝对特征基线。括号内为 `Recall@1% FPR / 测试集经验 FPR`。

| 留出 wrapper | 上行 | 下行 | 双向参考 |
|---|---|---|---|
| AnyTLS | 0.930 / 0.120 | 0.739 / 0.055 | 0.923 / 0.012 |
| Hysteria2 | 0.913 / 0.001 | 0.462 / 0.004 | 0.819 / 0.007 |
| Mieru | 0.910 / 0.269 | 0.496 / 0.009 | 0.882 / 0.024 |
| Trojan | 0.721 / 0.999 | 0.468 / 0.001 | 0.588 / 0.001 |
| VLESS | 0.941 / 0.000 | 0.693 / 0.005 | 0.820 / 0.007 |

因此，名义 Recall 不能脱离经验 FPR 单独报告。Trojan 上行的名义 Recall 为 0.721，但经验 FPR 接近 1；它不是通过固定误报约束的有效结果。Trojan 下行保留较弱但可校准的信号，说明困难 wrapper 不是完全不可辨识，但上行证据的跨 wrapper 校准明显失败。

## 2. 观测前缀不具有单调性

在 16、32、64、128、256 个 capture-order 事件前缀上，早期前缀有时出现很高的名义 Recall，但经验 FPR 会随 wrapper 变化而失控。Trojan 上行 16 事件前缀的经验 FPR 为 1.0，不能解释为早期检测成功。下行和双向输入在 Hysteria2 的 64–128 事件区间出现明显下降，随后又恢复。

当前证据不支持“观测越多，证据必然单调增强”的假设。RQ2 必须允许证据下降、质量变化和校准失效，不能只维护一个无约束累加分数。

## 3. 稳定特征与 Trojan 偏移

在排除样本不足的 Shadowsocks 后，上行中 `payload_mean`、`frame_bytes`、`iat_mean_ms` 和 `first_to_last_ms` 在五个 wrapper 上方向较稳定；`payload_std` 的 ToP/Pure 差异方向也一致，但 Trojan 的幅度明显不同。下行主要保留持续时间和平均 IAT 的方向稳定性，ToP/Pure 的包量和字节量差异较弱。

Trojan 的上行 `payload_bytes` 标准化差异接近 0，而其他 wrapper 约为 0.74–0.80；`payload_std` 的差异为 -2.31，也明显偏离其他 wrapper。这支持“承载条件改变证据幅度”这一解释，不能把 Trojan 失败归因于单向信息完全不存在。

## 4. wrapper 与候选流诊断

- wrapper-only 探针的宏 F1 为上行 0.256、下行 0.241、双向 0.263；六类 wrapper 的随机基线约为 0.167。流量中存在承载信息，但简单统计不能高精度恢复 wrapper，当前结果不支持“模型完全记住 wrapper”这一解释。
- Trojan ToP 候选流数量极不平衡：每对中位数 43 条、95 分位数 133 条、最大 264 条；Trojan Pure Proxy 中位数为 1 条。其他 wrapper 的中位数大多为 1–2 条。
- 因此 pair-balanced 选择是必要的诊断单位。使用全部候选流时，Trojan 测试集变为 461,195 条 ToP 对 10,008 条 Pure，1% 工作点的经验 FPR 为上行 0.795、下行 0.355、双向 0.426，不能用于正式结论。

## 5. 配对监督的诊断含义

把每对 ToP/Pure 流先做 pair-centered 变换后，Trojan 上行 AUROC 从 0.681 提升到 0.841，1% 工作点 Recall 从 0.721 提升到 0.925。这个变换在推理时需要同时看到配对样本，因此不是可部署检测器；它只说明配对关系可能能消除一部分 wrapper 绝对形状偏移。

正式方法必须把配对监督放进训练目标，推理时仍只接收一条单向流，不能把配对对端作为输入。

## 机制关口判定

| 条件 | 判定 |
|---|---|
| 至少一个方向存在跨 wrapper 信号 | 通过，但强依赖校准方式 |
| 困难 wrapper 上保持固定 FPR | 当前绝对基线未通过；Trojan 上行失败，Trojan 下行较弱但可校准 |
| wrapper-only 解释全部收益 | 未支持，探针只显示中等 wrapper 信息 |
| 候选数量不平衡可忽略 | 不通过，Trojan 候选流严重失衡 |
| 配对监督值得继续设计 | 通过诊断关口，但 pair-centered 结果不能作为部署结果 |

RQ1 可以进入正式算法设计。第一设计目标应是**wrapper-robust 的单向条件证据和经验 FPR 可验证的校准状态**，而不是先堆叠更复杂的编码器。

## 来源

- 机制分析摘要：[rq1_mechanism_summary.json](./rq1_mechanism_summary.json)
- wrapper 留出和前缀指标：[wrapper_leaveout_prefix_metrics.csv](./wrapper_leaveout_prefix_metrics.csv)
- 特征稳定性：[feature_stability.csv](./feature_stability.csv)
- wrapper 探针：[wrapper_probe_metrics.csv](./wrapper_probe_metrics.csv)
- 候选流数量：[candidate_multiplicity.csv](./candidate_multiplicity.csv)
- 全候选 Trojan 敏感性：[all-candidate-trojan-baseline.json](./all-candidate-trojan-baseline.json)
