# Paper#3 最小验证：TorVerse SS 数据可行性审计

## 运行来源

- 远程主机：`das@192.168.34.15`
- TorVerse 项目：`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/openworld_tor_flow_v1`
- 原始 PCAP 根目录：`/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap`
- 使用 metadata：`cache/torsift_fair_comparison_v2_001/common_flow/metadata_confirmation.parquet`
- wrapper：`ss`
- 配对数：240
- 审计样本：480 个 bag/window 记录，ToP 240，Pure Proxy 240
- 远程代码：`paper3_min_validation_001/code/data_audit.py`

## 结果

- 480/480 个 metadata 记录的 PCAP 存在并可由 TShark 读取。
- 480/480 个记录的 `flow_path_audit` 存在。
- 479/480 个窗口包含至少一个 TCP payload event。
- 窗口内 TCP tuple 数量范围为 1–10，中位数为 4。
- 只有 1/480 个记录是单 tuple，96/480 个记录不超过 2 个 tuple。
- 窗口内 TCP event 数量中位数为 74，90 分位数为 525，最大值为 3,000。

## 当前判定

这批 TorVerse 资产能够支持 bag/window 级 arrival replay，但不能直接作为单条 ToP/Pure 流的流级 FPR 验证集。metadata 的标签和 pair_id 绑定到 bag/window，PCAP 窗口通常包含多个 TCP tuple，`flow_path_audit` 也没有提供当前 bag 与某一条目标流的唯一映射。

因此本轮没有运行流级 repeated-look FPR、乱序证据区间或 anytime-valid 停止实验。继续运行会把 bag-level 结果误写成 flow-level 结论。

## 后续所需数据

需要补充以下任一项后才能继续流级验证：

1. ToP/Pure 配对的单流 PCAP 或明确的 bag-to-flow selection manifest；
2. 每条目标流的 packet event 序列、方向、时间、payload length 和独立 session/capture 分组；
3. 能够把同一 wrapper 下的 ToP 与 Pure Proxy 绑定到相同观察单元的可审计 pair manifest。

本审计只读取 TorVerse 数据和 metadata，没有修改 TorVerse 项目、冻结结果或原始 PCAP。
