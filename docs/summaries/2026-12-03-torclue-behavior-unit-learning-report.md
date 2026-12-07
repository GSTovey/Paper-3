# TorClue 双向通信行为单元研究报告

2026-12-03 · `paper3-torclue-behavior-units-20261203T091408Z`

**本轮结束以双向行为单元作为任意位置识别主方法的开发。** 首次确认规则使 W4m 中后段的 10 秒一单元支持接近完整。将两单元分开量化能保留已知起点的早期判别信息，但在中后段、跨承载、跨负载和真实配置干预中，未建立相对于固定或等时 R1b 的稳定工作点收益。

## 1. 行为单元的定义和可得性

本轮重放 8,314 次批准的开发访问，包括 W4m 994 次、W1 2,534 次、W2 472 次和 C1 4,314 次。W4m 覆盖五种 TCP 承载和 497 个真实类别对，按外层可见起点后 0、13、24、30、43、50 秒取样。跨负载使用 SS、Trojan、VMess、VLESS 的共同起始口径。C1 沿用既有 AnyTLS 填充和 Hysteria 2 配置及匹配块。按先前计量口径核对的 17,050 个固定窗，其两方向字节数、事件数和连接数逐窗一致。 [W4m 回执](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage1-W4m/receipt.json) · [W1](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage1-W1/receipt.json) · [W2](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage1-W2/receipt.json) · [C1](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage1-C1/receipt.json)

每条可见连接独立处理。按抓包时间和帧顺序计入去重后的正载荷事件，相邻同向事件合并为方向段。为控制可能的左截断，统一弃去首次看到的方向段。下一次异向载荷确认前一段结束，最后一段等待确认。两个相邻完整段组成一个单元，用第二段之后的第一个异向事件确认，确认事件不计入该单元。固定初始方向可能需要跳过第二个方向段。首次确认规则接收任一方向起始的首个完整单元，锁定该连接及配对方向，继续非重叠累计单元。它只需等待最先可用的确认事件，时间相同则按原抓包帧顺序。 [可复现构造](../../code-results/code/data-processing/paper3_torclue_behavior_units.py)

令截取后的第一段为 $b_1$。首次确认规则要取得 $K$ 个单元，须看见 $b_2$ 到 $b_{2K+1}$，以及 $b_{2K+2}$ 的第一个载荷事件。固定起始方向可能还需看到一段。等待由方向翻转密度决定，因此相同时间长度可以给出显著不同的覆盖。主分析按类使用同一确认规则。观察截止于预算或数据能够验证的合法尾界，W4m 延长回放止于请求结束及采集截尾，W1/W2 优先采用已验收的自然结束时间。应用及捕获状态只用于确定离线适用分母。所报等待使用 PCAP 时钟。

| W4m 观察条件 | 固定上行起始 | 固定下行起始 | 首次确认 | 真对数 |
| --- | ---: | ---: | ---: | ---: |
| E，5 秒，1 单元 | 93.8% | 99.8% | 99.8% | 497 |
| M，5 秒，1 单元 | 0.2% | 4.8% | 5.4% | 497 |
| M，10 秒，1 单元 | 47.3% | 96.6% | 98.0% | 497 |
| M，10 秒，2 单元 | 1.2% | 24.5% | 25.8% | 497 |
| M，20 秒，2 单元 | 98.6% | 98.8% | 98.6% | 497 |
| M，20 秒，4 单元 | 14.9% | 59.8% | 63.4% | 497 |
| L，10 秒，1 单元 | 67.2% | 95.4% | 97.8% | 497 |
| L，10 秒，2 单元 | 7.8% | 19.9% | 24.5% | 497 |
| L，合法尾界内，2 单元 | 51.9% | 53.7% | 62.0% | 497 |
| L，合法尾界内，4 单元 | 0.0% | 0.0% | 0.0% | 497 |

