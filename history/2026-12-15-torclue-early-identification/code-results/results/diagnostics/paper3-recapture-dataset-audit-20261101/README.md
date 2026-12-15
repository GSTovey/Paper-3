# Paper#3 重抓数据审计证据

- 主报告：[2026-11-01-paper3-recapture-dataset-audit.md](../../../../docs/summaries/history/2026-11-01-paper3-recapture-dataset-audit.md)
- 机器可读摘要：[audit-summary.json](./audit-summary.json)
- 远程来源：`das@192.168.34.15:/mnt/data/zcx/dataset_2610`
- 完整元数据：远程 `metadata/`（含 `MANIFEST.csv`、`capture_index.csv`、`NODE_MAP.csv`、`_meta/`、`_preflight/`）。
- 审计方式：只读递归枚举、逐 PCAP 头和记录解析、逐包 TCP/UDP 解析、Pairs 文件名配对检查；流级 manifest 作为正式实验前处理由脚本从 PCAP 生成。
- 远程数据未修改；原始 PCAP 未复制到本地。
