# TorClue · 强标识受限的行为表示学习

2026-12-03 · paper3-torclue-identifier-restricted-20261203T073010Z

**三种负载的 5 秒起始窗存在一个可复现的受限候选。** 单独使用八档双向算术均长比，三个负载的全部 15 个源折学到了同一条决策规则。三负载六个有向迁移的平均 BER 为 1.18%，最差为 2.02%。稀疏中后段的可分性明显减弱，固定双片段组织也没有建立稳定增量。本轮保留单坐标起始窗候选，方法结论限于已检验的任务条件。[研究计划](../../ideas/history/2026-12-03-torclue-identifier-restricted-representation-plan.md) · [候选复算](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/candidate/rule-by-source-fold.csv)

## 0 · 整组输入约束

预处理在已验证的外层流量中按原窗口规则去重。实体、连接键、负载、承载、站点、阶段、绝对字节与事件规模、绝对长度和时间都留在预处理或评估端。学习器的输入只有下面的受限数值。八档编码为 $Q(x)=\min(7,\lfloor 8x\rfloor)$，它为同一变换范围预定义等宽区间。分类器的条件矩阵为零列。精确比例、历史原始表示和支持位各自有单独的诊断入口。[表示实现](../../../code-results/code/main-model/paper3_torclue_restricted_features.py) · [拟合与评分代码](../../../code-results/code/evaluation/paper3_torclue_restricted_evaluate.py)

| 候选 | 学习输入 | 最低支持 |
| --- | --- | --- |
| R1a | 上行字节占比 $Q(B_\uparrow/(B_\uparrow+B_\downarrow))$ | 两方向都有事件 |
| R1b | 双向均长份额 $Q(\bar\ell_\uparrow/(\bar\ell_\uparrow+\bar\ell_\downarrow))$ | 两方向都有事件 |
| R2 | 各方向最大最小长度的相对差 $Q((\ell_{\max}-\ell_{\min})/(\ell_{\max}+\ell_{\min}))$ | 各方向至少两个事件 |
| R3 | 异向与同向相邻事件的正间隔中位数对比 $Q(m_{\mathrm{switch}}/(m_{\mathrm{switch}}+m_{\mathrm{same}}))$ | 两类正间隔都存在 |
| R4 | R1b、R2、R3 共四维 | 四项均可计算 |

充分支持的输入使用固定长度向量。缺失时由评分器返回不可评分状态，完整分母保留这一状态，主分类头仅处理有效值。S 单独读取双向可见、分方向是否至少两个事件以及时间关系可用等支持位。配对后两侧方向计数相同的格子进一步控制了可见规模。合计重放 59,387 个观察，并在 658 个实采窗检查连接重编号、载荷共同乘以 $3/4$、保持事件集合的时间同乘和时间平移。空窗、单方向、单事件、并列时间和零载荷也单独检查。尺度不变性对应这组规定变换，外层分段或方向不对称封装可改变结果。[W4m 提取回执](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/data-W4m/receipt.json) · [W1](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/data-W1/receipt.json) · [W2](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/data-W2/receipt.json) · [C1](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/data-C1/receipt.json)

### 联合恢复

令 $p_B=B_\uparrow/(B_\uparrow+B_\downarrow)$，$p_L=\bar\ell_\uparrow/(\bar\ell_\uparrow+\bar\ell_\downarrow)$。则

$$
\operatorname{logit}(p_B)-\operatorname{logit}(p_L)=\log\frac{N_\uparrow}{N_\downarrow}.
$$

精确 R1c 在实采窗复算的最大绝对误差为 $8.9\times10^{-16}$。量化的 R1c 仍暴露事件数比的区间。单凭两个档位，W1/W2 5 秒 E 中有 24.38%/26.45% 的可评分窗就能确定严格偏向哪个方向。三负载共有承载 E 窗的浅树站点折外恢复中，八档 R1c 对方向事件数对数比的 $R^2$ 为 0.858，Pure 和 ToP 类内仍为 0.767 和 0.522。对总字节和事件总数的对数尺度 $R^2$ 分别为 0.550 和 0.505。R1c 因此保持诊断身份。R4 的联合输入采用均长比、两项方向内极值对比和间隔对比。[解析与区间检查](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/probe/joint-recovery.csv) · [站点折外恢复](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/probe/auxiliary-recovery.csv)

