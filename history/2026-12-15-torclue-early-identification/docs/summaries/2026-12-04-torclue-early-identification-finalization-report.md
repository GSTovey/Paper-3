# TorClue 受限早期识别最终验证与论文路线决定

2026-12-04 · `paper3-torclue-early-identification-20261204T032358Z`

**采用情形 B，保留两单元作为受限早期表示的实证发现。** 在已知外层 SYN 起点，两单元能更早给出部分准确决定。同时间下，较早的到达仍受两类覆盖制约，完整分母上的正确覆盖没有在主比较中稳定超过各时限 R1b。主体判别信息来自两个单元中较小的均长关系，典型信号集中在 ToP 启动期。论文定位收敛为复杂代理承载下判别证据的条件有效性研究，本轮结束方法搜索。 [研究计划](../ideas/history/2026-12-04-torclue-early-identification-finalization-plan.md)

## 1. 观察、冻结和评价分母

既有名单包含 4,000 次开发访问。W1 的 13 次未通过共同 SYN 锚点，主分母为 W1 的 2,521 次、W2 的 472 次和 W4m 的 994 次，合计 **3,987 次**。从同一外层 SYN 回放 0.5、1、1.5、2、3、4、5 和 10 秒。历史可复现的 5／10 秒窗口共有 5,695 个计量一致的重叠窗。复用 3,922 条固定 16 事件前缀、3,648 条两单元前缀以及 125,750 条按源任务和读出计数的旧预测。复用预测前核对了源拟合与校准身份、观察身份和确认时间。 [W4m 回执](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/replay-W4m/receipt.json) · [W1 回执](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/replay-W1/receipt.json) · [W2 回执](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/replay-W2/receipt.json) · [预测复用与逐源折](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/source-fits.csv)

以已出现连接均看到双向 FIN 作为可观测终止候选，1,253 次触发中有 523 次未复现既有已验收终止。正式固定时间曲线统一使用定时触发，可信采集不足时该访问保留为未决。事后应用状态和退出时间用于核对录制边界及诊断。E2–E5 在各自观测条件首次达到时冻结一次决定，后续时限只比较这条决定的时间戳。E3–E5 的两个单元来自同一批事件和同一确认帧。拟合采用共用的已验收起始源，测试折 $j$、源校准折 $(j+1)\bmod5$，其余三站点折拟合。E1 对每个时限独立训练，E2–E5 固定用 5 秒源支持。 [时间及终止核验](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/receipt.json) · [事件回放](../../code-results/code/data-processing/paper3_torclue_early_replay.py) · [评价程序](../../code-results/code/evaluation/paper3_torclue_early_evaluate.py)

每一类的完整访问数在时限间固定。下文的正确覆盖指 ToP 与 Pure 各自已正确决定比例的平均。BER 下界是两类已发生错误比例的平均，上界再计入两类的全部未决比例。两者描述未决导致的不确定区间。条件 BER、Macro-F1、AUROC、Recall 和 FPR 使用已评分部分。 [全量评价列](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/metrics.csv)

## 2. 同时间下的早期收益与代价

W4m 站点留出的 E3 到 10 秒已评分 993／994 次访问，实际决定时间 P50／P90／P95 为 **1.38／3.24／4.67 秒**。用 2 秒作上限时，已确认 807 次，条件 BER 为 2.11%。同时间 E1 在这 807 次上的 BER 为 9.96%，差值 −7.85［−10.46，−5.20］个百分点。E3 相对使用同一事件集合的 E5 降低 30.33［27.11，33.22］个百分点 BER，相对固定 16 事件的 E2 在 733 个同支持访问上降低 20.35［18.18，22.43］个百分点。事件数、时限和原始事件集合的控制分别支持早期组成确有判别价值。 [同支持对照及站点聚类区间](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/contrasts.csv)

下表为相同目标分母的 W4m LightGBM 结果。E1 和 E3 的 BER 各自按已评分访问统计。两单元在 0.5 秒只给 24 次 Pure 决定，该格条件 BER 无定义。 [性能、覆盖、风险边界及配对差值图](../../paper-writing/figures-drawing/2026-12-04-torclue-early-time-performance.pdf)

