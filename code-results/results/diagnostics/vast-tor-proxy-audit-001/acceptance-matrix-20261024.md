# Vast 单流数据基础验收矩阵

| 要求 | 当前证据 | 状态 | 说明 |
|---|---|---|---|
| ToP/Pure 路径级配对 | `path-candidates-001/path_candidates.csv`，69,950 对 | 已证明 | 配对键为 wrapper/site/编号 |
| ToP/Pure pair 同一划分 | V5 manifest；69,950 个共同键的 split_group 与 split 一致 | 已证明 | 适用于 pair/capture 级划分 |
| 目标 TCP flow 唯一映射 | 共同 endpoint IP:port 过滤器 | 候选已建立 | 依赖配对交集假设，尚无采集端独立记录 |
| 标签来源可追溯到 flow | 用户确认的成功访问条件 + 共同代理 endpoint 规则 | 条件通过 | 没有独立连接日志，属于 operational-scope label |
| flow 标签纯度 | 全量 endpoint 审计、端口审计、用户确认的目标流定义 | 条件通过 | 无 payload 流已单独标记，仍缺独立连接日志 |
| ToP/Pure 流一一配对 | 全量候选 manifest | 不成立 | ToP/Trojan 与 Pure/Trojan 流数严重不平衡 |
| 逐包事件序列 | 全量 event sidecar：27,768,595 events，637,930 streams | 通过 capture-order | 未记录真实 arrival-order |
| 乱序/丢包/截断真值 | 原始 PCAP | 缺失 | 只能后续做公开参数模拟，不能声称真实网络 arrival |
| 训练/校准/测试无泄漏 | V5 split_group 与 pair 对齐 | 部分通过 | 仅证明 capture/pair 级；flow 标签仍未闭合 |
| 有效单流 manifest | 用户确认 operational-scope manifest，637,930 条流 | 条件通过 | 标签依赖用户确认和 endpoint 规则，不是独立日志真值 |
| 可开始在线机制验证 | 依赖 valid-flow 标签 | 未通过 | 不应开始算法或完整实验 |

## 当前结论

Vast 已形成一个可复现的 **user-confirmed operational-scope flow layer**，并完成逐包 capture-order sidecar。若论文接受用户确认的采集语义作为标签来源，它可以进入后续数据分析；若要求独立连接日志或真实 arrival-order 保证，仍需要补充采集 provenance。
