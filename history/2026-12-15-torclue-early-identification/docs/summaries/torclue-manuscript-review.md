# TorClue 论文复评

2026-12-13 · `ff9cfce` · [英文成稿，15 页](../../paper-writing/latex/paper3.pdf) · [当前源码](../../paper-writing/latex/paper3.tex)

## 1. 结论

**保留题目，把 When 写成全文的主问题。** 现有实验足以讲清在已知代理、已划定访问连接的条件下，观察起点和事件分组怎样改变 Tor 的可识别性。最有辨识度的发现是，同一批访问换一个起点，短交换依旧能区分类别，指向 Tor 的方向却反了。完整前缀对这一变化的反应又不同。这解释了为什么一个看似可靠的早判规则会在另一个时段失效。

当前稿将这个发现和多项分类指标并列，摘要最后给人留下的是 94.37% 召回率。按这个重点读，最自然的问题就是为什么不用 ECHO。建议把 TorClue 的角色写清楚，用同一套简单编码分开检验行为出现的时间、聚合后能否保留、提前判决是否值得。第一轮修改可以全部利用已有记录完成。

## 2. 主要优点

### 同样的事件，聚合方式决定能否看见差异

第 7 页 Table III 的最佳对照是 **pooled 与 minimum**。两者最后都只交给分类器一个八档值，所用事件、可用时刻和样本相同。两秒内可确认两次交换的 807 次 RR 访问中，BER 从 32.44% 降至 2.25%，配对下降 30.18 个百分点，站点重采样 95% 区间为 26.89–33.15。保留顺序得到 2.11%，贡献主要来自保留较小的方向比值。该结果支持这两种聚合的差异，尚不能确定真实方向边界优于所有等规模分段。[配对差值，E5 对 S-min](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/contrasts.csv)

### 换起点后，原来的读法失效

第 7 页 Fig. 6 和附录 I 的 237 对 RR 访问在两个起点、四个视角都能确认两次交换。客户端外层从 SYN 开始，215 对的 ToP 最小编码更低。对齐到应用请求开始，236 对更高。其余均为平局。按原零档规则，BER 从 4.64% 升至 54.43%。对齐后事后改用高档识别得到 0.63%，说明仍有信息可读。该阈值用了目标标签作诊断，不能并入在线性能。[配对效应](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-paired-order.csv) · [规则与排序](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/local-direction-rules.csv)

**本次复核还找到一项可直接回应样本选择疑问的结果。** 仅看客户端外层的五秒窗，从 SYN 开始有 496/497 次 ToP 确认，其中 495 次为零档、1 次为一档。应用窗 497/497 次均确认，全部至少二档。因此两窗都可见的 496 次 ToP 最小编码全部升高。Pure 两窗分别有 454 和 451 次可确认，零档各 21 次。这里报告外层单类分布，四视角配对效应仍用原来的 237 对。[各视角分母](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/view-support.csv) · [按 attributed、client_outer 和 lo 汇总](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-states/view-state-distribution.csv)

在另一组支持前缀比较的 495 对上，五秒前缀 BER 只从 1.82% 变为 1.72%。ECHO 则从 0.81% 变为 21.21%，应用对齐后的 210 次 ToP 漏判中有 209 次发生在早退，末端分数仍能完美排序。把这组结果紧接在 Fig. 6 后，读者能区分表示保留了什么、阈值是否适用，以及何时已经来不及改判。[五秒同对比较](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv)

### 逐次访问能解释提前判决的收益为何消退

以 497 对 RR 为固定分母，各预算独立回放。下表是默认 TorClue 相对同预算 TorClue-Global 的变化。两者未决数相同，平均正确覆盖率差等于新增正确数减去新增错误数，再除以 994。

| 预算 | 补回 ToP | 新增 Pure 误报 | 平均正确覆盖率差，百分点 | 配对 95% 区间 |
|---|---:|---:|---:|---:|
| 1 s | 27 | 4 | +2.31 | +1.20 至 +3.32 |
| 1.5 s | 143 | 9 | +13.48 | +11.47 至 +15.49 |
| 2 s | 78 | 15 | +6.34 | +4.21 至 +8.53 |
| 3 s | 14 | 19 | −0.50 | −2.31 至 +1.01 |
| 4 s | 0 | 20 | −2.01 | −3.92 至 −0.51 |
| 5 s | 1 | 21 | −2.01 | −4.02 至 −0.40 |
| 10 s | 0 | 21 | −2.11 | −4.11 至 −0.60 |

