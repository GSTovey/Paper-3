# 目标承载输入统计适配探针

[执行报告](../../../../docs/summaries/history/2026-11-06-paper3-target-input-adaptation-probe.md)

远程结果位于 /mnt/data/zcx/paper3/data/results/diagnostics/paper3-target-input-adaptation-20261106/。

- metrics.csv、macro_metrics.csv 给出固定站点和五折 OOF 的源阈值及目标 Pure 参考。
- paired_changes.csv 给出同 cohort 召回/FPR 差与站点区间。
- fold_metrics.csv 保留逐折样本量、参考 Pure 数量和实际评估 FPR。
- target_moments.json 给出目标统计、事件数、站点区间和组成敏感性。
- false_alert_events.csv、pure_event_distributions.json、event_distribution_summary.csv 给出 Pure 误报触发与长度/IAT 对照。
- protection_pi_grid*、protection_pi_summary.csv、pi_grid_feasibility.csv 保留 0.1%/1%/5% 保护层网格。不可实现的正类比例和无穷阈值已标记。
- decision.json 给出正式条件训练关口，当前均未触发。
- validation.json、test_results.json、site_folds.json 保留基线复现、测试和站点分折。
- configuration_evidence.json 只记录安全的配置选项路径，不据此认定协议原因。
- REMOTE_SOURCES.json 逐文件记录远程来源与字节数。

复用 216 个检查点，BCE 和生成式都使用相同目标统计估计。确认站点未用于本轮适配、阈值参考或评估。主探针保留目标池实际 ToP 组成，权重不更新，源阈值冻结。

现有 GRU 没有 BatchNorm。本轮为输入统计替换探针，不作为完整 AdaBN 复现。逐流预测、大型日志和所有检查点继续保留在远程。
