# TorClue 投稿前科学验证与论文完善

2026-12-07 · Manuscript Refinement and Scientific Validation

TorClue 的主要结果同时来自三类证据。同条件实验显示，新起点、持续通信与真实填充变化分别改变了判别表示和冻结工作点的有效性。联合代数恢复和残余统计关联说明，显式输入限制可以保留有用的双向行为关系，也给出了这种限制的科学含义。局部确认和整体定时读出的逐访问分解与 CPU 实测共同说明，框架在已知起点的短窗中提供了可解释的提前决定与较低的计算成本。

[本轮计划](../ideas/2026-12-07-torclue-manuscript-refinement-plan.md) · [完整英文 PDF](../../paper-writing/latex/paper3.pdf) · [英文稿版本快照](../../paper-writing/latex/history/2026-12-07-torclue-reconstruction-manuscript/README.md)

## 1. 固定来源和共同分母

使用 `04673a39a52448894289ee562669fcddce74e8ed` 及工作区后续更新。Linux 运行 `paper3-torclue-refinement-20261207T030304Z` 重放 994 次 W4m SYN 合格访问和两个 AnyTLS 归档对照涉及的 2,158 次独立 C1 访问。四视角、应用时钟和 C1 连接角色来自既有记录。W4m 用原站点折，C1 的默认和干预臂共享同一折和读出。C1 的 38 个站点中，11 个与 W4m 重叠并使用对应的 W4m 留出折，其余沿用 C1 的既有折。C1 TCP 预算从目标连接 SYN 开始，登记录制边界为 teardown 和停止录制时间的较早者。

原生适配归档保留输入、源角色、工作点和预测。使用相同源输入、设置和运行时恢复原读出后，ECHO 的 20,874 条 SYN 决定和时间、源工作点以及源误报计数复现。NestTor 与 ET-BERT 的 301,203 条原输出行在已登记的源身份、阈值和目标分数下复现，核对范围包括三个工作点的重复评分行。ECHO 使用原分箱，新增分箱试验为零。新条件脚本在原 SYN 观察上再次比对 15,904 条 ECHO/NestTor 决定和时间。F3 分别使用原后段预测和来源明确的 W4m 冻结模型，C1 目标数据只用于评分。 [输入回执](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/w4m.json) · [ECHO 恢复](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/frozen-models/echo-receipt.json) · [原生读出恢复](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/frozen-models/native-receipt.json) · [机制运行回执](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/receipt.json)

完整分母报告类别召回、FPR、平均正确覆盖与未决率。在已决定的两类中计算条件 BER。同一条件变化使用相同访问或 C1 匹配块，2,000 次站点聚类重采样估计配对差的 95% 区间。折内 AUROC 以折内正负样本对数加权。ECHO 的终点分数用于排序，实际决定使用原多时点退出。单访问决定时间以相应观察起点为零。

## 2. 应用时间对齐

495 个整体真对在 1、2、5 秒的三方法共同支持分别为 424、489、495 对。237 个局部真对纳入局部最小档位后分别为 14、160、237 对。早预算中较小的局部共同支持体现了确认条件，完整注册分母的未决与正确覆盖见结果表。

| 五秒、默认工作点 | 真对 | 召回 % SYN → 应用 | FPR % SYN → 应用 | BER % SYN → 应用 | 平均正确覆盖 % SYN → 应用 | 正确 ToP P50 s SYN → 应用 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ECHO dist–LR | 495 | 98.38 → 57.58 | 0.00 → 0.00 | 0.81 → 21.21 | 99.19 → 78.79 | 1.00 → 1.00 |
| NestTor PAST–HGB | 495 | 99.80 → 92.73 | 0.00 → 0.00 | 0.10 → 3.64 | 99.90 → 96.36 | 5.00 → 5.00 |
| 冻结 R1b | 495 | 99.80 → 99.80 | 3.43 → 3.23 | 1.82 → 1.72 | 98.18 → 98.28 | 5.00 → 5.00 |
| 局部最小档位 | 237 | 99.58 → 0.00 | 8.86 → 8.86 | 4.64 → 54.43 | 95.36 → 45.57 | 1.373 → 无正确 ToP |

上表各行的两侧未决均为零。ECHO 的 BER 增加 20.40 个百分点，区间 17.20–23.75。NestTor 增加 3.54 个百分点，区间 2.32–4.86。R1b 的变化为 −0.10 个百分点，区间 −0.41–0.20。在两个起点都能确认局部证据的 237 对上，ECHO、NestTor、R1b 的 BER 分别由 0.42%、0.00%、2.74% 变为 22.78%、4.01%、2.74%，同访问控制保留了两种整体表示和局部信号的差异。

