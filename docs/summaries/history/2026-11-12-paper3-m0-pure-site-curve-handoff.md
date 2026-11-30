---
type: paper3-workstream-handoff
workstream: M0-Pure-site-curve
created: "2026-11-12"
status: completed
remote_root: "/mnt/data/zcx/paper3"
---

# Pure 站点多样性学习曲线交接

该实验比较训练 Pure 站点数为 50、100、200、全部时的未见站点 FPR。每个 M0 上下文使用已经由校准折选定容量的 BCE，三个种子为 42/43/44。ToP 训练池固定，各规模仅改变 Pure 站点子集，训练标准化统计随相应训练输入拟合。

站点子集按 seed 42 的同一顺序嵌套抽取，同站点的地区、任务和连接一起保留。校准折、评估折、12 轮训练与源阈值规则沿用 M0。全部 Pure 站点规模复用 M0 已完成结果。

运行入口为 `/mnt/data/zcx/paper3/code/evaluation/run_m0_pure_site_curve.py`。结果位于 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112/pure_site_curve/`，日志为同结果根目录下的 `pure_site_curve.log`。

每个上下文保存 `sampling.json`、训练统计、检查点、预测、指标和 `complete.json`。全部上下文结束后生成 `metrics.jsonl` 与 `summary.json`。主报告为已见承载未见站点，另给出未见承载且未见站点。曲线保留 FPR、召回、覆盖率及站点区间。

全部 100 个上下文已完成，新增 900 个 BCE 拟合，全部 Pure 站点规模复用已有 M0 检查点。全部规模的平均实际站点数为上行 258.3、下行 256.98，差异来自同方向有效训练序列的覆盖。

以下为相同评估分母上的等权上下文宏平均 FPR。

| 方向 | 测试 cohort | 50 站点 | 100 站点 | 200 站点 | 全部 |
|---|---|---:|---:|---:|---:|
| up | 已见承载、未见站点 | 0.57% | 0.53% | 0.50% | 0.49% |
| up | 未见承载、未见站点 | 2.35% | 3.42% | 3.86% | 3.84% |
| down | 已见承载、未见站点 | 0.58% | 0.64% | 0.62% | 0.55% |
| down | 未见承载、未见站点 | 0.98% | 1.52% | 2.63% | 2.71% |

联合偏移上行 Recall 从 54.31% 升至 67.42%，下行从 48.58% 升至 66.95%。Pure 多样性增加带来召回提升，FPR 的变化需要与此取舍共同解释。

本地结果包括 [summary.json](../../../code-results/results/main-experiments/paper3-m0-20261112/pure_site_curve/summary.json)、[曲线点表](../../../code-results/results/main-experiments/paper3-m0-20261112/pure_site_curve/curve_points.csv) 和 [曲线图](../../../code-results/results/main-experiments/paper3-m0-20261112/pure_site_curve/pure_site_curve.png)。每个上下文的站点区间及实际站点、任务、流数保存于 metrics.csv，站点抽样仅使用一个嵌套排序种子 42。
