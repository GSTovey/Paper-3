---
type: paper3-workstream-handoff
workstream: WS6
created: "2026-11-12"
status: completed_available_evaluation_snapshot
remote_root: "/mnt/data/zcx/paper3"
permitted_use: evaluation_only
---

# WS6 现实性压力测试交接

## 目标

评估 W2–W5 负载和 C4 常驻会话下的误报，并模拟 bootstrap 后中途接入的观察者。

## 已完成

- `/mnt/data/zcx/paper3/code/evaluation/run_workload_observer_stress.py` 提供 W2–W5 分层评估和 C4 observer segment 构造。
- W2–W5/C4 保持 `evaluation_only`，不进入训练或校准。
- C4 观察起点使用 `tor_bootstrapped` 或登记的 observer start；bootstrap 前事件排除。
- 单个 `session_id_steady` 内保持连续状态，起点状态清零；十二次访问不作为十二个 IID 负样本，独立负类单位按 session cluster 记录。
- 缺失或不确定的 observer start 保留为 unresolved，不静默补齐。
- 准备输出位于 `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws6-stress-physical`。

## 当前结果状态

早期 `ws6-stress-physical` 保留输入未齐的状态。当前已接入 M0 已选检查点、训练标准化统计和固定源阈值，逐个对已完成的 M0 上下文生成 evaluation-only 分数。

## 下一接手动作

输入准备入口为 `/mnt/data/zcx/paper3/code/evaluation/prepare_m0_ws6.py`，评分入口为 `score_m0_ws6.py`，聚类指标汇总入口为 `summarize_m0_ws6.py`，均位于同一远程 evaluation 目录。结果根目录为 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112/ws6_stress/`。

使用 WS0 冻结的 evaluation-only 快照。C4 主观察起点为第 7 次访问开始，状态与首个同向 IAT 在新观察片段重新初始化，沿用 offset32 和 256 个输入事件。告警延迟按 PCAP 时间跨度报告。缺失观察起点时保留未决和覆盖率记录。

完成后报告 W2–W5 分负载/承载/方向的 FPR，C4 会话聚类 FPR、召回、覆盖率及告警时间。W2 的区间按站点聚类，其余固定目标负载和 C4 按任务/会话聚类。模型折和种子对同一会话的重复评分保留模型规格标签。

## M0 接续完成结果

已完成全部 100 个 M0 上下文的已选模型评分与聚类汇总。使用 1,807 个任务、5,088 条有效外层流的冻结快照，其中 W2 为 338 个任务、W3 为 338、W4 为 684、W5 为 347、C4 为 100 个会话。C4 包含 57 个 Pure 与 43 个 ToP 会话。该完成状态对应此快照，后续补采仍可独立接续。

| 方法 | 方向 | W2 FPR | W3 FPR | W4 FPR | W5 FPR | C4 会话 FPR |
|---|---|---:|---:|---:|---:|---:|
| BCE GRU | up | 19.76% | 0.00% | 99.75% | 0.48% | 11.27% |
| BCE GRU | down | 10.92% | 0.00% | 87.77% | 1.59% | 5.33% |
| Generative GRU | up | 23.13% | 0.02% | 21.36% | 43.87% | 6.42% |
| Generative GRU | down | 8.80% | 1.37% | 4.70% | 1.86% | 40.02% |
| TANDEM order-1 GRU 适配 | up | 3.66% | 0.00% | 96.48% | 0.18% | 8.10% |
| TANDEM order-1 GRU 适配 | down | 7.81% | 6.03% | 34.20% | 4.81% | 13.94% |
| 统计 LR | up | 9.71% | 0.00% | 16.67% | 0.00% | 0.00% |
| 统计 LR | down | 10.40% | 0.00% | 88.97% | 0.00% | 0.00% |

W2–W5 列为流级 FPR 的模型规格宏平均，C4 列以会话任一流告警为风险单位。不同方法的召回和覆盖率在机器结果中同时保留。C4 的全部流覆盖率约为 up 34.37%、down 34.75%，报告同时保留全会话流清单与观察起点之后实际暴露流的指标。

完整结果位于 [WS6 summary.json](../../../code-results/results/main-experiments/paper3-m0-20261112/ws6_stress/summary.json)，逐方法/方向/承载/折/种子的整数计数、聚类区间和告警跨度位于同目录 metrics_clustered.jsonl。延迟使用从第 7 次访问开始的 PCAP 时间跨度。后续将这些压力结果交由用户判断方法与部署条件。

