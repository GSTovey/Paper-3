# Paper#3 方向 A · 增强型行为表示开发评价

2026-12-01 · paper3-direction-a-refinement-20261201T082221Z

**把候选表示收敛到原 13 维、可用性指示和 G1 边际，读出采用普通条件交互。** 该方案的实证价值集中在只用起始窗训练时的中、后窗排序。后窗的固定工作点也改善，中窗的 BER 仍偏高。G2 和 G3 留作诊断分量。充分监督的三窗联合场景仍以原 13 维条件读出和 LightGBM 为强参照。[执行协议](../../ideas/history/2026-12-01-paper3-direction-A-prototype-refinement.md) · [逐单元结果](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/metrics.csv)

## 1. 评价对象与实现

使用前轮冻结台账的同一批 951 个完整类别对，其中 W2 355 对、W4m 596 对，以及 W4m 三窗的 587 个原类别对。相同的外层事件、站点折、访问权重和原始 13 维用于全部比较。两种完整访问模式分别拟合。局部窗口中，调度负载恒为 W4m，两种模式的输入逐折核对相同。主分箱固定为 2×2。[上一轮台账与口径](2026-12-01-paper3-direction-A-prototype-report.md) · [冻结配置](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/protocol.json)

完成 V0–V6、V3 的扁平参照以及支持位匹配对照，使用共享逻辑回归、普通条件交互、LightGBM 三种主读出。原 A-I 在 V0 和完整增强表示上提供收缩参照。可用性为方向级输入，数值坐标按相同规则屏蔽。在同样的屏蔽下，扁平联合频率可由边际与有效残差精确重建。LightGBM 本轮使用相同的训练侧标准化，表中树模型比较使用本轮基准。[表示实现](../../../code-results/code/data-processing/paper3_direction_a_refinement_features.py) · [统一评价入口](../../../code-results/code/evaluation/paper3_direction_a_refinement_evaluate.py)

Linux 于北京时间 16:22:27 开始拟合，16:23:40 完成。950 次拟合产生 526,620 条折外分数。六项实现核验通过，覆盖 13 维保留、稀疏及单连接条件、联合频率重建、支持位匹配、置换隔离和矩阵登记。[核验记录](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/verification.txt) · [运行收据](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/receipt.json)

## 2. 阶段迁移的收益来自哪里

下表使用普通条件交互。每格为 **AUROC / 配对排序率 / BER**，单位为 %。M、L 分别使用 587 对。三窗联合按承载和时段等权。[指标表](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/metrics.csv)

| 训练与评价 | V0 原 13 维 | V1 加可用性 | V2+mask 边际 | V3+mask 边际与残差 | V3-flat+mask 扁平联合 |
| --- | --- | --- | --- | --- | --- |
| E→M | 68.37 / 77.17 / 38.86 | 74.17 / 82.04 / 36.86 | **85.04 / 87.93 / 40.31** | 82.36 / 85.45 / 46.42 | 82.48 / 85.10 / 38.45 |
| E→L | 80.78 / 85.20 / 28.74 | 83.90 / 87.70 / 24.89 | **89.12 / 89.84 / 20.48** | 86.63 / 88.16 / 28.86 | 87.84 / 89.87 / 21.91 |
| 三窗联合 · 平均 | 99.33 / 99.82 / 1.87 | 99.16 / 99.69 / 1.95 | 99.08 / 99.56 / 1.89 | 99.12 / 99.65 / 1.88 | 99.10 / 99.69 / 1.69 |

- **可用性。** 单独添加支持位，E→M/L 的 AUROC 分别增加 **5.80**［4.71，6.90］和 **3.12**［2.44，3.80］个百分点，BER 分别下降 2.00 和 3.85 个百分点。支持位携带的判别信号在比较组织数值时需要实际控制。
- **边际。** 在匹配支持位后，G1 再使 E→M/L 的 AUROC 增加 **10.87**［7.88，13.70］和 **5.22**［3.25，6.83］个百分点。共享逻辑回归的对应增量为 9.30 和 6.11 个百分点。LightGBM 的边际增量为 +0.28 和 −0.25 个百分点，区间均跨零。两个线性读出中的边际收益有重复支持，树模型在加入支持位后已达到相近的排序水平。
- **工作点。** 对照 V1，普通条件交互加入 G1 后，M 窗 BER 增加 **3.45**［1.49，5.42］个百分点，L 窗下降 **4.41**［2.69，6.24］个百分点。M 的同对排序增加 5.90 个百分点。中窗结果支持用增强表示排序，固定阈值下 V1 的错误更少。[读出和分量的配对差值](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/contrasts.csv)

## 3. 联合组织、连接分配与读出选择