ECHO 的五秒终点分数在两个起点的折内 AUROC 均为 1.000。应用对齐后的 210 个 ToP 误判中，209 个在终点前已退出为 Pure，196 个具有足以通过原终点门槛的终点分数。两秒预算的终点排序也发生变化，应用对齐后的折内 AUROC 为 0.756。NestTor 对齐后在五秒仍保有 0.979 的折内 AUROC，召回降幅小于 ECHO。可见观察起点一方面改变较短窗中进入表示的信息，另一方面改变多时点决策何时能沿用源工作点。应用时点支持时间范围解释，外层事件与具体协议阶段的归因需要独立证据。 [1／2／5 秒全指标](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv) · [同访问分数变化、决定转移和配对区间](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-contrasts.csv)

## 3. 观察位置与跨度

0、30、50 秒分别是 E/M/L 起点。在原有的 646 次后段共同访问及 409 次连接数不变控制中，F3 沿用以起始窗为源的原读出，R1b 使用固定档位，ECHO 与 NestTor 在每个预算使用该预算的原起始窗读出。独立逐窗核对了 3,876 个历史 F3 窗口，重放的两向字节和事件计数、连接计数及实际跨度均吻合。四种方法在三个位置、两个预算全部可判的共同支持为 627 次，连接数不变的共同子集为 397 次。

| 627 次共同访问，BER % | E 5 s → 10 s | M 5 s → 10 s | L 5 s → 10 s |
| --- | ---: | ---: | ---: |
| F3 | 1.29 → 2.04 | 3.51 → 4.09 | 3.01 → 34.77 |
| 冻结 R1b | 1.76 → 3.58 | 30.53 → 28.13 | 28.13 → 22.14 |
| ECHO dist–LR | 1.01 → 1.01 | 49.86 → 49.86 | 50.00 → 50.00 |
| NestTor PAST–HGB | 0.14 → 0.00 | 49.50 → 49.57 | 51.04 → 50.43 |

在 L 窗，给定共同支持后，延长至 10 秒让 F3 的 BER 增加 31.76 个百分点，区间 28.80–34.83。R1b 减少 5.99 个百分点，区间 2.94–9.05。ECHO 把该 L 窗的全部访问判为 Pure，终点排序仍随跨度从 0.843 提升到 0.918。NestTor 在这两个 L 窗的排序接近 0.5，体现的信息损失与 ECHO 不同。646 次原注册访问中的 F3 延长结果依然为 3.22%→34.43%，409 次连接数不变时为 3.37%→34.32%。控制连接计数后现象仍在，新增证据集中于给定观察窗口中出现的行为组成。 [共同支持登记](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-support.csv) · [结果与已评分分母](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv)

## 4. 真实 AnyTLS 配置与历史全连接控制

限时评价以 2 秒为主要说明窗口。原有关闭填充和改变填充长度分别登记 360 和 359 个四访问块。在 1、2、5 秒，两臂所有方法均能评分的块分别为 323／355／41 和 334／353／39。5 秒完整分母中，三种纯定时路径约有四成未决，ECHO 的早退在一部分未达到 5 秒的录制中已产生决定。

| 两秒共同支持 | 关闭填充，BER % 默认 → 干预 | 差值与 95% 区间，百分点 | 改变填充长度，BER % 默认 → 干预 | 差值与 95% 区间，百分点 |
| --- | ---: | ---: | ---: | ---: |
| ECHO dist–LR | 15.35 → 9.30 | −6.06 [−10.98, −1.41] | 15.72 → 26.35 | +10.62 [5.46, 15.52] |
| NestTor PAST–HGB | 28.03 → 26.06 | −1.97 [−5.62, 1.05] | 28.19 → 29.18 | +0.99 [−0.75, 2.82] |
| F3 | 31.83 → 43.94 | +12.11 [3.53, 20.65] | 31.44 → 50.28 | +18.84 [13.02, 25.21] |
| 冻结 R1b | 13.94 → 3.94 | −10.00 [−14.37, −6.00] | 14.02 → 21.67 | +7.65 [4.56, 10.96] |