| 时限 | E1 条件 BER | E3 条件 BER | E3 覆盖 Pure／ToP | E1／E3 完整分母正确覆盖 | E3 的 BER 边界 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.5 秒 | 29.39% | 1.50% | 59.96%／61.97% | 68.11%／60.06% | 0.91%–39.94% |
| 2 秒 | 12.29% | 2.11% | 70.42%／91.95% | 87.12%／79.68% | 1.51%–20.32% |
| 3 秒 | 3.12% | 2.38% | 79.48%／98.59% | 96.78%／87.12% | 1.91%–12.88% |
| 4 秒 | 1.61% | 2.35% | 84.91%／99.60% | 98.39%／90.24% | 2.11%–9.76% |
| 5 秒 | 1.81% | 2.30% | 91.35%／99.80% | 98.19%／93.46% | 2.11%–6.54% |
| 10 秒 | 3.22% | 2.12% | 99.80%／100.00% | 96.78%／97.79% | 2.11%–2.21% |

2 秒时，E3 的全类平均正确覆盖比 E1 低 7.44［5.11，9.80］个百分点。ToP 的完整分母正确比例由 78.67% 提升至 91.75%，Pure 由 95.57% 降至 67.61%，其未决比例升至 29.58%。这支持在该开发条件下更早获取 ToP 的正向证据。整体识别仍须计入 Pure 的等待。10 秒时 E3 的正确覆盖点值高于固定 10 秒 E1 1.01 个百分点，站点区间为［−1.61，3.62］，且固定 4 秒已达到更高的正确覆盖。 [逐类正确、错误、未决与决定时间分布](../../paper-writing/figures-drawing/2026-12-04-torclue-early-time-performance.pdf) · [完整指标](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/metrics.csv)

## 3. 两单元组成的有效关系

八档有序空间理论上有 64 状态，无序空间有 36 状态。5 秒内实际出现的状态高度集中。W4m 的 Pure 以 `(1,2)` 和 `(1,3)` 为主，分别占可评分访问的 67.62% 和 24.89%。ToP 以 `(0,2)` 和 `(0,3)` 为主，分别占 59.48% 和 20.16%。三负载中，最小档位为 0 的 ToP 次数为 1,253／1,253、236／236、495／496，Pure 为 93／973、22／189、21／454。该区分也出现在按真对和站点核查的支持内。 [有序与无序真实分布热图](../../paper-writing/figures-drawing/2026-12-04-torclue-two-unit-states.pdf) · [各负载、承载与状态支持](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/state-distribution.csv) · [真对分母](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/state-true-pairs.csv)

同一批 W4m 5 秒可评分访问上，整体均长比例、仅最大档位、有序两单元、无序两单元、仅最小档位的 BER 分别为 **34.00%、40.47%、2.30%、2.41%、2.41%**。平滑无序状态表为 2.08%。有序表示换作 LR 后为 20.50%，最小档位的 LR 仍为 2.41%。直接复核了 W4m 站点留出、五个留一承载和六个跨负载方向的两种读出。5 秒可评分部分的 17,404 条重复任务决定全部等价于最小档位取 0 时判为 ToP。无序频率表能读到主要局部信号，但单独记忆完整状态在未见承载上仍有风险。 [最小读出与状态表对照](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/contrasts.csv) · [最小档位规则逐任务核对](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-state-audit/lower-bin-rule-agreement.csv)

最小档位为 0 等价于两个单元至少有一个满足 $p<1/8$，即该单元的上行／下行均长比小于 $1/7$。整体均长分别按两方向事件数加权，混合两个单元后不能由整体比例恢复这项极小关系。较大档位在各承载间更易变化。首次确认选择同一规则下的最早完整单元，状态分布在第一个载荷连接和其他连接中均可见，主要判别状态在两类中受初始方向、连接组织与承载共同影响。 [状态与连接选择](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/state-by-connection-choice.csv)

### 四视角与应用对齐