R1b 的单坐标在每个方向内整体复制该方向的事件时保持不变，方向计数比可以随复制次数改变。共同乘性缩放也能任意改变绝对均长而保持 R1b。统计恢复仍需单独检验。下表在同一 3,724 个 E 窗上进行，连续量为对数尺度 $R^2$，域变量和连接数为平衡准确率。由单坐标估计上行绝对均长的混合样本 $R^2$ 为 0.924，Pure/ToP 内分别降到 0.060/0.034，下行则由 0.746 降到 0.084/0.042。混合样本高可预测性包含很强的类别间成分，类内仍有统计关联。R4 尤其增加了承载和负载回推能力，需按条件解释其收益。[辅助预测完整表](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/probe/auxiliary-recovery.csv)

| 辅助目标 | 常数 | R1b | R1c 八档 | R4 | 原 27 维 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 上行绝对均长 | 0.000 | 0.924 | 0.928 | 0.924 | 0.981 |
| 下行绝对均长 | −0.001 | 0.746 | 0.878 | 0.749 | 0.958 |
| 总字节量 | −0.001 | 0.090 | 0.550 | 0.140 | 0.945 |
| 事件总数 | −0.001 | 0.173 | 0.505 | 0.269 | 0.915 |
| 方向事件数对数比 | −0.001 | 0.467 | 0.858 | 0.471 | 0.896 |
| 连接数三档 | 33.33% | 55.54% | 54.92% | 58.35% | 99.99% |
| 代理承载 | 23.31% | 27.50% | 28.72% | 39.12% | 56.01% |
| 负载 | 33.33% | 33.99% | 43.70% | 44.00% | 62.87% |

## 1 · 单窗判别与可见性

W4m 五承载仍按原 100 站五折。每折 60 站拟合、20 站源验证选点、20 站测试。源 V3 中每个纳入的访问权重总和为 1。表中每格为 **覆盖 / AUROC / BER**（%），有弃权时 AUROC、BER 仅对应可评分样本。完整窗、同条件和跨条件的 Macro-F1、召回、FPR、配对排序率、逐类覆盖和全分母 BER 边界均保留在表中。5 秒 L 保留 993 窗，M/L 双单连接为 102/95 个真实对。[各窗口及支持分母](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/observation/metrics.csv)

| 输入 | 5 秒 E 全部 | 5 秒 M 双单连接 | 5 秒 L 双单连接 |
| --- | ---: | ---: | ---: |
| U0 · 历史 D1 | 100.00 / 99.99 / 0.40 | 100.00 / 99.63 / 6.37 | 100.00 / 98.63 / 9.47 |
| U1 · 历史 F3 | 100.00 / 99.97 / 1.01 | 100.00 / 99.77 / 1.47 | 100.00 / 97.57 / 2.63 |
| U2 · 历史 C0 | 100.00 / 99.62 / 0.40 | 100.00 / 50.00 / 50.00 | 100.00 / 50.00 / 50.00 |
| U3 · 历史 P2 | 100.00 / 99.93 / 0.60 | 100.00 / 87.05 / 32.84 | 100.00 / 89.87 / 26.32 |
| R1a | 100.00 / 98.67 / 2.11 | 98.04 / 56.99 / 44.03 | 97.89 / 53.84 / 46.77 |
| R1b | 100.00 / 98.26 / 1.81 | 98.04 / 68.51 / 30.60 | 97.89 / 69.22 / 33.87 |
| R2 | 100.00 / 68.63 / 39.84 | 32.84 / 65.52 / 55.78 | 36.32 / 62.86 / 51.41 |
| R3 | 100.00 / 54.23 / 45.77 | 60.78 / 51.23 / 49.57 | 64.74 / 44.23 / 55.35 |
| R4 | 100.00 / 99.20 / 2.01 | 24.51 / 62.65 / 49.05 | 25.79 / 70.72 / 41.48 |
| S · 只用支持状态 | 100.00 / 50.00 / 50.00 | 100.00 / 65.55 / 34.31 | 100.00 / 62.14 / 41.05 |