在关闭填充的共同支持上，ECHO 和 R1b 的改善主要来自更低的 Pure FPR。改变填充长度后，ECHO、F3 和 R1b 的 BER 增加。NestTor 的两类分数保持 0.99 以上折内 AUROC，原 W4m 阈值仍产生较多 Pure 误报，说明新承载上的类别排序与源工作点的迁移可以有不同表现。

历史全连接 C1 数据用于回答独立的完整目标生命周期问题。两个方法逐访问键完全一致，每块各含默认与干预臂的一次 ToP 和一次 Pure。F3 与八档 R1b 均使用默认臂拟合的站点折读出。AnyTLS 上的历史 R1b 决定与固定档位规则在实测支持上吻合，Hysteria 2 则使用源折工作点。

| 全连接配置 | 匹配块 | F3 BER % | R1b BER % |
| --- | ---: | ---: | ---: |
| AnyTLS 关闭填充 | 360 | 0.69 → 7.22 | 9.86 → 5.56 |
| AnyTLS 改变填充长度 | 359 | 0.70 → 8.50 | 9.89 → 16.85 |
| Hysteria 2 Salamander | 359 | 13.79 → 19.08 | 22.70 → 22.14 |
| Hysteria 2 Brutal 与带宽共同变化 | 359 | 13.79 → 14.07 | 22.70 → 22.14 |

[历史 F3 配置结果](../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/configuration/configuration-metrics.csv) · [历史 R1b 配置结果](../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/C1/metrics.csv)

## 5. 受限表示保留的信息

方向均长份额在双向正支持固定时，对共同的正乘法缩放和方向内等次数复制保持不变。这个等式适用于已确定的事件集合，实际协议改变连接、分段、方向或确认支持时，表示随新的支持计算。显式排除绝对长度、连接数和事件总量限定的是读出的信息通道。

对方向字节份额 $p_B$ 和均长份额 $p$，有 $\operatorname{logit}(p_B)-\operatorname{logit}(p)=\log(N_\uparrow/N_\downarrow)$。在 3,724 个窗口和 269 个站点的样本外诊断中，联合八档坐标 R1c 对对数方向事件数比的 $R^2=0.858$，单整体档位为 0.467。两坐标即使量化也可限制该比值的可能范围。 [联合恢复的原始计算表](../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/probe/auxiliary-recovery.csv)

在 W4m 五秒可用的 950 次访问中，无序两单元状态的站点留出探针达到 54.50% 的五类承载平衡准确率，均匀类别参照为 20%。对数上行绝对均长、下行绝对均长、单元合计事件数和确认前可见连接数量的样本外 $R^2$ 分别为 0.658、0.540、0.474、0.734，以源折均值为参照。这些值描述联合两单元状态。应用对齐后性能与这些关联共同说明，共同尺度不变性与实测尺度相关性可以同时出现。 [承载关联](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/context-probes.csv) · [尺度关联](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/scale-probes.csv)

同事件池化的 BER 为 34.00%，最小档位为 2.41%，说明判别信息集中于特定低档单元。跨负载的 1,985 个五秒已确认 ToP 中，1,984 次确认发生在引导完成前。对齐应用请求后，237 个共同真对的外层 ToP 零档由 236 次降至 0 次，Pure 维持 21 次。整体五秒的 495 对仍有 1.72% BER。局部正证和整体证据分别覆盖启动附近和更宽的早期时段。 [局部确认与同事件来源](2026-12-04-torclue-early-identification-finalization-report.md)

## 6. 计算效率和状态开销

同一 Xeon Gold 6330 固定 CPU 23，使用 Linux、Python 3.10.20 和单线程程序库。在 W4m 五载体×五站点折的每个分层抽取两个真对，共 100 次访问、40 站点、3 地区，均在 1 秒内有事件并录制到 5 秒。对 1、2、5 秒执行七条默认路径。稳定运行中每访问计时三次，累计复现 2,100 个归档决定与时刻，300 次共同 TCP 事件重放逐项一致。

| 两秒预算 | 特征／读出 P50，ms | 总处理 P50／P95，ms | 加共同 TCP 重放 P50／P95，ms | 两阶段吞吐，访问／秒 |
| --- | ---: | ---: | ---: | ---: |
| 冻结 R1b | 0.0224／0.0004 | 0.023／0.047 | 0.144／0.295 | 41,391／6,095 |
| Local Evidence | 0.0229／0.0005 | 0.023／0.036 | 0.147／0.279 | 41,025／6,087 |
| TorClue Basic Joint | 0.0314／0.0006 | 0.032／0.050 | 0.156／0.296 | 29,471／5,752 |
| Confidence Cascade | 0.0527／0.2470 | 0.306／0.449 | 0.459／0.568 | 3,251／2,235 |
| ECHO dist–LR | 0.2803／0.0073 | 0.287／0.567 | 0.477／0.741 | 2,802／2,013 |
| NestTor PAST–HGB | 4.5388／2.4652 | 6.991／11.342 | 7.155／11.552 | 138／135 |
| ET-BERT pooled adaptation | 345.9027／0.2032 | 346.105／645.512 | 346.255／645.765 | 2.80／2.80 |

