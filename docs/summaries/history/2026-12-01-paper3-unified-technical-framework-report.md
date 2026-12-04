# Paper#3 · 统一技术框架执行报告

2026-12-01 · paper3-unified-framework-20261201T113020Z

已完成条件化行为证据矩阵、冻结编码器与跨条件模型库。三套产物共享外层观测口径、类别对身份和数据谱系。当前结果支持把**条件依赖的行为证据建模、低容量增强及同协议的迁移验证**作为相互关联的贡献。源侧工作点实验进一步表明，起始窗监督不足与固定规则失效仍是可测边界。[技术框架与冻结协议](../../ideas/history/2026-12-01-paper3-unified-technical-framework.md) · [Linux 收据](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/receipt.json)

## 1. RQ1 · 条件化行为证据矩阵

证据库有 **43 个实际条件和 39 个行为量**。1,677 个登记单元中，1,494 个有有效类别对，183 个保留未取得该指标的状态。1,521 个条件和特征对照中，1,187 个具有共同支持。筛查输出 251 条经验反转，其中 115 条的两侧区间分别支持相反方向。条件和互补边际之间共享观测，回溯解释按来源及配对支持进行。[条件目录](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/evidence-index.json) · [证据矩阵](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/evidence-matrix.csv) · [条件差值与反转](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/evidence-comparisons.csv)

| 查询 | 实际结果 |
| --- | --- |
| W1 TCP 全程连接数量 | 1,267 对中 ToP 更多／平／Pure 更多为 433／634／200，胜率 59.19%。按旧台账所登记的实际代理端点计算，并与原路径核查频数对齐。 |
| W2 与 W4m TCP 连接数量 | 各自全量胜率 3.55% 和 97.69%。42 个共有地区、承载、实际域块覆盖 21 个域，等块加权胜率为 3.57% 和 96.43%，方向一致翻转。配对分母沿各自负载使用。 |
| C1 AnyTLS 默认到关闭填充 | 360 个匹配块的上行相对短载荷胜率从 97.22% 到 24.44%。同块差为 −72.78 个百分点，与既有配置验证的点值一致。 |
| 缺失及比较范围 | W1 上行相对短载荷缺少冻结值，跨 W1/W2 查询返回共同支持不足。未采的 W1 中窗返回条件未观测。 |

W1 的旧台账以字符串保存端口，外层摘要以整数保存。已统一类型，并用三分频数加固校验。W1 的完整连接计数在全体 1,267 对上可用，原 13 维只随芝加哥历史提取范围使用。A1 的逐访问追溯从原观测摘要返回四视角摘要及窗内活动核对，C1 记录实际配置摘要、已验收视角数和外层接受情况。应用请求具体使用的内部路径等角色沿既有机制证据解释。[类别对账本](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/evidence-pairs.jsonl.gz) · [物理观测与机制来源](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/evidence-origins.jsonl.gz) · [历史连接组成](2026-12-01-paper3-connection-composition-review.md)

证据查询入口提供 cell、compare、reversals 和 trace 四个子命令。真实条件查询、缺失状态、共同支持状态、反转检索和带四视角摘要的逐样本追溯均已运行核验。[查询实现](../../../code-results/code/evaluation/paper3_unified_evidence.py)

## 2. RQ2 · 冻结表示和可重载分类器

冻结向量为 13 维统计、6 个方向级可用性位和 8 个相对分布边际。编码入口接受给定时长的封闭观察及按方向标记的载荷事件，事件包含相对纳秒、帧序号、方向、有效载荷长度及可见连接标识。推理可以读取原始事件或既有编码记录，并输出 logit、两个固定工作点的决定。线性读出另外提供组分贡献。已从模型文件加载普通交互及 LightGBM，对真实归档样本逐条复现，并用无标签事件验证编码至推理路径。[编码和推理入口](../../../code-results/code/main-model/paper3_unified_recognition.py) · [模型参数库](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/models.jsonl.gz)

源侧证据规则对每个源外折只用源训练站点及相应时段，量化已见条件的判别方向。实际生成 3,240 条建议。E、M、L 单阶段源各有 810 条时段覆盖不足记录。联合源的 810 条建议中，389 条为阶段间共享方向，151 条为条件特定方向，270 条仍未定。这些计数来自同一队列的重复外折。规则确立了证据矩阵可以给出源侧使用建议的接口，也说明单阶段证据缺少识别未见阶段变化的基础。当前分类器由冻结编码器提供固定输入，筛查输出作为证据模块的产物。[源侧证据规则](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/source-evidence-rule.csv)

## 3. RQ3 · 阶段、负载与配置迁移

360 个正式外折模型保存了实际线性系数或树参数、训练中心尺度、可用条件、训练身份摘要和两种工作点。其中阶段 120 个，负载 90 个，C1 配置 150 个。1,440 个源侧内折拟合产生 346,632 条源分数用于工作点选择。模型库生成 154,704 条外折目标分数。与已存 E／联训、负载联训及 C1 结果重叠的 89,616 条 logit 全部精确复现。[模型清单](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/model-index.csv) · 源侧折外分数见 Linux 的 /mnt/data/zcx/paper3/data/results/main-experiments/paper3-unified-framework-20261201T113020Z/results/source-oof.jsonl.gz · [目标逐样本分数](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/predictions.jsonl.gz)

