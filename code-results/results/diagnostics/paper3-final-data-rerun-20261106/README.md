# Paper#3 最终 3,000 任务重跑

[最终报告](../../../../docs/summaries/history/2026-11-06-paper3-final-data-rerun-report.md)

远程结果目录：

`/mnt/data/zcx/paper3/data/results/diagnostics/`

本地结果包：

- `manifest_summary.json`：从 `attempts.jsonl` 和四份 PCAP 重建的 3,000 个有效任务。
- `final_eligible_manifest.jsonl`：最终有效任务清单。
- `mapping_summary.json`：5,484 条外层候选映射。
- `final_macro_metrics.csv`：最终全量开发复训宏平均。
- `final_full_model_summary.json`：324 个模型训练组合的执行摘要。
- `s0_final_full_comparison.csv`：S0 与最终 3,000 任务对照。
- `full_comparison_summary.json`：最终重跑判断。
- `REMOTE_SOURCES.json`：同步文件的远程来源。

最终全量复训使用非 confirmation 站点的 4,485 条 resolved 外层候选流。原始 PCAP、检查点、逐事件预测和完整训练日志留在远程。
