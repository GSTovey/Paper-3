# TorClue 论文重构蓝图

2026-12-07 · Scientific Content Frozen · 冻结参照 `torclue_or_20261215` · [当前方法设计](2026-12-15-torclue-waiting-value.md)

**TorClue: When Can Proxy Traffic Reveal the Presence of Tor?**

## 1. 最终科学问题与研究定位

**在复杂加密代理承载下，如何表达并利用有限观测中可见的 Tor 判别证据？**

*How can discriminative evidence of Tor communication be effectively represented and utilized under limited observation of encrypted proxy traffic?*

TorClue 将受限双向行为表示、整体和局部证据构造、证据确认及访问级决策组织为一个框架。任务是在已知代理承载、可验证客户端外层 TCP SYN 和访问范围的条件下，区分经该代理接入 Tor 的访问与同承载的普通代理访问。研究单位是访问，一次访问可含多个外层连接。运行时依据外层可见事件，四视角和应用时钟用于离线解释。中途截获、常驻会话、自动访问归组及真实实时部署的适用性在 Discussion 说明。

全文从三个已建立的关系推进。连接组织、绝对载荷长度和相对表示的有效性随通信条件变化。限制显式输入后，整体前缀保留应用对齐后的早期判别能力，局部单元保留启动敏感的正证，同时存在承载和规模的统计关联。逐访问对齐后可以区分提前决定、新增正确 ToP、被改判的 Pure 和仍未决访问。工作点复核与同主机资源实测给出识别与计算的适用范围。实验、模型、数据划分和方法流程全部冻结。[综合研究报告](../summaries/2026-12-07-torclue-manuscript-refinement-report.md)

## 2. 三项正式贡献

1. **揭示判别证据的条件依赖性。** 使用同承载真实类别对、共同支持和真实配置干预，量化连接组织、绝对长度和相对表示随通信条件的变化。联合比例的代数恢复和实测的残余关联说明，输入约束需要考虑整个表示及其事件支持。
2. **提出 TorClue 行为证据建模框架。** 用统一的受限双向均长关系构造整体前缀和由可见方向翻转确认的局部证据。五秒整体读出在应用对齐后保持低 BER，局部正证支撑 SYN 起始窗的提前决定。逐访问分解给出召回、误报与正确覆盖的变化。
3. **量化有限观察中的识别收益和代价。** 用完整分母量化提前决定和额外误报，以单线程共同输入说明处理成本。两秒预算计入共同 TCP 重放后，ECHO 与基础联合读出的配对耗时中位比为 3.02。

## 3. TorClue 模块与术语

| 模块 | 输入、操作与输出 |
| --- | --- |
| Identifier-Restricted Behavioral Representation | 确认可见外层起点，按连接和方向计算指定范围内每帧新增 TCP 序列空间的字节数，保留正载荷事件。仅将双向均长关系的档位送入判别。连接键、方向、帧和时间用于组织和调度。 |
| Global Behavioral Evidence | 汇总一次访问所有合法外层连接的预算内事件，得到整体档位 $z_G(T)$ 和冻结整体读出 $G_T$。录制跨度或双向支持不足时返回未决。 |
| Local Behavioral Evidence | 用第一完整单元确认帧锁定同一连接及方向，等待两个非重叠完整单元，输出两档位、首次可得时间 $\tau_L$ 及最小档位正证。 |
| Evidence-to-Decision Modeling | 基础联合在正证确认时不可撤回地输出 ToP，其他访问等待定时整体决定。同帧确认变体在同一帧检查全外层档位，度量误报控制及代价。 |

| 对象 | 稿件和图表中的角色 |
| --- | --- |
| C0 | 仅有载荷连接数量的结构证据参照，RQ1。 |
| F3 | 双向绝对载荷长度统计读出，RQ1 的固定源工作点和干预对照。 |
| R1c | 字节份额和均长份额的信息恢复探针，RQ1 及方法表示约束。 |
| R1b | 冻结整体行为读出。按时限源拟合的 R1b 单列为工作点比较。 |
| 两单元最小档位 | 局部受限行为证据。独立评价可在确认后输出两类，联合提前路径只使用其 ToP 正证。 |
| 基础联合、同帧确认变体 | 证据到决定的实例及误报控制对照，RQ3。 |
| 普通置信度级联 | 内部技术比较，同可见档位与自然确认条件。 |
| ECHO、NestTor、ET-BERT | 保持各自原生表示的访问适配，比较任务、时钟、开发分母和源工作点。 |
| A5、T4 等 | 前期多尺度读出与历史证据，归档索引保留其原定义。 |

