# TCP conversation candidate sample

远程运行目录：

`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/vast_flow_candidate_manifest_003/`

抽样设计与端点抽样相同：7 个 wrapper、2 个目录类别、首/中/尾网站目录、每个目录前 3 个 PCAP，共 126 个 PCAP。

结果：492 条 TCP conversation 候选，其中 ToP 402 条、Pure Proxy 90 条；每条流都保留 `tcp_stream`、五元组、包数、payload 统计、首末抓包时间和远端 endpoint。所有 `flow_label` 都是 `unknown`，所有事件顺序都标记为 `capture_time_order`，`arrival_order_available=false`。130 条没有 payload packet。

这份清单用于验证事件提取和标签审计边界，不能作为训练或评估 manifest。
