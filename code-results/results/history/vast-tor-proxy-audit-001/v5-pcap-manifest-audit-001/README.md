# V5 PCAP manifest 复核

远程权威输入：

`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/openworld_tor_flow_v1/manifests/v5/pcap_protocol_audit_002/candidate_pcap_manifest.parquet`

对应实现：

`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/openworld_tor_flow_v1/src/vastbench/v5/protocol.py`

该 manifest 有 874,590 行，`sample_id`、`source_pcap`、`bag_id` 和 `pcap_path_audit` 均一一对应。`Tor_proxy_family` 有 278,173 行，其中：

- 69,950 个 `Tor_over_Proxy`；
- 70,000 个 `Pure_Proxy`；
- 138,223 个 `Traffic_Pairs`。

V5 对前两类的 `label_scope` 是 `campaign_anchored`，不是 `flow_evidence`；`Traffic_Pairs` 为 `unmapped`。这说明现有 V5 流水线保留了 PCAP/campaign 级标签，但没有完成目标 TCP flow 的独立标签验证。

配对划分方面，69,950 个共同路径键的 ToP 与 Pure Proxy 都具有相同的 `split_group` 和 `split`；`split_group` 在不同 split 之间没有交集。这个结果支持把路径配对作为同一分区单元，但不能证明 PCAP 内每条 TCP flow 都属于目标代理流。

详细计数和远程文件哈希见 `summary.json`。

复核脚本：`/Users/tovey/Desktop/Paper#3/code-results/code/data-processing/audit_v5_pcap_manifest.py`。本次远程运行目录为：

`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/vast_v5_manifest_audit_001/`

V5 自己的预注册协议进一步明确：目录和 capture 标签是 presence metadata，不是 flow labels；`campaign_anchored` 只表示受控 capture 在 bag 层建立了 Tor presence，辅助流不能强制继承 Tor 标签。这个定义直接支持当前审计结论：V5 manifest 可用于 pair-aware split 审计，但不能直接作为第三篇的逐流真值。

相关远程证据：

- `reports/v5_preregistered_protocol.md`，SHA-256 `7b58f58e7974fe22660c85c442f424897900070622594b6ee24e1b5f76a5705d`；
- `src/vastbench/v5/protocol.py`，SHA-256 `e7954e63f43457b10bb8c32596f459c55d441c1887d1c7b5c98fdd454d1db3e1`；
- `src/vastbench/torsift_corrected/pipeline.py`，SHA-256 `b2950844e5179ac543a88022c641989cac81f3a6471079b0e3079829f0f0bd59`，其中保留 `flow_level_labels_claimed: false` 的审计状态。
