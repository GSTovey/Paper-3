---
type: administrative-status-report
status: rq1-gate-not-passed-calibration-boundary
created: "2026-10-27"
updated: "2026-10-27"
title: "第三篇论文研究工作阶段性行政汇报"
scope: "Research objectives, completed evidence, blockers, and current decision"
---

# 第三篇论文研究工作阶段性行政汇报

## 一、当前结论

第三篇论文的研究方向仍然成立，第一阶段数据审计和单向可辨识性研究已经完成。当前尚未进入最终算法定型阶段。

现阶段最明确的结论是：

> Vast 数据中存在单向 ToP/Pure 判别信号，但在未知 wrapper 上，简单证据模型的经验 FPR 校准不稳定；配对监督和观测质量状态尚未解决这一问题。

因此，当前研究应暂时收敛为：

> **单向 ToP/Pure 证据的稳定性、跨 wrapper 校准失效和可迁移边界测量。**

RQ2 的在线证据更新和 RQ3 的序贯停止规则暂不启动。

## 二、原计划目标

### 1. 研究定位

核心科学问题原定为：

> 在未知代理承载下，仅凭单向、逐步到达且可能中断的外层流量，如何学习可迁移的 ToP/Pure Proxy 判别证据，并在有限观测预算下作出可靠的序贯决策？

三个 RQ 原计划为：

| RQ | 研究问题 | 预期贡献 |
|---|---|---|
| RQ1 | 单向证据能否跨 wrapper 迁移 | 单向条件判别证据学习 |
| RQ2 | 单向事件如何逐步积累为证据 | 增量证据状态和不确定性更新 |
| RQ3 | 何时输出 ToP、Pure 或未决 | 受误报和观测成本约束的序贯决策 |

### 2. 第一阶段原计划

第一阶段原定完成四项基础工作：

1. 审计 Vast 数据有效性，确认 ToP/Pure 配对、单向事件和 Hysteria2 UDP/QUIC 覆盖。
2. 冻结 wrapper、网站、会话、采集批次隔离和观测协议。
3. 完成上行、下行和双向参考基线，重点检查未知 wrapper 的 Recall@固定 FPR。
4. 根据失败案例判断问题来自单向信息不足、wrapper 干扰、辅助流混入还是采集偏差。

## 三、已经完成的工作和结果

### 1. Vast 传输层审计

- 审计 PCAP：139,950 个。
- 成功解析：139,949 个。
- 损坏文件：1 个 `Pure_Proxy/anytls/independent.co.uk/008.pcap`。
- 可解析 PCAP 中 UDP 包数：0。
- 可解析 PCAP 中 QUIC 标记包数：0。
- Hysteria2 PCAP：19,991 个，UDP/QUIC 均为 0。
- 抽查 Hysteria2 PCAP 显示，当前采集点记录的是客户端到本地代理 `192.168.65.254:7897` 的 TCP 流。

结论：当前数据支持客户端到本地代理 endpoint 的单向 TCP 研究，不能支撑远端 Hysteria2 QUIC/UDP 的观测结论。

### 2. 候选流和事件层

- ToP/Pure 共同路径键：69,950 个。
- 共同 endpoint 配对：49,855 对。
- 候选 TCP 流：637,930 条。
- capture-order 事件：27,768,595 个。
- 当前标签来源：user-confirmed operational scope。
- 独立连接日志和逐采集 config 映射：没有。
- 真实 arrival-order：没有，当前只有 PCAP capture order。

这些结果可以支持条件性机制分析，不能直接升级为独立 flow 真值或真实在线到达保证。

### 3. 第一轮单向基线

在 pair-balanced 候选流、wrapper 留出和网站组校准条件下：

- 上行在 AnyTLS、Hysteria2、Mieru 和 VLESS 上保留较强判别信号。
- 下行整体较弱。
- Trojan 是主要困难 wrapper，上行 AUROC 约为 0.68。
- Shadowsocks 候选流数量不足，不能形成独立的 wrapper 留出结论。

但名义 Recall 不能直接当作有效低 FPR 结果。例如 Trojan 上行名义 Recall@1% FPR 约为 0.72，测试集经验 FPR 却接近 1。

### 4. RQ1 机制分析

当前已完成：

- 16、32、64、128、256 和 full 事件前缀比较；
- Trojan 特征偏移分析；
- wrapper-only 探针；
- 候选流数量不平衡审计；
- pair-centered 诊断上界。

主要发现：

- 证据随观测长度不是单调增强；
- Trojan ToP 候选流中位数为 43 条，Pure Proxy 中位数为 1 条；
- pair-centered 变换可以改善 Trojan，但推理时需要配对对端，不能作为部署方法；
- wrapper-only 探针显示存在承载信息，但不足以证明全部收益来自 wrapper 记忆。

### 5. 三种最小方法比较

已比较：

1. 绝对统计基线；
2. 训练时加入 ToP/Pure 配对排序损失、推理时只输入单流；
3. 增加观测质量状态。

结果：

- 配对排序没有修复 Trojan 上行的经验 FPR 失效；
- 质量状态使 Trojan 上行 AUROC 从约 0.67 提升到约 0.87，但经验 FPR 仍约为 0.02，未达到 1% 约束；
- 下行配对方法的有效 wrapper 数量从 3/5 提高到 4/5，但收益幅度有限；
- 质量状态增加了 wrapper 可识别性，存在承载捷径风险。

### 6. 机制发现和 RQ2/RQ3 先导

后续 oracle/迁移阈值分析进一步区分了失败来源：

