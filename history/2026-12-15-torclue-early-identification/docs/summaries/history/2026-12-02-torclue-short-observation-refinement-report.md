# TorClue 短时局部观察与识别改进总结

2026-12-02

**保留 T4（运行标签 `T4_rate`），并将 5 秒作为 W4m 持续 TCP 通信的主短窗设置。** 原 497 对样本上的 Pure Proxy 中段误报由 244 个降至 8 个。局部窗口的表现取决于源窗覆盖及目标窗内的事件支持。

## 中段和 Shadowsocks 后段的失效

原 TorClue 的中段 AUROC 为 93.33%，同对排序率为 96.38%。原工作点的 BER 为 26.36%，在目标分数上做诊断性阈值扫描可达到 14.08% BER，在 FPR 不超过 20% 时可达到 88.93% 召回。Shadowsocks 后段从原工作点的 28.50% BER 到诊断最优值 15.50%。这两组结果显示，源工作点和目标分数分布的偏移解释了相当一部分分类错误，目标排序仍有剩余缺口。[失效指标](../../../code-results/results/diagnostics/paper3-torclue-short-observation-20261202T025659Z/shift/diagnostics.csv) · [ROC](../../../code-results/results/diagnostics/paper3-torclue-short-observation-20261202T025659Z/shift/roc.csv)

包间隔统计是 Pure Proxy 分数上移最大的分量。中段误报窗口相对于同一访问的 E 窗，该分量平均增加 8.97 个 logit 单位，正确识别的 Pure 窗平均增加 6.00。Shadowsocks 后段的对应变化为 9.31 和 6.04。冻结模型的分量替换检查中，单独恢复 E 包间隔贡献可翻转中段全部 244 个 Pure 误报，同时使 ToP 召回降至 63.58%。单独恢复 E 的通信规模贡献会增加误报。有载荷连接数贡献变化较小，三项规模同时匹配的中段和后段分别只有 1 对和 3 对。证据支持包间隔与通信速率共同影响分数，规模匹配不足以识别独立因果作用。[分量分布](../../../code-results/results/diagnostics/paper3-torclue-short-observation-20261202T025659Z/shift/by-outcome.csv) · [分量替换](../../../code-results/results/diagnostics/paper3-torclue-short-observation-20261202T025659Z/shift/substitutions.csv) · [真实配对规模匹配](../../../code-results/results/diagnostics/paper3-torclue-short-observation-20261202T025659Z/shift/scale-matched.csv)

## 局部观察与样本支持

使用授权开发范围内的 W1 2,534 次、W2 710 次、W4m 1,192 次访问。每个窗只用当窗实际报文计算新增载荷、方向和连接标识。评估按实际站点保持五折隔离，类别对、物理采集和派生窗在同折。短窗 ToP 标签需要核实四视角中的 Tor 中继活动，捕获截断、无载荷及活动未决各自计入覆盖统计。原 10 秒回归复用已冻结的 497 对、100 站点和 E/M/L 几何窗口。

| TCP 固定预算队列 | 1 秒可评分 | 2 秒可评分 | 5 秒可评分 | 10 秒可评分 |
| --- | ---: | ---: | ---: | ---: |
| W4m 起始 | 889/994 | 987/994 | 994/994 | 994/994 |
| W4m 中段 | 363/994 | 656/994 | 994/994 | 994/994 |
| W4m 后段 | 377/994 | 646/994 | 993/994 | 994/994 |
| W2 起始 | 534/592 | 583/592 | 584/592 | 509/592 |

W1 统一起点下，2 秒和 5 秒分别有 2,500/2,534 和 2,466/2,534 个可评分窗口。W4m 额外核查登记外层起点后 13、24 和 43 秒开始的窗口。共同可比队列、真实类别对和全部可评分窗口均保留；覆盖表包含逐承载有效事件数分位数及未评分原因。[逐队列覆盖与事件数](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/coverage/coverage-by-cohort.csv)

自然结束需要应用成功且访问中已发起或传过数据的所有外层连接在采集器拆除前完成双向 FIN。10 秒内确认自然结束的 W1 为 1,116 次、W2 为 145 次，均为 Pure Proxy。持续时间中位数分别约为 2.74 秒、5.78 秒。W1 有 1,239 次、W2 有 280 次 TCP ToP 至拆除前仍有外层连接未关闭。将 W4m 的冻结模型迁到自然结束的纯负类窗口，T4 在 W1 和 W2 的 FPR 分别为 73.21% 和 100.00%。这批数据可以估计该迁移下的负类误报，缺少自然结束 ToP 的召回和双类性能证据。[自然结束时长](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/coverage/natural-duration-by-carrier.csv) · [自然队列预测指标](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/budget-workpoints/metrics.csv)

## 方法与原 10 秒回归

