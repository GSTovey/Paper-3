# Paired common-endpoint target-flow candidate pilot

Remote run directory:

`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/vast_full_tcp_endpoint_audit_002/target_flow_candidates_pilot_001/`

Input: 751 wrapper-stratified ToP/Pure path pairs with a unique common IP:port endpoint from the pilot port audit.

Output: 11,781 TCP stream candidates, with 10,522 ToP-side rows and 1,259 Pure Proxy-side rows. Every pair has at least one candidate on each side, but the flow counts are highly imbalanced; some ToP/Trojan pairs contain more than 200 candidate streams while the paired Pure Proxy capture contains one.

All `flow_label` values remain `unknown`; the mapping status only records that the stream endpoint matched the ToP/Pure common endpoint. 1,320 candidate streams have no payload packet, and all events use capture order rather than a verified arrival order.

This pilot is a candidate mapping artifact, not an accepted training, calibration or test manifest.
