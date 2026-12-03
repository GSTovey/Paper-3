# Paired endpoint intersection audit

For each common path key `(wrapper, site, pcap basename)`, the full endpoint audit compared the non-client endpoint IP sets in the ToP and Pure Proxy PCAPs. This is a candidate mapping test only; it does not assign flow labels.

Results over 69,950 common path keys:

- exactly one common endpoint IP: 49,855 pairs;
- no common endpoint IP: 20,095 pairs;
- more than one common endpoint IP: 0 pairs;
- one corrupted Pure Proxy PCAP is included in the zero-intersection group.

The one-common-endpoint pairs are concentrated in AnyTLS, Hysteria2, Mieru, Trojan and VLESS. Shadowsocks has only one such pair, and VMess has none. A 751-pair port-level pilot across the eligible wrappers found one common IP:port for every pair: `192.168.65.254:7897` for AnyTLS/Hysteria2/Mieru/VLESS, `45.76.51.23:443` for Trojan, and one Shadowsocks backend case on port 10710.

The full port-level verification completed with 49,855/49,855 pairs having exactly one common IP:port and no TShark failures. The stable patterns are `192.168.65.254:7897` for AnyTLS, Hysteria2, Mieru and VLESS; `45.76.51.23:443` for Trojan; and one eligible Shadowsocks pair on `209.248.42.195:10710`.

This is strong evidence for a reproducible **candidate flow selector** for these paired captures. It is still not a label proof: every selected flow remains `unknown` until the capture-side semantics and auxiliary-flow exclusion are independently verified.