T4 保持 27 维和轻量分类头。四维原始字节及事件计量换为 \(\log(1+B_d/T)\) 和 \(\log(1+N_d/T)\)。四维包间隔改为同方向、同连接的 \(\log(1+\Delta t\,N_d/T)\) 的均值和标准差。若某方向提供 \(m_d\) 个可计算间隔，则以 \(m_d/(m_d+2)\) 衰减标准化后的间隔响应，无间隔时该分量贡献为零。连接数量、长度统计、结构可用性和相对边际沿用原定义。\(T\) 是本次观察时长。

源访问的 1、2、5、10 秒视图完全落在源窗内部。每次访问总权重为 1，各可用预算等权，同预算的多个起点再均分。每折用原 60 个 E 站点训练、20 个 E 站点的源视图选方法和工作点，留出 20 站点评价。五折均由源视图选中 T4。推理输入是当窗的事件和时长，模型无需 E/M/L 标签。

| 方法 | E→E BER | E→M BER | E→M Macro-F1 | E→M FPR | E→M Recall | E→M AUROC | E→L BER | Shadowsocks E→L BER |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 原 TorClue | 0.00% | 26.36% | 72.21% | 49.09% | 96.38% | 93.33% | 10.56% | 28.50% |
| T1 原表示及多视图 | 0.60% | 6.34% | 93.64% | 12.47% | 99.80% | 99.83% | 1.91% | 5.50% |
| T2 相对间隔及支持度，仅原 E 窗训练 | 0.00% | 37.73% | 56.01% | 0.00% | 24.55% | 98.06% | 39.13% | 38.50% |
| 相对间隔及多视图，保留原规模 | 0.60% | 10.56% | 89.32% | 21.13% | 100.00% | 99.82% | 3.42% | 12.50% |
| **T4 多视图、相对间隔与速率** | **0.40%** | **1.81%** | **98.19%** | **1.61%** | **97.99%** | **99.80%** | **1.51%** | **3.00%** |

T4 相对原 TorClue 的中段 BER 差为 −24.55 个百分点，站点聚类 95% 区间为 [−28.62, −20.44]。相对该队列中原最优的 YaTC，差值为 −15.09 个百分点，区间 [−18.41, −11.85]。中段五种 TCP 承载的 BER 从 24.24%–28.00% 收敛至 1.50%–2.50%。Shadowsocks 后段 FPR 从 51.00% 降至 3.00%，BER 差值为 −25.50 个百分点，区间 [−30.50, −20.50]。T1 已给出大部分收益，完整组合改善了固定工作点。T2 单独使用时排序改善而召回不足。[消融和总体指标](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/refinement/metrics.csv) · [逐承载](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/refinement/by-carrier.csv) · [配对差值及区间](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/contrasts/paired-key-deltas.csv)

## 2 秒、5 秒及其他观察起点

十种方法均已完成 W4m 的 2 秒和 5 秒比较。固定源预算比较沿用原 10 秒 E 源窗和站点角色，评分使用各预算共同的目标窗。对照的原生表示、训练办法和工作点沿用原记录。等预算比较让训练与评价使用相同预算，TorClue 增强仍完全位于共同源窗内。

| 源监督与目标预算 | 中段 BER | 中段 Macro-F1 | 后段 BER | 其他起点 BER 范围 |
| --- | ---: | ---: | ---: | ---: |
| 原 10 秒 E → 2 秒 | 32.02% | 63.14% | 30.88% | 30.38%–33.63% |
| 原 10 秒 E → 5 秒 | **12.68%** | **87.14%** | **11.09%** | **10.20%–11.19%** |
| 2 秒 E → 2 秒 | 42.31% | 47.21% | 42.44% | 41.37%–45.66% |
| 5 秒 E → 5 秒 | 34.61% | 60.87% | 37.40% | 32.16%–35.66% |
| 混合 E/M/L 2 秒源 → 2 秒 | 22.46% | 77.13% | 16.88% | 18.31%–24.07% |
| 混合 E/M/L 5 秒源 → 5 秒 | 13.88% | 86.11% | 13.29% | 12.70%–13.09% |

在原 10 秒源预算下，2 秒和 5 秒的中段、后段均由 TorClue 取得最低 BER。5 秒中段的次优方法 LR 13D 为 29.07% BER，TorClue 的差值为 −16.40 个百分点，区间 [−19.88, −12.93]。5 秒中段的 FPR、召回和 AUROC 分别为 0.80%、75.45%、92.60%。5 秒在另外三个起点可评分 991–993 个窗，在各自的共同目标上均具有较低的 BER。共享 2 秒源窗时，LightGBM 27D 的中段 BER 为 33.08%，低于 T4 的 42.31%。

