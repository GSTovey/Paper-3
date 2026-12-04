# TorClue 主方法收敛与论文实验总结

2026-12-02 · `paper3-torclue-finalization-20261202T074751Z`

**主方法保留冻结的 T4（`T4_rate`）。** 五种 TCP 承载上，10 秒中段和后段 BER 分别为 1.81% 和 1.51%。5 秒中段 BER 为 12.68%，漏报是主要错误。保持原模型和工作点，延长至 6 秒和 8 秒后，该值降至 7.24% 和 2.41%。

## P0 · 主方法与核心比较

TorClue 对一次双向外层观察评分。输入包含本窗时长、事件的时间、方向、新增有效载荷和可见连接标识。27 维表示把两个方向的载荷量和事件量换算为速率，用 `log(1 + Δt·N/T)` 衡量同方向、同连接的有效间隔。该方向有 `m` 个有效间隔时，以 `m/(m+2)` 为其两项间隔统计加权。无有效间隔时相应响应为零。源训练的 1、2、5、10 秒视图全在原 10 秒 E 窗内，每次访问总权重为 1，按预算和同预算起点依次均分。五折 W4m E-only 读出实际均有 0 个条件列，推理使用共享线性分数与源验证工作点。A0 指原 27 维单窗方法。[评价入口](../../../code-results/code/evaluation/paper3_torclue_local_evaluate.py) · [推理入口](../../../code-results/code/main-model/paper3_torclue_local_inference.py)

核心对照使用原 497 对、994 次访问、100 个站点和五种 TCP 承载。每折 60 个站点训练、20 个源验证、20 个测试。十种方法的逐窗身份逐一对齐。9 种基线沿用既有分数与实现，TorClue 采用冻结 T4。表中差值是 TorClue 减同格 BER 最低的基线，以百分点计。区间来自 2,000 次站点聚类配对自举，种子为 13。

| 目标 | 可评分窗 | TorClue Macro-F1 | BER | AUROC | 最低 BER 基线 | BER 差值及 95% 区间 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| 10 秒 M | 994 | 98.19% | 1.81% | 99.80% | YaTC 16.90% | −15.09 [−18.41, −11.85] |
| 10 秒 L | 994 | 98.49% | 1.51% | 99.94% | YaTC 15.39% | −13.88 [−16.83, −11.16] |
| 5 秒 M | 994 | 87.14% | 12.68% | 92.60% | LR 13D 29.07% | −16.40 [−19.88, −12.93] |
| 5 秒 L | 993 | 88.79% | 11.09% | 92.19% | LR 13D 30.92% | −19.83 [−23.39, −16.25] |

10 秒起点上，多种基线的 BER 已达 0%，TorClue 为 0.40%。2 秒 M/L 的 TorClue BER 为 32.02%/30.88%，对应覆盖为 656/994 和 646/994。13、24、43 秒起点的 5 秒 BER 分别为 11.19%、10.93%、10.20%，各有 991–993 个可评分窗口。统一表同时保留全部可评分窗、2/5/10 秒共同样本以及逐承载结果。[统一指标](../../../code-results/results/main-experiments/paper3-torclue-finalization-20261202T074751Z/comparison/metrics.csv) · [逐承载](../../../code-results/results/main-experiments/paper3-torclue-finalization-20261202T074751Z/comparison/by-carrier.csv) · [站点配对差值](../../../code-results/results/main-experiments/paper3-torclue-finalization-20261202T074751Z/comparison/contrasts.csv)

### 最终消融

A0、A1 和 A5 沿用冻结工件，相关逐窗 logit 精确复现。A2–A4 补齐 15 个折模型。A1–A5 共享训练视图、权重方案和模型容量。无连续衰减的相对间隔版本在零有效间隔时仍将该分量关闭。表中各格为 BER。

| 版本 | 多尺度视图 | 速率替换 | 相对间隔 | 连续衰减 | 5 秒 M | 5 秒 L | 10 秒 M | 10 秒 L |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| A0 | — | — | — | — | 24.04% | 25.28% | 26.36% | 10.56% |
| A1 | ✓ | — | — | — | 11.77% | 11.19% | 6.34% | 1.91% |
| A2 | ✓ | ✓ | — | — | 12.78% | 11.89% | 1.61% | 1.61% |
| A3 | ✓ | — | ✓ | — | 12.27% | 12.19% | 6.34% | 2.31% |
| A4 | ✓ | ✓ | ✓ | — | 13.48% | 12.70% | 1.61% | 1.51% |
| A5（TorClue） | ✓ | ✓ | ✓ | ✓ | 12.68% | 11.09% | 1.81% | 1.51% |

