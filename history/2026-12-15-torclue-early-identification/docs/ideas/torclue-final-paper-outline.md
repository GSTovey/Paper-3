# TorClue 七章论文提纲

2026-12-07 · Scientific Content Frozen · 冻结参照 `torclue_or_20261215` · [当前方法设计](2026-12-15-torclue-waiting-value.md)

**TorClue: When Can Proxy Traffic Reveal the Presence of Tor?**

TorClue 研究如何在复杂加密代理承载下表达和利用有限观测中的 Tor 判别证据。以经过验证的客户端外层 TCP SYN 为访问起点，在已知代理路径上区分 ToP 与同承载 Pure。框架统一受限表示、整体及局部行为证据、证据确认和决策建模。 [数学方法与证据](torclue-manuscript-reconstruction-blueprint.md) · [投稿前验证报告](../summaries/2026-12-07-torclue-manuscript-refinement-report.md)

## 三项贡献

1. 通过真实类别对、固定读出和承载干预说明连接组织、长度和相对表示的条件依赖，明确联合代数恢复及残余承载与尺度关联。
2. 提出 TorClue 的多粒度受限行为证据建模框架，以统一的双向均长关系表达整体前缀和局部完整单元。五秒整体读出在应用对齐后维持低 BER，局部正证支撑 SYN 起始窗的提前决定。
3. 按访问量化联合决定的提前收益与误报代价。两秒单线程测试计入共同 TCP 重放后，ECHO 与 Basic Joint 的配对处理时间中位比为 3.02。

## I. Introduction

从共用代理的 ToP/Pure 路径切入，结合 42 块的连接计数反转与 F3 长度工作点变化，提出受限行为证据的科学问题与多粒度假设，介绍 TorClue 和三项贡献。Fig. 1 同时给观察场景和核心动机。

## II. Background

- **A. Tor-over-Proxy Communication**。介绍 ToP/Pure、外层代理识别研究及其类别定义，定位最接近的 NestTor。
- **B. Encrypted Traffic Classification**。联系长度与行为统计、YaTC 的多层流表示、NetMamba 与 TrafficFormer 的序列预训练、跨流聚合及环境捷径。
- **C. Early Traffic Identification**。比较起始固定事件、定时分类与置信度退出的技术机制，说明 ECHO 的早判交集。

## III. Methodology

- **A. Problem Formulation**。定义访问、可验证 TCP SYN、窗口边界、已去重的外层事件及三值决定。
- **B. Framework Overview**。给出四模块和真实信息流。
- **C. Identifier-Restricted Behavioral Representation**。给出显式输入限制、固定支持上的均长份额不变性、非对称变换、R1c 联合恢复及统计关联。
- **D. Multi-Granularity Behavioral Evidence**。定义冻结整体 R1b、首确认锁定、同连接两单元和最小档位。
- **E. Evidence-to-Decision Modeling**。给出基础联合与同帧确认，分解召回、误报、正确覆盖和配对时延。分析 TCP 去重、连接组织、增量统计和读出的开销。

## IV. Experimental Setup

- **A. Datasets**。W1、W2、W4m 共 3,987 个合格开发访问，配套四视角与 C1 真实配置。
- **B. Comparison Methods**。C0、F3、R1c 的证据角色，普通置信度级联和 ECHO、NestTor、ET-BERT 的输入及读出。
- **C. Evaluation Protocol**。站点留出、五种 TCP 留一承载、四共有承载六向跨负载、同事件、冻结原生模型的应用对齐和位置跨度对照，以及 C1 AnyTLS 限时配置干预。
- **D. Evaluation Metrics**。完整分母召回、FPR、正确覆盖和未决，已决定样本的 BER、Macro-F1、正确决定时间，以及同主机热态处理时延、吞吐、增量状态和模型常驻资源。

## V. Evaluation

| RQ | 正文的科学发现 |
| --- | --- |
| RQ1 · Conditional Validity of Behavioral Evidence | How do communication conditions affect the validity of behavioral evidence? 连接反转、共同分母后段嵌套窗、C1 全连接 F3/R1b 对照、四视角与 R1c 联合恢复共同解释表示的条件依赖。 |
| RQ2 · Discriminative Information in Restricted Representations | What discriminative information is retained by restricted behavioral representations? 冻结 R1b 的起始窗迁移与应用对齐、局部最小档位和同事件控制定位两种证据。无序两单元的承载与对数尺度预测量化残余关联。 |
| RQ3 · Evidence Availability and Identification Performance | How does evidence availability affect identification under limited observation? 逐访问重叠解释短窗收益与误报，主结果涵盖源约束和六向跨负载，补充 ECHO、NestTor 条件响应和同主机资源开销。 |

## VI. Discussion

讨论判别证据在已知起点和已知访问归属下的价值，解释局部确认的类别不对称、不可撤回误报、常驻和未知起点，以及开发验证与独立终评的适用范围。

## VII. Conclusion

总结多粒度关系保留的信息、逐访问互补及已测量的计算优势，将适用条件和相应识别效果写入结论与摘要。

正文图表和原始记录见[蓝图证据表](torclue-manuscript-reconstruction-blueprint.md#7-正文图表与原始证据)。全预算、六向迁移、留一承载、严格源工作点及验证补表对应附录与冻结记录。 [互补报告](../summaries/2026-12-04-torclue-complementary-evidence-finalization-report.md) · [早期识别报告](../summaries/2026-12-04-torclue-early-identification-finalization-report.md)
