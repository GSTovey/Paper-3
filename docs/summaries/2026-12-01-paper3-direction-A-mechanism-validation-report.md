# Paper#3 方向 A · 冻结候选的价值与 C1 机制验证

2026-12-01 · paper3-direction-a-mechanism-20261201T084155Z

**现有证据适合以行为证据的条件依赖性为论文主贡献，冻结表示作为轻量缓解方案。** 只用起始窗训练时，它改善了线性排序，且在本次固定源工作点上比 LightGBM 保留了部分识别能力。同信息 LightGBM 的排序表现相近，单条推理更快。C1 证实了实际配置变化也可以反转一种行为的判别方向，四项配置对照的原 13 维基准均已达到观测上限。[冻结方案](../ideas/2026-12-01-paper3-direction-A-mechanism-validation-plan.md) · [运行收据](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/receipt.json)

## 1. 强基线、E 窗条件和推理开销

冻结表示 $\Phi(x)=[\phi_{13}(x),\mathbf m(x),p^t(x),p^\ell(x)]$ 共有 27 列，采用上轮的 2×2 分箱和普通条件交互。以下结果使用同一批折外分数。每格为 **AUROC / 配对排序率 / BER**，单位为 %。三窗联合按承载和观测时段等权。[强基线指标](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/strong-baselines.csv)

| 表示与读出 | E→M | E→L | 三窗联合 |
| --- | --- | --- | --- |
| 原 13 维 · 普通条件交互 | 68.37 / 77.17 / 38.86 | 80.78 / 85.20 / 28.74 | 99.33 / 99.82 / 1.87 |
| 原 13 维与可用性 · 普通条件交互 | 74.17 / 82.04 / 36.86 | 83.90 / 87.70 / 24.89 | 99.16 / 99.69 / 1.95 |
| 冻结候选 · 普通条件交互 | **85.04 / 87.93 / 40.31** | **89.12 / 89.84 / 20.48** | 99.08 / 99.56 / 1.89 |
| 原 13 维 · LightGBM | 80.72 / 80.58 / 50.00 | 87.73 / 87.02 / 50.00 | 99.63 / 99.74 / 1.24 |
| 原 13 维与可用性 · LightGBM | 84.94 / 84.60 / 50.00 | 88.90 / 88.20 / 50.00 | 99.63 / 99.74 / 1.24 |
| 冻结候选表示 · LightGBM | 85.22 / 85.12 / 50.00 | 88.65 / 87.93 / 50.00 | 99.62 / 99.74 / 1.33 |

- **阶段迁移排序。** 候选相对原 13 维 LightGBM 的 E→M AUROC 增加 4.32［1.12，7.89］个百分点。给 LightGBM 加入可用性后，中、后窗差值缩至 +0.10［−2.41，3.11］和 +0.22［−2.23，2.78］。给两种读出提供完整候选表示，差值为 −0.18［−2.88，2.88］和 +0.47［−1.99，3.00］。线性模型内 G1 的收益明确，跨模型的排序优势尚未建立。
- **固定工作点。** 三种 LightGBM 在 E 训练后都将 M/L 判为 Pure，尽管仍有较强排序。候选保留了部分 ToP 判定，M/L 的 BER 分别比这些树基线低 9.69 和 29.52 个百分点。中窗仅加可用性的线性读出 BER 为 36.86%，是这些读出中最低的。当前比较的工作点是训练后的零 logit。
- **覆盖全部阶段。** 三窗联合的原 13 维 LightGBM 达到 99.63% AUROC、1.24% BER。候选的 AUROC 低 0.55［0.19，0.91］个百分点。完整访问同样接近饱和。[同折差值](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/strong-baseline-differences.csv) · [预测为 ToP 的比例](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/strong-baselines.csv)

**E 窗评分契约。** 五折的训练时段输入均只有 0 秒，训练侧编码因此生成零个时段列。虽然评价包含 0、30 和 50 秒，实际条件向量始终只有 TCP、UDP 两列。候选的 logit 是共享截距与共享斜率，加上可见传输类型对应的截距与斜率偏差。M/L 的变化来自同一评分规则所见的特征变化。相同训练配置在 Linux 复现了被计时模型的原折外分数。[条件输入核查](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/E-observation-and-timing.json) · [读出实现](../../code-results/code/main-model/paper3_direction_a_readout.py)

单核 Intel Xeon Gold 6330 上，测量从内存中的数值特征和条件矩阵到 logit 的实际 Python 路径。每项取五折各自中位数的中位数，包括标准化、掩码和现有预测接口。候选接口同时计算加性分量。时延单位为 µs。[逐折计时及 P95](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/inference-timing.csv)

