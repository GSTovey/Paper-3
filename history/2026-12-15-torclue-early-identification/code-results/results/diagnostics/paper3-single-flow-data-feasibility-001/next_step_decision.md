# 下一步决策建议

## NestTor

路线 A 目前具备继续核验的基础。主 manifest 有每条记录的 `flow_id`、`pcap_path`、`binary_label`、`background_group`、`carrier`、`capture_id`、`domain_group`、`pcap_sha256` 和划分字段。NestTor 的观测长度 manifest 复用相同的流级记录，说明离线前缀数据由单流样本生成。

远程服务器核验已经完成。333/333 个唯一 PCAP 路径存在，617/617 条 manifest 流都能按 `flow_id` 恢复精确 TCP tuple，所有记录都有首末包时间戳。586/617 条流包含 payload event，ToP 与 Pure Proxy 子集均可进入包级 replay。manifest 没有显式 session 或 campaign 字段，`capture_id` 与 `domain_group` 可以作为现有分组字段，但不能直接等价为 session/campaign。

## TorVerse

路线 B 暂不作为主路线。此前 SS 全量 240 对的 PCAP 审计证明窗口通常包含多个 TCP tuple，标签绑定到 bag/window，当前记录没有可审计的 bag-to-target-flow 唯一映射。不能从这些记录恢复流级标签。

## 统计门槛

主 NestTor 确认 manifest 有 256 条 Pure Proxy。零误报时，按单侧 95% Clopper–Pearson 上界估计，其 FPR 上界仍约为 1.16%，不能支撑 0.1% 独立流级验证。0.1% 目标在零误报情况下需要约 2,995 条独立负样本，实际还需考虑 session/capture 相关性。

## 结论

当前最小动作是：用 NestTor 617 条可恢复单流记录建立 replay 和停止规则机制验证。严格低 FPR 统计验证需要后续补充独立 Pure Proxy 流。TorVerse 不进入流级算法验证。
