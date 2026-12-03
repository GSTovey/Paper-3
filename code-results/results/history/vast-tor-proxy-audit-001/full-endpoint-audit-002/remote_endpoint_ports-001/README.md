# Multi-endpoint port audit

This table covers the 4,760 PCAPs from the full endpoint audit that contained more than one non-client endpoint. It records endpoint IP:port pairs and does not assign labels.

The dominant Shadowsocks pattern is two backend IPs on port 10710. Other patterns are different: ToP/Trojan and ToP/VMess captures can contain an apparent proxy endpoint alongside other public HTTPS or relay-like endpoints. Those flows require source-generation evidence before any target-flow selection rule can be accepted.
