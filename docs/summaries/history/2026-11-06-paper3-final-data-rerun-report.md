---
type: final-data-rerun-report
status: completed-full-development-rerun
created: "2026-11-06"
title: "Paper#3 最终 3,000 合格任务重跑与 S0 对照"
remote_root: "/mnt/data/zcx/paper3"
---

# 最终采集数据重跑报告

## 1. 数据闭合

最终采集目录为：

`/mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104/`

采集统计：

- 有效 PCAP 12,000 / 12,000
- 合格任务 3,000
- 每个合格任务四个观测点 PCAP 全部保留
- 总尝试 4,509
- HTTP 访问失败 1,395
- 抓包或传输失败 114
- 失败 PCAP 0
- 服务正常结束，Result=success

我从 `metadata/attempts.jsonl` 和每个 `raw/<attempt_id>/result.json`、四份 PCAP 重新构建最终有效任务清单。最终得到 3,000 条任务，四份 PCAP 均存在，按 wrapper 和 condition 的计数记录在 `manifest_summary.json`。

全量流提取完成：

- 3,000 个任务
- 5,484 条 client_outer 候选映射记录
- 所有候选均保留
- 映射使用客户端源端口、VPS ingress、代理连接编号、egress IP 目标和 Pure 的 SNI/Host 证据
- 不按连接大小选择唯一流

## 2. 全量复训协议

沿用 S0 的模型和评估入口：

- wrapper leave-one-out
- 训练种子 42、43、44
- BCE GRU、生成式 GRU、TANDEM order-1 适配
- start、request、request_offset32
- up/down 两个单向方向
- 16、32、64、128、256 个事件预算
- ever-alert 和 terminal/prefix 评分
- 源 Pure 校准阈值
- S0 confirmation 站点继续留出

最终模型输入包含非 confirmation 站点的 4,485 条 resolved 且传输有效外层候选流。确认站点没有用于训练或校准。共完成 324 个模型训练组合。

## 3. 结论发生了变化

下面是 request_offset32、256 事件上限、ever-alert 的 wrapper 宏平均结果。FPR 是当前开发留出 cohort 的经验值，覆盖率表示达到 256 事件的比例。

| 方向 | 模型 | S0 Recall / FPR | 最终 3,000 任务 Recall / FPR |
|---|---|---:|---:|
| 上行 | BCE GRU | 41.76% / 9.33% | 57.26% / 1.50% |
| 上行 | 生成式 GRU | 55.51% / 5.33% | 41.79% / 2.92% |
| 上行 | TANDEM 适配 | 40.32% / 10.67% | 48.23% / 0.84% |
| 下行 | BCE GRU | 61.51% / 2.89% | 47.75% / 6.62% |
| 下行 | 生成式 GRU | 51.70% / 2.89% | 56.82% / 4.84% |
| 下行 | TANDEM 适配 | 62.30% / 3.33% | 45.03% / 8.56% |

S0 中的“生成式 GRU 上行改善、下行下降”没有在最终 3,000 任务上保持。最终数据表现为：

- 上行由 BCE GRU 获得更高 Recall，且 FPR 低于 S0。
- 下行由生成式 GRU 获得最高 Recall和最低 FPR。
- TANDEM 适配在上行的 FPR 最低，但 Recall 低于 BCE。
- 没有一个模型在两个方向都占优。

因此，当前方法结论应改成方向特定的条件证据问题。生成式 LLR 仍有研究价值，但不能作为方向无关的主模型优势。

## 4. 对原研究判断的影响

最终数据支持继续研究条件事件证据学习，也支持把承载变化和方向差异作为核心问题。结果不支持“新增成功数据会自动改善模型”的假设。新增任务改变了：

- wrapper 和 condition 的样本比例；
- 可解析候选流的覆盖；
- Pure 分数尾部；
- 源域校准阈值；
- 训练与留出站点的组成。

这正是需要在增量训练中固定 confirmation 集并分别报告 arrival-test 的原因。

当前 FPR 仍不能写成可靠的 1% 保证。最终开发模型的 256 事件覆盖率约为 0.74%–2.11%，且 wrapper 级有效负样本规模与站点聚类仍有限。当前结果适合比较机制和方向差异，不能作为正式低 FPR 验收。

## 5. 已完成与未完成

已完成：

- 最终 3,000 任务有效清单；
- 全量四观测点流提取；
- 全量候选连接映射；
- 720 任务 pilot 对照；
- 3,000 任务全量开发集流级输入；
- 324 个最终模型训练组合；
- S0 与最终任务集的关键指标对照；
- 结果回写本地。

仍需单独完成：

- 最终 3,000 任务上的 A/B 密度残差与分量贡献完整重跑；
- S0 confirmation 与新增 confirmation 的正式增量确认评估；
- C 阶段单因素环境变换；
- 因果环境状态原型；
- 正式确认集上的 1% FPR 工作点验收。

本轮最终模型运行是全量开发重跑。A/B 诊断的完整报告仍以 S0 版本为主，不能把 S0 的密度拟合诊断数字直接当作最终 3,000 任务的 A/B 结果。

[最终结果索引](../../../code-results/results/diagnostics/paper3-final-data-rerun-20261106/README.md)
