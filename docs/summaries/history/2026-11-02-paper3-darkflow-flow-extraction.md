---
type: processing-report
status: complete
created: "2026-11-02"
updated: "2026-11-02"
title: "Paper#3 Darkflow 流提取与正式数据派生报告"
scope: "Darkflow offline flow reconstruction, flow manifest, and capture-order event shards"
source: "das@192.168.34.15:/mnt/data/zcx/dataset_2610"
output: "das@192.168.34.15:/mnt/data/zcx/paper3/data"
---

# Paper#3 Darkflow 流提取与正式数据派生报告

## 1. 处理方案

本次使用远程服务器已有的 Darkflow 离线 PCAP 处理能力，不重新实现五元组流重建。

Darkflow 的 `darkflow` 特征集直接输出：

- flow key、源/目的 IP 和端口、传输协议；
- 首包时间和 flow duration；
- 包方向序列；
- 包长度序列；
- 相对包时间序列；
- FIN、SYN、RST 等标志序列。

随后使用 Paper#3 派生脚本完成：

1. 将 Darkflow flow 与 `capture_index.csv` 关联；
2. 生成唯一 `flow_id`；
3. 按 allowed endpoint 和流量规模标记 `target_outer`、`parallel_wrapper`、`local_control` 和 `auxiliary_external`；
4. 保留已有 `pair_id`、condition、wrapper、file_role 和 `capture_order_replay`；
5. 将包方向、长度和时间序列展开为 gzip JSONL 事件分片。

## 2. 完成情况

| 项目 | 结果 |
|---|---:|
| 输入 PCAP | 78,899 |
| Darkflow 成功 | 78,899 |
| Darkflow 失败 | 0 |
| 残留 `.partial` 文件 | 0 |
| 派生 flow | 140,848 |
| 唯一 flow ID | 140,848 |
| 覆盖 capture | 78,899 |
| 派生事件 | 18,483,837 |
| 事件 JSON 解析错误 | 0 |
| 事件分片 | 19 个 gzip JSONL |

`data/darkflow/smoke_pure_vless.csv` 是正式批处理前保留的单文件 smoke 输出，不属于正式 78,899 个镜像结果。

事件总数与此前逐 PCAP 解析得到的 TCP/UDP 包总数一致。

### 2.1 Flow 角色分布

| 角色 | 数量 |
|---|---:|
| `target_outer` | 57,872 |
| `parallel_wrapper` | 53,265 |
| `local_control` | 29,590 |
| `auxiliary_external` | 121 |

每个采集单元均得到一个主目标流；Pairs 的 pre 侧 loopback SOCKS 流保留为 `local_control`，post 侧外层流按 endpoint 规则标记。

### 2.2 传输层分布

| 传输 | Flow 数 |
|---|---:|
| TCP | 134,848 |
| UDP | 6,000 |

Hysteria2 的 UDP 流已进入正式派生数据。

## 3. 输出位置

远程服务器：

```text
/mnt/data/zcx/paper3/
├── README.md
├── extract_darkflow.py
├── derive_flow_manifest.py
└── data/
    ├── darkflow/
    ├── flow-manifest/flow_manifest.csv
    ├── flow-manifest/flow_manifest_summary.json
    ├── events/events_*.jsonl.gz
    ├── logs/
    └── checksums/processing_metadata.json
```

原始数据仍在：

```text
/mnt/data/zcx/dataset_2610/
```

未修改原始 PCAP 和原始 metadata。

## 4. 证据边界

- 事件顺序固定为 `capture_order_replay`。
- 当前没有真实 `arrival_timestamp`，事件中的该字段为 `null`。
- Darkflow 当前 packet sequence 输出包长、方向、时间和 TCP 标志，但不输出逐包 payload length；事件中明确标记 `payload_length_status=unknown_from_darkflow_sequence`。
- 这不影响基于方向、包长、时间和终止标志的第一轮 RQ1/RQ2/RQ3 处理；若后续实验需要 payload length，再增加独立的逐包 payload 派生步骤。

## 5. 下一步

现在可以直接使用 `flow_manifest.csv` 和 `events_*.jsonl.gz` 进入 Paper#3 正式实验前处理：

1. 冻结 D1–D4 的 split manifest；
2. 对 `target_outer` 运行 RQ1 单向基线；
3. 对 Pairs 的 pre/post 运行 capture-order 前缀回放；
4. 运行 RQ3 流级序贯指标，并同时保留任务窗口聚合视图。

处理版本、命令参数和哈希记录见远程 `data/checksums/processing_metadata.json`。
