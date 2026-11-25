# Full paired common-endpoint TCP candidate manifest

Remote authoritative artifact:

`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/vast_full_tcp_endpoint_audit_002/target_flow_candidates_full_001/target_flow_candidates.csv`

SHA-256: `23da3c28154cb95ca837d614a1a3da1caf5947a87dbb9afdea249aa86f9976e5`  
Size: 271 MB

The manifest contains 637,930 TCP stream candidates from 49,855 paired wrapper/site/PCAP keys. Every pair has ToP and Pure Proxy candidates. The candidate counts are highly imbalanced: 542,554 ToP-side streams and 95,376 Pure Proxy-side streams; ToP/Trojan alone contributes 461,195 candidates. 129,309 candidates have no payload packet.

Every row has `flow_label=unknown`, `mapping_status=paired_common_endpoint_candidate`, `event_order=capture_time_order`, and `arrival_order_available=false`. The manifest is therefore a complete candidate-flow audit artifact, not an accepted labeled dataset.

The companion `candidate_flow_group_counts.csv` separates payload-bearing and payload-free streams. Payload-free candidates are especially concentrated in ToP/Trojan (109,553 rows) and Pure Proxy/AnyTLS (5,911 rows), so they cannot be silently treated as early behavioral evidence.