原冻结模型直接跨预算时，W4m 中段 2 秒和 5 秒 BER 分别为 38.86% 和 24.04%；同预算重新训练的原方法分别为 49.71% 和 35.61%。5 秒的主要收益来自丰富的源视图和贴合观察尺度的表示。2 秒时 T4 的识别仍受分数偏移以及覆盖率限制，仅按源侧 2 秒视图选择工作点可将中段 BER 降至 26.59%，召回为 49.43%。混合起点监督的原表示也能将 2 秒中段 BER 降至 21.60%，说明该设置下主要收益来自训练起点覆盖。1 秒保留为探索结果。[原短窗基线](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/budget-baseline/metrics.csv) · [固定源 2 秒十方法](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/W4m-2s/results-E10/metrics.csv) · [固定源 5 秒十方法](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/W4m-5s/results-E10/metrics.csv) · [短窗对照图](../../../paper-writing/figures-drawing/2026-12-02-torclue-short-observation-ber.pdf)

## 负载和承载适用范围

- **同负载起点。** W1 上 T4 的 2 秒和 5 秒 BER 为 0.80% 和 0.32%，W2 为 2.92% 和 0.68%。原 27 维方法在相同队列上已经达到很低的 BER。短时起点可用性与自然结束任务各自评价。[同负载结果](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/extended/metrics.csv)
- **跨负载。** 5 秒 TCP 条件下，W2→W4m 起点为 0.10% BER，中段为 48.59%；W4m→W2 起点为 48.61%。四种共有 TCP 承载上，W1→W2、W2→W1 起点的 5 秒 BER 分别为 5.45%、0.84%；W1→W4m 起点为 0.00%、中段 36.15%，W4m→W1 起点为 34.01%。源和目标的负载与采集批次同时变化。既有完整访问迁移作为独立参照，局部观察的增量结论采用本轮结果。[W2/W4m 迁移](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/extended/metrics.csv) · [W1 迁移](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/w1-transfer/metrics.csv) · [完整访问参照](2026-12-01-paper3-unified-technical-framework-report.md)
- **Hysteria 2。** W4m 的 5 秒 E 窗 BER 为 0.00%，M/L 为 48.39% 和 49.98%，两处均有 189/198 个可评分窗。M 的 AUROC 为 80.34%，召回仅 3.23%。相同 5 秒 W4m 源监督下，LR 13D 的 M/L BER 为 46.10%/46.62%，两种 LightGBM 均约 50%。五种 TCP 承载上的中后段收益没有在 Hysteria 2 上复现。[UDP TorClue 与迁移](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/extended/by-carrier.csv) · [兼容 UDP 的统计对照](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/udp-baselines/metrics.csv)

## 效率与复现

Linux 单 CPU 线程，以已解码的 W4m 观测事件为计时起点。每个预算随机抽取 64 个窗口并重复三次。T4 在 5 秒窗口的特征计算和模型评分中位数分别为 1.183 和 0.150 毫秒，合计中位数为 1.335 毫秒，P95 为 2.011 毫秒。原 TorClue 的合计中位数为 1.176 毫秒。T4 每折读出参数和工作点的 JSON 中位大小为 2,035 字节，5 秒窗的 Python 峰值追踪分配为 48,210 字节。观察预算独立记录。推理入口在被抽取的 1/2/5/10 秒实测窗口上恢复了实验分数。[效率实测](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/efficiency/efficiency.csv) · [局部推理入口](../../../code-results/code/main-model/paper3_torclue_local_inference.py)

远程权威运行按 UTC 启动标识 `20261202T025659Z` 在 `/mnt/data/zcx/paper3/data/results/main-experiments/` 下定位，目录匹配 `paper3-*-short-observation-20261202T025659Z`。源选择使用已登记的五折，站点聚类重采样使用 2,000 次和种子 13，TFE-GNN 沿用种子 32 和原始训练协议。窗口台账、折级工作点、逐窗预测、训练脚本及权重保存在各运行子目录。原 E-only 改进模型位于 `refinement/models.jsonl.gz`，`train_group=W4m_E10`、`method=T4_rate`，按折选择。五个原模型用原冻结训练身份恢复，和原逐窗分数逐条核对。本地保存主要指标、逐承载结果、预测和绑定回执。原回执的 SHA-256 对应远程产物。经本地名称统一的结果表、协议和来源回执分别用 `local_files_sha256`、`local_protocol_sha256` 和 `local_reference_receipt_sha256` 核验。[运行结果](../../../code-results/results/main-experiments/paper3-torclue-short-observation-20261202T025659Z/) · [正式方法配置](../../../code-results/code/evaluation/paper3_comparison_methods.py) · [局部训练与评价](../../../code-results/code/evaluation/paper3_torclue_local_evaluate.py)

## 论文主线判断

现有开发证据支持把论文方法主线收敛到 **利用源窗内的多尺度局部视图与观测速率归一化，改善五种 TCP 承载下的中后段 ToP 识别**。5 秒可以作为持续通信局部观察的主设置。源窗覆盖足够长时，目标侧可以从已测试的中后段或其他时点独立评分。当前结果足以支撑这一范围内的方法和实验章节。自然结束 ToP、跨负载稳定性、Hysteria 2 中后段和更广泛的未见数据迁移仍需相应证据，现阶段应视为方法的适用边界。
