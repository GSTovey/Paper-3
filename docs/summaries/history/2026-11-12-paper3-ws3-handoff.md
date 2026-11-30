---
type: paper3-workstream-handoff
workstream: WS3
created: "2026-11-12"
status: completed
remote_root: "/mnt/data/zcx/paper3"
---

# WS3 跨地区泛化交接

## 目标

在相同冻结检查点、固定源阈值和共同站点键下，比较 Chicago 参考与 Tokyo、Singapore 测试，区分地区偏移和承载偏移。

## 远程产物

- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws3-physical-input-final/ws3_summary.json`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws3-physical-input-final/ws3_region_metrics.csv`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws3-physical-input-final/ws3_paired_region_deltas.csv`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws3-physical-input-final/ws3_carrier_shift_metrics.csv`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws23_scores_72spec_fixed3.jsonl`

## 冻结协议

- 只使用 C2 W1、dev_v3、W1、fresh cohort；confirmation、evaluation_only、pilot、warmup 和无效方向流排除。
- 公平键为 `registered_domain, carrier_id, repeat, condition, workload_type, session_mode`。
- Chicago 为 reference，Tokyo/Singapore 为 test；source threshold 固定，不在 Chicago 重新拟合。
- 72 个规格与 WS2 相同；不训练，S0/S1 未打开。

## 主要结果

| 方法 | 方向 | Chicago | Tokyo | Singapore |
|---|---|---:|---:|---:|
| BCE GRU | up | 0.5427 / 0.0405 | 0.6690 / 0.0552 | 0.6429 / 0.0498 |
| BCE GRU | down | 0.6653 / 0.0304 | 0.7438 / 0.0282 | 0.7776 / 0.0263 |
| Generative GRU | up | 0.7631 / 0.0320 | 0.7884 / 0.0391 | 0.7971 / 0.0387 |
| Generative GRU | down | 0.4215 / 0.0134 | 0.4985 / 0.0401 | 0.5013 / 0.0364 |

表中单元为 Recall/FPR。结果总计 72 个规格、762,804 条 score rows、257,940 条匹配区域结果和 3,240 条 carrier-pair 结果。

## 限制与接手动作

这些是匹配 cohort 下的描述性地区差异，不能单独作为地区因果机制结论。旧 20-site `cross-region-reference` 不作为 seen-carrier 主公平基线。后续引用以 `ws3-physical-input-final/` 和 fixed3 score manifest 为准。

