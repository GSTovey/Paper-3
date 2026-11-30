# M0 全量开发数据与补充评估结果

本目录保存远程运行 `paper3-m0-20261112` 的小型结果副本。权威来源为 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112/`，检查点、逐流预测和运行日志保存在该远程目录。源代码快照位于远程 `source/`。

训练快照包含 27,625 个任务、472 个站点和 44,590 条连接，按十个基础承载、五个站点折、物理 up/down 执行 M0。神经方法 seeds 为 42/43/44，统计 LR seed 为 0。容量只在校准折选择，S0/S1 保持封存。

| 文件 | 内容 |
|---|---|
| [summary.json](summary.json) | 最终 M0 汇总、逐承载计数与区间、三项分支统计、补充任务索引 |
| [metrics.csv](metrics.csv) | M0 每个方法、方向、承载、站点折与种子的三个 cohort 指标 |
| [protocol.json](protocol.json) | 原 M0 冻结协议与训练配置 |
| [supplement_protocol.json](supplement_protocol.json) | M0 完成 47/100 时登记的补充规则 |
| [completion_inventory.json](completion_inventory.json) | 100 个 M0、100 个曲线、30 个严格族留出、100 个 WS6 上下文的完成数量 |
| [Pure 曲线汇总](pure_site_curve/summary.json) | 50/100/200/全部 Pure 站点的 FPR、召回与覆盖率 |
| [Pure 曲线点表](pure_site_curve/curve_points.csv) | 曲线坐标和实际 Pure 站点、任务及流数 |
| [Pure 曲线图](pure_site_curve/pure_site_curve.png) | 上下行两个方向的曲线预览，SVG 保存在同目录 |
| [M0 承载族分层](ws5_family/summary.json) | 已见族内新承载与严格未见族的分层指标 |
| [严格族留出](ws5_strict_family/summary.json) | 排除目标族训练和校准的原始分数诊断及未决状态 |
| [WS6 压力评估](ws6_stress/summary.json) | W2–W5 与 C4 的固定检查点评分汇总 |
| [WS6 聚类明细](ws6_stress/metrics_clustered.jsonl) | 整数 FP/N、Recall、聚类区间、覆盖率与 PCAP 告警跨度 |

`summary.json` 的 `decision_reports` 先在每个承载与种子内部汇总五个站点折，再平均种子，最后对十个承载宏平均。`aggregates` 保留等权上下文汇总。重复种子和模型折沿用相同评估样本。

WS6 对应冻结的 1,807 个 evaluation-only 任务、5,088 条流，其中 C4 为 100 个会话。主观察起点设为第 7 次访问开始，指标同时保留全会话流和起点后实际暴露流，延迟范围为 PCAP 时间跨度。

M1 已完成代码与三项单元测试，训练和评估折运行数均为 0。后续研究方向由用户结合本次完整结果确定。

研究交接入口为 [M0 handoff](../../../../docs/summaries/history/2026-11-12-paper3-m0-handoff.md)。