在 5 秒上限内的 1,985 个可评分 ToP 中，1,984 次在已有引导完成时点前确认两个单元。W1/W2 的 1,489 次确认均在该时点前。1,616 个可评分 Pure 的确认均在应用请求开始后。相同的 237 个 W4m 真对在两个起点、四视角都能确认两单元。原 SYN 对齐时，pre 的最小档位为 0 有 ToP 194 次、Pure 77 次，客户端外层为 236 与 21。应用时间对齐后，pre 为 1 与 0，客户端外层为 0 与 21。对应 ToP 在 pre 和客户端外层之间的精确无序状态一致率，从 4.2% 变为 59.9%。这将主要低档位状态定位在原观察起点附近的通信组织。承载与对齐均会改变统计状态。既有 5 秒整体 R1b 在应用对齐中仍保持较高分离，表明两项证据覆盖的行为阶段不同。 [确认相对应用时间](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/application-timing-audit.json) · [四视角状态与匹配分母](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/view-state-distribution.csv) · [相同访问状态变化](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/view-state-agreement.csv) · [既有 R1b 应用对齐结果](history/2026-12-03-torclue-r1b-mechanism-report.md)

## 4. 迁移、配置及残余标识

六向跨负载任务在 2 秒时，E3 的条件 BER 平均／最差为 3.10%／4.36%，E1 为 10.30%／12.37%。完整分母平均正确覆盖为 79.75% 和 88.95%。固定 3 秒 E1 的六向平均／最差 BER 已达 2.22%／2.90%，平均正确覆盖 96.84%。延长至 5 秒后，E3 的平均正确覆盖为 87.71%，E1 为 87.18%，E3 的条件 BER 则为 3.94%，高于 E1 的 1.25%。E3 的 5 秒点值收益集中在以 W1 为目标的两个方向，E1 的 Pure 可评分比例为 43.12%，E3 为 77.41%。多数短 Pure 访问在 5 秒之前结束可信记录，截尾访问仍保留在分母。此前允许经事后验收的自然结束，冻结 R1b 的 5 秒六向平均 BER 为 1.18%，与本轮定时口径分别保留。 [六向均值与最差格](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/workload-summary.csv) · [逐方向与逐类时间指标](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/metrics.csv)

留一承载在 2 秒时呈现局部收益。E3 的完整分母正确覆盖在 Trojan、VLESS、VMess 上分别为 88.50%、88.78%、91.41%，对应 E1 为 82.50%、82.14%、89.39%。VLESS-Reality 上 E3 较低。SS 的 5 秒共同可评支持有 159 次，有序 E3 将 100 个 ToP 全判错。这些访问的有序状态是训练中缺失的 `(0,4)` 和 `(0,5)`。无序 E4 与仅最小档位均保留该局部关系，SS 条件 BER 降至 2.54%。Pure 覆盖仍只有 59.00%，全分母正确覆盖为 78.00%，同期 E1 为 98.00%。另一种失败来自整状态记忆。留出 VLESS-Reality 时，平滑表将状态 `(3,0)` 的 100 个 ToP 全判错，E3、E4 与最小档位对这 100 个的决定正确。 [留一承载逐状态源支持与错误](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-state-audit/ordered-held-carrier-errors.csv) · [同时间完整分母差值](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/contrasts.csv)

在 W4m 的 950 个 5 秒可用访问上，站点留出辅助读出从无序状态预测五类代理承载的平衡准确率为 54.50%，均衡参照为 20%。按 ToP 分开，`(0,3)`、`(0,4)`、`(0,5)` 共 200 个访问，状态条件的承载预测逐一正确，主要状态和特定承载关联集中。四共有承载上的负载预测 35.87%，均衡参照 33.33%。样本外预测上、下行绝对均长、单元事件数和确认前可见连接数的 $R^2$ 分别为 0.658、0.540、0.474、0.734。共同乘法尺度不变性与实采样本上的统计相关可以同时成立，后者约束了独立技术贡献的解释。 [状态内承载关联](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/carrier-association-by-state.csv) · [承载与负载探针](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/context-probes.csv) · [尺度、事件和连接量探针](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/scale-probes.csv)

C1 沿用已验收的目标连接全程及真实配置匹配块，和上述 5 秒早期任务分别解释。AnyTLS 关闭填充时，B4 的 BER 从 32.31% 变为 51.11%，固定全程 R1b 从 9.86% 变为 5.56%。改变填充长度时，干预端分别为 25.00% 和 16.85%。Hy2 的 Salamander 和拥塞控制替换在干预端给出 41.36%、40.39% 的两单元 BER，全程 R1b 两者均为 22.14%。这些真实变化确定了观察机制的适用边界。 [既有 C1 同块干预结果](../../code-results/results/diagnostics/paper3-torclue-behavior-units-20261203T091408Z/stage2-3-earliest/configuration-contrasts.csv)