**G2 的独立增量未建立。** 在匹配支持位、保留边际的普通条件交互中，增加 G2 使 E→M/L 的 AUROC 下降 2.68 和 2.49 个百分点。改用等信息扁平联合频率，对照同一组边际也分别少 2.57 和 1.28 个百分点。结构化残差对扁平参照在 M 窗的 AUROC 差为 −0.12［−1.37，1.14］，L 窗为 −1.21［−2.02，−0.43］个百分点。三窗联合时，加入残差的 AUROC 差为 +0.04［−0.11，0.19］，扁平读出的固定 BER 低于残差读出 0.20［0.05，0.34］个百分点。按当前协议，G1 是阶段迁移中更简洁的附加表示。[G2 与等信息对照](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/contrasts.csv)

**置换表明模型会用到关联，实际价值依观测条件而变。** 三窗联合中，只置换 V3+mask 的评价端使 AUROC 下降 0.51［0.17，0.87］个百分点，训练和评价一致置换的差值为 −0.11［−0.29，0.06］。仅用 E 训练时，一致置换使 M/L 的 AUROC 分别回升 2.15 和 2.34 个百分点。残差列和维度保留，置换改变的是同向时间格与长度格的配对。实际关联的效用与模型依赖可以由这两种对照区分。[置换差值](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/contrasts.csv)

**G3 的附加效果较小且依赖支持。** 在相同支持位下，将 G3 单独加到原 13 维，三窗联合 AUROC 差为 −0.04［−0.12，0.04］个百分点。E→L 的配对排序增加 1.01［0.17，1.93］个百分点，同窗 AUROC 差为 −0.02［−0.41，0.54］。Shadowsocks M/L 的上行 G2 可用率在 Pure 为 12%/6%，在 ToP 为 73%/66%。按两侧方向模式相同且至少一向可用筛选，只剩 24/17 对可核对 G2，G3 分别只有 2/1 对。基础 Hysteria 2 的 M/L 单会话组共各 90 对，G3 支持数为零。其 G2 同支持子集各有 73/74 对，三窗联合模型在两组上的残差 AUROC 差分别为 +0.03［−1.37，1.89］和 +0.35［−2.81，3.18］个百分点。[分量支持与匹配子集](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/support.csv) · [逐承载差值](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/contrasts.csv)

**默认读出采用普通条件交互。** V0 三窗联合的普通交互相对共享逻辑回归提升 0.77［0.39，1.19］个百分点 AUROC，BER 下降 1.00［0.59，1.44］个百分点。原 A-I 收缩形式在 V0 上的 AUROC 比普通交互低 0.14［0.04，0.28］个百分点。三窗联合中，V0 LightGBM 给出 99.63% AUROC 和 1.24% BER，仍是性能参照。配对损失在 E→M/L 的普通交互读出上影响接近零，在三窗联合的 V5 支持匹配组上使 BER 下降 0.15［0.03，0.30］个百分点，作为独立训练因素保留。[读出与配对对照](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/metrics.csv) · [差值区间](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/contrasts.csv)

## 4. 完整访问与方法取舍

普通条件交互下，W2/W4m 的 V0、V1 和 V2 加支持位均达到 100% 同对排序。标准外层模式的 BER 分别为 W2 的 0.14%/0.14%/0.14% 和 W4m 的 1.02%/0.26%/0.18%。已知负载模式的 BER 为 W2 的 0.14%/0.00%/0.14% 和 W4m 的 1.10%/0.18%/0.09%。现有访问集接近饱和，支持位在 W4m 固定工作点的改善比增加组织分量更明显。[完整访问结果](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/metrics.csv)

阶段迁移候选可写成 $\Phi(x)=[\phi_{13}(x),m_1,m_2,m_3,p^t,p^\ell]$，其中各支持位和边际按方向记录。普通条件交互使用该表示和当前模式可获得的条件。现有证据支持时间与相对长度边际在起始窗监督有限时改善后续排序，也刻画了收益随读出、阶段与阈值而改变的范围。G2 的残差分解、G3 的连接统计和完整组合继续用于解释及对照。充分阶段监督下优先引用 V0 与强基线的结果。C1 是表示收敛后可用的真实配置验证资料。[增强表示协议](../../ideas/history/2026-12-01-paper3-direction-A-prototype-refinement.md)

## 5. 复核材料

本地核对了前轮台账摘要、计划、源码与产物摘要。从逐样本记录独立复算 11,424 个评分单元和 14,518 个差值的点值，并核对每个支持子集的样本数与方向可用率。按共享抽样种子独立复现 E→M/L 的八组主对照区间。V0 的共享逻辑、原 A-I 和已对应的普通交互与前轮 29,022 条折外 logit 一致。上述区间和取舍属于重复利用开发队列的评价，独立实采终评资格仍待核实。[逐样本分数](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/predictions.csv.gz) · [观察身份与可用性](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/observations.csv.gz) · [收据](../../../code-results/results/main-experiments/paper3-direction-a-refinement-20261201T082221Z/receipt.json)