| E-only 读出 | 模型结构量 | 1 条调用 | 64 条调用 | 64 条折合每条 |
| --- | --- | ---: | ---: | ---: |
| 冻结候选 · 普通条件交互 | 84 个拟合系数，54 个标准化量 | 98.97 | 131.70 | 2.06 |
| 原 13 维 · LightGBM | 160 棵树，478–525 叶 | 53.84 | 178.23 | 2.78 |
| 原 13 维与可用性 · LightGBM | 160 棵树，478–521 叶 | 54.54 | 176.11 | 2.75 |
| 冻结候选表示 · LightGBM | 160 棵树，479–528 叶 | 54.21 | 184.96 | 2.89 |

候选的批量数值评分开销低于三种树读出，单条调用则更高。抓包解析与特征生成另有开销，当前时延结论限于上述路径。

## 2. C1 配置干预

正式验收的 4,317 次访问全部有四个视角的登记和文件，重算的 client_outer 摘要逐条匹配。每次均有有效的双向目标外层载荷。2,157 个同臂双侧类别对进入配对拟合，另有 3 次为单侧访问。40 个计划站点对应 38 个实际注册域，114 次芝加哥接续录制按原物理身份归属。2,159 次 AnyTLS 访问均按已验收的连接角色排除了预热连接。C1 使用新启 W1，观察跨度为目标连接首末帧，ToP 的目标连接整段包含启动活动。匹配块按地区、计划站点、实际注册域、轮次及接续来源复核。各比较中，匹配块内四次访问的起始时间跨度中位量约为 77–149 秒。[C1 数据覆盖](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/coverage.json) · [单侧排除记录](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/exclusions.jsonl.gz)

### 行为响应

胜率为同一配置内 ToP 行为值大于 Pure 的比例加半数同分。差值在同一配置块上计算。上行相对短载荷占比统计低于该次访问上行有效载荷均长的事件比例，用于描述外层载荷的相对长度分布。[诊断响应全表](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/c1-behavior-responses.csv)

| 干预 | 匹配块 | 代表行为的 ToP 配对胜率，基准 → 干预 | 变化，百分点 |
| --- | ---: | --- | --- |
| AnyTLS 关闭写入填充 | 360 | 上行相对短载荷占比 97.22% → 24.44% | −72.78［−79.17，−66.39］ |
| AnyTLS 调整填充长度 | 359 | 上行相对短载荷占比 97.21% → 87.60% | −9.61［−13.45，−6.11］ |
| Hy2 Salamander，保留 BBR | 359 | 下行前半段事件占比 70.75% → 76.04% | +5.29［0.73，10.59］ |
| Hy2 Brutal 与 10 Mbps | 359 | 下行前半段事件占比 70.75% → 73.82% | +3.06［−2.53，8.80］ |

关闭 AnyTLS 填充后有 **263/360** 个块由 ToP 严格较高变为 Pure 严格较高，三地区各自也出现方向反转。两类的上行相对短载荷占比均提高，Pure 平均提高 25.52 个百分点，ToP 提高 5.04 个百分点。相对长度证据的反转因此有匹配的配置级对照。AnyTLS 的证据来自专项干预，核心承载按已冻结的六种配置定义。

