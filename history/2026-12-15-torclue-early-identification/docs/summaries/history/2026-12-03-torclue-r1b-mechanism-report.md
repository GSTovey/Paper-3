# TorClue · R1b 的形成机制与有效时间范围

2026-12-03 · paper3-torclue-r1b-mechanism-20261203T082014Z

**W4m 中，R1b 的 5 秒高可分性在应用对齐后保留，差异在本地代理入口已经可见。** 四视角共同支持的 495 个真实对上，客户端外层固定 0.6 规则的 BER 由 **1.82% 变为 1.72%**，配对胜率均为 100%。两类在原始锚点确实处于不同通信状态，但单靠这种错位难以解释 5 秒高性能。分界仍随观测层次和应用进程变化。最强的后段动态信号在应用时间对齐后明显减弱，暂不足以发展新表示。[批准后的执行补充](../../ideas/history/2026-12-03-torclue-r1b-mechanism-execution-addendum.md) · [同对阈值复算](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/verification/matched-threshold.csv)

## 1 · 外层采集锚点

原外层起点要求登记代理端点的首帧为客户端发起的 TCP SYN，且没有 ACK 位。重放对 ToP、Pure 使用同一规则，逐次核对原标签、配对、站点、折、承载和捕获摘要。三个负载的 3,987 个既有可用访问均重现该锚点。W1 有 10 个 Pure 和 3 个 ToP 原来就因起点未验证而未纳入；两类使用同一个准入规则。这个锚点可在完整记录的外层连接开始处观察，任意位置截取的窗没有这项起点证据。[锚点汇总](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/anchor-summary.csv) · [复算回执](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/verification/receipt.json)

| 负载 | 同规则可用访问 Pure / ToP | 请求开始相对起点中位数 Pure / ToP（秒） | 请求开始落在 ToP 起始 5 秒内 |
| --- | ---: | ---: | ---: |
| W1，四共有承载 | 1,257 / 1,264 | −0.140 / +2.562 | 1,246 / 1,264 |
| W2，四共有承载 | 236 / 236 | −0.147 / +2.753 | 229 / 236 |
| W4m，五 TCP 承载 | 497 / 497 | −0.147 / +2.951 | 490 / 497 |

W4m 的 497 个 Pure 请求都在外层锚点前或当时开始。ToP 的 490 次引导完成及请求开始都落在 E5 内，另 7 次在其后。W4m 原始 E5 中，ToP 上行事件 25,464 个，16,079 个在引导完成前，占 63.14%。Pure 的原始 E5 所见载荷事件均落在已记录的应用区间。因而原始 E5 的确混有不同状态。应用对齐后，ToP 的同一批记录仍出现已记录的 ORCONN、CIRC 和 STREAM 事件，所以这里把它称为应用对齐观察。[活动分段](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/timing-breakdown.csv) · [控制事件时间统计](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/control-overlap.csv)

## 2 · 应用对齐和四视角分界

对既有 W4m 的 994 次访问重放应用请求开始后的 5 秒，要求区间位于已验证的捕获和请求活动范围内。ToP 仍用已登记的目标路径活动确认。客户端内外侧共用时钟，VPS 使用已有保守对齐区间，Pure 出口沿用双向字节前缀归属。以同一真实对的两类在原始 E5 和应用窗、四个视角都可评分为条件，得到 495 对。$\theta$ 表示 ToP 的均长比大于同对 Pure 的概率，平局计半。类间差异报告同对 $\log r^+-\log r^-$ 的均值。0.6 是外层建立的工作点，其他视角的 BER 用来诊断数值边界移动。[共同真对差值](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/same-pair-contrasts.csv) · [两类阈值指标](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/verification/matched-threshold.csv)

