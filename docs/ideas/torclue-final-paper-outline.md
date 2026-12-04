# TorClue 七章论文提纲

2026-12-04 · Method Finalization and Manuscript Preparation

**TorClue: When Can Proxy Traffic Reveal the Presence of Tor?**

TorClue 研究如何在复杂加密代理承载下表达和利用有限观测中的 Tor 判别证据。以经过验证的客户端外层 TCP SYN 为访问起点，在已知代理路径上区分 ToP 与同承载 Pure。完整框架包含受限表示、整体证据、局部证据和证据到决策建模。 [正式蓝图、数学方法与证据表](torclue-manuscript-reconstruction-blueprint.md)

## 三项贡献

1. 用真实类别对和配置对照揭示连接组织与绝对长度的条件依赖性，并量化联合比例恢复的程度。
2. 提出统一的多粒度受限行为证据框架，给出首次确认、两类读出、未决状态和逐访问决策分解。
3. 用四视角、同事件控制与跨条件开发验证量化两类证据的有效时段、完整分母识别能力和观察代价。

## I. Introduction

从共用代理的 ToP/Pure 路径切入，结合 42 块的连接计数反转与 F3 长度工作点变化，提出受限行为证据的科学问题与多粒度假设，介绍 TorClue 和三项贡献。Fig. 1 同时给观察场景和核心动机。

## II. Background

- **A. Tor-over-Proxy Communication**。介绍 ToP/Pure 与外层、代理入口和出口，定位最接近的 NestTor。
- **B. Encrypted Traffic Classification**。说明长度及行为、字节预训练、跨流聚合、环境捷径和匹配观察研究。
- **C. Early Traffic Identification**。比较起始固定事件、定时分类与置信度退出的技术机制，说明 ECHO 的早判交集。

## III. Methodology

- **A. Problem Formulation**。定义访问、可验证 TCP SYN、窗口边界、已去重的外层事件及三值决定。
- **B. Framework Overview**。给出四模块和真实信息流。
- **C. Identifier-Restricted Behavioral Representation**。给出均长份额、共同尺度与等倍复制性质、非对称变换及 R1c 联合恢复。
- **D. Multi-Granularity Behavioral Evidence**。定义冻结整体 R1b、首确认锁定、同连接两单元和最小档位。
- **E. Evidence-to-Decision Modeling**。给出基础联合与同帧确认，分解新增召回、误报、正确覆盖和配对时延。

## IV. Experimental Setup

- **A. Datasets**。W1、W2、W4m 共 3,987 个合格开发访问，配套四视角与 C1 真实配置。
- **B. Comparison Methods**。C0、F3、R1c 的证据角色，普通置信度级联和 ECHO、NestTor、ET-BERT 的输入及读出。
- **C. Evaluation Protocol**。站点留出、五种 TCP 留一承载、四共有承载六向跨负载、同事件、应用对齐与配置干预。
- **D. Evaluation Metrics**。完整分母召回、FPR、正确覆盖和未决，已决定样本的 BER、Macro-F1 和正确决定时延。

## V. Evaluation

| RQ | 正文的科学发现 |
| --- | --- |
| RQ1 · Conditional Validity of Behavioral Evidence | 连接计数反转、F3 同分母后段退化及 AnyTLS 真实干预共同说明可分性依赖条件。内外层配对和 R1c 补充说明长度信号来源及联合标识。 |
| RQ2 · Effectiveness of Restricted Behavioral Representation | 冻结 R1b 在三负载 5 秒起始窗保有可迁移工作点。应用对齐后整体分离保留、局部信号明显衰减，同事件池化和最小档位消融定位局部信息。 |
| RQ3 · Evidence Availability and Identification Performance | 逐访问重叠量化早到 ToP、补判 Pure 和新增误报。以全分母展示观察曲线和源约束，在 W4m、留出 SS 与六向跨负载上对比普通级联及原生输入工作点。 |

## VI. Discussion

讨论判别证据在已知起点和已知访问归属下的价值，解释局部确认的类别不对称、不可撤回误报、常驻和未知起点，以及开发验证与独立终评的适用范围。

## VII. Conclusion

总结条件依赖、受限多粒度关系及有限观察下将证据转为决定的代价。

正文图表和原始记录见[蓝图证据表](torclue-manuscript-reconstruction-blueprint.md#7-正文图表与原始证据)。全预算、六向迁移、留一承载、严格源工作点及验证补表对应附录与冻结记录。 [互补报告](../summaries/2026-12-04-torclue-complementary-evidence-finalization-report.md) · [早期识别报告](../summaries/2026-12-04-torclue-early-identification-finalization-report.md)
