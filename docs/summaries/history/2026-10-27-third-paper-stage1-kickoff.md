---
type: research-stage-kickoff
status: stage1-data-audit-and-single-direction-baseline
created: "2026-10-27"
updated: "2026-10-27"
title: "第三篇正式启动：数据审计与单向可辨识性基线"
scope: "Vast ToP/Pure Proxy, single-direction evidence, wrapper-held-out feasibility"
---

# 第三篇正式启动：数据审计与单向可辨识性基线

## 当前判断

第三篇的研究定位、三个 RQ 和与 NestTor、TorVerse 的边界已经冻结，正式进入第一阶段：

> **先确认单向 ToP/Pure 判别信息是否跨 wrapper 存在，再决定证据学习和序贯决策的具体形式。**

当前不提前固定网络架构，也不把候选流结果写成正式实验结果。

## 第一阶段关口

| 关口 | 已有证据 | 当前状态 | 进入条件 |
|---|---|---|---|
| ToP/Pure 路径级配对 | 69,950 个共同路径键，pair 级 split 一致 | 通过 | 可复用 pair-aware 划分 |
| TCP 候选流与事件 | 49,855 对、637,930 条候选流、27,768,595 个事件 | 条件通过 | 标签遵守用户确认的 operational scope |
| 单向事件方向 | 客户端上行和代理服务器下行字段已在 capture-order sidecar 中生成 | 条件通过 | 继续检查方向定义和空载荷流 |
| Hysteria2 UDP/QUIC 覆盖 | 139,949 个可解析 PCAP 中 UDP=0、QUIC=0；Hysteria2 19,991 个 PCAP 同样为 0 | 已完成（采集点边界） | 当前采集点记录的是客户端到本地代理 endpoint 的 TCP；远端 QUIC/UDP 不在观测面内 |
| 独立 flow 真值 | 无连接日志或逐采集 config 映射 | 未获得 | 结果标记为 conditional，不用于最终低 FPR 结论 |
| 真实 arrival order | 原始材料只有 PCAP capture order | 未获得 | 在线实验只可使用公开参数 arrival 模拟并明确标注 |

## 已建立的执行入口

### 1. 传输层审计

`code-results/code/data-processing/paper3-stage1-transport-audit-001/audit_vast_transport_scope.py`

该脚本只读 Vast 原始 PCAP，逐 PCAP 统计 TCP、UDP、QUIC、payload、stream 数量和 capture-order，专门检查 Hysteria2 是否被 TCP-only 流程遗漏。它不分配 flow label，也不选择目标流。

输出目录固定为：

`code-results/results/diagnostics/paper3-stage1-transport-audit-001/`

### 2. 单向可辨识性基线

`code-results/code/evaluation/paper3-stage1-single-direction-baseline-001/run_baseline.py`

基线比较客户端上行、代理服务器下行和双向参考，使用简单统计特征与逻辑回归，按 wrapper 留出测试，并在网站组内划分训练和校准数据。输出 Recall@固定 FPR、AUROC 和 AUPRC。它是第一轮可辨识性诊断；完整的网站、采集批次和会话交叉隔离矩阵在传输审计通过后补齐。

该入口默认拒绝运行，必须显式传入 `--allow-conditional-operational-labels`，以防止把用户确认的 operational-scope 条件标签误写成独立 flow 真值。它只用于完整 capture-order 候选流的可行性基线，尚不构成在线检测结果。

## 固定的第一阶段协议

1. 先完成 TCP+UDP/QUIC 传输审计，核对 wrapper、网站和 ToP/Pure 两组覆盖。
2. 保留 capture、pair、website 和 wrapper 的分组信息；测试 wrapper 完全留出。
3. 只使用当前方向内已到达事件的统计量；双向输入只作为信息充分参考。
4. 报告每个 wrapper 的 Recall@固定 FPR、最差 wrapper、单向到双向性能差和样本覆盖。
5. 先分析失败来源：单向信息不足、wrapper 承载差异、辅助流混入或采集偏差。
6. 只有单向信号跨 wrapper 成立，才进入 RQ2 的增量证据和 RQ3 的停止决策设计。

## 当前未完成项

