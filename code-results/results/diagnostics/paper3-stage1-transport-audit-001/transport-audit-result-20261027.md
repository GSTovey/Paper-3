# Vast 阶段一传输层审计结果

## 结论

在 `Tor_over_Proxy` 和 `Pure_Proxy` 的 139,950 个 PCAP 中，139,949 个成功由 TShark 解析，1 个 `Pure_Proxy/anytls/independent.co.uk/008.pcap` 损坏。可解析 PCAP 的 UDP 包数为 **0**，QUIC 标记包数为 **0**；Hysteria2 的 19,991 个 PCAP 中 UDP 和 QUIC 均为 **0**。

因此，当前采集点没有观察到 Hysteria2 的远端 QUIC/UDP 承载。这个结果不是 TCP-only 过滤造成的遗漏：审计使用 `-Y "tcp or udp"`，并同时读取 UDP stream、UDP 端口、UDP 长度和 `frame.protocols`；对 Hysteria2 样本直接运行 `tshark -z conv,udp` 也没有 UDP conversation。

抽查的 Hysteria2 PCAP 显示：

```text
172.17.0.2:* <-> 192.168.65.254:7897
```

该采集点记录的是客户端到本地代理 endpoint 的 TCP 流。Hysteria2 远端 QUIC/UDP 承载不在这批 PCAP 的观测面内。

## 按 wrapper 的包计数

| wrapper | 可解析 PCAP | TCP 包 | UDP 包 | QUIC 包 |
|---|---:|---:|---:|---:|
| AnyTLS | 20,000 | 4,794,196 | 0 | 0 |
| Hysteria2 | 19,991 | 5,369,867 | 0 | 0 |
| Mieru | 20,000 | 4,452,954 | 0 | 0 |
| Shadowsocks | 19,990 | 5,903,690 | 0 | 0 |
| Trojan | 19,971 | 7,400,071 | 0 | 0 |
| VLESS | 20,000 | 5,793,299 | 0 | 0 |
| VMess | 19,998 | 3,769,117 | 0 | 0 |

## 对第一阶段的影响

1. 当前 Vast PCAP 可以继续用于**客户端到本地代理 endpoint 的单向 TCP 证据**研究。
2. 不能把这批数据写成“同时覆盖远端 Hysteria2 QUIC/UDP 的外层观测”。
3. Hysteria2 仍可作为 wrapper 条件，但它在当前采集点体现为本地 TCP 承载，不能单独支撑 UDP/QUIC 迁移结论。
4. 如果第三篇必须研究远端 UDP/QUIC 观测，需要另找代理服务器侧或隧道出口侧 PCAP；这属于新的观测位置，不应混入当前单向 TCP 基线。

## 可复现来源

- 远程主机：`das@192.168.34.15`
- 原始 PCAP 根：`/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/Tor_proxy_family`
- 远程结果目录：`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/paper3_stage1_transport_audit_001/`
- 远程脚本 SHA-256：`46ae24713e7bd24c7446e67a54e3eb2fa02c656918e37d1b14235dd4da56608e`
- 汇总 SHA-256：`6f460080788aec2210ad5e98014bfb8a868cc15ef9c23828ae44052996761d8e`
- 逐 PCAP CSV SHA-256：`e2f75294a6cd8aecff5ee1169219f1706672bae303f0fac732b2f861cbea441a`

本地副本：

- `remote_summary.json`
- `pcap_transport_audit.csv`
- `summary.json` 中的审计脚本输出摘要

标签仍遵守此前的 user-confirmed operational scope；本审计只确认传输层覆盖，不把 PCAP 目录标签升级为独立 flow 真值，也不提供真实 arrival-order 证明。