**再固定两秒时发生改判的那 93 次访问。** 在补回的 78 次 ToP 中，前缀单独判决到三秒已判对 72 次，四秒和五秒均判对全部 78 次。那 15 次 Pure 在三、四、五秒仍被前缀正确识别，提前判决持续误报。可见提前判决把一部分正确识别提前到了短时限内，也把原本能判对的部分 Pure 提前判错。三秒差值区间跨零，数据不能定位精确的临界时刻。

复核取[逐访问记录](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/joint-decisions.csv.gz)的 site、W4m-E、W4m、R1b-frozen。在 2,000 ms 选 local_state 为 positive 且 overall_prediction 为 0 的访问，按 visit_key 连接其余预算，核对 pair_key 和 label。各预算有相同的 994 个访问键。[各预算配对统计](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/contrasts.csv)

## 3. 关键问题

### C001 — 观察起点与 Tor 启动

第 4 页 §IV-B 交代了负载和代理，第 14–15 页附录 I 才交代交换与引导的先后。采集程序在 ToP 任务内启动 Tor，等引导完成后再发起请求。RR 请求启动记录相对外层 SYN 的中位数为 Pure −0.147 秒、ToP +2.951 秒。跨三个负载，五秒内能确认两次交换的 1,985 次 ToP 中，1,984 次确认早于引导完成。这能解释局部规则为何在新启动时有效。应用对齐后前缀仍强，也说明启动错位不能解释全部结果。建议将进程生命周期、两个时钟及该计数放回实验设置和主结果，明确常驻 Tor 上的新访问仍待独立检验。[采集顺序](../../code-results/code/data-processing/paper3_regional_capture.py#L519-L535) · [时钟分布](../../code-results/results/diagnostics/paper3-torclue-r1b-mechanism-20261203T082014Z/results/anchor-summary.csv) · [确认时点](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/application-timing-audit.json)

<details><summary>评审记录 C001</summary>

- 类型: clarification
- 严重程度: major
- 位置: §IV-B、附录 I
- 证据: RR 两类请求时钟相差约 3.10 秒（中位数之差）
- 反证复核: 应用对齐后，整体前缀仍可区分两类
- 判断: 启动时序尤其影响局部交换
- 维度: 正确性
- 解决或改判条件: 在实验设置说明进程与请求顺序
- 状态: unresolved

</details>

### C002 — 域名留出与独立验证

§IV-D 的域名折隔离和 §V-D 的语料内迁移说明准确。[研究记录](2026-12-04-torclue-complementary-evidence-finalization-report.md)同时表明这批访问参与过多轮方法设计。补一句交代规则如何确定、哪些选择发生在交叉验证之外。这里能评价固定设计在既有语料上的折外表现，独立新采集的泛化仍未验证。已知代理及访问连接归属须保留。安全方向稿件还应交代流量来源、涉及哪些参与方、数据处理与潜在误用，按实际采集事实写。

<details><summary>评审记录 C002</summary>

- 类型: clarification
- 严重程度: major
- 位置: §IV-D、§V-D
- 证据: 开发阶段多次使用该队列
- 反证复核: 训练、校准与测试已按域名分折
- 判断: 设计选择与每折拟合的范围需要分别说明
- 维度: 可复核性
- 解决或改判条件: 标明数据参与设计的范围和规则选择依据
- 状态: unresolved

</details>

### C003 — 早判的比较对象

Fig. 8 已画出默认外部方法，Table V 另列源侧 1% 校准，正文对默认策略的直接横比过弱。以下是两秒 RR 默认结果，P50 按各方法正确识别的 ToP 计算。

| 方法 | 召回率 | 实测 FPR | 平均正确覆盖率 | 正确 ToP P50 |
|---|---:|---:|---:|---:|
| TorClue-Global | 78.67% | 3.22% | 87.12% | 2.000 s |
| TorClue | 94.37% | 6.24% | 93.46% | 1.382 s |
| ECHO | 96.98% | 0/497 | 98.09% | 1.000 s |
| NestTor | 98.19% | 2.01% | 97.69% | 2.000 s |

两种 TorClue 规则共同判对 391 次 ToP，其中 378 次提前，节省中位数 0.639 秒。纳入另外 13 次未提前的共同正确访问，中位数为 0.635 秒。摘要原值正确，点明 378 次即可。0.156 ms 与 ECHO 的 0.477 ms 衡量单线程处理开销，无法推导观察等待时间更短。[内部方法](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/internal/metrics.csv) · [ECHO](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/echo/metrics.csv) · [NestTor](../../code-results/results/diagnostics/paper3-torclue-complementary-evidence-20261204T072942Z/external/metrics.csv)

<details><summary>评审记录 C003</summary>

- 类型: clarification
- 严重程度: major
- 位置: 摘要、Table IV–V、Fig. 8
- 证据: 默认 ECHO 的召回率、误报率、正确 ToP 判决中位数均更好
- 反证复核: 正文已给出严格校准结果和计算时间
- 判断: 提前收益的比较对象是同预算前缀
- 维度: 意义
- 解决或改判条件: 并列报告默认工作点和配对节省人群
- 状态: unresolved

</details>

### C004 — 实验与表格的对应关系

Table III 表题应指明使用 LightGBM。附录 B 提到树模型，但同批数据换成逻辑回归后，有序双码 BER 为 17.08%，最小码仍为 2.25%。这进一步突出了最小码的价值。§IV-C 提到固定 16 事件，后文未给对应结果，可在附录用 733 次共同可判访问交代其与有序双码的 BER 为 21.61% 和 1.26%。两种方法选取的事件不同。PL 还应说明最多取 10 个资源、最多 4 路并发，RR 说明持久会话和 2–5 秒请求间歇。PL 客户端按 netloc 匹配并接受 HTTP 和 HTTPS，文中 same-origin 比代码条件更严。[不同分类器](../../code-results/results/diagnostics/paper3-torclue-early-identification-20261204T032358Z/early-evaluation/metrics.csv) · [PL](../../code-results/code/data-processing/paper3_workload_client.py#L117-L137) · [RR](../../code-results/code/data-processing/paper3_interactive_workloads.py#L90-L119)

<details><summary>评审记录 C004</summary>

- 类型: confirmed_flaw
- 严重程度: minor
- 位置: §IV-B–C、Table III
- 证据: 固定事件对照缺结果，PL 资源筛选条件表述过严
- 反证复核: 附录 B 提到树模型，既有结果含两类分类器
- 判断: 有序编码结果依赖分类器
- 维度: 可复核性
- 解决或改判条件: 明确读出模型、客户端设置和固定事件结果
- 状态: unresolved

</details>

### C005 — 叙事与知识库对照

防御语气较轻，审计感集中于结果组织。引言三条贡献反复用 We characterize、We define、We measure，读者知道做了哪些工作，却要到第 7 页才看到最强发现。RQ1 从连接数、长度、填充讲到相对量恢复和八模型横评，读者需要连续切换问题。建议把式 (5) 的规模恢复并入附录 A，把 Table II 明细与附录 H 合并，正文保留后段 YaTC、NetMamba 反超的结论。附录 G 逐折列出迭代上限可留给复现材料。结论首尾两次限定研究场景，最后一次可用于解释早判误报为何持续。

| 知识库原文 | 最值得借鉴的安排 | 落到本稿 |
|---|---|---|
| [Xue 等，USENIX Security 2024](../../../Traffic_Papers/00-inbox/PDFs/2024-USENIX-Fingerprinting_Obfuscated_Proxy_Traffic_with_Encapsulated_TLS_Handshakes.pdf)，PDF 第 2–3 页，Fig. 1–2 | 先画观察者能看见的路径，再用协议层次定位新发现 | 首页就让读者看出两个相同外层起点为何对应不同活动 |
| [Xue 等，NDSS 2025](../../../Traffic_Papers/00-inbox/PDFs/2025-NDSS-The_Discriminative_Power_of_Cross-layer_RTTs_in_Fingerprinting_Proxy_Traffic.pdf)，第 1、3–4 页，Fig. 2–3 | 从会话终点差异推导可观测的时序差异 | 用两个时钟引出排序翻转，将日志证据与在线输入分开画 |
| [Deng 等，CCS 2024，Holmes](../../../Traffic_Papers/00-inbox/PDFs/2024-CCS-Robust_and_reliable_early-stage_website_fingerprinting_attacks_via_spatial-temporal_distribution_analysis.pdf)，第 1–2 页，Fig. 1 | 提前展示部分流量与完整流量的识别时差 | 将 Fig. 11 的单次回放提前，解释 Fig. 8 的各预算独立回放 |

<details><summary>评审记录 C005</summary>

- 类型: clarification
- 严重程度: minor
- 位置: 摘要、引言、§V-A
- 证据: 关键对照分散在 RQ1 和 RQ2
- 反证复核: 摘要已经提及翻转
- 判断: 工作清单削弱主要发现
- 维度: 清晰度
- 解决或改判条件: 围绕起点变化和分组控制展开
- 状态: unresolved

</details>

### C006 — 视觉层次与逐图建议

双栏实看，矢量字体、留白和整体配色合格。最需要调整的是读者先看见什么，以及一张图里不同标记的含义。

| 图与页码 | 判断与建议 |
|---|---|
| 1，第 1 页 | 适合手绘。现有两行方框缺观察点和共同时间参照。沿同一外层 SYN 对齐两条时间线，标出引导、应用请求与两秒截止。离线时间用虚线，注明示意或样本来源。 |
| 2，第 3 页 | 适合手绘。现图右侧先出现截止判决，早退失败再向上读。将确认和截止沿时间从左到右排列，用一条未提前判决的路径接到前缀。 |
| 3，第 3 页 | 适合保留真实例子手绘。现图等大的点只表达顺序。可给两个方向加字节均值，解释零档从何而来。保留首段跳过、第四段首事件确认并计入下一交换、第六段首事件只确认第二交换这三处语义。 |
| 4–5，第 6–7 页 | Fig. 4(a) 把 Mean、SD 标为单项替换，避免和 5 s、10 s 被读成同一横轴。Fig. 5 分别给起点变化与窗口后移加组标题，小柱的数字对齐方法。 |
| 6–7，第 7–8 页 | Fig. 6 是主图，值得扩为通栏。上排紫色表示 ToP，下排紫色表示应用起点，建议固定类别颜色，改用形状区分起点。Fig. 7(c) 在阈值旁直接标出 182/237 次 ToP 越线，避免用两组中位数暗示逐次变化。 |
| 8，第 9 页 | 首要改图。五条曲线挤在顶部，放大的 FPR 面板只剩两种方法，覆盖率面板还有局部曲线从边缘进入。保留全方法绝对比较，把下排换成相对前缀的召回、误报、正确覆盖率差及其配对区间。零线能直接说明收益何时消失。 |
| 9–10，第 10 页 | Fig. 9(b) 同一目标误报率下，五种承载三种持平、两种提高，配对点图更容易读。Fig. 10(a) 对数轴合适，(b) 行为状态和原生缓存属于不同对象，建议分组排列，避免被当成总内存比较。 |
| 11–13，第 13–14 页 | Fig. 11 最直接回答何时判出，应进入正文并保留 ECHO。Fig. 12 适合附录。Fig. 13 共用色标和不可行区域处理合理，可加强零频白色与极低频浅紫的区分。 |

<details><summary>评审记录 C006</summary>

- 类型: clarification
- 严重程度: minor
- 位置: Fig. 6、8、11
- 证据: Fig. 8 放大区不能显示全部方法
- 反证复核: 图注明示放大区域和独立回放
- 判断: 关键差值读数不便
- 维度: 清晰度
- 解决或改判条件: 保留绝对结果，增加同预算的配对差值
- 状态: unresolved

</details>

## 4. 评分概览与置信度

科学发现有辨识度，证据对既定采集场景有说服力。跨场景解释、首页叙事和默认方法的比较仍需实质修改。语言基本成熟，最关键的改动集中在科学信息的取舍。对时间、判决、样本数和图面判断把握较高。对真实常驻会话的表现不作推断。

本次检查了英文全文及附录、13 张原图与版面、采集和评估代码的相关部分、已存的统计及逐访问判决，样文取自本地知识库。未重新采集、训练或从原始流量复跑。以当前英文稿为准，中文 PDF 是旧构建。

## 5. 下一步

按 [C001] 和 [C002] 先交代数据如何生成与使用。按 [C003] 和 [C005] 将全文重心移到三个连续问题上。为何换起点会翻转，为什么池化会抹掉差异，提前行动在什么时限内值得。用 [C004] 提高可复核性，按 [C006] 先处理 Fig. 6、8、11。Fig. 1–3 交由作者手绘。本轮仅评审。
