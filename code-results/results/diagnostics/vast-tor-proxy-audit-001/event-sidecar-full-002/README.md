# Full capture-order event sidecar

Remote authoritative directory:

`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/vast_full_tcp_endpoint_audit_002/event_sidecar_full_002/`

The sidecar covers all 49,855 common-endpoint pairs and all 637,930 candidate streams. It contains 27,768,595 packet events in 276 compressed JSONL parts. Every candidate stream has events; there were no extraction failures.

Each event records candidate ID, pair/condition, TCP stream, packet index, capture timestamp, direction, frame length and TCP payload length. The order is `capture_time_order`; no real arrival-order metadata is available. Labels remain conditional on the user-confirmed operational scope and are not independent connection-log labels.