| 视角 | 配对胜率 E5 → 应用对齐 | 平均对数比例差 E5 → 应用对齐 | 0.6 BER E5 → 应用对齐 |
| --- | ---: | ---: | ---: |
| pre | 99.60% → 100.00% | +0.730 → +0.825 | 14.14% → 4.24% |
| client_outer | 100.00% → 100.00% | +0.618 → +0.704 | 1.82% → 1.72% |
| vps_ingress | 100.00% → 100.00% | +0.622 → +0.704 | 1.72% → 1.72% |
| vps_egress | 100.00% → 100.00% | +0.493 → +0.482 | 9.39% → 9.19% |

客户端外层 BER 差为 −0.10［−0.50，0.20］个百分点，比例差增加 +0.086［0.077，0.095］。只要求客户端外层两种观察都可用时，497 对的结果为 1.81% → 1.71%，五种 TCP 承载及三个地区的平均对数比例差均扩大。固定工作点下，495 对的 Pure 仅有一个误报纠正，ToP 的一对翻转相互抵消。pre 则有 118 个 Pure 从误报转为正确、1 个反向，还有 19 个 ToP 由正确转为漏报。应用对齐后的 pre 与 client_outer 配对胜率相同，但 pre 的比例差更大，固定 BER 也更高。方向、类间间距和工作点分别受观测层次影响。[类别决策翻转](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/verification/class-transitions.csv)

同一 447 对还支持四视角上的 E5、应用对齐和 M/L。客户端外层 BER 依次为 **1.90%、1.79%、29.19%、28.30%**。pre 对应为 13.98%、4.25%、44.85%、44.52%。因此，分离已经在进入外层代理前出现，且对齐请求之后的最初 5 秒仍很强；持续到中后段时，固定边界明显变弱。在各段四视角各自共同支持的 476/469 对中，客户端外层 M/L 的配对胜率仍为 82.98%/83.16%。排序还有信息，源工作点的稳定性下降。[四时段共同样本](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/verification/matched-threshold.csv) · [各段分母及排序](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/view-metrics.csv)

### 比例变化的算术来源

取每次访问在两种观察间的变化，再对 ToP 与同对 Pure 做差，分解为：

$$
\Delta\log r
=\Delta\log B_\uparrow-\Delta\log B_\downarrow
-\Delta\log N_\uparrow+\Delta\log N_\downarrow.
$$

下表报告四项在类间对数比例差变化上的平均贡献。正值扩大 ToP 相对 Pure 的比例差。载荷字节量包含传输和封装后的可见规模，事件数包含传输分段和事件组织的影响。分解的粒度是统计变化，因果贡献仍未识别。[四项贡献及站点区间](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/ratio-decomposition.csv)

| 同对变化 | 对数上行字节 | 负对数下行字节 | 负对数上行事件数 | 对数下行事件数 | 合计 |
| --- | ---: | ---: | ---: | ---: | ---: |
| pre E5 → 应用对齐，495 对 | −0.499 | +0.269 | +0.746 | −0.421 | +0.095 |
| 外层 E5 → 应用对齐，495 对 | −0.559 | +0.393 | +0.595 | −0.343 | +0.086 |
| 外层应用对齐 → M5，485 对 | −0.960 | +0.541 | +0.842 | −0.828 | −0.405 |
| 外层应用对齐 → L5，479 对 | −0.986 | +0.582 | +0.867 | −0.865 | −0.402 |

E5 到应用对齐时，上行字节项收缩，但上行事件数项抵消并超过了这部分收缩，方向间规模和事件安排同时改变。应用对齐到 M/L 时，两项事件数贡献几乎抵消，类间比例差的衰减主要落在两方向相对字节量上。外层平均对数比例差的下降在 M 为 −0.405［−0.461，−0.352］，在 L 为 −0.402［−0.462，−0.350］。绝对字节和事件数均留在离线分析。

## 3 · 冻结规则的时间适用范围

