# Paper#3 阶段一：Vast 传输层覆盖审计

本目录预留给 `audit_vast_transport_scope.py` 在远程 Vast 原始 PCAP 上生成的审计结果。

审计范围：

- `Tor_over_Proxy` 与 `Pure_Proxy` 的七个 wrapper；
- TCP 与 UDP 事件；
- UDP stream、payload 和 `frame.protocols` 中的 QUIC 标记；
- wrapper、网站和 ToP/Pure 分组覆盖；
- PCAP 内 capture-order 的可重建性。

脚本不做以下操作：

- 不给 TCP/UDP conversation 分配独立标签；
- 不把 PCAP 目录标签传播为正式 flow 真值；
- 不把 capture order 解释为真实 network arrival order；
- 不在本目录保存原始 PCAP 或完整事件副本。

当前状态：远程全量审计已完成。结果和解释见 [transport-audit-result-20261027.md](./transport-audit-result-20261027.md)。`remote_summary.json` 显示 139,949 个可解析 PCAP 中 UDP/QUIC 均为 0，Hysteria2 19,991 个 PCAP 也均为 0；这表示当前采集点没有远端 QUIC/UDP 观测，不表示 Hysteria2 协议本身没有 UDP/QUIC。
