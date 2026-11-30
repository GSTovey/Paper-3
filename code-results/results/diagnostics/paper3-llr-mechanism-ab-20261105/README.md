# Paper#3 条件事件证据 A/B 诊断

[诊断报告](../../../../docs/summaries/history/2026-11-05-paper3-llr-mechanism-ab-report.md)

远程结果：/mnt/data/zcx/paper3/data/results/diagnostics/paper3-llr-mechanism-ab-20261105/

- A_component_summary、A_segments：前 32 与后续事件的分量贡献。
- A_residuals、A_residual_summary：密度残差、尾部和相关性。
- A_flag_calibration、A_training_fit_audit：稀有标志的实际发生率与预测概率。
- A_peak_contributions：正确/错误告警分量。
- A_cohort_aligned_score_accounting、A_score_accounting_summary：冻结隐藏状态的输出记账，不是重新训练的输入消融。
- B_rank_threshold、B_macro_summary、B_wrapper_summary：排序、阈值、FP/N、TP/P。
- B_pure_tails_primary：源/目标 Pure 分位数。
- B_common_cohort、B_same_flow_accumulation*：固定 cohort 的位置比较。
- B_full_observed_slice、B_observed_end_summary：实际片段末端回放。
- protocol、summary、diagnostic_decision：协议、检查和阶段判断。
- REMOTE_SOURCES.json：各文件的远程来源与字节数。

复用 324 个已有检查点，无新增训练；原 256 事件 ever-alert 决策差异为 0。S0/S1 确认集未使用。目标同集 oracle 只作诊断；种子×流记录不等于独立流数。