所有基准与干预臂的上行字节数都是 ToP 较大，四项比较的配对胜率均为 100%。在 AnyTLS 中，G2 上行残差范数的配对胜率随关闭／调整填充分别变化 +14.44／+20.89 个百分点。各臂的 G1 与 G2 上行有充足支持，G3 上行数值在四项比较均缺少两类、两臂同时可用的完整块。可用性及下行分量有独立结果列。Hy2 Brutal 对照的作用单位是拥塞控制与带宽的联合配置。[配置登记](../ideas/history/2026-12-01-paper3-carrier-scope-reassessment.md#4-c1-六个干预臂) · [全分量响应](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/c1-behavior-responses.csv)

### 固定源规则

每项配置对照的基准臂均在其他站点拟合，在相同的留出块评价基准与干预，另有同配置重拟合参照。每个源臂的训练条件只有一种传输类型和全程 W1，实际条件矩阵为零列，候选在此使用共享读出。

四项固定源迁移中，五个实际读出全部达到 **AUROC 100%、配对排序 100%、BER 0%**，共 20 个方法和配置测试单元。同配置目标参照也达到这个表观结果。原 13 维逻辑读出已在这一观察设定达到上限，候选的附加识别收益因而缺少可辨空间。各臂 ToP 的中位目标跨度为 10.10–10.48 秒，Pure 为 2.18–2.97 秒。C1 为真实配置变化下的全程观察，A1 为固定等长窗下的训练阶段覆盖问题。[配置迁移指标](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/c1-metrics.csv) · [固定源与同配置参照](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/c1-differences.csv)

## 3. 论文贡献与证据结构

**主线采用「复杂承载下 ToP 行为证据的条件依赖性及其有效利用」。** 引言并列呈现负载反转与 C1 配置反转，用保持判别力的基本计量解释全程高性能与局部行为反向如何共存。技术部分随后回答训练阶段覆盖有限时可用什么信息补充已有表示。

| 研究问题 | 论证顺序 |
| --- | --- |
| **RQ1 行为证据如何随通信条件改变？** | 先用 W2/W4m 同承载连接数的反转建立现象，再用四视角解释 TCP 连接来源及 Hy2 多目标转发如何集中于单一可见会话。C1 的 AnyTLS 配置比较补上同一任务、站点与轮次下的相对长度反转。A1 的阶段内可分性和跨阶段规则损失提供另一项证据。[连接组成核查](history/2026-12-01-paper3-connection-composition-review.md) · [A1 阶段记录](history/2026-12-01-paper3-A1-stage-dependence-report.md) |
| **RQ2 如何表达和利用具有条件依赖性的证据？** | 定义由原 13 维、方向可用性、归一化边际和可获得条件的交互构成的表示。支持位匹配的消融给出 G1 在起始窗监督下的线性排序增益，读出审计复核传输项与计算开销。技术贡献定位为特定条件下的轻量缓解方案。G2、G3 和原收缩形式用作诊断和参照。[增强原型结果](2026-12-01-paper3-direction-A-prototype-refinement-report.md) |
| **RQ3 表示及证据在哪些条件下有效？** | 结合完整访问、起始窗训练、三窗联合及 C1 固定跨配置对照，区分排序与固定工作点。强树读出缩小了排序差距，C1 的全程上限限制了增强收益的判断，中窗 BER 与单条计时进一步界定方法作用。[强基线](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/strong-baselines.csv) · [C1 配置差值](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/c1-differences.csv) |

当前能支撑论文整体贡献的是**行为证据的反转及来源、在限定监督下利用边际证据的设计、以及在真实配置和不同观测口径上复核有效范围的实证体系**。候选的比较优势限于本次测得的工作点与评分规模。条件覆盖和同信息基线应与模型结果一并写入贡献陈述。

## 4. 独立终评资格

| 来源 | 审计状态及当前作用 |
| --- | --- |
| W2/W4m 与 A1 | 已用于发现、表示选择及读出开发，站点折外结果属于开发证据。 |
| C1 | 4,317 个验收身份逐一命中历史 WS1 记录，本轮配置留出与站点留出属于干预开发评价。[WS1 原协议](history/2026-11-12-paper3-ws1-handoff.md) |
| C6、S0/S1 | 11 月 25 日由 G2-A4 冻结后开封并评分，保留历史评价用途。[开封交接](history/2026-11-25-paper3-g2-a4-execution-handoff.md) |
| C4 | 212 个会话已按旧协议评价，另 261 个涉及保护站点。其独立身份及与 A1 一致的观察口径尚待核实。[C4 历史用法](history/2026-11-24-paper3-g1-g4-execution-handoff.md) |
| 跨地区参考与 dataset_2610 | 前者有三地 1,440 次参考访问，有历史对照用途。后者是正式重抓库，其适合本题的同承载、同条件 ToP/Pure 类别对及实际使用谱系仍需核实。[历史数据用途](history/2026-11-11-paper3-capture-data-handoff.md) · [既有来源审计](../ideas/2026-12-01-paper3-evidence-validity-literature-review.md#6-独立验证来源) |

尚未核实可用的独立实采终评队列。资格核查以访问、物理采集、会话、站点及历史用途为单位，要求与开发证据隔离，且原数据支持相同任务标签及相应观察口径。确认来源后，应先绑定冻结表示、条件入口、强基线、源工作点和评价分母，再评价。当前实证范围为授权开发数据和历史记录。

## 5. 运行与复核

Linux 于北京时间 16:41:58–16:44:22 完成 C1 提取，16:47:54–16:48:06 完成旧分数核对、计时和 C1 评价。C1 共 150 个折内拟合、35,950 条折外分数。20 个 E-only 复现拟合用于计时。从已归档的折外分数核对 444 个强基线记录及 370 个跨读出差值的点值。用 C1 逐样本分数独立复算 240 个评分单元和 224 个配置／方法差值，并从冻结特征台账独立复核四项干预的主行为胜率。源码、冻结配置和产物摘要一致。[C1 折外分数](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/c1-predictions.jsonl.gz) · [拟合布局](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/c1-fit-layout.csv) · [运行收据](../../code-results/results/main-experiments/paper3-direction-a-mechanism-20261201T084155Z/receipt.json)
