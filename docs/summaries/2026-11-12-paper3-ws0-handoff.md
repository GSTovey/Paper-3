---
type: paper3-ws0-handoff
workstream: WS0
created: "2026-11-12"
status: completed
remote_root: "/mnt/data/zcx/paper3"
---

# WS0 统一数据底座交接

## 目标

为 WS1–WS6 提供统一的逐任务、逐连接和逐事件输入，固定方向、承载族、事件顺序、站点折分与 `permitted_use`。

## 远程产物

- `/mnt/data/zcx/paper3/code/evaluation/ws0_physical_data.py`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws0-physical-input/task_manifest.jsonl`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws0-physical-input/flow_manifest.jsonl`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws0-physical-input/events/<attempt_id>.jsonl.gz`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws0-physical-input/ws0_summary.json`

## 冻结协议

- 物理 `up` 为 client→VPS；首个 TCP SYN 或首个 UDP 客户端数据报必须为 `up`。`invalid_direction` 保留但不评分。
- `observable_family` 按每条连接的实际传输层、该连接的 TLS ClientHello 或 QUIC long-header 证据推导，不按整份 PCAP 聚合。
- AnyTLS 只使用 `warmup_closed` 之后的 `target_lifetime` 连接；事件保持 capture order。
- `registered_domain` 使用 seed 42 冻结为五折，`site_fold` 为 0–4。
- S0、S1 和 `confirmation` 封存，不读包、不评分。
- `beta=0.01`；混合池比例为 `pi={0.001,0.01,0.05}`；W2–W5/C4 为 `evaluation_only`。

## 已完成证据

- 38,819 个任务；29,924 个活动任务；8,895 个封存任务。
- 56,280 条逐连接流；29,924 个事件文件。
- `tcp_tls_visible` 34,125、`udp_quic_visible` 9,784、`tcp_opaque` 8,762、`udp_opaque` 3,609。
- 52,608 条流方向和映射检查通过；3,672 条 `invalid_direction` 流被保留并排除评分。

## 限制

流清单的连接级状态用于统一物理输入和评分筛选，不能替代每个 VPS egress 候选都具有独立网站真值的假设。WS6 当前仍缺少 evaluation-only 固定模型分数。

## 下一接手动作

下游统一引用 `ws0-physical-input`；不要引用 `ws0-unified-data` 或旧 `ws0-scores-*`。