共同 TCP 重放从已解析且已归属端点的帧开始，两秒 P50/P95 为 0.124／0.251 ms。逐访问将全预算共同重放时间与独立计算时间相加，所得比值反映这一输入边界的处理成本。抓包 I/O、报文解析和实际到达等待在该边界之前。相对 Basic Joint，ECHO 的同访问耗时中位比由事件输入后的 9.04 倍降至含重放的 3.02 倍，后者 95% 站点聚类区间为 2.62–3.20。同样口径下，普通置信度级联为 2.93 倍 [2.67, 3.14]，NestTor 为 45.78 倍 [44.06, 48.07]。这些是本机单线程、预载和指定访问支持下的实测对比。

R1b、Local、Basic Joint、普通级联的 CPython 在线行为状态中位数分别为 280、700、872、872 B。该状态与 TCP 去重区间和连接键分开。TCP 区间列表的单次插入最坏受活跃区间数约束，状态随连接和各方向活跃区间增长。整体行为更新使用四个计量值。局部首次确认前按可见连接保留候选段，锁定后更新选中连接。两秒时，ECHO、NestTor、ET-BERT 的原生缓冲中位数分别为 4,305.5、6,706.5、2,078 B，描述各自的缓冲实现。

基础联合按固定规则读出。两秒单折模型的中位制品大小为普通级联 420,411 B、ECHO 系数 984 B、NestTor HGB 381,982 B、ET-BERT LR 6,828 B。ET-BERT 编码器有 504 MiB 张量，其独立进程的五折模型组预载 RSS 增量为 1,209 MiB，包含运行时和加载开销。该进程的首次预载为 5.057 s，首次访问为 445.028 ms。每个方法的冷启动、预载 RSS、增量状态及 1／2／5 秒各分项见结果。ECHO 归档记载 1,000 个 TPE 试验、合计 1,482.33 个试验工作进程秒；原完整运行墙钟为 355.50 s，其中还包含输入重放和其它阶段。

[效率分项](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/efficiency/metrics.csv) · [配对耗时比与置信区间](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/efficiency/paired-runtime-ratios.csv) · [平台及运行回执](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/efficiency/receipt.json)

## 7. ET-BERT 工作点与迁移核对

ET-BERT pooled adaptation 在 W4m 两秒的源校准、目标折外 AUROC 分别为 0.499 和 0.506。目标 Pure 和 ToP 的 LR 分数中位数分别为 0.203 和 0.256，两个类别的四分位区间高度重叠。默认工作点的目标召回为 90.95%、FPR 为 79.68%，源 1% FPR 工作点的目标召回为 0.20%、FPR 为 1.41%。严格工作点截取重叠分布的高分尾部，ToP 目标仅 1/497 判为正类。按原先训练记录和归档预测复现后的迭代数，315 个 LR 拟合中有 6 个达到 1,000 次上限，均为 W1 源。以目标折编号标记，折 2 为 3／4 秒，折 3 为 1.5／2／3 秒，折 4 为 3 秒。W4m 站点留出拟合均在上限内。 [分数分布和 AUROC](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/frozen-models/etbert-score-distributions.csv) · [源折迭代数](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/frozen-models/etbert-iterations.csv)

三个负载的 15 个历史源折得到相同八档离散边界。历史五秒已评分迁移平均 BER 为 1.18%。在另一个定时五秒协议的 W2→W4m 共同 794 次访问上，冻结 R1b 的平均正确覆盖为 97.98%，NestTor 为 69.02%，配对差为 28.97 个百分点，区间 26.45–31.52。ECHO 在该方向同样表现强，召回 99.75%，观察到的 FPR 为 0。冻结规则在两秒的三个目标结果已合并，六向差异以真正依赖源折拟合或校准的对照呈现。 [跨负载与逐访问来源](2026-12-04-torclue-complementary-evidence-finalization-report.md)

## 8. 文献、公式和表格

