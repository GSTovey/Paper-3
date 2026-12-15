# W4 排序与连接形态诊断结果

运行标识为 paper3-workload-shortcut-20261112，权威来源为 `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workload-shortcut-20261112/`。输入来自 M0 已冻结的 WS6 分数和现有计数/IAT 缓存，本轮模型训练和新增分类器拟合均为 0。

- [summary.json](summary.json) 保存主汇总、逐承载结果、覆盖率、区间和解释范围。
- [protocol.json](protocol.json) 保存形态评分、源校准和任务 bootstrap 协议。
- [w4_by_carrier.csv](w4_by_carrier.csv) 保存按承载、方向与方法的 AUROC、任务 AUROC、固定阈值 FPR、Recall 和区间。
- [w4_per_spec.csv](w4_per_spec.csv) 保存每个模型折与种子的整数计数及覆盖率。
- [shape_calibration.jsonl](shape_calibration.jsonl) 保存形态基线在 W1 Pure 校准折上的尺度和阈值。
- [w4_time_count_descriptions.csv](w4_time_count_descriptions.csv) 保存 W4 可评分流的计数、时长和正 IAT 变异系数描述。

分析覆盖六个现有承载、350 个 Pure 任务与 334 个 ToP 任务。AUROC 在可评分流上计算，风险指标分母包括全部候选，同时报告两类的覆盖率。500 次任务 bootstrap 在各模型折和种子间共享任务重采样。任务级结果为同任务可评分流的最高分。

形态联合基线使用两个预先固定为 1 的系数，W1 Pure 校准尺度和阈值只使用对应源校准折。统计特征限于同方向事件计数和 IAT，组件对照为计数单项、观察时长单项。

结果解释见 [独立 handoff](../../../../docs/summaries/history/2026-11-12-paper3-workload-shortcut-handoff.md)，分析代码副本为 [analyze_w4_shortcut.py](../../../code/evaluation/analyze_w4_shortcut.py)。
