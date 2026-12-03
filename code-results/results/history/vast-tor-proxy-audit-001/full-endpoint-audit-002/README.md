# Vast full TCP endpoint purity audit

Remote run directory:

`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/vast_full_tcp_endpoint_audit_002/`

The audit scans all 139,950 ToP/Pure Proxy PCAPs with TShark, records TCP stream counts, remote endpoint sets, ambiguous streams, payload-free streams, and parse failures. It does not assign flow labels and does not modify original PCAPs.

Launch PID at the remote host: `1420887`.

The run completed with:

- 139,949 successful PCAP parses and 1 TShark error;
- 715,246 TCP streams;
- 45 PCAPs with streams for which no non-client endpoint could be identified;
- 4,760 PCAPs with more than one non-client endpoint;
- 11,121 PCAPs containing at least one payload-free TCP stream;
- 131,037 payload-free TCP streams in total.

The filtered exception table contains 15,753 PCAP rows. The full remote CSV hash is `623f0533bb299fc8e7d72ab9bdc91d45b55732f9ff97548af922d56c6c7280ee`; the local exception table is the review-sized artifact. These results rule out assigning the directory label to every TCP stream without a further target-flow rule.

The targeted port audit shows why the extra endpoint matters: many Shadowsocks multi-endpoint cases are two proxy backend IPs on port 10710, but ToP/Trojan and ToP/VMess cases also contain ordinary HTTPS or Tor-relay-like endpoints alongside the apparent proxy endpoint. Examples include `23.249.16.35:443` plus `45.76.51.23:443`, and ToP/VMess Instagram captures with 5–16 public endpoints. These cannot be collapsed into one proxy endpoint by a generic rule.
