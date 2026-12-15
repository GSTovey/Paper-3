# 第三篇单流在线检测：数据可行性复核

## 审计范围

本目录按四项任务检查 NestTor 单流资源、TorVerse bag-to-flow 映射、低误报样本量和在线 replay 条件。所有检查均为只读审计，没有训练新模型，没有修改原始数据、代码或冻结结果。

## NestTor 结论

主确认 manifest 有 617 条记录：

- ToP 260 条；Pure Proxy 256 条；Direct Tor 67 条；Normal 34 条；
- 333 个唯一 PCAP 路径、333 个 capture、34 个 domain group；
- 记录包含 `flow_id`、`pcap_path`、`binary_label`、`carrier`、`capture_id`、`domain_group`、`pcap_sha256` 和划分字段；
- 333/333 个远程 PCAP 路径存在；
- 617/617 条流可按 manifest 的 tuple 从 PCAP 恢复；
- 586/617 条流包含 payload event；ToP 和 Pure Proxy 子集都有 payload event；
- 所有恢复流都有首末包时间戳，可构造事件顺序；
- manifest 没有显式 session 或 campaign 字段。`capture_id` 与 `domain_group` 可以作为现有分组，但不能直接等价为 session/campaign；
- 20 个 `flow_id` 在不同 capture/domain 中重复，单独使用 `flow_id` 不能作为全局唯一键，应使用 `sample_id` 或 `capture_id + flow_id`。

这说明路线 A 已经满足单流 replay 的数据入口条件。已有前缀实验仍然是离线分类结果，本审计没有把它们改写成在线结果。

包级核验使用远程 TShark 提取 `frame.time_epoch`、IP/TCP tuple 和 TCP payload length。它足以重建 PCAP 中的捕获事件顺序和流边界。现有 manifest 与 PCAP 没有单独的网络 arrival timestamp、迟到状态或永久丢失标记，因此真实到达机制仍需用公开参数的 delay、reorder、loss 和 timeout 模拟。模拟结果必须单独标记为 controlled replay。

## TorVerse 结论

SS 全量配对审计包含 240 对、480 个 bag/window 记录。PCAP 均可读取，但窗口内 TCP tuple 中位数为 4，标签绑定在 bag/window，现有 `flow_path_audit` 没有提供 bag 到唯一目标流的可审计映射。因此 TorVerse 只适合 bag/window 级诊断，不进入本篇的流级 FPR 或序贯算法验证。

## 低误报统计门槛

NestTor 当前可直接复用的 256 条 Pure Proxy 不足以支撑 0.1% 流级 FPR。零误报时，单侧 95% 上界约为 1.16%。在零误报假设下，目标 0.1% 约需 2,995 条独立负样本，且还要进一步按 session/capture 相关性折减有效样本量。

因此，后续应分为两阶段：

1. 用 NestTor 单流数据做机制验证，报告经验 FPR、重复查看造成的膨胀、告警延迟和观测成本，不宣称 0.1% 保证；
2. 另行补充独立 Pure Proxy 流，完成严格低 FPR 的校准和最终测试。

## 交付文件

- `data_availability.csv`：资源、字段和代码入口；
- `class_group_counts.csv`：NestTor 与 TorVerse 的标签和分组计数；
- `fpr_sample_size.json`：不同 FPR 预算下的零误报样本量估算；
- `nesttor-pcap-path-audit/pcap_path_check.csv`：远程 PCAP 存在性和 SHA-256；
- `nesttor-packet-audit-run003/flow_packet_check.csv`：逐流 tuple 和包级恢复结果；
- `next_step_decision.md`：路线决策与限制；
- `remote_inventory.json`：两台远程服务器上的 PCAP 总量盘点。

## 远程总量盘点

617 条是正式确认 manifest 的规模，不是远程数据总量。补充盘点显示：

- Vast 的 `Raw_Pcap` 树有 874,590 个 PCAP/PCAPNG/CAP 文件，约 408.8 GB；
- `Tor_proxy_family` 有 278,173 个文件，其中 ToP 69,950、Pure Proxy 70,000、Traffic_Pairs 138,223；
- `Tor-over-Proxy` 目录还有 9,022 个文件，包含 tor、tor_shadowsocks、tor_trojan、tor_vmess 和 normal；
- `continual_flowcrawl_dataset-pcaponly` 还有 19,767 个文件，覆盖 SS、Trojan、VLESS、VMess；
- `ja4tor/data` 另有 `tor`、`tor_ss`、`tor_trojan`、`tor_vmess`、`normal`、ISCXTor2016、SJTUAN21 和 continual flowcrawl 等资源。

这些数量表示原始或派生 PCAP 资产规模，不能直接等价为独立的单流 ToP/Pure Proxy 标签数量。下一步应从 `Tor_proxy_family/Traffic_Pairs` 和现有 ToP/Pure Proxy manifest 中恢复可审计的流级映射，再估计可用于 FPR 验证的有效样本量。
