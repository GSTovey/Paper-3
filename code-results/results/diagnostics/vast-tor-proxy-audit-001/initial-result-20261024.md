# Vast 单流 ToP/Pure Proxy 数据审计：初步结果

## 结论

Vast 不是只有 617 条数据。当前远程原始树中，`Tor_proxy_family` 包含 69,950 个 `Tor_over_Proxy` PCAP、70,000 个 `Pure_Proxy` PCAP 和 138,223 个 `Traffic_Pairs` 文件；按 wrapper、网站目录和编号匹配得到 69,950 个路径级 ToP/Pure Proxy 候选。

但这些数量还不能写成单流样本数。Vast 的一个 PCAP 可能包含多条 TCP conversation，且数量随类别和 wrapper 变化。当前审计已经证明“路径级配对规模很大”，尚未证明“每条 conversation 的 ToP/Pure 标签可以从源记录唯一确定”。

## 已完成的审计

1. **路径级配对**：七个 wrapper 均有约 1,000 个网站目录；69,950 个 ToP 路径都有对应 Pure Proxy 路径。配对依据固定为 `wrapper + site directory + pcap basename`，结果记录在 `path-candidates-001/path_candidates.csv`，状态为 `path_candidate`。

2. **PCAP 与时间顺序**：从七个 wrapper 的第一个、中间和最后一个网站目录各取前三个 PCAP，对 ToP/Pure 两组共 126 个 PCAP 做了 TShark conversation 和 `capinfos` 检查。126/126 个 PCAP 可读取、含 TCP conversation、并报告严格递增的抓包时间顺序。这只支持按抓包时间构造 replay，不代表真实网络到达顺序。

3. **多流结构**：118/126 个 PCAP 的 TCP conversation 只指向一个非客户端远端 endpoint；另外 8 个只出现在 ToP/SS 抽样中，远端是同一端口的两个服务 IP。TCP conversation 数量并不固定：Pure Proxy 抽样为 1–5 条不等，ToP/Trojan 抽样最高达到 87 条。由此排除了“一个路径候选就是一条目标流”的解释。

4. **已有特征资源**：Vast 已有 ToP 侧 Darkflow per-PCAP/merged 链路，但当前没有同目录结构的 Pure Proxy 特征输出；已有特征的 `label` 继承自源类别，不能代替逐 conversation 标签审计。

5. **现有 V5 manifest**：远程 V5 PCAP manifest 已覆盖 278,173 个 `Tor_proxy_family` PCAP，其中 139,950 个 ToP/Pure Proxy 记录被标为 `campaign_anchored`，138,223 个 `Traffic_Pairs` 记录仍为 `unmapped`。69,950 个共同路径键的 ToP/Pure Proxy 具有相同 `split_group` 和 `split`，说明划分协议可以复用；同时，V5 的 `label_scope` 仍是 campaign/PCAP 级，不能作为逐 TCP flow 真值。

6. **逐 flow 候选清单**：对 126 个抽样 PCAP 逐条抽取出 492 条 TCP conversation（ToP 402、Pure Proxy 90）。所有 `flow_label` 都保留为 `unknown`；130 条没有 payload packet。该结果证明事件序列可以重建，但不支持把目录标签传递到每条 flow。

7. **全量 endpoint 审计**：对全部 139,950 个 ToP/Pure Proxy PCAP 完成 TShark 复核。139,949 个成功解析，1 个 Pure Proxy PCAP 损坏；共 715,246 条 TCP stream，4,760 个 PCAP 含多个非客户端 endpoint，45 个 PCAP 没有可识别的非客户端 endpoint，11,121 个 PCAP 含无 payload stream。这个结果排除了把 PCAP 目录标签无条件传递给所有 TCP stream 的做法。

8. **多 endpoint 端口复核**：4,760 个多 endpoint PCAP 中，部分 SS 样本是同一代理端口的后端 IP；但 ToP/Trojan 和 ToP/VMess 还出现代理 endpoint 与其他公网 HTTPS、Tor-relay-like 或辅助 endpoint 并存的情况。因此不能用一个通用 endpoint 规则恢复所有目标流。

9. **配对 endpoint 交集**：在 69,950 个共同路径键中，ToP/Pure endpoint IP 集合有 49,855 个恰好一个共同 endpoint、20,095 个没有共同 endpoint。端口级 pilot 对 751 个分层 pair 全部得到唯一共同 IP:port，显示了一条可能的受控映射路线，但它仍需全量端口核验和标签纯度验证，不能直接升级为 flow 真值。

10. **全量端口核验**：对 49,855 个共同 endpoint IP 的 pair 完成了 ToP/Pure TCP 端口复核，49,855/49,855 对都得到唯一共同 IP:port，且无解析失败。这个结果验证了一个可复现的候选流选择器，但仍未验证这些候选流的 ToP/Pure 标签纯度。

11. **全量候选流清单**：使用共同 IP:port 选择器提取了 49,855 个 pair 的 637,930 条 TCP stream 候选（ToP 542,554、Pure Proxy 95,376），其中 129,309 条没有 payload packet。所有标签仍为 `unknown`，因此这是候选流审计清单，不是验收后的训练或评估数据集。

## 当前不能下的结论

- 不能把 69,950 个路径候选写成 69,950 个有效流级配对。
- 不能把已有聚合 inventory 中的 flow 数写成目标流真值；其中部分标签在 bag 或 PCAP 类别层级。
- 不能依据最长流、流量最大、模型分数或事后统计差异选择目标流。
- 不能把 `Traffic_Pairs` 的 `_pre/_post` 当作 Pure Proxy 负类。已有项目记录确认它们是同一 Tor 通信在代理前后的两种观察，均属于 Tor 正类；它们与 `Pure_Proxy` 的语义不同。

## 当前验收判断

| 验收项 | 状态 |
|---|---|
| Vast 资源规模与目录结构 | 通过 |
| ToP/Pure 路径级候选 | 通过 |
| 抽样 PCAP 可读性 | 通过 |
| 抓包顺序 replay 可构造 | 通过，但仅代表 capture order |
| 独立目标流选择依据 | 未通过 |
| 逐流标签纯度 | 未通过 |
| 有效流级配对 manifest | 未通过 |
| 在线机制验证 | 暂不进入 |

## 下一步的唯一关键动作

继续寻找 Vast 采集端的代理 endpoint/config、连接日志、source-generation 脚本或 flow manifest。目标是验证一个可复现的逐 conversation 规则：哪些 endpoint 属于代理服务，哪些 conversation 应保留，哪些必须标为 `unknown`。只有这条规则获得独立来源依据并通过跨 wrapper/网站抽样，才开始生成 Pure Proxy 特征、事件序列和训练/校准/测试划分。

详细抽样证据见：

- `README.md`
- `path-candidates-001/path_candidates.csv`
- `purity-sample-001/endpoint_sample_summary.json`
- `purity-sample-001/endpoint_sample_rows.csv`
- `purity-sample-001/vast_proxy_endpoint_sample.json`
- `provenance.json`
- `v5-pcap-manifest-audit-001/summary.json`
- `flow-candidate-sample-003/flow_candidates.csv`
- `full-endpoint-audit-002/summary.json`
- `full-endpoint-audit-002/pcap_endpoint_exceptions.csv`
- `full-endpoint-audit-002/remote_endpoint_ports-001/multi_endpoint_ports.csv`
- `minimum-missing-provenance-20261024.md`
- `paired-endpoint-intersection-001/summary.json`
- `paired-port-intersection-full-001/paired_port_intersection.csv`
- `target-flow-candidates-full-001/summary.json`
- `next-step-decision-20261024.md`