### 文献与工程链接

Background 保留原有三个小节。SoK 与 BiasSeeker 对应输入依赖和评价设计，Cross-layer RTT 对应代理条件下的交互证据，Holmes 对应 Tor 流量的早期网站标签，FlowLens 对应量化状态与资源开销，DecETT 对应内外层训练视图，FlowPic 对应基于长度及时间的分布表示。TorClue 的实质区分落在已知承载上的访问级 ToP 标签、有限可见支持和可逐访问核对的局部—整体决定。已核对原文、正式发表信息和引用。 [SoK](https://doi.org/10.1109/SP61157.2025.00165) · [BiasSeeker](https://doi.org/10.1109/IWQoS70441.2026.11661209) · [Cross-layer RTT](https://doi.org/10.14722/ndss.2025.240966) · [Holmes](https://doi.org/10.1145/3658644.3670272) · [FlowLens](https://doi.org/10.14722/ndss.2021.24067) · [DecETT](https://doi.org/10.1145/3696410.3714643) · [FlowPic](https://doi.org/10.1109/INFCOMW.2019.8845315)

NestTor 使用论文第 6 页标注的 `GSTovey/NestTor` 工程。JA4Tor 仓库仍可访问，其项目入口指向 NestTor 工程。已同步当前蓝图和两处历史引用。 [NestTor 论文](https://doi.org/10.1109/TNSM.2026.3743261) · [作者工程](https://github.com/GSTovey/NestTor)

### Eq. (1)

PDF 第 3 页的分母为 $B_\uparrow N_\downarrow+B_\downarrow N_\uparrow$，与源码和读出等价式一致。共同尺度与等次数复制的条件在公式后说明。

### Table V

PDF 第 7 页的 True ToP 与 True Pure 各 497 次，两组的列顺序均为 ToP、Pure、未决。True Pure 三行依次为 `0 / 15 / 0`、`10 / 325 / 0`、`6 / 135 / 6`，与冻结交叉表及互补分解的正文一致。[逐访问重叠汇总](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/complementarity.csv)

### Table VIII 与全文版面

PDF 第 10 页的 Table VIII 合并为 W1、W2、W4m 三个目标行，分别含 2,521、472、794 次访问，并在表注注明两秒冻结工作点。Table IX 单列依赖源侧的六向结果。已用 XeLaTeX 和 BibTeX 重建 11 页英文稿，逐页检查编号、图表、公式、字体和版面。补强前的 21 个快照文件与基线提交逐字节一致，快照的 LaTeX 也已独立重编译。

## 9. 科学闭环与交付

**行为机制。** ECHO 的早退在应用对齐后的失误与其终点排序分开，NestTor 更明显的排序损失出现在中后段，F3 在同一后段延长时出现明显的源边界偏移，R1b 在延长后的相同支持上部分恢复。真实 AnyTLS 干预进一步表明，对条件的响应取决于具体改变和使用的表示。

**方法设计。** 数学不变性、联合恢复、残余统计关联和同事件局部实验构成受限表示的解释链。局部启动正证和整体早期关系来自不同支持，逐访问分解将这种差异落实为新增正确 ToP、提前决定、新增 Pure 误报与整体补判。

**技术价值。** 在 W4m 两秒、每类 497 次访问上，基础联合把平均正确覆盖从 87.12% 提高到 93.46%，恢复 78 个 ToP 并在 378 个共同正确访问上提前 0.639 秒中位数，同时新增 15 个 Pure 误报。严格源工作点下，原生方法与普通级联仍是有竞争力的选择。联合框架的低计算开销、无拟合权重和可计量的状态进一步明确了它在资源和观察受限场景下的价值。所有推断来自既有开发队列，部署误差仍需面向目标观察环境独立估计。

[输入重放代码](../../code-results/code/data-processing/paper3_torclue_refinement_inputs.py) · [归档读出恢复代码](../../code-results/code/evaluation/paper3_torclue_refinement_frozen.py) · [条件评分代码](../../code-results/code/evaluation/paper3_torclue_refinement_evaluate.py) · [效率基准代码](../../code-results/code/evaluation/paper3_torclue_refinement_efficiency.py)

[七章提纲](../ideas/torclue-final-paper-outline.md) · [论文蓝图](../ideas/torclue-manuscript-reconstruction-blueprint.md) · [LaTeX 主文件](../../paper-writing/latex/paper3.tex) · [PDF](../../paper-writing/latex/paper3.pdf)