表中覆盖要求同一真对的 ToP 和 Pure 都在预算内确认。W4m 的中段可支撑 20 秒内的两单元比较，10 秒内的一单元比较也有共同支持。后段可用观察范围受既有结束区间限制，Pure 和 ToP 的中位合法剩余时长分别为 10.04 和 13.14 秒。首次确认下，W1、W2 的 5 秒起始两单元共同覆盖为 75.8% 和 80.1%。延长至各自合法尾界后，四单元的真对共同覆盖仍只有 3.2% 和 4.2%。C1 有完整目标连接的配置诊断，其中 UDP 数据报条件与 TCP 有效载荷条件分别解释。 [两类覆盖、等待及合法观察范围](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage1-W4m/support.csv) · [起始方向和首次确认的真对覆盖](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage3-mechanism-earliest/orientation-joint-support.csv)

## 2. 受限表示的数学性质和比较口径

对完整单元保留一个档位 $z=Q(p)$，其中

$$
p=\frac{B_\uparrow N_\downarrow}{B_\uparrow N_\downarrow+B_\downarrow N_\uparrow},
\qquad Q(p)=\min(7,\lfloor 8p\rfloor).
$$

若两方向的载荷长度同时乘同一个正数且事件方向顺序不变，$p$ 和 $z$ 不变，选中的方向段及确认时刻相同。未量化的精确比例也无法唯一确定绝对尺度。对某一方向的分段数单独加倍、同时固定该方向总字节数时，其平均长度减半，比例可以改变。承载还可能改变方向翻转本身。固定数量的档位不直接提供绝对尺度和事件数，是否仍有统计关联由样本外辅助预测检验。

所有比较采用同一站点五折，测试折 $j$、源校准折 $(j+1)\bmod 5$、其余三折拟合，复用固定参数 LR 和 LightGBM。源与目标隔离站点及捕获摘要。W4m 分别由起始源和混合位置源拟合，单一模型在任意位置使用。B0 固定窗采用同样量化，保留历史冻结的 $z\ge3$ 作为复算参照。B1 最早在单一连接收齐固定数目的事件，B2 读出一个完整单元。B3 汇总 $K$ 个单元的并集，B4 对同一批事件按单元分别量化。逐观察核对 B3/B4 的事件摘要、逐方向计量及源折身份。B5 打乱单元顺序，排序多重集验证无序组成。等时全外层和单连接对照在同一确认帧消费已见事件。 [完整对照设计及查新](../ideas/history/2026-12-03-torclue-behavior-unit-learning-plan.md) · [评价实现](../../code-results/code/evaluation/paper3_torclue_behavior_unit_evaluate.py)

## 3. 同信息量实验与跨条件识别

下表使用 W4m 混合位置源的站点留出 LightGBM。BER 基于各行 B3/B4 的同一可评分集合，单单元时 B3 与 B2 同值。B0 在同目标集合重算，B-time 在单元确认帧对全外层已见前缀评分。20 秒后段的既有合法尾界均短于 20 秒，固定预算 B0 无完整窗，保留等时对照。 [共同分母差值](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage2-3-earliest/contrasts.csv) · [站点聚类区间](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/paired-site-intervals.json)

| 位置、预算、K | 共同访问 | B0 | B-time | B3 | B2 或 B4 | B5 | 单元等待中位数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| E，5 秒，2 | 950 | 1.86% | 40.20% | 34.00% | 2.52% | 2.85% | 1.36 秒 |
| E，10 秒，2 | 993 | 3.23% | 40.14% | 38.95% | 2.02% | 2.22% | 1.38 秒 |
| M，10 秒，1 | 984 | 27.72% | 31.30% | 37.33% | 37.33% | — | 6.13 秒 |
| L，10 秒，1 | 983 | 22.18% | 31.54% | 37.63% | 37.63% | — | 6.16 秒 |
| M，20 秒，2 | 987 | 26.53% | 29.28% | 34.95% | 34.88% | 34.88% | 10.01 秒 |
| M，20 秒，4 | 792 | 27.13% | 26.87% | 34.59% | 29.84% | 30.98% | 17.27 秒 |
| L，20 秒上限，2 | 798 | — | 26.98% | 33.52% | 31.80% | 31.80% | 9.57 秒 |