- 多尺度视图解释了最大幅度的改善。A0 到 A1 在 10 秒中段 BER 降低 20.02 个百分点，95% 区间为 [−24.60, −15.26]。5 秒中段相应差值为 −12.27 [−15.73, −8.97]。
- 速率替换在 10 秒中段有独立增益。A1 到 A2 的 BER 差值为 −4.73 [−7.44, −2.11] 个百分点，A3 到 A4 同样为 −4.73。相对间隔的独立 BER 收益在四个核心观测格上缺少一致支持。
- 连续衰减在 5 秒条件下有增量。A4 到 A5 的中、后段 BER 差值分别为 −0.80 [−1.61, −0.10]、−1.61 [−2.63, −0.71] 个百分点。A1 的 5 秒中段 BER 为 11.77%，FPR 为 3.02%，召回为 79.48%。A5 的同格 FPR 为 0.80%，召回为 75.45%。

A5 的五折源验证平均 BER 为 3.70%，A2 和 A4 分别为 3.78% 和 3.74%。保持冻结 T4 的依据是已有源选择、10 秒回归以及 5 秒的支持度对照。各模块的收益体现在不同误差类型和观测时长。[完整消融指标](../../../code-results/results/ablation/paper3-torclue-finalization-20261202T074751Z/metrics.csv) · [配对区间](../../../code-results/results/ablation/paper3-torclue-finalization-20261202T074751Z/contrasts.csv) · [源验证和条件列](../../../code-results/results/ablation/paper3-torclue-finalization-20261202T074751Z/source-checks.csv)

## P1 · 5 秒漏报与观测时长

6 秒和 8 秒只在原 W4m 五 TCP 队列补取 M、L 目标窗。训练源、模型参数、阈值和起点均沿用原口径。下表显示全部可评分窗上的点值。共同样本固定为中段 656 个和后段 646 个，纳入五种时长均可评分的访问。

| 时长 | M BER | M 召回 | M 覆盖 | L BER | L 召回 | L 覆盖 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 秒 | 32.02% | 36.29% | 66.00% | 30.88% | 38.94% | 64.99% |
| 5 秒 | 12.68% | 75.45% | 100.00% | 11.09% | 78.02% | 99.90% |
| 6 秒 | 7.24% | 86.32% | 100.00% | 7.95% | 84.51% | 100.00% |
| 8 秒 | 2.41% | 96.38% | 100.00% | 2.31% | 96.58% | 100.00% |
| 10 秒 | 1.81% | 97.99% | 100.00% | 1.51% | 98.19% | 100.00% |

中段共同样本的 5/6/8/10 秒 BER 依次为 10.47%、5.90%、2.08%、1.98%。从 5 秒到 8 秒，差值为 −8.39 [−10.64, −6.19] 个百分点。8 秒覆盖已与 10 秒相同，8 至 10 秒的点值收益小于 5 至 8 秒。三种源训练范围对 5 秒中段也有不同影响。10 秒 E、5 秒 E、5 秒 E/M/L 多起点源的 BER 分别为 12.68%、34.61%、13.88%。[时长指标](../../../code-results/results/main-experiments/paper3-torclue-finalization-20261202T074751Z/budgets/metrics.csv) · [共同样本差值](../../../code-results/results/main-experiments/paper3-torclue-finalization-20261202T074751Z/budgets/contrasts.csv) · [三种训练范围](2026-12-02-torclue-short-observation-refinement-report.md)

5 秒中段有 122 个 ToP 漏报和 4 个 Pure 误报。漏报样本与正确识别 ToP 的连接数中位数分别是 1 与 2，上行有效间隔分别是 0 与 1。延长同次观察至 10 秒后，113 个漏报恢复。全部 122 个原漏报的模型分数平均增加 5.10，其中连接数、可用性和间隔的平均贡献增量为 3.12、1.07、0.45。相同中段访问上，5 秒与 10 秒 AUROC 为 92.60% 和 99.80%。用目标标签逐折扫描阈值，5 秒最低诊断 BER 为 10.97%，低于源阈值的 12.68%，仍高于冻结 10 秒的 1.81%。排序差距与分量变化共同支持当前表示在短窗中的证据受限。诊断阈值只用于离线分析，现有源证据不足以支持再改主方法。[错误转移](../../../code-results/results/diagnostics/paper3-torclue-finalization-20261202T074751Z/budgets/misses-transitions.csv) · [四类结果与分量](../../../code-results/results/diagnostics/paper3-torclue-finalization-20261202T074751Z/budgets/misses-profile.csv) · [固定和诊断工作点](../../../code-results/results/diagnostics/paper3-torclue-finalization-20261202T074751Z/budgets/diagnostic-workpoints.csv) · [逐折诊断 ROC](../../../code-results/results/diagnostics/paper3-torclue-finalization-20261202T074751Z/budgets/diagnostic-roc.csv)

### 泛化与独立验证资格

