# Capture-order event sidecar pilot

Remote run directory:

`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/vast_full_tcp_endpoint_audit_002/event_sidecar_pilot_001/`

For 751 paired common-endpoint candidates, the extractor processed 1,502 PCAPs and wrote 361,334 packet events covering all 11,781 candidate streams. Each event includes candidate ID, pair/condition, packet index, timestamp, direction, frame length and TCP payload length.

The sidecar records `capture_time_order`; no real arrival-order metadata exists. This confirms the event-sidecar construction, but remains conditional on the user-confirmed target-flow scope and does not independently prove flow labels.
