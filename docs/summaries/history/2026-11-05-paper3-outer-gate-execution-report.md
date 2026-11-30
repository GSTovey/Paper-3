---
type: experiment-execution-report
status: completed-development-pilot
created: "2026-11-05"
title: "Paper#3 单向中段可观测性、条件 LLR 与增量数据快照"
remote_root: "/mnt/data/zcx/paper3"
code_revision: "outer-gate-20261105-log-sni-streaming-shards"
---

# Paper#3 当前快照最小验证报告

## 1. 结论与关口

**当前数据存在连接起点之外的 ToP/Pure 信号，但生成式 LLR 的整体优势与跨 wrapper 误报控制尚未成立。**

从请求窗口中再丢弃前 32 个单向事件后，BCE GRU 在 AnyTLS、SS、Trojan、VLESS、VMess 上，三个种子均获得非零召回且该 pilot 的经验 ever-alert FPR 不超过 1%；Hysteria2 未通过。每个 wrapper 只有 25–52 条可解析 Pure 流，零误报不能解释为已经保证 1% FPR。

神经生成式 LLR 在中段上行优于 BCE，在下行低于 BCE；未见变换参数的合成实验暴露出明显 Pure 尾部失稳。保留该机制继续研究，当前不能写成生成式方法普遍优于普通因果分类器。

长度残差探针在六种 wrapper 上均出现 ToP/Pure 差异；尚未独立确认 SENDME 事件、周期或真实承载参数。因此本轮没有启动承载边缘化模型与全量神经实验。这个条件分支依照原计划的结构与校准关口停止；原始数据采集继续运行。

## 2. 数据快照与使用单位

S0 固定来源：

`/mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104/metadata/pcap_retained_20261105T025122Z.jsonl`

本轮逐次读取对应 result 的应用与采集状态，确认当前 S0 的 1,633 个任务均满足 application_ok、capture_transport_ok 且四份 PCAP 存在。此结果与历史 handoff 的“1,589 HTTP 成功、44 失败”记录不同，本轮使用当前逐次记录；未修改原始数据。

- 全量四视图抽取：20,283 条流记录，其中 client_outer 3,013 条、vps_egress 7,593 条。
- 日志与 SNI/Host 映射：2,662 条 resolved、222 条 ambiguous、129 条 unresolved。
- 开发 pilot：每个 wrapper 选 30 对完整 Pure/ToP 任务，共 360 个任务、677 条外层流。
- 主比较使用其中 583 条 resolved 且传输有效的外层流：329 条 ToP、254 条 Pure。其余候选完整保留。
- 200 个站点按 seed 42 固定为 train/calibration/confirmation；S0 的 304 个确认任务未进入任何本轮模型、归一化或阈值拟合，也未用于结果选取。

采集过程中另冻结 S1：2,181 个成功有效任务，较 S0 新增 548 个。累计训练任务 1,358 个、累计校准任务 447 个，保留原 S0 确认任务 304 个，并将新到达的 72 个确认任务单列。**S1 已冻结清单，本轮尚未进行 S1 增量复训或确认集评估。** 这些数字属于快照，不代表持续采集的最终数量。

## 3. 映射、输入与实现修正

映射链路为：client_outer 客户端端口 → VPS ingress 的来源端点 → 代理日志连接编号 → 日志目标 → VPS egress 的 IP 目标，或同次抓包中的 TLS SNI/HTTP Host。QUIC 一个外层连接对应多个逻辑目标时保留完整集合；同一日志连接存在多个匹配 egress 时保留 ambiguous。

该关联依赖当前采集环境中的端口保持及日志完整性；不将它推广为任意 NAT 环境下的逐包精确映射。egress/SNI/日志用于标注，模型仅接收 client_outer。

发现并修正了早期执行中的三个问题：

1. 早期 pilot 把 VPS 端当作本地端，导致 up/down 反向；当前 up 明确为客户端到 VPS。
2. task_id 包含 top/pure 后缀；当前先恢复同次请求对的 pair_group，再按站点固定划分。
3. 仅按时间重叠关联会引入大量假候选；Pure 日志还包含域名目标，需以同期 egress SNI/Host 验证。早期时间候选映射和方向错误的 pilot 不进入当前指标。

