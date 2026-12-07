# TorClue 互补行为证据验证与论文定型

2026-12-04 · 开发验证 · `paper3-torclue-complementary-evidence-20261204T072942Z`

1. **存在逐访问互补。** W4m 站点留出 2 秒时，局部规则补回 78 次冻结 R1b 漏判的 ToP，并提前确认双方均正确的 378 次 ToP。这 378 次的观察时间中位数节省 0.639 秒。代价是 15 次原本正确的 Pure 被改判为 ToP。
2. **基础联合在接受额外误报的短窗改善固定 R1b。** W4m 2 秒时，平均正确覆盖由 87.12% 升至 93.46%，FPR 由 3.22% 升至 6.24%。按源侧 5% FPR 预算，基础联合在该格仅 4/5 折可行。外部比较中，冻结 R1b 在 W2→W4m 的 5 秒识别上优于 NestTor PAST–HGB 的源工作点。ECHO 在相同方向保留同等召回，并更早决定。
3. **收益源于局部极小均长份额和整体补判。** 极小份额提供一条启动阶段的正向路径，整体定时决定给局部未决的访问补上两类覆盖。在更严格的误报预算下，同受限输入的普通置信度级联取得更好的短窗覆盖和时延权衡。
4. **论文定型为条件有效性研究。** 以冻结 R1b 和两单元最小档位作为两项受限证据探针，用逐访问结果解释在什么场景能提前判、需要付出多少误报，以及整体补判何时有效。基础联合和确认变体用于检验互补能否转化为技术增量。 [定型提纲](../ideas/torclue-final-paper-outline.md)

## P0 · 两种证据在哪里互补

沿用原 4,000 次开发访问名单。3,987 次通过共同 SYN 锚点，W1 为 2,521、W2 为 472、W4m 为 994。W4m 五种 TCP 承载都进入域内站点留出和留一承载。跨负载使用 SS、Trojan、VMess、VLESS 四种共同承载，W4m 在迁移中为 794 次。每次访问在各时限均留在其类别分母。录制量不足时定时分支未决，已发生的局部决定保留。时间来自统一的外层捕获回放。 [上一轮锚点与源折](2026-12-04-torclue-early-identification-finalization-report.md) · [研究计划](../ideas/history/2026-12-04-torclue-complementary-evidence-finalization-plan.md)

每条局部记录对应最早规则选出的同连接两个完整双向行为单元。保持原方向段闭合、连接选择和确认帧。局部正向信号是 $\min_j z_j=0$，其中 $z_j=\min(7,\lfloor8p_j\rfloor)$，$p_j$ 为上行均长占双向均长之和的份额，等价于某单元上下行均长比小于 $1/7$。固定时间整体规则使用相同八档量化并以 $z_G\ge3$ 判 ToP，等价于均长比 $\ge0.6$。逐访问对齐复用了已有确认时间、前缀事件指纹、标签、预测、站点折和承载。每时限源训练的 R1b 同时保留，W4m 站点留出 2 秒两条整体规则的决定一致。 [逐访问匿名联合表](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/joint-decisions.csv.gz) · [按负载、承载及类别的全交叉表](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/complementarity.csv)

| W4m 站点留出，2 秒 | 局部 ToP＋，整体 ToP | 局部 ToP＋，整体 Pure | 局部 ToP＋，整体未决 | 局部无正证，整体正确 | 局部未确认，整体正确 |
| --- | ---: | ---: | ---: | ---: | ---: |
| ToP（497） | 378 | 78 | 0 | 1 | 12 |
| Pure（497） | 0 | 15 | 0 | 325 | 135 |

在剩余格中，28 次 ToP 的局部尚未确认且整体判 Pure。16 次 Pure 被整体误判，其中 10 次局部已确认但无正证，6 次局部尚未确认。另有 6 次 Pure 双方均未给出决定。78 次新增正确 ToP 的确认中位时间为 1.514 秒。整体分支为局部尚未确认的 135 次 Pure 补判，也保留了另 325 次局部无正证的正确 Pure。 [W4m 逐类重叠](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/complementarity.csv)

四承载共同口径下，2 秒时 W1、W2、W4m 分别补回 85、33、62 次 ToP，新增 71、15、10 次 Pure 误报。5 秒时补回降为 8、2、1 次，新增误报升到 93、20、16 次。局部正证到达早，整体正确 ToP 随预算增长，额外路径的召回收益随之收窄。 [三负载域内与六向交叉表](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/complementarity.csv)