稀疏观察有两层困难。第一层是条件覆盖。全体 5 秒 M 中 R4 仅覆盖 79/497 个 Pure、297/497 个 ToP，L 则是 82/497 和 273/496。对应全分母 BER 边界为 11.37%–73.54% 和 10.98%–75.21%，区间由缺失决策产生。第二层是条件内行为变弱。两侧上、下行事件数分别完全一致时，双单连接 M/L 只剩 24/13 个真实对，R1b 的 BER 为 45.83%/46.15%，量化均长比的配对胜率降至 64.58%/57.69%，同档对占 62.50%/69.23%。S 在全部 M/L 的 AUROC 分别为 76.48% 和 75.07%，支持状态本身已有可观的类别关联。S 的可分性与 R4 的覆盖差异，一同解释了为何缺失编码会污染受限表示比较。[按方向事件数控制的统计](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/probe/representation-direction.csv) · [原分母及弃权](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/observation/metrics.csv)

在 R4 可观测的相同训练和目标支持上，双单连接 M/L 的 R1b 匹配参照 BER 为 31.30%/29.36%，R4 为 49.05%/41.48%。R2 的无量纲极值对比在起始窗粗量化后大量打平，R3 在几种启动场景的方向和数值不一致。这解释了单独增加形态与时间坐标的局限。[同支持比较和差值](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/observation/contrasts.csv)

## 2 · 跨条件验证

### 三负载 5 秒起始窗

共有承载为 SS、Trojan、VMess、VLESS。W1 评分 2,465/2,466 窗，唯一不具备 R1b 支持的窗是 Pure。W2 和 W4m 分别评分全部 465 和 794 窗。表内为固定源工作点的 BER（%）。精确和八档均长比使用同一种 L2 LR 与同一支持，历史 F3/P2 保留原输入口径。[迁移矩阵](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/load/metrics.csv) · [精确和八档的配对对照](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/candidate/candidate-contrasts.csv)

| 源 → 目标 | 八档 R1b | 精确均长比 | 历史 F3 | 历史 P2 |
| --- | ---: | ---: | ---: | ---: |
| W1 → W1 | 0.44 | 1.36 | 0.25 | 0.24 |
| W1 → W2 | 1.08 | 1.73 | 0.43 | 0.21 |
| W1 → W4m | 2.02 | 6.42 | 0.76 | 0.76 |
| W2 → W1 | 0.44 | 1.28 | 0.49 | 0.32 |
| W2 → W2 | 1.08 | 1.95 | 0.65 | 0.42 |
| W2 → W4m | 2.02 | 6.05 | 1.01 | 1.13 |
| W4m → W1 | 0.44 | 0.95 | 38.05 | 1.44 |
| W4m → W2 | 1.08 | 3.18 | 33.32 | 2.54 |
| W4m → W4m | 2.02 | 1.51 | 2.27 | 0.50 |
| 六个有向迁移的平均 / 最差 | **1.18 / 2.02** | 3.27 / 6.42 | 12.34 / 38.05 | 1.07 / 2.54 |

R1b 的 LR 和树在九格的 BER 相同。全部 15 个源折的 LR 决策为 00011111，等价于可观测时比较 $p_L\ge 3/8$，也即 $\bar\ell_\uparrow/\bar\ell_\downarrow\ge 0.6$。按这个映射重放了 11,172 条有效决定，逐条一致。八档 R1b 的六个迁移 AUROC 为 98.05%–99.59%，精确比值为 99.94%–99.97%，精度压缩改变的主要是源工作点的迁移。相对精确比值，W1/W2→W4m 的 BER 分别降低 4.41［2.77，6.25］和 4.03［2.40，5.79］个百分点。W4m→W1/W2 在完整 5 秒预算的 1,473/416 窗上 BER 为 0.83%/1.26%。R1a 的平均/最差迁移 BER 为 8.17%/22.04%，R4 为 1.95%/4.80%。历史 P2 的平均 BER 点估计略低，单坐标 R1b 的最差格更低，二者输入契约不同。[规则逐折重放](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/candidate/rule-by-source-fold.csv) · [工作点与精度控制](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/candidate/candidate-metrics.csv)

### 留一承载及真实配置

W4m 留一承载时同时隔离测试站点。R1b 的 5 秒双单连接 M/L BER 分别为 26.59%–34.92%、25.00%–41.67%。R4 双单连接覆盖通常只有约 20%–33%，其中 Trojan 的 M 窗 R4 评分只有一个类别，BER 空缺。对同一承载的全分母指标还应结合逐类别覆盖判断。[承载留出指标](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/carrier/metrics.csv)

