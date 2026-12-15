# TorClue 投稿前科学补强与论文完善

2026-12-08。论文起点为 `77b09972effdc67b8bb6b182d1954e189db97aae`，文献库起点为 `bb5b959fbe774d293315e1c39aef476b6eecf449`。本轮使用冻结 W1 和 W4m 访问及既有窗口、分类器和阈值。分析重用归档输入，必要的回放在 Linux 上执行。  [完整论文 PDF](../../paper-writing/latex/paper3.pdf) · [分析结果和回执](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/) · [修改前论文](https://github.com/GSTovey/Paper-3/tree/77b09972effdc67b8bb6b182d1954e189db97aae/paper-writing)

## M1 局部判别方向

W4m 有 497 对已登记访问，237 对在 SYN 和应用起点的五秒窗内均能在四个视角确认前两个局部单元。共同支持覆盖 93 个站点。每一对只计一次，最小档位以较高值指向 ToP，平局记半。区间由 2,000 次站点聚类自助抽样获得，随机种子为 13。 [逐载体与视角统计](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-paired-order.csv) · [共同支持](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-support-composition.csv)

| 视角 | SYN 的配对效应 | 应用起点的配对效应 |
| --- | ---: | ---: |
| 代理前 | −0.401 | −1.000 |
| 客户端外层 | −0.907 | +0.996 |
| 代理入口 | −0.764 | +0.996 |
| 代理出口 | −0.810 | +1.000 |

客户端外层的 ToP 最小档位在 SYN 窗低于匹配 Pure Proxy 的有 215 对，平局 22 对。应用对齐后有 236 对高于对应 Pure Proxy，平局 1 对。固定方向的合并 AUROC 从 0.0464 升至 0.9983。五个 TCP 承载均翻转，SS、Trojan、VMess+TLS、VLESS+TLS、VLESS+REALITY 分别支持 56/100、46/100、44/99、54/98、37/100 对。逐访问配对显示，237 条 Pure Proxy 访问在客户端外层的最小档位均相同。 [规则和固定方向 AUROC](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-direction-rules.csv) · [逐访问变化计数](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-within-visit-changes.csv)

原零档规则在两个起点的 Recall/FPR/BER 分别为 99.58%/8.86%/4.64% 和 0.00%/8.86%/54.43%。同一应用对齐样本的事后反向阈值给出 100.00%/1.27%/0.63%，用于量化所保留的信息。在线实验继续评价 SYN 起点下的冻结零档读出。外层翻转在五个承载中的一致性只涉及共同支持的那部分访问。

## M2 十秒固定窗口横评

原横评的早、中、晚三组各含 994 窗、497 对访问和 100 个站点，共复核 2,982 个窗口。新增的 TorClue-Global 从正式归档的去重窗口计数算出档位，并逐记录核对访问、配对、站点折、承载、标签和位置。分类使用冻结阈值 $z_G\ge3$。七种历史外部基线沿用归档预测。 [十秒窗口回执](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/receipt.json) · [新增整体分支结果](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/ten-second-global.csv)

| TorClue-Global | Recall % | FPR % | Macro-F1 % | BER % | AUROC % | 已决 % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Early | 100.00 | 6.44 | 96.78 | 3.22 | 96.89 | 100.00 |
| Middle | 77.06 | 32.60 | 72.17 | 27.77 | 72.79 | 100.00 |
| Late | 77.46 | 22.33 | 77.57 | 22.43 | 81.00 | 100.00 |

YaTC 的 Early、Middle、Late BER 为 32.90%、16.90%、15.39%，NetMamba 为 32.49%、18.41%、15.59%。二者后段 BER 低于 TorClue-Global，且 AUROC 也较起始窗改善。核查了共同窗口、工作点复算和五包输入构造。编码器按预训练冻结权重进入推理模式，截取分类头前的表示，窗口内按流均值池化。分类头与阈值只使用从 Early 划出的源训练和验证折。历史输入先按合格负载事件排序，清除地址、端口、序列号和其他指定报头字段，短流按既有字节布局补零。模型输入沿用脱敏后的字节序列，方向计数由共同事件账本核对。 [编码器实现](../../code-results/code/evaluation/paper3_compare_window_encoders.py) · [窗口结果与载体明细](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/)

在连接数稳定的 982 次访问中，两种模型的后段改善仍存在。起始窗口的 ToP 流都能为五包输入提供五个包，后段有 53.1% 的 ToP 流不足五包，Pure Proxy 后段这一比例为 3.2%。后段分类头的类别分数与阈值间距也变化。包数档案在三个窗口完全一致的 402 次访问只含 4 个 ToP，样本支持不足以隔离短流补零的贡献。 [输入组成](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/mfr-input-by-class.csv) · [分承载输入](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/mfr-input-by-carrier.csv) · [分数控制](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/mfr-score-controls.csv)

ECHO 的三个位置也核对到完全相同的窗口身份、方向字节数、事件数和连接数。原策略沿用五秒源分箱、各时间点的冻结头、0.95 的置信切分与约 0.5 的终点阈值，按各窗口起点重置时间。开启早退时三个位置 BER 为 0.80%、49.90%、50.00%。只读十秒终点时为 0.00%、49.90%、50.00%，相应 AUROC 为 1.000、0.920、0.920。这组分数使用 ECHO 自己的源工作点，附录保留两条读出路径及其训练口径。 [窗口同源检查](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/echo-window-parity.csv) · [ECHO 两种读出](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/echo-window-policies.csv)

## M3 整体与局部的组成

按归档事件哈希和确认时刻逐项复现 474 次访问在两个起点的代理前与客户端外层单元，分析每个单元的方向字节数、新增事件数、均长、持续时间和方向段构成。以较小档位选最小单元，同档位时以连续的方向均长比作解释性选取。客户端外层 SYN 窗的 ToP 最小值来自第二单元的有 181 次，第一单元有 56 次。应用对齐后，两个单元的档位有 79 次相同。 [最小单元位置](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-minimum-unit.csv) · [分方向统计](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-minimum-components.csv)

由 SYN 切换到应用起点时，ToP 最小单元的中位上行均长由 78.5 B 升到 558 B，下行由 1,138.5 B 降到 735 B。外层 ToP 的均长份额对数几率平均增加 2.34，方向字节项合计贡献 +2.07，方向事件数项合计 +0.27。代理前两类的最小单元比值均可随对齐而移动，Pure Proxy 移动更大，保留了原有排序方向。 [逐访问字节与事件项分解](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-logit-decomposition.csv)

两个单元、同连接其余事件和其他连接的事件在每个方向内构成对完整前缀的互斥分解。外层 ToP 在 SYN 窗的中位对数几率依次为 −1.07、+0.06 和 −0.13，完整全局前缀为 −0.13。182/237 条 ToP 访问从两单元池化后低于全局阈值变为整段越过阈值。SYN 窗最小单元的确认均早于对应的 bootstrap 完成记录，控制记录显示部分单元期间存在电路活动。具体 Tor 消息仍缺直接事件匹配证据。 [事件组计数与均值](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/global-mixture-summary.csv) · [阈值跨越](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/global-mixture-changes.csv) · [协议活动时间](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-clock-associations.csv)

## M4 绝对长度退化

409 次连接数不变的访问在五秒和十秒窗中的连接身份完全一致。前五秒、后五秒和合并窗的方向统计经事件逐项重建。用冻结 LightGBM 和原站点折阈值重算的 818 个实测分数与原预测一致。两类后五秒事件占比中位数均约为 0.50。Pure Proxy 的上行对数长度标准差中位增加 1.21，均值下降 0.70。在两段都含上行事件的 278 条 Pure Proxy 访问中，段内方差变化项中位为 0.98，段间均值差项为 0.26。 [方向特征变化](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/length-feature-shifts.csv) · [方差分量](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/length-variance-components.csv)

实际扩窗使 BER 从 3.37% 升到 34.32%。仅代入十秒窗的方向标准差，冻结模型给出 32.93%。仅代入方向均值时为 5.02%。181 条原本正确的 Pure Proxy 访问变为误报，另有 1 条 Pure Proxy 和 1 条 ToP 由错误转为正确。冻结模型敏感性将退化主要定位到长度离散度及相应阈值决策，具体新增协议事件仍缺直接归因。 [冻结特征代入](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/length-frozen-sensitivity.csv) · [错误转换](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/length-transition-counts.csv)

## M5 W1 观察终点

2,521 次已验证访问上的五秒规则正确覆盖率为 70.97%，已决 BER 为 0.58%。718 条未决中，714 条 Pure Proxy 的记录早于五秒结束。另有 1 条 Pure Proxy 和 3 条 ToP 读到五秒时缺一个方向。已决访问产生 12 次分类错误。

| 同一完整分母 | Recall % | FPR % | 平均正确覆盖 % | 平均未决 % | 已决 BER % |
| --- | ---: | ---: | ---: | ---: | ---: |
| 固定五秒 | 98.97 | 0.16 | 70.97 | 28.56 | 0.58 |
| 双向关闭且离线核实的子集 | 98.97 | 0.16 | 88.79 | 10.74 | 0.50 |
| 仅对早结束记录回退到记录终点 | 98.97 | 0.16 | 99.37 | 0.16 | 0.48 |
| 全部访问在实际记录终点读出 | 92.25 | 0.00 | 96.12 | 0.00 | 3.88 |

五秒前观察到所有已见连接双向关闭的候选共有 1,029 条，均为 Pure Proxy，其中 610 条与冻结的自然结束标记一致。仅在一致子集读出可恢复 448 条此前未决的正确分类。用记录终点回退可恢复 714 条 Pure Proxy，且没有新增错判。把所有访问都读到各自记录结束需要对 695 条超出归档十秒的记录重放。该离线读出恢复全部未决，也纠正原来的 10 个错误，同时将 96 条原本正确的 ToP 变为漏报。全程终点评价的正确 ToP 中位决策时间为 10.04 s。连接关闭与应用访问结束的逐条对应仍缺足够证据，已核实子集使用离线结束记录，中位时间与性能按其各自时钟解释。 [五秒与回退](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/w1-endpoint-policies.csv) · [终点指标](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/w1-literal-record-end.csv) · [逐类状态转换](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/w1-literal-record-transitions.csv) · [未决访问的连接状态](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/w1-pending-close-summary.csv)

## M6 计算与系统贡献

TorClue-Global、TorClue-Local 与基础联合规则的行为状态中位数为 280、700、872 B。ECHO 和 NestTor 在测量实现中的缓存为 4,305.5 与 6,706.5 B。两秒预算、同一单线程下，基础联合规则和 ECHO 含 TCP 重放的中位计算耗时为 0.156 与 0.477 ms，逐访问耗时比的中位数为 3.02。ECHO 归档采用 1,000 次 TPE 试验，累计 1,482.33 个工作进程秒。论文区分方向统计状态、TCP 重放状态、原始输入缓冲、模型权重与进程内存，也区分计算时长和观察等待时间。 [效率回执与结果](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/efficiency/) · [FlowLens 原文](https://www.ndss-symposium.org/ndss-paper/flowlens-enabling-efficient-flow-classification-for-ml-based-network-security-applications/) · [ECHO 出版记录](https://cris.tau.ac.il/en/publications/non-uniformity-is-all-you-need-efficient-and-timely-encrypted-tra/)

## M7–M9 稿件与验收

| 论文位置 | 更新与证据 |
| --- | --- |
| 摘要、引言、方法、讨论、结论 | 贯通统计量在固定支持上的数学不变性、表示与类别关系的条件变化，以及冻结决策的适用范围。方法节区分默认读出与源校准变体。 |
| RQ1 与附录 F | 新图 4 加入冻结模型特征代入，图 5 显示相同十秒窗口上的 TorClue-Global 与七个历史方法。附录保留完整指标及 ECHO 的原决策路径。 |
| RQ2 与附录 G | 图 7 保留四幅热图并呈现四视角的配对方向，图 12 汇总选中单位的分方向长度和全局合并结果。 |
| RQ3 与附录 H | 保留联合规则的两秒收益、误报约束、预算与迁移比较。加入 W1 终点诊断，图 10 对照两种计时起点与行为状态。 |
| 参考文献与最终 PDF | 核查题名大小写、DOI、作者、年份、页码和交叉引用。通过 XeLaTeX 重新构建，并逐页检查双栏、公式、图表、字体与附录。 |

## 复现入口

归档运行目录为 `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z`。回执记录上游窗口、事件和预测的校验值，以及本轮代码与输出的校验值。公开稿图只依赖随项目保留的汇总文件。逐访问衍生统计留在同一远端运行目录，原始录制与模型路径沿用既有归档。 [运行回执](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/receipt.json) · [归档结果统计](../../code-results/code/evaluation/paper3_torclue_strengthening.py) · [有限回放](../../code-results/code/evaluation/paper3_torclue_strengthening_replay.py) · [论文构建和图表索引](../../paper-writing/latex/README.md)