## 5. 定向查新与论文最终定位

| 最接近工作 | 技术交集及本轮可证实差异 |
| --- | --- |
| Bernaille 与 Teixeira，PAM 2007，Li 等，Computer Networks 2009 | 已从连接开头少量报文做早期分类，讨论固定事件窗的精度与等待。本文用首次确认和同事件池化对照定位 ToP 的行为证据。 [早期加密应用识别](https://who.rocq.inria.fr/Renata.Teixeira/bernaill/earlyclassif.html) · [固定事件窗原文](https://mcanini.github.io/papers/eai.comnet09.pdf) |
| ECHO，ICNP 2025 | 已用非均匀量化与多时点置信度级联改善时延。TorClue 本轮只检验一次行为确认时的决定及两类完整分母，已确认观测单位的局部收益与代价。 [ECHO 原论文](https://arxiv.org/html/2406.01852) |
| ET-BERT，WWW 2022，Choi 等，ICTC 2025 | 已用 BURST 或空闲门限聚合加密流量行为，分别用于片段预训练和局部统计。TorClue 的证据来自同一原始事件的整体／分单元量化及最小关系消融。 [ET-BERT §3.2](https://arxiv.org/pdf/2202.06335#page=3) · [Burst 特征提取原文](https://d2j16w31g89z0j.cloudfront.net/site/ictc2025/abs/P05-8.pdf) |
| BiasSeeker 和 WireGuard 匹配视角研究，2026 年预印本 | 前者发现原始字节中的环境捷径，后者用隧道前后同流量检验表征迁移。本文实证聚焦限制强标识以后，识别局部信号保留的程度、终止与时限的覆盖代价以及嵌套 ToP 的适用边界。 [BiasSeeker](https://arxiv.org/abs/2601.10180) · [WireGuard 匹配视角](https://arxiv.org/abs/2608.30000) |
| NestTor，TNSM 2026 | 已建立同任务的双向交互与承载变换基础，以单个双向 TCP 流的代理门控和代理条件读出给出判定。TorClue 的新增证据在于受限前缀中判别证据随时点、确认条件和承载变化的可比较范围。 [作者公开实现](https://github.com/GSTovey/NestTor) · [论文](https://doi.org/10.1109/TNSM.2026.3743261) |

**科学问题。** 在限制强标识的前提下，复杂代理外层何时仍能观察到 ToP 的判别证据，这些证据的可得性、类别差异和工作点如何随观察时点、负载和承载变化？

**贡献决定。** 冻结 R1b 作为可复现的早期受限识别参照。将两单元及最小档位结果作为同事件的判别证据定位，保留已知起点的较早正向确认、对齐后的信号衰减及类别覆盖差异。四视角和真实干预支持有边界的机制解释。以更短等待和稳健迁移为核心的新方法论证，缺少同时间完整分母与跨条件的稳定证据。

**文章结构。** 引言和观测设定先界定 ToP 与 Pure、外层可见事件、强标识限制和可验证时间边界。主体按三条研究问题组织。第一，连接与绝对长度何时提供判别证据、何时丧失迁移。第二，受限均长关系及局部组成保留了什么、应用对齐怎样改变它。第三，时间、两类覆盖和跨条件工作点共同限定什么识别范围。实验依次给出强标识对照、冻结 R1b、同事件组成控制、完整分母曲线及承载／负载／配置评价。讨论收束证据有效范围。所有本轮比较来自已多轮使用的开发队列，独立终评资格另行解释。 [阶段科学证据综述](2026-12-03-torclue-research-consolidation.md)

## 6. 复现入口

Linux 权威运行位于 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-torclue-early-identification-20261204T032358Z/`。本地保留汇总、源折身份、阶段回执、复核及图表源。逐访问预测、按站点中间结果和重放事件留在 Linux。 [复现清单](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/reproduction.json) · [绘图源](../../paper-writing/figures-drawing/paper3_plot_torclue_early_identification.py)