**起始窗存在同事件的表示增量。** 在 10 秒上限下，两单元分别量化比整体量化降低 36.93［34.34，39.17］个百分点 BER，等待中位 1.38 秒、90 分位 3.24 秒。相比同支持的固定 10 秒，差值为 −1.21［−3.81，1.32］个百分点。打乱或排序两个单元只使 BER 从 2.02% 变为 2.22%，表明组成贡献大于顺序贡献。限 5 秒时，两类覆盖为 Pure 91.35%、ToP 99.80%，全分母 BER 在把全部弃权分别算作正确和错误时为 2.31%–6.74%，固定 5 秒 R1b 为 1.81% 且两类全覆盖。早判优势体现为较短等待条件下可评分部分的有效决策。 [逐类覆盖、Macro-F1、AUROC、Recall、FPR、配对排序及全预算边界](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage2-3-earliest/metrics.csv)

**中后段的固定时间 R1b 仍有较低 BER。** 10 秒限额下，M/L 的一单元覆盖接近完整，B2 在共同样本比固定时间多 9.61 和 15.46 个百分点 BER。固定八事件 B1 在自己的可评交集也分别比 B0 多 4.46 和 11.01 个百分点，Pure 覆盖仅 43.46% 和 42.86%。M 的两单元，把同一批事件由整体改为局部关系后，AUROC 从 66.33% 升至 72.62%，配对排序率从 70.51% 升至 76.43%，但 BER 差为 −0.07［−3.75，3.40］个百分点，召回从 65.45% 降至 56.10%。四单元在 M 获得同信息量 BER 增量 −4.74［−8.86，−0.76］个百分点，等时 R1b 的 BER 仍更低。固定起始源迁到 M 时，20 秒两单元 BER 为 50.00%。混合源恢复了部分排序与工作点。 [首次确认与等时控制](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage2-3-earliest/contrasts.csv) · [指定上行起始的敏感性对照](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage2-3/contrasts.csv)

留出五种 TCP 承载时，10 秒 M/L 的一单元在全部十格上劣于共同分母的固定窗，增幅为 6.84–18.87 个百分点。四共有承载的 5 秒起始跨负载迁移中，两单元比同支持的冻结 R1b 在五个有向格增加 1.69–4.23 个百分点 BER，W1→W4m 改善 0.14 个百分点。W4m→W1 的全目标 Pure 覆盖为 77.41%，ToP 为 99.52%，完整分母的差距随弃权增加。C1 的 AnyTLS 关闭填充干预，在跨配置共同块上使两单元 BER 从 32.31% 增至 51.11%。在干预目标的两方法共同支持上，固定全程 R1b 和两单元分别为 5.56% 和 50.97%。两个 Hy2 配置干预中，两单元为 41.36% 和 40.39%，同支持固定全程参照均为 22.14%。 [站点、承载与负载完整对照](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage2-3-earliest/contrasts.csv) · [C1 同块源到目标差值](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage2-3-earliest/configuration-contrasts.csv)

## 4. 四视角组织与残余强标识

W4m 同访问四视角共重放 23,856 个视角窗口，客户端内外层同用抓包时钟，VPS 视角采用已验收的路径归属与保守对钟区间。以 50 毫秒容差匹配同向翻转，起始窗里 pre 的边界有 90.5%（Pure）和 95.4%（ToP）能在客户端外层找到相近翻转。与此同时，以访问计，Pure 和 ToP 的外层分别有 79.9% 和 66.2% 比 pre 包含更多方向翻转。按应用起点对齐后，Pure 的 pre 翻转反而在 497 次访问中均多于外层，且只有 65.0% 能在外层找到相近边界。更多边界或更少边界与拆分、合并相符，连接汇合、分段及不同视角的负载事件可见性均可能改变计数。这里以访问和时间区间核对组织。 [四视角支持](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage3-mechanism-earliest/view-support.csv) · [边界配对及连接数](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage3-mechanism-earliest/view-organization.csv)

