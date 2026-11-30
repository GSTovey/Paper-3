---
type: research-direction-update
created: "2026-11-12"
stage: post-M0-workload-diagnosis
status: step1_completed_collection_spec_pending
---

# 承载与负载偏移下的序贯工作点稳定性

## 当前证据与问题定位

W1 范围内，已见承载、未见站点的源阈值 FPR 约为 0.5%，Pure 站点学习曲线在 50 个站点之后相对稳定。承载留出仍有 AnyTLS 集中的尾部风险。

W4 增加了更强的负载偏移。BCE 上/下行 FPR 为 99.75% / 87.77%，但 W4 内部的流级 AUROC 仍为 0.8717 / 0.8463。固定时长评分产生 99.89% / 87.10% FPR，支持连接形态敏感与源工作点迁移失稳的解释。等权计数/时长联合基线的 FPR 为 10.57% / 0.46%，伴随较低召回，说明形态表示与校准方式本身也会改变取舍。

立即分析结果和复现入口见 [W4 诊断 handoff](../../summaries/history/2026-11-12-paper3-workload-shortcut-handoff.md)。当前因果归因仍以多负载训练和控制消融补足。

## 训练级多负载数据

下一阶段拟补齐 W2、W4 的 Pure/ToP 配对，覆盖十个承载，作为新的开发训练环境。现有 W2–W5/C4 evaluation_only 数据继续保留其用途。

新增负载的候选为 WebSocket 消息、API 轮询和 SSH 类交互会话，拟选择 2–3 种整类留出，用于未见负载评估。W3/W5 继续用于评估。具体数量、目标端、访问脚本、配对键与采集批次由补采规格确定。

## M0′ 与 M1 顺序

扩展训练池后先执行 M0′，维持基线主干与容量选择规则，衡量多负载数据本身对工作点的改善。随后评估 M1，环境改为 carrier_id × workload_type。地区字段保留为来源与稳健性分层。

M1 的对照包括同主干 BCE、环境重加权，以及 BCE 加事后混合校准。评估同时报告留一承载、留一负载和 AnyTLS 单项。成功标准沿用相对同主干 BCE 降低 FPR 且召回不降。

M1 原型代码已经支持 carrier_id × workload_type 默认分组，当前阶段完成代码与测试，训练运行数为 0。S0/S1 继续封存，到方法冻结后一次性使用。

## 三个研究问题

- RQ1 考察外层证据在承载与负载偏移下的迁移，分别测量排序、源阈值工作点及连接形态相关性。
- RQ2 考察常驻会话中的中途观察者和在线证据累积。
- RQ3 考察最差承载与负载环境的尾部风险目标能否稳定工作点。

## 2026-11-17　COSINT 资料关联与用途对齐

[2026-COSINT-北邮时金桥关联分析](2026-11-17-paper3-cosint-research-directions.md) 补充了表示混淆、困难负类邻域、冻结源工作点和局部/累计证据的候选诊断。M0′ 与 M1 按前文顺序讨论，邻域候选的比较条件见关联分析。

本文“训练级多负载数据”段记录 11 月 12 日的计划时点。最新 A1–A3 用途登记为 W2/W4（含既有及后续）和 C5 属于开发训练，W3/W5/C4 用于已检视压力评估，C6 W6/W7 为封存整类留出。W4 分 `ny_fixed` 与 `multi_site`。具体来源见 [C5/C6 记录](../../summaries/history/2026-11-12-paper3-c5c6-capture-execution.md) 和 [最新数据交接](../../summaries/history/2026-11-11-paper3-capture-data-handoff.md)。