同负载 W1 和 W2 的 5 秒起点 BER 分别为 0.32% 和 0.68%。跨负载结果不稳定。W2→W4m 的 5 秒起点和中段分别为 0.10% 和 48.59%，W4m→W2 起点为 48.61%。 历史完整访问迁移使用原 27 维读出，W2→W4m 与 W4m→W2 的承载等权 BER 分别为 37.60% 和 18.55%。Hysteria 2 的 W4m 5 秒 M/L BER 为 48.39%/49.98%，两处各有 189/198 个可评分窗口。自然结束判据得到 W1 的 1,116 个和 W2 的 145 个不足 10 秒的 Pure 访问，缺少对应 ToP。持续通信局部截窗和自然短通信分别计量。[扩展实测](2026-12-02-torclue-short-observation-refinement-report.md#负载和承载适用范围) · [完整访问迁移参照](2026-12-01-paper3-unified-technical-framework-report.md) · [自然结束支持](2026-12-02-torclue-short-observation-refinement-report.md#局部观察与样本支持)

现有授权队列未发现同时满足未参与开发、任务一致和可重建局部观察的独立验证集。W1/W2/W4m 和 C1 已进入开发或机制分析。C6 的 W6/W7 与 S0/S1 在早期研究中已开封并用于分析，任务和先前使用也限制了资格。主结论对应整站留出的开发评价。[采集交接](2026-11-11-paper3-capture-data-handoff.md) · [历史开封记录](2026-11-25-paper3-g2-a4-execution-handoff.md)

### 计算效率

统一选择 64 个 5 秒窗口，中、后段各 32 个，种子 13。十种方法均逐窗预热后重复三次，评分与归档 logit 核对。Xeon Gold 6330 的单线程测量以已解码事件和所需帧元数据为起点。RTX 4090 测量从已清理的逐流字节开始，四种冻结骨干的评分时间包含其原生输入转换，TFE-GNN 单独计入未缓存的图构建。采集等待与 PCAP 解码在计时范围之外。

TorClue 的单窗口输入构造、模型评分和合计用时中位数分别为 1.184、0.150、1.335 ms，合计 P95 为 1.566 ms。每折模型及阈值 JSON 中位大小为 2,035 字节。LR 13D、LightGBM 13D 和 LightGBM 27D 的 CPU 合计中位数为 0.238、0.238、1.168 ms，NestTor 为 7.033 ms。GPU 的五种对照分别保留计算设备、输入构造、评分、合计 P50/P95 和权重体量。[十种方法计时](../../../code-results/results/main-experiments/paper3-torclue-finalization-20261202T074751Z/efficiency/metrics.csv) · [计时回执](../../../code-results/results/main-experiments/paper3-torclue-finalization-20261202T074751Z/efficiency/receipt.json)

## P2 · 论文与复现

六章中文稿件统一使用 T4、W4m 五 TCP 队列与本轮结果。RQ1 的依据为配对行为证据，包含 42 个共同条件块的连接数反转和 360 个匹配配置块的 AnyTLS 填充反转。RQ2 由给定局部观测的表示、源侧视图学习和六项消融支撑。RQ3 由相同源监督、共同可评分样本和固定工作点下的时长分析支撑。Figure 1、Figure 2 保留图题与空白。Figure 3 显示 Macro-F1、ToP 召回和覆盖率。实验图均用 Python 从已核验结果生成矢量 PDF。[六章稿件](../../../paper-writing/latex/paper3.pdf) · [Figure 3](../../../paper-writing/figures-drawing/torclue-observation-budget.pdf) · [十方法短窗对照](../../../paper-writing/figures-drawing/2026-12-02-torclue-short-observation-ber.pdf)

远程权威运行位于 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-torclue-finalization-20261202T074751Z/`。旧源权威标识为 `20261202T021206Z` 与 `20261202T025659Z`。新增目标提取沿用 Conda 环境及 Scapy 2.6.1，正式评分在 `zcx-baselines` 运行，效率沿用各基线已登记的环境。运行目录保留 `extract.sh`、`evaluate_cpu.sh`、`compare.sh`、`evaluate_roc.sh` 和 `profile-verified.sh`，并保存参数、逐窗分数和输入身份回执。本地镜像包含已校验的汇总结果、代码及图稿。[主实验结果](../../../code-results/results/main-experiments/paper3-torclue-finalization-20261202T074751Z/) · [消融结果](../../../code-results/results/ablation/paper3-torclue-finalization-20261202T074751Z/) · [诊断与覆盖核验](../../../code-results/results/diagnostics/paper3-torclue-finalization-20261202T074751Z/) · [补充评价脚本](../../../code-results/code/evaluation/paper3_torclue_finalization.py) · [计时脚本](../../../code-results/code/evaluation/paper3_torclue_efficiency.py) · [Figure 3 绘图脚本](../../../paper-writing/figures-drawing/paper3_plot_torclue_observation_budget.py)

两份预算回执沿用远程同级布局记录的文件名和 SHA-256。本地预算的 `metrics.csv` 与 `contrasts.csv` 位于主实验的 `budgets/`，诊断工作点、漏报和逐折 ROC 位于诊断结果的 `budgets/`。