模型输入固定五维：log1p(frame length)、log1p(payload length)、log1p(同方向 IAT 毫秒)、FIN、RST。每个片段第一事件的 IAT 重置为零。IP、端口、绝对时间、wrapper、condition、日志、SNI、连接编号及任务信息均不进入模型。

三个视图分别为：

- start：从单条外层连接起点观察；
- request：仅保留 request_started 至 request_finished 的事件；
- request_offset32：在 request 中，按每个方向再丢弃前 32 个事件，重置状态后观察。

request 可能仍包含新建连接；offset32 是受控片段实验。二者均不等同于常驻 Tor、长寿命 guard 连接上的随机中段观测。

## 4. 模型、训练和评估

运行了 36 个视图×方向×留出 wrapper 组合，三个种子 42/43/44，共 **324 次神经网络训练**；同时运行线性条件高斯 LLR、边际 LLR、因果统计 Logistic Regression。

神经模型均为一层 hidden=32 的 GRU。BCE 与 TANDEM 适配各 3,777 个参数；生成式模型共享同规格主干、使用类别条件输出头，共 4,272 个参数。它们的主干相同，参数总量并不完全相等。生成式头为三个连续特征的对角高斯与两个标志位的 Bernoulli 分布。

TANDEM 对照是 **order-1 GRU 适配**：重叠双事件 posterior log-odds 减去单事件 log-odds，配合 multiplet BCE 和 LLLR。它依据[官方损失实现](https://github.com/TaikiMiyagawa/SPRT-TANDEM/blob/master/models/losses.py)，不作为原论文 TensorFlow/LSTM 完整复现报告。

训练配置为 12 epochs、AdamW、lr=0.001、weight decay=0.0001、batch=64、梯度裁剪 5；每流先平均损失，再按任务和类别加权。连续特征的归一化只使用源 wrapper 训练数据。所有训练、分析和依赖安装均在远程项目中完成，使用项目内 `.venv-outer-gate`，本轮采用 CPU。

观察预算为 16/32/64/128/256 个单向事件。阈值仅用源 wrapper 的 calibration Pure 选择；ever-alert 阈值以整条校准轨迹的最大分数确定。短流保留终止前的全部告警，不能因未到达预算而抹去误报。阈值相等时采用向上的 nextafter，避免最大值并列导致额外误报。

下表为观察上限 256 的 **ever-alert、固定 resolved cohort、六 wrapper 宏平均，再对三个种子平均**。短流和片段中无事件的流计入原 cohort；召回并非仅在到达 256 个事件的流上计算。1% 是源域校准目标，表中 FPR 为实际留出域结果。

| 观察视图 | 方向 | BCE 召回 / FPR | 生成式 GRU 召回 / FPR | TANDEM 适配召回 / FPR |
|---|---|---:|---:|---:|
| 连接起点 | 上行 | 82.19% / 16.67% | 83.57% / 7.00% | 80.08% / 16.67% |
| 连接起点 | 下行 | 84.31% / 1.31% | 82.01% / 0.33% | 85.32% / 0.99% |
| 请求窗口 | 上行 | 78.25% / 5.22% | 78.22% / 4.10% | 79.52% / 14.33% |
| 请求窗口 | 下行 | 78.04% / 1.21% | 69.04% / 1.00% | 79.98% / 1.32% |
| 请求窗口再去前 32 事件 | 上行 | 41.76% / 9.33% | 55.51% / 5.33% | 40.32% / 10.67% |
| 请求窗口再去前 32 事件 | 下行 | 61.51% / 2.89% | 51.70% / 2.89% | 62.30% / 3.33% |

完整 CSV 同时记录 TP/P、FP/N、名义 Wilson 区间、AUROC/AUPRC、预算覆盖和首次告警成本。对于 offset32，达到 256 个事件的流比例很低；上述 ever-alert 结果主要由较短片段贡献，不能改写成“每流均观察了 256 包”。

按站点聚类的探索性 paired bootstrap（2,000 次、未做多重比较校正）显示：offset32 上行生成式模型相对 BCE 的流加权召回差为 +15.91 个百分点，95% 区间 [11.80,19.90]；下行差为 -9.42 个百分点，区间 [-13.89,-5.34]。该分析按流加权，与表中的 wrapper 宏平均不是同一汇总。三个种子属于重复训练，不能把负样本数乘三。

首次告警成本以输入片段内的事件、字节和 capture-time span 统计；offset32 的定位与前 32 事件等待成本没有计入。当前结果不支持真实 arrival-order 或端到端实时延迟结论。样本量也不足以分辨 0.1% FPR，本轮未将其作为可验证运行点。

## 5. 结构探针与未见变换

结构探针在训练站点拟合 0–128 字节偏移，再在独立校准站点比较 514 字节附近的长度残差。上行 ToP 命中率约 79%–90%，Pure 约 0%–8%；每个 wrapper 仅 4–9 个校准 pair。这是长度结构线索，拟合偏移不能解释成已经识别真实封装开销。

[Tor cell 规范](https://spec.torproject.org/tor-spec/cell-packet-format.html)允许 cell 被分割到不同 TLS records，也允许一个 record 包含多个 cell。[Proposal 324](https://spec.torproject.org/proposals/324-rtt-congestion-control.html)将 SENDME 增量改为可配置参数，并列出 31-cell 默认值；因此不能把“每 100 cell”固定为本批现代 Tor 的已知周期。实际 Tor 日志版本为 0.4.9.15。当前缓存共识的 cc_alg=2 只作环境记录，不能倒推每个历史电路的协商状态。

31/100-cell 字节网格自相关均作为代理探针输出。由于没有 cell/SENDME 事件真值，也没有已知 wrapper 开销，本轮没有把自相关峰解释为 SENDME 被观测到。

合成实验使用类别条件 AR 依赖，训练 scale=1、shift=0；源校准为 1.1/0.1，未见测试为 2.2/1.5。源校准阈值保持固定时：

- 线性条件 LLR 在未见变换上的 ever-alert FPR 为 60.2%；
- 神经生成式 LLR 为 78.9%–100%；
- BCE 为 0.8%–91.4%，TANDEM 适配为 3.1%–51.6%，均存在种子不稳定。

这些结果只说明该受控变换下的失效，不代表真实 wrapper 的性能，也不验证增量复训必然有效。接下来的增量评估必须在同一冻结确认集上比较，并单列新到达确认集。

## 6. 交付与后续入口

远程当前代码位于 `code/evaluation/` 与 `code/models/`，规范与环境信息见结果包中的 protocol.json、environment.json 和 run-manifest.json。主结果目录：

`/mnt/data/zcx/paper3/data/results/diagnostics/paper3-outer-gate-parallel-s0-20261105/`

本地小型结果包：

[paper3-outer-gate-20261105](../../../code-results/results/diagnostics/paper3-outer-gate-20261105/README.md)

包中 REMOTE_SOURCES.json 逐文件给出远程来源与字节数。原始 PCAP、检查点、逐事件预测和完整训练日志继续保留在远程；本地没有执行模型训练。

已验证：三种 GRU 的未来追加因果性、逐事件状态与整段评分一致性、真实梯度更新、阈值并列值处理、所有留出 wrapper 与确认站点隔离。最大逐事件/批量差小于 6e-8。中断或输入错误的旧运行保留为失败/不完整工程记录，不作为负面科学结果；未删除已有文件。

增量入口为 `code/evaluation/freeze_outer_arrivals.py`。它复用固定 site partition，分别产出累计训练、累计校准、原 S0 确认和新增确认清单；未知站点保持 unassigned，不自动加入训练。S1 的复训、冻结确认集复评及真实承载边缘化模型均尚未执行，不能把本轮报告写成这些工作已经完成。
