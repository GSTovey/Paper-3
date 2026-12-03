# Vast 单流数据基础的下一步决策

## 当前可接受的证据层

Vast 已经形成以下可复现的候选层：

- 69,950 个路径级 ToP/Pure Proxy 配对；
- 49,855 个具有唯一共同 IP:port 的 pair；
- 637,930 条按共同 endpoint 过滤得到的 TCP stream 候选；
- ToP/Pure pair 继承同一 `split_group` 和 `split`；
- 每条候选流保留五元组、stream、抓包时间、方向/长度统计和来源 PCAP。

这层数据可以用于继续审计，但所有 `flow_label` 仍必须保持 `unknown`。

## 尚未通过的验收项

1. 共同 endpoint 仍是由 ToP/Pure 配对交集推断出来的，尚未由采集配置或连接日志独立确认；
2. V5 现有协议明确把标签定义在 campaign/bag 层，并禁止辅助流自动继承 Tor 标签；
3. ToP/Trojan 候选流数量远高于 Pure Proxy，说明 pair 不是单流一一对应关系；
4. 129,309 条候选流没有 payload packet；
5. 现有时间戳只能重建 capture order，没有真实 arrival order、迟到包或永久丢失记录；
6. 因此当前不能生成 valid-flow 标签、训练/校准/测试 manifest，也不能进入在线误报实验。

## 唯一关键补充

需要为每个采集单元补充一份连接级 provenance：

```text
pair_id
wrapper/config hash
session/campaign
pcap hash
target TCP tuple or tcp.stream
proxy endpoint
connection log / process mapping
auxiliary-flow exclusion reason
label confidence
```

如果这些记录在远程服务器上找不到，最小可行方案是重新采集一个规模受控的 ToP/Pure 数据集，并在采集时同步保存 PCAP、代理配置、连接日志和 flow manifest。当前不应把候选清单降级为带假设的正式标签数据集，也不应开始模型开发。

本轮又检查了 Vast root、相关 Experiments/Tools、旧采集容器配置以及 `/home/das/.bash_history`；没有找到能把当前 69,950 个 Vast ToP/Pure PCAP 映射到唯一目标 TCP tuple 的连接记录。这个缺口已经连续多轮存在，候选层审计无法再把它消除。

2026-10-26，研究者补充确认：每个保存的 PCAP 对应一次成功的网站访问，失败访问不保存；代理链路通过 Clash 或 V2Ray 节点配置产生。这解决了 PCAP 级成功条件和 wrapper 生成机制的来源说明，但仍需确认 PCAP 是否包含辅助流、目标流是否定义为所有代理 endpoint stream，以及是否存在配置/监听端口到 PCAP 的映射记录。

后续确认已经给出：PCAP 包含该次访问期间的全部客户端流量；连接到配置代理 endpoint 的每条 TCP stream 都是目标流候选；只有 PCAP 和目录语义，没有连接日志。基于此，当前 637,930 条流可以形成一份“用户确认操作范围”的条件性流 manifest，并配套完整 capture-order event sidecar。额外抓取不是形成这份条件性数据集的必要条件；只有在需要独立连接日志或真实 arrival-order 保证时，才需要重新采集并记录 tuple/配置映射。