## 4. 数学与算法

### 4.1 观察、记号与限制

令 $Y=1$ 表示 ToP，$Y=0$ 表示 Pure，$\bot$ 表示未决。以登记代理端点上客户端 SYN（无 ACK）为 $t=0$。访问事件 $e_i=(t_i,d_i,\ell_i)$ 按捕获时间和帧序排序，其中 $d_i\in\{\uparrow,\downarrow\}$，$\ell_i>0$ 是去重后的新增载荷字节。观测器为每个事件维护连接归属，决策读出接收固定维度档位。协议的定时窗口为 $[0,T)$，对应现有 `bisect_left` 实现。局部确认采用 $\tau_L\le T$，同帧前缀切到该帧并包含该帧，以原帧序打破同时间并列。

| 符号 | 含义 |
| --- | --- |
| $S,\ B_d(S),\ N_d(S)$ | 观察范围及方向 $d$ 的新增载荷字节总数与事件数。 |
| $p(S),\ z(S)$ | 上行均长占两方向均长之和的份额及其八档编码。 |
| $S_G(T),\ z_G(T),\ G_T$ | 定时全外层前缀、档位和 ToP/Pure/未决读出。 |
| $U_1,U_2,\ \tau_L$ | 同一连接的首两个完整单元及第二个单元的确认时刻。 |
| $z_L,L$ | 两局部档位的最小值与对应的正向规则。 |
| $G^*(\tau_L),\ A_T,\ D_T$ | 确认帧的全外层读出、提前正向集合与联合决定。 |

### 4.2 受限行为表示

对具备双向支持的 $S$，令 $\bar\ell_d=B_d/N_d$。编码为

$$
p(S)=\frac{\bar\ell_\uparrow}{\bar\ell_\uparrow+\bar\ell_\downarrow}
=\frac{B_\uparrow N_\downarrow}{B_\uparrow N_\downarrow+B_\downarrow N_\uparrow},
\qquad z(S)=\min\bigl(7,\lfloor 8p(S)\rfloor\bigr).
$$

两方向的载荷共同乘以 $c>0$ 时，分子分母同乘 $c$。在固定支持内把方向 $d$ 的全部事件等次数复制，也使该方向 $B_d,N_d$ 同乘，均长保持。后一性质描述已确定的事件集合，方向序、连接、去重或确认帧改变时应重新构造支持。方向尺度分别乘以 $a,b>0$ 时，$p'=ap/(ap+b(1-p))$，只有仍落在同一量化区间时档位保持。只增加一个方向的分段数而保持其字节总量，可以改变均长。显式输入约束针对读出，固定事件支持上的数学不变性与实采数据中的载荷尺度、承载及覆盖相关性可以同时成立。

R1c 的联合恢复给出明确约束。对字节份额 $p_B=B_\uparrow/(B_\uparrow+B_\downarrow)$，有 $\operatorname{logit}(p_B)-\operatorname{logit}(p)=\log(N_\uparrow/N_\downarrow)$。精确比例可恢复事件数比，量化后仍限制其区间。正文用站点折外 $R^2=0.858$ 的既有诊断支撑输入选择。 [联合恢复与辅助预测](../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/probe/auxiliary-recovery.csv)

### 4.3 整体、局部与同帧证据