固定整数条件逐条重现上一轮 15 个源折在三负载起始窗的 11,172 条有效决定。以下表为原始外层起点的全部可评分窗，格内为 **BER（%） / 实际评分窗数**。窗口真实标签与阶段只用于分组。完整分母另记先前不具备可靠标签的窗口和因方向缺失而弃权的窗口。[冻结规则逐窗范围](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/window-metrics.csv) · [身份复核回执](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/receipt.json)

| 既有起始窗 | 1 秒 | 2 秒 | 5 秒 | 10 秒 |
| --- | ---: | ---: | ---: | ---: |
| W1 | 51.18 / 2,394 | 6.53 / 2,498 | 0.44 / 2,465 | 5.01 / 1,797 |
| W2 | 47.01 / 440 | 11.34 / 465 | 1.08 / 465 | 3.57 / 401 |
| W4m | 47.48 / 887 | 12.26 / 985 | 1.81 / 994 | 3.22 / 994 |

1 秒起点窗的配对胜率分别为 28.68%、36.36%、33.00%，均呈反向；2 秒已升到 97.40%、92.58%、92.42%。对在四个预算均可评分的同一批访问，1 秒至 5 秒的变化可与覆盖分开判断。5 到 10 秒使用同支持的访问，W1、W2、W4m BER 分别为 0.33%→4.92%、0.61%→3.62%、1.57%→3.37%；W1/W2 的确切分母仍采用各自原自然完成口径，完整预算子集另有结果。[同一访问的可评分交集](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/timing-controls/nested-window-metrics.csv)

W4m 将 5 秒窗口移到 13、24、30、43 和 50 秒后，BER 分别为 27.05%、28.63%、28.91%、29.46%、27.57%。M/L 双单连接窗为 30.60%/33.33%，同一真实对内两类上下行事件数也相同时只剩 24/13 对，BER 为 45.83%/46.15%。对 M/L 的 2/5/6/8/10 秒嵌套窗，沿用原先各预算均可评分的 656/646 个访问，R1b 在 5 秒的覆盖为 649/656、634/646。再固定所有预算都具备双向支持的 471/427 个访问，5 到 10 秒 BER 分别是 29.56%→29.16%、26.78%→21.54%。扩大窗长没有复现绝对长度 F3 的后段 10 秒失效，R1b 已经在中后段的 5 秒工作点明显退化。W1/W2 的中后段同口径迁移仍缺评估分母。[观察预算与连接层](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/window-metrics.csv) · [双单连接且等方向计数](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/timing-controls/single-direction-count-control.csv) · [五预算复算](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/reproduction.json)

## 4 · 同访问动态与去重边界

令 $z_1=\log r_1$、$z_2=\log r_2$ 和 $z_\Delta=z_2-z_1$。下表在同一批真实对上报告三者的配对胜率。前三行为既有 0–1 秒与 1–2 秒槽，采用共有四承载；W4m 的 72 对来自五承载预查的 95 对中的四承载交集。其后为 W4m E/M/L 的 10 秒父窗前后五秒。各行使用父窗去重后拆分，并要求两种去重口径均有双向支持。[三个统计对象的配对区间](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/trajectory-metrics.csv)

| 观察条件 | 共同对 | $z_1$ | $z_2$ | $z_\Delta$ |
| --- | ---: | ---: | ---: | ---: |
| W1 起始相邻 1 秒 | 780 | 25.26% | 95.00% | 94.62% |
| W2 起始相邻 1 秒 | 184 | 34.24% | 92.39% | 90.22% |
| W4m 起始相邻 1 秒 | 72 | 12.50% | 86.11% | 91.67% |
| W4m E 相邻 5 秒 | 486 | 100.00% | 88.07% | 41.77% |
| W4m M 相邻 5 秒 | 472 | 82.42% | 84.11% | 53.81% |
| W4m L 相邻 5 秒 | 471 | 83.01% | 95.54% | 87.15% |

