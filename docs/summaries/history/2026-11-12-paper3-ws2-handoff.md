---
type: paper3-workstream-handoff
workstream: WS2
created: "2026-11-12"
status: completed
remote_root: "/mnt/data/zcx/paper3"
---

# WS2 工作点验证与低基率校准交接

## 目标

在冻结检查点和固定源阈值下，使用 C2 W1 的 dev_v3 cohort 检验 1% 工作点，并以不复制流量的 `pi={0.001,0.01,0.05}` 做交叉拟合校准。

## 远程产物

- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws2-physical-input-final/ws2_summary.json`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws2-physical-input-final/ws2_workpoint_metrics.csv`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws2-physical-input-final/ws2_calibration_folds.jsonl`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws23_scores_72spec_fixed3.jsonl`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws23_flow_manifest.jsonl`

## 冻结协议

- cohort 为 `c2-pure-w1/dev_v3/W1/fresh`，347 个 registered_domain、23,717 条有效流。
- seed 42 五折；同站点的地区、承载、重复、条件、任务和连接共折。
- 6 个 held-out wrapper × BCE/generative 两方法 × up/down 两方向 × seeds 42/43/44，共 72 个规格；不训练、不更新 checkpoint。
- `pi=0.001` 只做 global；`pi=0.01/0.05` 可做 global 与 carrier。source threshold 逐方法复用原 `wrapper_metrics.csv`；OOF 只表示交叉拟合程序。
- 独立负类单位是站点级任一告警，不是流 IID；零事件且名义 95% 上界不超过 1% 至少需要 299 个独立站点级负类单位。

## 主要结果

| 方法 | 方向 | Recall | FPR | coverage |
|---|---:|---:|---:|---:|
| BCE GRU | up | 0.4633 | 0.1039 | 0.5043 |
| BCE GRU | down | 0.5661 | 0.0262 | 0.5343 |
| Generative GRU | up | 0.5420 | 0.0784 | 0.5043 |
| Generative GRU | down | 0.3972 | 0.0494 | 0.5343 |

Generative GRU global OOF 混合校准的 Recall/FPR：up 在 pi=.001/.01/.05 为 0.4176/0.0112、0.3598/0.0047、0.1169/0.0000；down 为 0.2643/0.0088、0.2245/0.0068、0.1278/0.0030。

## 限制与接手动作

结果只覆盖 W1、dev_v3 和当前采集 cohort；固定源阈值迁移后的 FPR 仍较高。不得将 OOF 或零经验误报写成稳定 1% 保证。后续引用以上述 final 目录和 fixed3 score manifest 为准。