- **整体。** 在 $S_G(T)=\{e_i:0\le t_i<T\}$ 计算 $z_G(T)$，冻结决定 $G_T=\mathbb 1[z_G(T)\ge3]$ 等价于 $\bar\ell_\uparrow/\bar\ell_\downarrow\ge0.6$。定时证据有效需要可信外层记录达到 $T$，且前缀有两方向载荷。其余返回 $\bot$。
- **局部。** 每条连接独立合并同向连续事件，统一跳过第一个方向段 $b_1$。异向载荷闭合前段。访问上最先确认的 $(b_2,b_3)$ 锁定连接与方向。第二单元 $(b_4,b_5)$ 由 $b_6$ 的首帧确认。$b_4$ 的首帧确认 $U_1$，同时属于 $U_2$。$b_6$ 的首帧只作确认，排除在两个单元的载荷统计之外。两单元跨连接不得拼接，锁定连接只有一个单元时继续未确认。
- **局部正证。** $z_L=\min(z(U_1),z(U_2))$，$L=\mathbb 1[z_L=0]$。有一个单元满足 $p(U_j)<1/8$ 即激活，等价于 $\bar\ell_{j,\uparrow}/\bar\ell_{j,\downarrow}<1/7$。同事件池化按各方向事件数加权，无法由汇总均长恢复单元最小值。例如两单元的均长分别 $(1,8),(7,8)$ 与 $(4,8),(4,8)$，且方向内计数相同，两组池化份额均为 $1/3$，最小档位分别为 0 和 2。
- **同帧证据。** $G^*(\tau_L)$ 使用截至第二确认帧的全外层事件，包含确认帧。基础联合依赖 $L=1$；确认变体还要求 $G^*(\tau_L)=1$。两个分支均使用同一个冻结整体阈值进行默认定时读出。

### 4.4 决策与互补性

令 $A_T=\{X:\tau_L(X)\le T,\ L(X)=1\}$，基础联合在 $A_T$ 上于 $\tau_L$ 输出 ToP，其他访问在 $T$ 使用同一个 $G_T$，保留其未决。对固定的末端规则，新增 ToP 判断的类别分解为

$$
\begin{aligned}
\Delta\mathrm{TPR}(T)&=P(A_T,G_T\ne1\mid Y=1),\\
\Delta\mathrm{FPR}(T)&=P(A_T,G_T\ne1\mid Y=0),\\
\Delta C(T)&=\tfrac12\bigl[\Delta\mathrm{TPR}(T)-P(A_T,G_T=0\mid Y=0)\bigr].
\end{aligned}
$$

$C$ 是两类完整分母正确覆盖的等权均值。Pure 从未决转成 ToP 计为新增误报，只在原先判对 Pure 时减少正确覆盖。对 $A_T\cap\{G_T=1,Y=1\}$ 报告配对时延节省 $T-\tau_L$，与新补回的 ToP 分别计数。同帧变体将 $A_T$ 换成其子集。源误报预算比较另行校准末端工作点，每个源折以 Pure 的完整整数预算扣除提前误报，提前超额的折记不可行。

```text
输入    已知代理访问的外层事件、预算 T、决策读出策略
维护    定时前缀的方向计量与各外层连接的方向段
在首次确认 U1 的帧    锁定该连接与成对方向
在锁定连接确认 U2 的帧（τL ≤ T）
    计算 zL，同帧变体同时计算截至该帧的全外层档位
    正证满足当前策略时输出 (ToP, τL)
到定时点 T 且尚无决定
    若定时窗口与两方向数据均可用，输出 (GT, T)
    否则输出未决
```

对应实现为[事件与窗口回放](../../code-results/code/data-processing/paper3_torclue_early_replay.py)、[首次完整单元构造](../../code-results/code/data-processing/paper3_torclue_behavior_units.py)和[逐访问决定与源工作点](../../code-results/code/evaluation/paper3_torclue_complementary.py)。

## 5. 七章详细目录

| 章节 | 内容与论证任务 |
| --- | --- |
| I. Introduction | 用 ToP/Pure 共用外层代理切入。以 W2/W4m 的连接计数方向反转提出科学问题，结合 F3 的绝对长度工作点劣化解释限制输入的动机。随后呈现假设、四模块与三项贡献。 |
| II. Background | A. Tor-over-Proxy Communication 定义 ToP/Pure、外层可见行为和四视角。B. Encrypted Traffic Classification 讨论统计与字节表示、Tracegram 及输入捷径。C. Early Traffic Identification 讨论固定事件、固定时间和置信度退出。 |
| III. Methodology | A. Problem Formulation 定义访问、时钟、输入和输出。B. Framework Overview 给出完整信息流。C. Identifier-Restricted Behavioral Representation 给出编码与数学性质。D. Multi-Granularity Behavioral Evidence 定义全局前缀与首次局部确认。E. Evidence-to-Decision Modeling 给出完整算法和逐访问分解。 |
| IV. Experimental Setup | A. Datasets 介绍 W1、W2、W4m、真实类别对、采集视角和 C1。B. Comparison Methods 列出原生输入和访问适配。C. Evaluation Protocol 定义站点折、承载留出、跨负载、同事件、冻结方法条件验证及单核资源评价。D. Evaluation Metrics 区分固定工作点、折内排序、完整分母、观察时延和计算耗时。 |
| V. Evaluation | A. Conditional Validity of Behavioral Evidence。B. Discriminative Information in Restricted Representations。C. Evidence Availability and Identification Performance。各节由同条件证据推进到机制和效率结论。 |
| VI. Discussion | 解释已知新连接场景的观察价值、类别相关可得性、不可撤回误报、应用时钟与 PCAP 时钟的含义，以及未验证起点、常驻代理、配置和独立终评适用范围。 |
| VII. Conclusion | 概括条件依赖、受限双向关系与有限观察下证据确认的收益和代价。 |