- 第一轮单向基线已经完成：AnyTLS、Hysteria2、Mieru、Trojan、VLESS 均可评估，Shadowsocks 候选流数量不足；结果见 [阶段一单向可辨识性基线结果](../../../code-results/results/diagnostics/paper3-stage1-single-direction-baseline-result-20261027.md)。
- RQ1 机制关口已经完成：结果显示单向信号存在，但绝对基线的留出 wrapper 校准不稳定；机制报告见 [RQ1 机制分析与设计关口](../../../code-results/results/diagnostics/paper3-rq1-mechanism-analysis-003/rq1-mechanism-report-20261027.md)，正式规格见 [RQ1 单向条件证据学习规格](../../ideas/history/2026-10-27-third-paper-rq1-conditional-evidence-specification.md)。
- 远程事件 sidecar 的完整 JSONL 未同步到本地，当前只保留远程权威路径和基线结果副本。
- 当前 Vast 传输层结果只支持客户端到本地代理 endpoint 的单向 TCP 观测；若要研究远端 Hysteria2 QUIC/UDP，需要新的服务器侧或隧道出口侧采集位置。
- 独立 flow 真值和真实 arrival order 仍未获得，候选流结果继续标记为 conditional。

## 第一轮机制线索

- 上行方向在 AnyTLS、Hysteria2、Mieru 和 VLESS 上保持较强信号。
- 下行方向整体明显变弱。
- Trojan 是当前最难迁移的 wrapper；上行 AUROC 为 0.6811。
- 这轮结果支持继续做 RQ1 的证据稳定性分析，不提前定型 RQ2/RQ3 的网络结构。
- 名义 Recall 必须与留出 wrapper 的经验 FPR 一起报告；Trojan 上行名义 Recall 0.721 对应经验 FPR 约 0.999。
- Trojan ToP 候选流中位数为 43 条、Pure Proxy 中位数为 1 条，候选数量不平衡不能忽略。
- 三种最小条件证据方法的比较未通过 Trojan 上行经验 FPR 关口；当前收敛到单向证据稳定性和校准边界，不推进 RQ2/RQ3。结果见 [RQ1 最小条件证据学习比较](../../../code-results/results/diagnostics/paper3-rq1-minimal-comparison-001/rq1-minimal-comparison-report-20261027.md)。
- 新机制发现实验显示：Trojan 下行的 oracle Recall@1% 约为 0.779，而迁移阈值 Recall 约为 0.093，分数尺度迁移失效占主导；下行 ToP 分数状态反转率约为 89.4%，时间证据先导已启动。结果见 [机制发现报告](../../../code-results/results/diagnostics/paper3-mechanism-oracle-trajectory-001/mechanism-discovery-report-20261027.md)。
- 由于现有数据没有连接日志和外层隧道映射，已建立[受控观测与目标流 provenance 规格](../../ideas/history/2026-10-27-third-paper-controlled-observation-capture-spec.md)；补充采集尚未执行。
- 已完成逐事件快照版统一 cohort：99,710 条 candidate flow 在 16、32、64、128、256 和 full 中保持同一 `candidate_id`；Trojan 的预算覆盖率从 67.6% 降至 2.4%，短流保留并标记未决。结果见 [逐事件统一 cohort 报告](../../../code-results/results/diagnostics/paper3-unified-cohort-prefix-003/unified-cohort-report-20261028.md)。此前首轮输出误用了完整流最终统计，已标记为失效诊断结果。
- 全量 candidate stream 终止审计已完成：50.1% 观察到 FIN，3.3% 观察到 RST，27.0% 同时观察到 FIN/RST，19.6% 没有观察到终止标记。结果见 [flow termination audit](../../../code-results/results/diagnostics/paper3-flow-termination-audit-001/flow-termination-report-20261028.md)。

## 依据

- [第三篇方向探索](../../ideas/history/2026-10-26-third-paper-direction-exploration.md)
- [与 NestTor、TorVerse 的关联分析](2026-10-26-third-paper-relation-to-nesttor-torverse.md)
- [Vast 审计验收矩阵](../../../code-results/results/diagnostics/vast-tor-proxy-audit-001/acceptance-matrix-20261024.md)
- [用户确认的 Vast 采集语义](../../../code-results/results/diagnostics/vast-tor-proxy-audit-001/user-provided-collection-semantics-20261026.md)