在原起始点与应用起点都具有完整四视角单元的 495 个相同真对上，首单元量化比例的 ToP 大于 Pure 的概率，由 pre 的 **78.1% 降至 0.6%**，客户端外层则由 **40.2% 升至 88.6%**，VPS 入侧由 **46.8% 升至 93.7%**。两种时点的整个 5 秒客户端外层均长比排序均为 100%。方向翻转作为传输边界可观测，其上形成的首个关系对时点和承载变换敏感。中、后段按同样条件共同支持分别只有 9 和 5 对，无法稳定估计应用对齐效应。 [同真对、同视角的时间对齐复核](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/alignment-verification.json) · [各视角的完整与受限排序](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage3-mechanism-earliest/view-pair-ordering.csv)

两单元的 W4m 20 秒中段，共 987 个可用访问，使用档位序列辅助预测上、下行绝对均长的样本外 $R^2$ 分别为 0.418 和 0.345，方向事件总数和计数比的 $R^2$ 分别为 −0.023 和 −0.014。五类承载的平衡准确率由起始窗 59.8% 降至中段 22.4%，五类均衡参照为 20.0%。在三个负载共有条件上，起始窗负载预测为 36.4%，均衡参照为 33.3%。量化关系保留部分与绝对尺度和承载相关的统计结构。在 10 秒两单元的 W1/W2 起始窗，单用是否可评分作离线诊断，AUROC 已达 61.0% 和 59.8%。两类覆盖和等待应作为评价量独立报告。 [规模预测](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage3-mechanism-earliest/size-probes.csv) · [承载和负载预测](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage3-mechanism-earliest/context-probes.csv) · [可用性和连接层核查](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage3-mechanism-earliest/support-probes.csv)

## 5. 峰值压缩与研究决定

保留两单元的完整组成在起始窗有效，随机置换和排序在主要比较中保留了大部分有效信息。据此用 $\max(z_1,z_2)$ 追加单坐标控制，检验较大的一个双向比例能解释多少收益。逐折复用 B4 的训练、验证和测试身份，确认帧及等待逐观察一致。混合源 LightGBM 的 W4m 5 秒起始窗 BER 从 B4 的 2.52% 增至峰值的 40.36%，10 秒共同的 993 次访问从 2.02% 增至 42.88%。六个 5 秒跨负载方向的峰值 BER 为 36.99%–40.48%。峰值不足以解释起始收益，两项关系的组成应作为解释对象。中段 20 秒的峰值为 34.77%，与 B4 接近，仍高于同支持固定 R1b 的 26.53%。 [峰值控制及复现身份](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage4-peak/contrasts.csv) · [源折记录](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage4-peak/source-fits.csv)

保留首次确认作为可复现实验观测规则，两单元组成作为已知起点的早判证据，冻结 R1b 作为更稳定的同口径时间参照。以行为单元作为任意位置识别主方法的技术分支结项。当前适合的论文主张是，复杂承载下判别证据随行为支持、观察位置和通信变换而改变。行为单元结果可以说明什么时候取得了可评分的证据、什么时候能把等待缩短，以及固定工作点为何仍会退化。现有各折反复用于开发，独立终评和方法型论文主张需要另外成立。 [阶段综合总结](2026-12-03-torclue-research-consolidation.md)

## 6. 复现与来源

Linux 权威运行位于 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-torclue-behavior-units-20261203T091408Z/`。Stage 1 保留接受数据和固定计量校验，Stage 2–3 分别保留固定方向与首次确认的完整预测，Stage 4 保留峰值读出及复用的对照。压缩观测、预测和运行日志在 Linux。局部汇总、参数、源折身份和源文件摘要可从运行回执核对。 [复现清单](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/reproduction.json) · [结果目录](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/)
