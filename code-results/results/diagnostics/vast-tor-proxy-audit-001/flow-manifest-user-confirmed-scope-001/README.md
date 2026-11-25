# User-confirmed operational-scope flow manifest

Remote authoritative directory:

`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/vast_full_tcp_endpoint_audit_002/flow_manifest_user_confirmed_scope_001/`

This manifest joins the 637,930 common-endpoint TCP candidates with the V5 split metadata and assigns ToP/Pure Proxy labels under the researcher-confirmed operational definition:

- each saved PCAP is one successful website access;
- the PCAP contains all client traffic for that access;
- every TCP stream connected to the configured proxy endpoint is a target-flow candidate;
- the proxy is generated through Clash or V2Ray.

The manifest has 542,554 ToP rows and 95,376 Pure Proxy rows, with zero split-group overlap and 49,855 pairs containing both conditions. Its status is `user_confirmed_operational_scope_conditional`: no connection log or per-capture config mapping exists, and events use capture order.
