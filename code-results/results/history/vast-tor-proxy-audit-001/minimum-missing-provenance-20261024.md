# Vast 单流数据的最小缺失 provenance

全量 PCAP 审计已经证明，目录语义和 endpoint 观察不能唯一确定目标 TCP flow。要把 Vast 转成第三篇可用的单流 ToP/Pure Proxy 数据集，至少需要补齐以下信息。

## 每个采集单元

- `pair_id`：ToP 与 Pure Proxy 的同条件配对 ID；
- `wrapper`、wrapper 版本和代理配置哈希；
- 网站、请求脚本、客户端配置、采集批次、session/campaign；
- ToP/Pure 标签的原始来源记录；
- PCAP 文件哈希与采集时间窗口。

## 每条目标连接

- pcap 内唯一 TCP tuple 或 `tcp.stream`；
- 客户端进程/容器与代理 endpoint 的连接日志；
- 该连接属于目标代理会话的依据；
- 连接是否为辅助连接、直连、DNS、失败握手或无 payload 控制流；
- 目标流标签和标签置信状态。

## 在线 replay 所需字段

- 抓包事件索引、时间戳、方向、长度、TCP stream；
- 是否存在真实到达时间、迟到包、丢包或截断记录；
- 若没有真实 arrival log，必须明确标记为 capture-order replay；
- 重传、重复包、乱序和流终止状态。

## 验收条件

只有同时满足以下条件，才能从 `unknown` 升级为 `valid_flow`：

1. 目标 tuple 可由源记录唯一确定；
2. ToP/Pure 标签不依赖最长流、最大流量或模型分数；
3. 同一 PCAP 内的辅助或直连流被明确排除或单独标记；
4. ToP/Pure 配对及其所有派生事件继承同一 split group；
5. 独立 session/capture/campaign 不跨训练、校准和测试分区；
6. 标签审计在所有 wrapper 上都有 unknown、排除和错误计数。

当前 Vast 只满足路径级配对和 split-group 对齐，尚未满足上述逐流验收条件。若无法恢复这些记录，最小可行路径是重新采集一个规模受控的数据集，并在采集阶段同时写出 PCAP、连接日志和流 manifest。