### 阶段矩阵

表内为**六承载等权 AUROC / 源侧工作点 BER**，单位 %。每个目标窗使用 587 对，候选为冻结 27 维及普通条件交互。[完整排序矩阵](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/migration-ranking.csv) · [固定工作点矩阵](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/migration-ber.csv)

| 源训练 | E | M | L |
| --- | --- | --- | --- |
| E | 100.00 / 0.00 | 85.04 / 40.31 | 89.12 / 20.48 |
| M | 99.99 / 8.67 | 98.51 / 2.95 | 98.19 / 3.77 |
| L | 99.60 / 8.67 | 98.75 / 2.69 | 98.57 / 2.72 |
| E/M/L 联合 | 100.00 / 0.08 | 98.78 / 2.08 | 98.46 / 3.24 |

中、后窗训练后的跨阶段排序高于 E 源向后的排序，固定工作点仍有方向差异。单阶段源模型的时段列为空，三个目标窗只使用相同的共享和 TCP/UDP 条件项。只有联合训练的源有足够的时段编码。

### 源侧工作点公平性

E 源的 30 个外折模型中 24 个选择零阈值，其余源最小误差阈值为正值。应用源侧阈值后，E→M/L 的六承载 BER 宏平均在六种方法上均沿用原值。同信息 LightGBM 对 M/L 的排序为 85.22% 和 88.65% AUROC，固定两种工作点时 BER 均为 50%。候选对应 BER 为 40.31% 和 20.48%，且中窗有更低的线性支持位基线 BER 36.86%。因此，源内工作点验证了这批树模型在阶段外的阈值问题，当前比较的技术效用取决于源阶段、读出和工作点协议。[源与目标决策结果](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/migration-ber.csv) · [前轮强基线审计](2026-12-01-paper3-direction-A-mechanism-validation-report.md)

### 负载与配置

跨负载的完整访问结果采用各目标已支持的类别对，W2 与 W4m 同时涉及负载与采集批次。各格为 **AUROC / 零阈值 BER / 源侧 BER**，单位 %。[全程及分承载迁移](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/migration-ranking.csv) · [两种 BER](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/migration-ber.csv)

| 迁移 | 原 13 维交互 | 27 维交互 | 原 13 维 LightGBM |
| --- | --- | --- | --- |
| W2 → W4m | 96.09 / 49.17 / 49.17 | 84.87 / 37.60 / 37.60 | 99.99 / 12.90 / 11.90 |
| W4m → W2 | 76.65 / 42.13 / 40.68 | 88.76 / 19.00 / 18.55 | 95.17 / 24.24 / 22.40 |

候选在两个负载方向的排序表现不同，工作点比较和排序比较给出的相对位置也不同。联合训练后，W2 与 W4m 的候选 AUROC 均达 100%。C1 四项完整匹配配置迁移的五种读出均达到 100% AUROC，固定零阈值与源侧阈值各为 0% BER。原 13 维的上限限定了可观察的增量空间。旧芝加哥 W1 预算迁移用历史索引保留，沿原输入、监督和评价协议读取。[历史迁移索引](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/historical-migration-index.csv) · [C1 原始对照](2026-12-01-paper3-direction-A-mechanism-validation-report.md)

## 4. 论文贡献与实证边界

| 技术对象 | 可以建立的论文论证 |
| --- | --- |
| 条件证据建模 | 在真实负载、时段及配置下量化同一行为的意义变化，用共同支持与四视角谱系限定可解释范围。W2/W4m 和 AnyTLS 配置反转为不同类型的直接结果。 |
| 增强行为编码 | 以冻结向量及可用条件的线性读出表达不同证据分量。在训练阶段覆盖有限时，边际能改善线性排序。同信息树参照和跨负载的双向实测共同限定贡献范围。 |
| 迁移识别技术 | 把训练环境、参数、可重载推理和源侧工作点联系起来。完整阶段矩阵检验方向不对称，配置与负载矩阵揭示证据反转、整体判别和工作点失效可以分别发生。 |

三项产物将同承载识别的证据、表示和评价连接起来。证据共享用于设计、诊断和追溯，冻结表示直接进入可重载识别模型。已有统计量、逻辑回归及 LightGBM 用于构建可验证的技术流程。当前观察与配对都来自授权开发来源，独立实采终评资格尚未确认。

## 5. 执行及核验

Linux 拟合产生的模型库在规范化 W1 摘要端口后通过摘要、模型实现与训练侧证据函数校验复用。新运行绑定了修正后的证据生成代码、冻结方案、同一训练输入和实际模型参数。独立核对 360 个源成员集合及阈值最优性、154,704 条工作点决定，并重算 806 个排序单元和 806 个 BER 单元的点值以及全部 1,677 个证据格的支持与可用胜率。实际模型库、运行入口、迁移表及追溯账本的散列见收据。[运行收据](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/receipt.json) · [冻结配置](../../../code-results/results/main-experiments/paper3-unified-framework-20261201T113020Z/protocol.json) · [训练与迁移实现](../../../code-results/code/evaluation/paper3_unified_migration.py)