C1 使用原默认臂的独立源折、匹配真实块，以及代理目标连接全程。AnyTLS 两项干预各自使用 360 和 359 个块，Hy2 各为 359 个块。下表为 BER（%），R1b 为固定参数树的源参照→干预，R4 同口径。历史 F3 仅列干预端作对照，R1b LR 的干预决定与 R1b 树相同。[真实配置指标](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/C1/metrics.csv) · [配置下的配对方向](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/probe/configuration-direction.csv)

| 干预 | R1b BER，默认 → 干预 | R4 BER，默认 → 干预 | 历史 F3 干预 BER |
| --- | ---: | ---: | ---: |
| AnyTLS 关闭填充 | 9.86 → 5.56 | 10.69 → 5.56 | 7.22 |
| AnyTLS 调整填充长度 | 9.89 → 16.85 | 10.72 → 16.85 | 8.50 |
| Hy2 Salamander，保留 BBR | 22.70 → 22.14 | 17.55 → 19.08 | 19.08 |
| Hy2 Brutal + 10 Mbps | 22.70 → 22.14 | 17.55 → 17.41 | 14.07 |

AnyTLS 的精确均长比胜率四格皆为 100%，八档胜率从 90.14% 升至 99.31%（关闭填充），从 90.11% 降至 83.29%（改变填充长度）。本轮的方向内极值比例 R2 在这些配置的胜率为 50%，其粗档在全程观察中缺少区分力。上一轮发生反转的量是方向内低于均长的事件比例，属于另一项组成统计。Hy2 的 C1 测量为 UDP 数据报有效载荷，Brutal 臂同时改变拥塞控制和带宽。W1 全程 C1 与 5 秒 E 以及稀疏 M/L 分别支持不同层次的结论。[上一轮配置基准](2026-12-03-torclue-behavioral-evidence-stability-report.md#真实代理配置) · [C1 匹配方向](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/probe/configuration-direction.csv)

### 数值敏感性

对 W4m 5 秒 M/L 的同一批双单连接事件重算派生坐标，再用冻结模型评分。表内为固定工作点 BER（%），R1b 基准和变换采用均有支持的 200/186 窗，F3 沿用上一轮 204/190 窗作参考。0.75 倍取整时，R1b 的这两个子集决策与基准相同。量化和加性偏移仍能改变结果，受限表示的好处体现在数值扰动后的稳定程度与精确绝对长度不同。[冻结敏感性](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/observation/metrics.csv) · [F3 历史敏感性](2026-12-03-torclue-behavioral-evidence-stability-report.md#4-绝对长度与相对关系)

| 人工变化 | R1b M / L | F3 M / L |
| --- | ---: | ---: |
| 原始 | 30.60 / 33.87 | 1.47 / 2.63 |
| 加 32 B | 32.54 / 34.95 | 9.80 / 6.84 |
| 32 B 量化 | 35.11 / 36.02 | 34.31 / 37.37 |
| 128 B 量化 | 32.70 / 37.10 | 39.22 / 37.89 |
| 0.75 倍缩放并取整 | 30.60 / 33.87 | 49.02 / 46.84 |

## 3 · 观察范围与局部组织

### 扩大观察范围

同起点 2/5/6/8/10 秒窗在 M/L 分别有 656/646 个原本均可评分的访问。对 R1b 而言，在五个预算都具备双向支持的访问为 471/427。冻结工作点下，从 5 到 10 秒 BER 在 M 为 29.56% → 29.16%，差 −0.40［−2.63，1.61］个百分点。在 L 为 26.78% → 21.54%，差 −5.25［−9.15，−1.31］个百分点。保持相同访问和支持后，未重现上一轮 F3 的 L 窗失效。R4 的原公共分母覆盖随预算增加而上升，始终能评分的小子集只有 60/62 次访问，扩大时间范围的改善主要表现在可评分人口的变化。[跨预算同访问指标](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/nested/nested-metrics.csv) · [同访问差值](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/nested/nested-contrasts.csv)

### 先受限，后组织

先将两个固定半窗各编码为一个 R1b 档位，再比较 L3 的两槽拼接和 L4 的档位平均与绝对差。L4 的两坐标可以恢复两个档位的无序对，它表达的是固定顺序是否重要。L0 是整体 10 秒，L1、L2 是前、后固定 5 秒。五种控制共享**完全相同的两槽可用 E 10 秒源父窗**。每个片段的原始字段和支持标记均在模型之前处理。L3/L4 有槽不足时弃权，表内所有方法都用同一批原本能评分且两槽可用的目标，数值为 BER（%）。[局部证据评分与覆盖](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/local/metrics.csv) · [共同父窗差值](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/local/contrasts.csv)

| W4m 10 秒父窗 | 共同窗 | L0 整窗 | L1 前半 | L2 后半 | L3 拼接 | L4 池化 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| E | 983 | 3.29 | 1.85 | 17.26 | 2.85 | 2.65 |
| M | 969 | 27.64 | 28.78 | 28.26 | 31.78 | 34.06 |
| L | 968 | 22.42 | 27.57 | 20.46 | 26.04 | 24.81 |

单个固定局部窗确实能保留一些整窗边界弱化的行为。L1 在 E 比 L0 的 BER 低 1.44［0.31，2.87］个百分点，L2 在 L 低 1.96［0.11，3.88］个百分点。两端对应不同窗口位置，未建立统一的局部选择规律。L3 相对 L0 在 M 和 L 的 BER 分别高 4.14［2.19，6.17］和 3.62［1.29，6.03］个百分点。L4 在 L 的排序有增量，AUROC 高 3.60［0.87，6.30］个百分点，固定 BER 差为 +2.39［−0.20，4.87］个百分点。全 V3 单窗控制与 L0 在相同目标窗的 BER 一致，L 的排序仍有差异。故保留单窗和固定片段对照，未将训练视图或分数排序变化认定为局部组织的稳定技术收益。[成对聚类区间](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/local/contrasts.csv)

10 秒 E 的跨负载结果还受到两槽支持限制。W4m→W1 只有 673/1,797 窗能让 L3/L4 评分，其中 Pure 12/1,133、ToP 661/664。W4m→W2 同口径为 278/401 窗，其中 Pure 54/177、ToP 224/224。在共同窗上，W4m→W1 的 L0/L3/L4 为 4.92%/9.23%/12.56% BER，W4m→W2 为 3.57%/4.75%/6.70%。W1 作为源时有一折的源验证缺少两槽均可用的 Pure，五个局部模型在该折没有拟合。由于这一覆盖限制及工作点表现，双片段组织没有建立跨负载增量。[两槽覆盖](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/local/metrics.csv) · [逐折源支持](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/local/source-fits.csv)

## 4 · 方法判断

**保留八档单均长比作为起始窗的轻量候选。** 各源折重现的规则只用一个合法坐标，在三负载 5 秒 E 的开发对照中改善了最差迁移工作点。它在目标观测起点可核验时有直接的技术价值。数值读出计时在同一 Linux 环境下，15 折的单窗中位数之中位数为 29.7 µs，64 窗批量为 52.8 µs。计时范围为已编码矩阵上的 LR 分数调用，采集、去重及编码开销须按实际推理管线另测。[候选数值计时](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/candidate/numeric-readout-timing.csv)

本轮的科学增量有三项。量化的联合比例仍能暴露可预测的方向事件规模。覆盖差异可以在中后段独立形成强类别信息。按上述两点约束之后，低维双向关系仍能支持起始窗迁移，而基于同一受限材料的固定双片段方法未建立稳健增量。候选的适用范围为现有开发队列的已知起点；AnyTLS 填充长度变化、W4m 稀疏中后段以及缺少同任务共同支持的跨负载验证仍限制普适方法结论。现有证据足以支持一项条件化行为表示结果。以跨阶段通用模型为主贡献的论证仍缺独立支持，下一阶段以起始窗的独立复核、条件外覆盖和源工作点稳定性为判据。

## 5 · 复现

权威运行位于 Linux 的 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-torclue-identifier-restricted-20261203T073010Z/`。各阶段保留源训练及校验窗口摘要、阈值、模型与逐窗分数。冻结标签从原已验收账本按样本、站点、折、承载和捕获哈希绑定。新表示本身的重放账本与标签来源分别保留。核对了 42 项远端文件哈希、715 个受限主读出的输入布局和 647,045 条有限决定的支持及阈值一致性。研究结论来自开发隔离验证。[复现清单](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/reproduction.json) · [数值结果与回执](../../../code-results/results/diagnostics/paper3-torclue-identifier-restricted-20261203T073010Z/) · [事件重放](../../../code-results/code/data-processing/paper3_torclue_restricted_data.py) · [信息恢复和时长诊断](../../../code-results/code/evaluation/paper3_torclue_restricted_diagnostics.py) · [候选规则复算](../../../code-results/code/evaluation/paper3_torclue_restricted_candidate_check.py)