此前 W4m 2 秒的 807 次共同可评分访问上，有序两单元与各时限 R1b 的条件 BER 分别为 2.11% 和 9.96%。同一两单元事件的池化对照支持保留单元间关系。该对照解释局部判别信息从何而来，逐访问重叠进一步计入它对全体访问的代价。 [同事件、同时间和共同支持证据](2026-12-04-torclue-early-identification-finalization-report.md#2-同时间下的早期收益与代价)

## P1 · 联合决定与唯一确认变体

基础规则在 $\tau_L\le T$ 且局部正证出现时提前输出 ToP，未退出的访问在 $T$ 采用整体决定，证据不足时返回未决。记提前退出集合为 $A_T$，相对同一整体规则，新增的正确 ToP 与误报分别是 $P(A_T,G_T\ne 1\mid Y=1)$ 与 $P(A_T,G_T\ne 1\mid Y=0)$。式中的 $G_T\ne1$ 同时覆盖已判 Pure 和未决。用同一访问的联合频数直接计算这两项。两个阶段都正确的访问才有相对整体决定的可比时延。

确认变体仅在同一确认帧的全外层已见前缀也达到 $z_G\ge3$ 时早退。用旧两单元台账的 `equal_time` 重建，逐条核验与确认帧对应的均长计量。W4m 2 秒冻结工作点下，确认变体消去了基础规则新增的 15 个误报，78 个额外正确 ToP 中留下 4 个。触发局部正证的 456 次 ToP 中只有 91 次获整体确认，79 次来自 SS。SS 的两个正向条件在确认帧上经常同时成立，解释了它在留承载时保留较多早判的现象。

常规级联在相同定时点和两单元确认帧读取已可见的八档信息。整体档位可用时取得基础分数，局部档位齐备时使用三个档位的普通分类概率。额外上下文、未决状态编码和绝对量均未进入分类器。级联在满足源置信度工作点时提前输出 ToP，末端复用同组 R1b。在源 FPR 约束比较中按源 Pure 全分母整数预算校准整条路径，将常规级联的一半预算分给早退。局部基础规则与确认变体的早退规则保持冻结，早退误报单独超额的源折标为不可行。 [所有源工作点与可行折](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/source-workpoints.csv)

## P2 · 相同预算、相近误报与跨条件

W4m 站点留出在各预算对所有 497 个 ToP 和 497 个 Pure 计数。默认工作点下的平均正确覆盖和整组误报如下。两单元最小档位保留待决定比例，整体补判同时改变可评分范围和分类结果。

| 预算 | 冻结 R1b 正确覆盖／FPR | 两单元最小档位正确覆盖／FPR | 基础联合正确覆盖／FPR | 基础联合正确 ToP P50 |
| --- | ---: | ---: | ---: | ---: |
| 1 秒 | 49.60%／7.85% | 14.89%／0.80% | 51.91%／8.65% | 1.000 秒 |
| 1.5 秒 | 68.11%／3.82% | 59.96%／1.81% | 81.59%／5.63% | 1.339 秒 |
| 2 秒 | 87.12%／3.22% | 79.58%／3.02% | 93.46%／6.24% | 1.382 秒 |
| 3 秒 | 96.78%／2.62% | 87.02%／3.82% | 96.28%／6.44% | 1.406 秒 |
| 4 秒 | 98.39%／3.02% | 90.14%／4.02% | 96.38%／7.04% | 1.410 秒 |
| 5 秒 | 98.19%／3.42% | 93.36%／4.23% | 96.18%／7.65% | 1.412 秒 |
| 10 秒 | 96.78%／6.44% | 97.69%／4.23% | 94.67%／10.66% | 1.412 秒 |

2 秒时，基础联合相对冻结 R1b 的 ToP 召回增加 15.69［12.68，18.88］个百分点，FPR 增加 3.02［0.80，6.22］个百分点。相对两单元最小档位，Pure 正确覆盖由 67.40% 提升至 92.56%，Pure 未决由 29.58% 降至 1.21%。基础联合的正确 ToP P50／P90／P95 为 1.382／1.780／1.969 秒，正确 Pure 的对应时点均为 2 秒。5 秒时相对整体规则的平均正确覆盖差为 −2.01［−4.02，−0.40］个百分点。区间使用 2,000 次站点聚类重采样。 [全量分类与时延指标](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/metrics.csv) · [配对差值与区间](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/contrasts.csv)

**相同或相近的目标 FPR。** W4m 2 秒在源 5% 预算下，确认变体与源训练 R1b 的目标 FPR 均为 3.02%，两者 ToP 召回分别为 66.80% 和 61.77%，差值 +5.03［3.22，7.20］个百分点。66 个双方均正确的 ToP 获得提前决定，两者正确 ToP P50 均为 2 秒。在源 1% 预算下，确认变体的目标 FPR／召回／P50 为 2.21%／41.85%／2.000 秒，普通置信度级联为 3.02%／61.97%／1.500 秒。在默认 5 秒比较中，基础联合与普通级联的目标 FPR 分别为 7.65% 和 8.25%，两者平均正确覆盖差 +0.40［−1.10，1.61］个百分点，双方均正确的 ToP 配对节省中位数为 0 秒。默认 3 秒时基础联合相对级联有 +1.11［0.10，2.11］个百分点的正确覆盖优势，源 5% 预算下该基础规则只有 3/5 折可行。 [可行性及工作点](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/source-workpoints.csv) · [已冻结工作点的目标前沿](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/frontier.csv)

**跨负载及承载。** 2 秒时，默认基础联合在六向迁移中相对冻结整体规则提高 ToP 正确覆盖 6.72–15.62 个百分点，同时增加 2.52–6.36 个百分点误报。按源 5% 预算，六向基础规则均至少一折不可行，确认变体相对末端 R1b 在 4/6 个方向提高召回，W2→W1 和 W2→W4m 下降。五个留一承载中，确认变体的主要收益集中在 SS，2 秒目标召回 91% 对固定时间读出的 73%，FPR 同为 4%，共 100 个 ToP 和 100 个 Pure。95% 区间及 1% 源预算结果按承载列在证据表。 [留一承载与跨负载](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/metrics.csv) · [分条件差值](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/contrasts.csv)

已决定部分的 Macro-F1、BER 和有可用多值评分时的 AUROC 随同保存。完整分母的 BER 下界计已经发生的错误，上界另外计入全部未决。不同方法的已决定样本可能不同，完整分母正确、错误和未决作为首要证据。性能–时延图的累计曲线以 50 ms 间隔展示，时间分位数按原始确认时点计算。 [性能–时延图](../../paper-writing/figures-drawing/2026-12-04-torclue-complementary-evidence-frontier.pdf)

## P3 · 代表性外部方法

**原生输入的访问适配。** NestTor 沿用 99 维 PAST、原 T 分支 HGB 参数和既有的窗内流特征均值。ET-BERT 沿用同一个预训练权重、每流前 5 个有载荷包的 128 token 编码、冻结的 CLS 向量、流间均值和同一个 LR 头。两者均重算七个时限，覆盖 W4m 站点留出、五个留一承载及六向跨负载。10 秒 W4m 起始窗的 994 条 ET-BERT 嵌入与旧实现逐访问匹配，最大绝对差为 $1.91\times10^{-6}$。ET-BERT 的原样 LR 头有 6 次达到 1,000 次迭代上限，其表现按这一冻结编码器适配解释。 [原生视角回执](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/native-views/receipt.json) · [外部方法回执](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/external/receipt.json)

**定时早退的直接对照。** ECHO 按第 7 节的 dist–LR 实例使用双向包长与相对到达时间直方图。保留双类置信度退出、10 档大小与时间编码、5 秒优化的共享大小分箱和每源折 200 次 TPE。候选边界沿用作者代码中的整数有序区间和每 25 次更新建议顺序。内层按源站点做五折，默认置信度依据源均匀分箱参照准确率减 0.05 选定。把访问的同一批合法外层载荷帧按 SYN 定时作为输入，采用原有帧长范围和双方计数。逐访问核验大小、时间直方图算法与作者实现一致。源 FPR 分组在相同路径上校准，补足误报预算的公平对照。 [ECHO 实验回执](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo/receipt.json) · [源端分箱试验](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo/source-binning-trials.csv)

| W4m 站点留出，2 秒，源 FPR 上限 1% | 实测 FPR | ToP 召回 | 平均正确覆盖 | 正确 ToP P50／P90 |
| --- | ---: | ---: | ---: | ---: |
| 源训练 R1b | 2.21% | 30.38% | 63.48% | 2.000／2.000 秒 |
| 确认变体 | 2.21% | 41.85% | 69.22% | 2.000／2.000 秒 |
| 同输入置信度级联 | 3.02% | 61.97% | 78.87% | 1.500／2.000 秒 |
| ECHO dist–LR | 2.62% | 95.37% | 95.98% | 1.000／1.000 秒 |
| NestTor PAST–HGB | 1.61% | 97.38% | 97.48% | 2.000／2.000 秒 |
| ET-BERT 冻结池化 | 1.41% | 0.20% | 48.99% | 2.000／2.000 秒 |

在 2 秒默认工作点比较中，ECHO 的正确覆盖为 98.09%，FPR 为 0/497，正确 ToP P50 为 1 秒。基础联合的正确覆盖低 4.63［2.73，6.71］个百分点，且误报更多。按源 5% 预算，ECHO 的目标 FPR 为 3.82%，与确认变体相差 0.80 个百分点，召回高 27.97 个百分点，决定 P50 早 1 秒。这些是同观察协议的实现对照，原生输入比较中的长度和时间信息另由同受限输入的级联控制处理。 [ECHO 全量指标](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo/metrics.csv) · [ECHO 配对区间](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo/contrasts.csv) · [NestTor 与 ET-BERT 全量指标](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/external/metrics.csv)

**留出 SS。** 这是同受限输入下确认变体最有利的一格。2 秒、源 1% 上限时，确认变体与 NestTor 均为 0/100 个 Pure 误报，ToP 召回分别为 79% 和 82%，73 次双方均正确的决定全部由确认变体提前，中位节省 0.424 秒。用其余承载重做 ECHO 后，同组源预算下 ECHO 的实测 FPR 为 1/100，召回为 95%，P50 为 1 秒。扩展到 5 秒时，确认变体和 ECHO 均为 0/100 个误报，召回为 91% 和 95%，P50 为 1.632 秒和 1 秒。有限信息下的 SS 早判收益成立，使用原生长度与时间的近邻仍有更早的决定。 [留出 SS 的 ECHO 复核](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo-ss/metrics.csv) · [SS 配对区间](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo-ss/contrasts.csv)

**5 秒跨负载。** R1b 在部分方向的优势来自短表示保持了可用的源工作点。以 W2→W4m 为例，同一批 794 次目标访问均完成判定，R1b 以 3.78% FPR 达到 99.75% 的 ToP 召回。NestTor PAST–HGB 达到 100% 召回，FPR 为 61.96%。平均正确覆盖差 +28.97［26.45，31.52］个百分点。另一个例子是 W1→W4m 的源 5% 工作点，NestTor 的已决定分数在合并目标折上仍接近完美排序，实测 FPR 升到 46.85%，同口径 R1b 为 3.78%。这些方向与 W4m 域内早判的排序不同，给出了受限整体表示相对该原生对照的具体收益。 [跨负载指标](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/external/metrics.csv) · [成对覆盖差值](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/external/contrasts.csv)

在六向同口径 ECHO 复核中，5 秒默认源工作点的平均正确覆盖六个点值均高于 R1b，五个配对区间排除零。W2→W4m 的 ECHO 召回同为 99.75%，实测 FPR 为 0/397，正确 ToP P50 为 1 秒。源 5% 工作点的 W1→W4m 是 R1b 正确覆盖优于 ECHO 的一格，差 +2.02［0.13，3.91］个百分点，同时实际 FPR 高 1.51 个百分点，正确 ToP P50 为 5 秒对 1 秒。R1b 的相对优势可以支撑受限证据与工作点迁移的结果，早期识别的主要性能–时延优势仍由原生 ECHO 方案取得。 [ECHO 六向复核](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo-workloads/metrics.csv) · [跨负载配对区间](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo-workloads/contrasts.csv) · [全方法前沿](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/frontier-all-methods.csv)

## 相关工作的边界

| 原论文 | 任务及已实现的机制 | 对当前证据的含义 |
| --- | --- | --- |
| Bernaille 等，CoNEXT 2006 | 在 TCP 起点用前几个有载荷包的长度和方向做应用识别。 | 固定事件早判有先例。这里单列固定 16 事件的同受限输入控制，计入达不到事件数的访问。 [原文，第 2–4 节](https://who.rocq.inria.fr/Renata.Teixeira/bernaille-conext06.pdf) |
| ECHO，ICNP 2025 | 每方向的包长和相对到达时间直方图，TPE 优化分箱，由多时点分类器在达到类别置信度时提前决定。 | 多阶段和早退已有直接先例。当前可检验的差别是局部两单元闭合的正证、终段整体判定以及同一访问的错误重叠。 [原文，第 3–7 节](https://arxiv.org/html/2406.01852) · [作者代码](https://github.com/echo-traffic/ECHO_traffic_classification) |
| ET-BERT，WWW 2022 | BURST 组织、字节 bigram 和两项预训练任务，下游对流或数据报做有监督适配。 | BURST 和多层上下文已有先例。访问级窗口对照使用项目归档的冻结流编码器及平均池化头，明确其训练接口。 [原文，第 3–4 节](https://arxiv.org/pdf/2202.06335) |
| NestTor，TNSM 2026 | 对双向外层 TCP 流进行代理门控和代理条件下的 Tor 判定，使用位置、方向和突发交互特征。 | 是最接近的标签任务。本轮两类都经过代理，以其条件 T 分支承接原生特征比较。 [论文](https://doi.org/10.1109/TNSM.2026.3743261) · [作者工程](https://github.com/GSTovey/NestTor) |
| MLETC，IEEE Access 2025，及 Tracegram，USENIX Security 2026 | 前者在字节、字段、包上组织预训练，后者在访问或迹线层组织流实例并保留跨流时间上下文。 | 多层证据和跨流聚合已有先例。两单元极小份额与整体比例在同一次访问的有效时段及净收益，才是本文直接检验的问题。 [MLETC 原文，第 IV 节](https://nmlab.korea.ac.kr/publication/published.papers/2025/2025.04-Multi-Level_Pre-training-IEEE.Access.pdf) · [Tracegram 原文，第 3、5 节](https://www.usenix.org/system/files/usenixsecurity26-qu.pdf) |

## P4 · 方法去留与正文证据

两种证据保留为主文探针。整体参照采用冻结八档 R1b，局部参照采用两单元最小档位。基础联合和同帧确认作为 RQ3 机制实验，解释早到的正证何时补回 ToP、何时累积误报、何时由整体取得正确 Pure。联合方法搜索结项。

正文围绕「哪些代理外层证据在有限预算内能区分 ToP 和同承载 Pure」组织。RQ1 用连接组成、F3 长度敏感性和 C1 配置检验证据依赖。RQ2 用同事件的两单元和池化、应用时间复核与受限 R1b 检验双向关系。RQ3 把完整分母逐访问重叠和性能–时延对照连在一起，以 W4m 站点留出、SS 条件和主要跨负载结果说明哪里存在收益、哪里尚缺收益。主要段落用完整分母和实测 FPR，同时附已决定部分的排序与正确时延。

沿用题目 **TorClue: When Can Proxy Traffic Reveal the Presence of Tor?**。按七章组织，Introduction 放动机，Background 含相关工作，Methodology 给出证据构造和决策分解，评价集中在 Evaluation 的三个 RQ。附录收录完整时限、跨负载、留一承载、严格源工作点、支持情况和附加控制。开发访问的复用、源工作点的迁移、已知起点和真实到达时间的区别在 Discussion 解释。 [最终提纲](../ideas/torclue-final-paper-outline.md)

## 复现与核验

Linux 权威运行使用 `paper3-torclue-complementary-evidence-20261204T072942Z`，在上一轮早期回放和两单元运行的只读记录上构建。逐访问本地表使用一致的访问、真对和站点组代号，远程保留原记录和连接索引。独立从匿名表复算了 186,886 条比较记录及 210 个基础联合格的混淆计数和未决数。各阶段的源模型参数、时间、随机种子、哈希及结果状态可由回执复核。 [复现清单](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/reproduction.json) · [联合评价代码](../../code-results/code/evaluation/paper3_torclue_complementary.py) · [ECHO 适配代码](../../code-results/code/evaluation/paper3_torclue_echo_early_evaluate.py)