- Trojan 上行 full 的 oracle Recall@1% 约为 0.600，迁移阈值经验 FPR 约为 0.999，属于信息不足与尺度迁移失效的混合问题；
- Trojan 下行 full 的 oracle Recall@1% 约为 0.779，迁移阈值 Recall 约为 0.093，分数尺度迁移失效占主导；
- Trojan 下行 ToP 分数状态反转率约为 89.4%，说明后续事件可能改变早期判断，RQ2/RQ3 先导仍有研究价值。

由于现有数据没有连接日志和外层隧道映射，已建立受控观测与目标流 provenance 规格，但尚未执行补充采集。

### 7. 统一测试总体修正

已重建固定 pair-balanced cohort：99,710 条流在所有预算中保持同一 `candidate_id`。短流不再删除，而是保留实际前缀并标记 `budget_unreached`。逐事件修正版已经替代首轮复用完整流统计的失效结果。

Trojan 下行预算覆盖率为：16 events 67.6%、32 events 6.8%、64 events 4.4%、128 events 3.6%、256 events 2.4%、full 100%。因此，原先不同预算之间的 Recall/AUROC 不能直接解释为同一总体上的时间退化。

全量终止审计显示 19.6% candidate stream 没有观察到 FIN/RST。当前不能把 PCAP 文件结束、没有终止标志和正常流结束合并处理。

统一 all-cohort 结果和 reachable-cohort 结果已经分开保存，时间先导继续作为机制诊断，不作为最终在线算法性能。逐事件修正版显示 Trojan 下行 reachable-cohort 的 oracle Recall 在 16 到 128 events 提高，但 all-cohort Recall 因覆盖率下降而降低；此前复用完整流最终统计的首轮输出已标记为失效诊断结果。

## 四、当前卡点

### 卡点一：跨 wrapper 校准失效

当前最大卡点不是模型容量不足，而是训练 wrapper 上选择的阈值不能稳定迁移到未见 wrapper。名义 Recall 和经验 FPR 可能严重背离。

### 卡点二：Trojan 上行证据幅度偏移

Trojan 的部分上行特征与其他 wrapper 方向相近，但幅度明显不同。绝对分数无法直接比较，配对排序损失也没有解决该幅度偏移。

### 卡点三：候选流数量不平衡

Trojan ToP 与 Pure Proxy 的候选流数量严重不对称。若直接使用全部候选流，分类器会被 ToP 候选重复数主导，经验 FPR 和 Recall 都失去清晰解释。

### 卡点四：标签和观察顺序仍是条件性的

当前没有独立连接日志，也没有真实 arrival-order。后续结果只能继续标记为 operational-scope conditional 和 capture-order diagnostic。

### 卡点五：观测质量状态可能引入承载捷径

质量特征提高了 Trojan 的排序能力，但也提高了 wrapper 探针性能。它们是否是可迁移的观测质量证据，仍需和 wrapper 不变性约束分开验证。

## 五、当前决策

| 项目 | 当前状态 | 决策 |
|---|---|---|
| 研究方向 | 成立 | 保留 |
| RQ1 单向可辨识性 | 有信号 | 继续研究 |
| RQ1 固定 FPR 跨 wrapper 迁移 | 未通过 | 作为当前核心问题 |
| 配对监督 | 有诊断价值，收益有限 | 保留为训练因素，不定型方法 |
| RQ2 在线证据更新 | 前置条件未满足 | 仅做分数轨迹先导，不实现最终更新算法 |
| RQ3 序贯停止决策 | 前置条件未满足 | 仅做反转/阈值先导，不实现最终停止算法 |
| 复杂神经网络架构 | 尚无必要 | 暂不设计 |

RQ2/RQ3 的“启动”当前仅指分数轨迹和反转机制先导，不代表已经实现在线更新或停止算法。

## 六、下一阶段建议

下一阶段只研究一件事：

> **如何把单向证据幅度变成跨 wrapper 可校准的条件证据。**

具体包括：

- 保持 pair-balanced 和 wrapper 留出协议；
- 设计保守的跨 wrapper 校准方法；
- 区分证据强度、观测质量和 wrapper 条件；
- 继续用经验 FPR 作为硬验收条件；
- 若校准仍无法通过，则将第三篇收敛为单向证据稳定性与校准边界研究。

在该关口通过前，不进入在线状态更新和停止规则设计。

## 七、证据文件

- [阶段启动和当前关口](./2026-10-27-third-paper-stage1-kickoff.md)
- [传输层审计结果](../../../code-results/results/diagnostics/paper3-stage1-transport-audit-001/transport-audit-result-20261027.md)
- [RQ1 机制分析](../../../code-results/results/diagnostics/paper3-rq1-mechanism-analysis-003/rq1-mechanism-report-20261027.md)
- [RQ1 最小方法比较](../../../code-results/results/diagnostics/paper3-rq1-minimal-comparison-001/rq1-minimal-comparison-report-20261027.md)
- [机制发现报告](../../../code-results/results/diagnostics/paper3-mechanism-oracle-trajectory-001/mechanism-discovery-report-20261027.md)
- [统一测试总体与时间证据先导](../../../code-results/results/diagnostics/paper3-unified-cohort-prefix-002/unified-cohort-report-20261027.md)
- [逐事件统一 cohort 报告](../../../code-results/results/diagnostics/paper3-unified-cohort-prefix-003/unified-cohort-report-20261028.md)
- [Flow termination audit](../../../code-results/results/diagnostics/paper3-flow-termination-audit-001/flow-termination-report-20261028.md)
- [受控观测与目标流 provenance 规格](../../ideas/history/2026-10-27-third-paper-controlled-observation-capture-spec.md)
- [RQ1 条件证据规格](../../ideas/history/2026-10-27-third-paper-rq1-conditional-evidence-specification.md)