早期 1 秒的变化在三个负载方向一致，但尚无前后两槽都能匹配类别内方向计数的真实对。中、后段满足该控制的分别仅 5 和 4 对。W4m 的后段变化分量很强，但后一窗的静态比例更强。中段变化的区间包含 50%。两种去重方法确实改变了一些后窗计量，W1/W2/W4m 起始轨迹分别有 35/3/18 次访问的后窗计量不同。共同支持上没有任何后窗 0.6 决定变化，队列级变化量配对胜率的最大差为 0.21 个百分点。因此这些主要动态现象在两种去重口径下均可见。[变化与静态量差值](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/trajectory-contrasts.csv) · [去重边界复算](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/dedup-comparison.csv)

### 应用时间复核

用同一批 W4m 原轨迹访问，在既有获批捕获内，将对应轨迹移到相同的应用相对时间。起始诊断使用请求后的两个 1 秒槽。中、后诊断分别使用请求后 30–40 秒和 50–60 秒的两个 5 秒槽。报告同一真实对的原刻度与应用刻度。后段原 471 对均已处于两类各自的请求活动区间以内，因而该控制还检验了**处在同一应用活动阶段时，距请求起点的时间是否一致**。[应用时钟共同支持与差值](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/timing-controls/trajectory-application.csv)

| W4m 轨迹 | 共同对 | $z_1$，原 → 应用 | $z_2$，原 → 应用 | $z_\Delta$，原 → 应用 |
| --- | ---: | ---: | ---: | ---: |
| 起始相邻 1 秒 | 66 | 12.12% → 100.00% | 84.85% → 92.42% | 90.91% → 75.76% |
| 中段相邻 5 秒 | 452 | 82.74% → 83.41% | 84.29% → 83.85% | 53.43% → 50.66% |
| 后段相邻 5 秒 | 461 | 82.86% → 82.86% | 95.66% → 83.08% | 87.31% → 51.95% |

应用对齐使后段 $z_\Delta$ 的配对胜率降低 **35.36［30.66，39.85］个百分点**，两窗静态比例保持相近的区分力。起始的变化量也降低 15.15［2.82，28.38］个百分点，而第一窗静态比例显著变强。这个同对变化显示，起始和后段的强动态对比都含有活动时间对齐成分，尤以后段明显。早期应用对齐补查仅覆盖 W4m；W1/W2 的跨负载早期变化结果仍对应原外层锚点。

## 5 · 研究判断与复现

R1b 的 5 秒起始窗证据包含两件事。同一可观测 SYN 保证了两类使用相同的锚点规则，而两类在这个锚点的通信状态确实不同。把窗口移到共同的应用请求起点后，前 5 秒的类间差异在 pre 和外层都保留，支持**应用开始后短时段的 ToP 路径行为差异**。现有观察尚不能把这项差异归为 Tor 协议本身的唯一效应，也无法从共同软件、应用路径和采集体系中完全拆出各自影响。

保留 R1b 为已知起点的候选。动态方法分支停在诊断：早期变化依赖对齐条件，后段的强变化在应用时钟下接近 50%，中段缺少稳定变化信号。已对齐的中后段只有 W4m 的实证，跨负载任意位置的识别结论仍待同任务数据。

Linux 权威运行保留在 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-torclue-r1b-mechanism-20261203T082014Z/`。独立复核覆盖 3,987 个有效锚点、31,774 个有支持的合法窗决定、27,683 个有支持的视角决定以及 1,494 行四项分解。各阶段的输入、源码、命令和 SHA-256 归档在复现清单；原始事件重放细节在远端留存。[复现清单](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/reproduction.json) · [结果目录](../../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/) · [事件重放](../../../code-results/code/data-processing/paper3_torclue_r1b_replay.py) · [冻结规则和机制分析](../../../code-results/code/evaluation/paper3_torclue_r1b_mechanism.py) · [时间复核](../../../code-results/code/evaluation/paper3_torclue_r1b_temporal_checks.py)
