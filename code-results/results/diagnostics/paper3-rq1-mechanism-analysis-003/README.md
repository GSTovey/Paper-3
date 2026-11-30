# RQ1 机制分析

本目录保存第一轮 RQ1 机制分析结果。数据来自 Vast 的 user-confirmed operational-scope candidate manifest 和 capture-order event sidecar。

核心结果见 [rq1-mechanism-report-20261027.md](./rq1-mechanism-report-20261027.md)，正式规格见 [RQ1 单向条件证据学习规格](../../../../docs/ideas/history/2026-10-27-third-paper-rq1-conditional-evidence-specification.md)。

分析包含：

- wrapper 留出前缀指标；
- 经验 FPR 校准有效性；
- Trojan 失败特征偏移；
- wrapper-only 探针；
- 候选流数量不平衡；
- pair-centered 诊断上界。

所有结果仍是条件性诊断，不构成在线检测或独立低 FPR 结论。