## 6. 三条 RQ 与对应科学发现

| RQ | 主要发现与证据口径 |
| --- | --- |
| **RQ1. How do communication conditions affect the validity of behavioral evidence?** | 42 个共同地区、承载、域名块的连接数 ToP 胜率由 3.57% 升至 96.43%。W4m 后段 646 次同访问中，F3 从 5 秒的 3.22% BER 升至 10 秒的 34.43%，连接数不变子集同向。真实配置的完整生命周期控制及有限时间复核给出表示差异。R1c 样本外恢复方向事件数比，$R^2=0.858$。 |
| **RQ2. What discriminative information is retained by restricted behavioral representations?** | 冻结 R1b 的历史五秒已评分平均迁移 BER 为 1.18%。495 个配对中应用对齐的外层 BER 为 1.72%；237 个局部配对的 ToP 零档从 236 到 0。950 个访问的同事件池化与最小档位 BER 为 34.00% 和 2.41%。无序状态可预测五类承载（54.50% 平衡准确率）及四项对数规模。 |
| **RQ3. How does evidence availability affect identification under limited observation?** | W4m 两秒、每类 497 次访问时，联合补回 78 个 ToP，新增 15 个 Pure 误报，378 个双方均正确的 ToP 节省 0.639 秒中位观察时间。外部方法在相同应用对齐、位置跨度及真实 AnyTLS 干预中出现不同的排序和工作点变化。2 秒效率基准中，Basic Joint 加共同 TCP 重放的处理 P50 为 0.156 ms，ECHO 为 0.477 ms。 |

历史 5 秒迁移和对齐按各自资格及已评分分母解释。早期决定曲线在每个预算保留全部 3,987 个合格访问中的当组分母，录制不足作为未决。相同 FPR 用实测目标比例描述，源预算按源折单独解释。主要差值使用共同站点聚类重采样。 [互补研究](../summaries/2026-12-04-torclue-complementary-evidence-finalization-report.md) · [同事件与应用对齐](../summaries/2026-12-04-torclue-early-identification-finalization-report.md)

## 7. 正文图表与原始证据

| 位置 | 图表及正文用途 | 冻结记录与复算入口 |
| --- | --- | --- |
| Fig. 1 · Introduction | ToP/Pure 共用外层代理的路径与 42 块的连接数方向反转。 | [逐条件比较表](../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/evidence-comparisons.csv)中 `workload/W2/full/tcp`、`workload/W4m/full/tcp`、`connections`、`site_carrier_overlap` 行。 |
| Fig. 2 · Methodology | 四模块、两个证据分支、同帧检查和不可撤回决定。 | [局部构造](../../code-results/code/data-processing/paper3_torclue_behavior_units.py) · [联合实现](../../code-results/code/evaluation/paper3_torclue_complementary.py) |
| Fig. 3 · Methodology | 同一事件序列的定时与首次确认、两个完整单元及末帧纳入边界。 | [同帧等时构造](../../code-results/code/data-processing/paper3_torclue_behavior_units.py) · [定时回放](../../code-results/code/data-processing/paper3_torclue_early_replay.py) |
| Table I–II · Setup | 承载、三负载主队列和 C1 证据范围；对照方法与访问输入。 | [锚点与分母](../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/anchor-summary.csv) · [对照回执](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/reproduction.json) |
| Table III · RQ1 | F3 在共同访问的后段嵌套窗，以及 AnyTLS 匹配配置前后。正文同时给出内外层例证及 R1c 联合恢复。 | [嵌套窗](../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/stability/metrics.csv) · [四视角](../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/egress/cross-view-effects.csv) · [真实配置](../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/configuration/configuration-metrics.csv) · [R1c](../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/probe/auxiliary-recovery.csv) |
| Fig. 4 与 Table IV · RQ2 | 把按两种起点对齐的整体和局部证据并列，标明各自真对分母。表内给出同事件组成消融，跨负载结果在相邻正文写明。 | [整体四视角](../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/verification/matched-threshold.csv) · [局部四视角](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/view-state-distribution.csv) · [共同支持消融](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/contrasts.csv) · [三负载迁移](../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/load/metrics.csv) |
| Table V、Fig. 5、Table VI · RQ3 | 2 秒逐访问重叠；完整分母性能与观察时长；源 1% 代表性横向比较及实测 FPR。正文点明 SS 和 W2→W4m。 | [联合交叉表](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/complementarity.csv) · [全分母与时延](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/metrics.csv) · [配对区间](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/contrasts.csv) · [外部指标](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/external/metrics.csv) · [ECHO 指标](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo/metrics.csv) |

