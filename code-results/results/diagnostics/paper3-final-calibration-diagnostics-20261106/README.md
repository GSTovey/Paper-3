# 最终承载校准与无对齐诊断

[执行报告](../../../../docs/summaries/history/2026-11-06-paper3-calibration-diagnostics.md)
[方向勘误](../../../../docs/summaries/history/2026-11-06-paper3-final-direction-erratum.md)

远程主结果位于 /mnt/data/zcx/paper3/data/results/diagnostics/paper3-calibration-independent-20261106/。

- wrapper_metrics.csv 给出各 wrapper、方向、预算、策略、种子的源阈值、oracle 和 FP/N。
- length_coverage.csv、length_only_metrics.csv、length_matched_metrics.csv 给出类别长度、覆盖与匹配对照。
- unaligned_window_metrics.csv 和 alert_cost_summary.csv 给出完整序列滑窗与告警成本。
- macro_summary.csv、mixture_summary.csv、confirmation_summary.csv 保留站点和 wrapper 不确定性。
- mixture_primary_metrics.csv、confirmation_primary_metrics.csv 导出污染上界 0.05 下的 Offset32 和 64 事件窗口明细。其他上界与窗口的全量逐拟合表留在远程。
- calibration_thresholds.json 索引全部 28,512 份阈值，并给出代表性分组记录。
- false_alert_examples.json、classical_fp_concentration.csv 给出具体误报流和 16.67% 宏平均的来源。
- input_validation.json、feature_replay_validation.json、test_results.json 保留隔离和执行检查。
- REMOTE_SOURCES.json 给出每个同步文件的远程来源与字节数。

当前表中的方向均为物理方向，trained_direction 保留旧检查点方向。S0/最终“方向优势反转”判断已撤回。混合校准的低误报伴随召回损失，分组回退结果不代表已经验证了分组收益。确认站点仅在冻结协议后评估，未用于拟合或选择。

复用正常入口时，指定新的输出根目录以保留原结果。完整流程使用 run_wrapper_calibration_diagnostics.py 的 --input、--models、--output 和可选 --worker/--stages 参数。run_unaligned_window_diagnostics.py 默认选择 windows 阶段。两者均位于远程 code/evaluation/。