Table III 保留全连接 C1 结果与后段 F3 的原支持。Fig. 4(c) 显示 ECHO 两秒终点排序在应用对齐后下降，五秒终点 AUROC 仍为 1.000。Section V-C.4 中的 Table VII 汇总两种对齐预算、后段跨度变化与两项 AnyTLS 干预下的共同支持 BER。Table VIII 给出共同输入的资源实测，Table IX 汇总三个固定目标，源依赖的六向结果另表。附录保留全预算与留一承载、ET-BERT 分数与迭代说明以及 R1c 代数推导。[机制指标与共同分母](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv) · [效率原始汇总](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/efficiency/metrics.csv)

## 8. 定向查新与最近工作

本轮优先核对 Traffic-Classification-Paper-LLM-Wiki 的原文，使用作者原稿、正式会刊和作者实现补齐身份与方法。近邻在下列问题或技术上有明确交集。

| 工作与已核实的机制 | 对 TorClue 创新表述的约束与实质区别 |
| --- | --- |
| **NestTor，TNSM 2026，方法和评价章节。** 由一个双向外层 TCP 流的阶段、方向及突发关系建立代理门控与 Tor 条件分支，最终按 AND 组合。 | 最接近同承载 ToP 标签。TorClue 以可验证起点的访问前缀为单位，建立受限关系及其局部确认、逐访问重叠与未决的联系。实验复用其 Tor 条件分支。 [作者公开实现](https://github.com/GSTovey/NestTor) · [论文](https://doi.org/10.1109/TNSM.2026.3743261) |
| **ECHO，ICNP 2025，第 3–7 节。** 双向包长、相对时间直方图，优化非均匀大小分箱并用多时点置信度退出。 | 早退、分箱和置信度级联已有技术先例。TorClue 的提前证据由本连接可见方向翻转确认，明确衡量它如何改变同一访问的整体判定。 [原文](https://arxiv.org/html/2406.01852) · [实现](https://github.com/echo-traffic/ECHO_traffic_classification) |
| **ET-BERT，WWW 2022，第 3.2–3.4 节。** 在 BURST 上做字节 bigram 表示、掩码建模及同源预测，再适配流或数据报任务。 | Burst 和多层流量表征已有先例。TorClue 的局部对照保留严格相同的载荷事件并比较池化与分单元均长关系。项目对照是冻结编码器的访问池化头。 [原文](https://arxiv.org/pdf/2202.06335#page=3) |
| **Choi 等，ICTC 2025，第 III 节。** 以空闲门限分割 Burst，在局部间隔上提取包级统计以识别应用。 | TorClue 以双向翻转闭合两个非重叠单元，在同一确认点验证局部正证与访问整体决定的关系。 [会刊原文](https://d2j16w31g89z0j.cloudfront.net/site/ictc2025/abs/P05-8.pdf) |
| **Tracegram，USENIX Security 2026，第 3–5 节。** 将多流轨迹作为实例包，以时间感知的多实例学习保留跨流上下文。 | 多流访问与时间上下文已有先例。TorClue 的局部支持是同一外层连接上可确认的双向单元，完整访问提供整体参照。 [会刊原文](https://www.usenix.org/system/files/usenixsecurity26-qu.pdf) |
| **BiasSeeker，IWQoS 2026，第 III–V 节；Sugar，SIGCOMM 2025。** 前者从数据相关性定位和分类型验证字节捷径，后者检验预训练流量分类受数据准备及环境线索影响的情况。 | TorClue 对连接组织、绝对长度、相对比例组合和证据可得性分别建立同承载对照，给出限制之后仍可保留的早期判别关系。 [BiasSeeker 原文](https://arxiv.org/html/2601.10180) · [Sugar 出版原文](https://doi.org/10.1145/3718958.3750498) |
| **Bernaille 等，CoNEXT 2006，及 Bernaille 与 Teixeira，PAM 2007。** 初始少量包的大小和方向用于早期识别，包含加密应用。 | 固定事件预算已有成熟先例。TorClue 在同时间及同事件下检验按完整方向单元划分的作用，另在全分母保留达不到确认条件的访问。 [CoNEXT 原文](https://who.rocq.inria.fr/Renata.Teixeira/bernaille-conext06.pdf) · [PAM 作者页](https://who.rocq.inria.fr/Renata.Teixeira/bernaill/earlyclassif.html) |
| **Xue 等，USENIX Security 2024；Razooqi 与 Pekar，CNSM 2026。** 前者用封装 TLS 握手识别外层代理，后者用同流内外匹配及早期统计评价 WireGuard 下应用类别迁移。 | 封装后证据与内外配对已有先例。TorClue 在已知代理的两类访问间识别内层 Tor，并考察同时可用的证据、可确认性与源工作点。 [代理指纹原文](https://www.usenix.org/conference/usenixsecurity24/presentation/xue-fingerprinting) · [WireGuard 作者稿](https://arxiv.org/pdf/2608.30000) · [CNSM 官方议程](https://cnsm-conf.org/2026/program.html) |
| **YaTC、NetMamba、TrafficFormer。** 分别使用多层流表示的掩码学习、单向状态空间序列建模和字节对分词的突发预训练。 | 已有方法学习报文、突发和流上下文。TorClue 直接检验双向均长档位在整体与局部支持上的判别能力和可得性。[YaTC](https://doi.org/10.1609/aaai.v37i4.25674) · [NetMamba](https://doi.org/10.1109/ICNP61940.2024.10858569) · [TrafficFormer](https://ieeexplore.ieee.org/document/11023272) |
| **Alice 等，IMC 2020；Wu 等，USENIX Security 2023。** 分析 Shadowsocks 和其他全加密代理的外层可识别性。 | 这些研究以外层代理为识别对象。TorClue 的两类访问共用已知代理承载，标签区别在于代理内部是否承载 Tor。[Shadowsocks](https://doi.org/10.1145/3419394.3423644) · [全加密流量](https://www.usenix.org/conference/usenixsecurity23/presentation/wu-mingshi) |

## 9. 写作顺序与旧稿继承

| 阶段 | 落到文件和内容 |
| --- | --- |
| P0 · 定型 | 本文为写作蓝图，项目 README、研究索引和七章提纲采用同一命名和方法分工。 |
| P1 · 方法与主图 | 写 `paper3-methodology.tex`、框架主图、证据构造图并并入伪代码和数学符号。按定时窗口、同帧前缀、首次锁定和未决四项逐条对代码。 |
| P2 · 证据与图表 | 用冻结结果组织三个 RQ，先核对队列、工作点、全分母及共同支持，再落入正文图表。 |
| P3 · 引言与背景 | 继承同承载的访问路径、连接组织动机和已有可核实引文。引言由反转现象引向科学问题，背景纳入最近工作。 |
| P4 · 全文 | 继承 IEEEtran、参考文献键、匹配和分组的事实。将启动阶段主分析、四视角和 C1 诊断写入 Setup/Evaluation，补独立 Discussion 与 Conclusion，最后完成英文 Abstract。 |
| P5 · 闭环 | 逐条检查三条 RQ、三项贡献、符号、算法、图表、脚本和来源。检查 PDF 的图表文字、公式、交叉引用和版面。独立终评属于单独的证据资格。 |

在原 IEEE 稿件入口 `paper-writing/latex/paper3.tex` 构建现行七章英文稿。[定稿 PDF](../../paper-writing/latex/paper3.pdf)与[内容定稿前快照](../../paper-writing/latex/history/2026-12-07-torclue-manuscript-before-final-edit/README.md)对应该轮修改。[投稿前验证报告](../summaries/2026-12-07-torclue-manuscript-refinement-report.md)保留冻结实验结果及其分母。
