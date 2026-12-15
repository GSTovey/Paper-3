# Paper#3 W4m TCP 横向对比结果

2026-12-02

## 共同评价口径

使用已授权的 C5 W4m 开发队列。五个 TCP 承载共 497 对 ToP/Pure 访问，覆盖 100 个站点。每个阶段有 994 个窗口，三阶段共 2,982 个窗口、4,638 条窗内流。E、M、L 为从同一外层观察锚点起的 `[0, 10)`、`[30, 40)`、`[50, 60)` 秒。以五折站点划分做 E→E、E→M、E→L，每折同一批窗口交给全部 11 个方法。

每折用其余 60 个站点的 E 窗训练，20 个站点的 E 窗选阈值，留出 20 个站点对三个阶段评分。阈值均在 E 验证集上使 BER 最小，平局选最接近零的分数阈值。逐折计算 AUROC，再按折内正负样本比较数加权。BER 与 Macro-F1 使用各折冻结阈值后汇总的决定。BER 区间使用站点聚类 bootstrap，共 2,000 次重采样。

所有方法从相同客户端外层抓包和去重后有新增载荷的 TCP 帧取样。已逐条重建并核对冻结窗口的事件计数及基础统计。字节及图模型输入的报头清理了地址、端口、序列号、校验和等字段。统计模型保留窗内全部有效事件，学习方法沿用各自编码长度。每条流存前 50 个合格帧，其中 ET-BERT 与 TrafficFormer 分别采用 128 和 320 token，YaTC 与 NetMamba 采用五包 MFR，TFE-GNN 采用每流 50 个包位。

四种预训练模型冻结骨干，对窗内流嵌入均值后统一用窗口级 L2 逻辑回归。NestTor 用原 99 维 PAST 表示的窗口均值和归档 T 分支 HGB 参数。TFE-GNN 从随机初始化训练，将其逐流 logit 在窗口内平均后用窗口标签计算损失。TFE-GNN 的种子为 32，按源验证 AUROC 及平局时的验证损失选模，五折选中轮次依次为 13、10、20、4、6。四种冻结模型均使用官方预训练权重。

## 排序与固定阈值结果

单元格依次为 **AUROC / BER / Macro-F1**，单位为 %。

| 方法 | E→E | E→M | E→L |
| --- | ---: | ---: | ---: |
| TorClue（27 维） | 100.00 / 0.00 / 100.00 | 93.33 / 26.36 / 72.21 | 96.42 / 10.56 / 89.42 |
| 逻辑回归（13 维） | 100.00 / 0.00 / 100.00 | 73.43 / 37.12 / 58.91 | 86.83 / 22.74 / 76.95 |
| Random Forest（13 维） | 100.00 / 0.00 / 100.00 | 93.62 / 49.50 / 34.44 | 97.22 / 49.60 / 34.22 |
| LightGBM（13 维） | 100.00 / 0.00 / 100.00 | 50.10 / 49.90 / 33.56 | 50.00 / 50.00 / 33.33 |
| LightGBM（27 维） | 100.00 / 0.00 / 100.00 | 61.85 / 49.90 / 33.56 | 62.04 / 50.00 / 33.33 |
| NestTor PAST 均值 + HGB | 100.00 / 0.00 / 100.00 | 50.20 / 49.80 / 34.30 | 49.80 / 50.20 / 33.60 |
| ET-BERT 冻结均值 | 50.22 / 46.48 / 49.26 | 48.86 / 45.77 / 48.59 | 44.65 / 50.10 / 44.35 |
| TrafficFormer 冻结均值 | 51.65 / 46.88 / 51.14 | 33.28 / 56.94 / 42.10 | 31.15 / 59.76 / 39.07 |
| YaTC 冻结均值 | 76.10 / 32.90 / 66.72 | 91.16 / 16.90 / 82.93 | 90.81 / 15.39 / 84.48 |
| NetMamba 冻结均值 | 75.69 / 32.49 / 67.12 | 81.01 / 18.41 / 81.23 | 83.73 / 15.59 / 84.13 |
| TFE-GNN 窗口监督 | 99.83 / 1.01 / 98.99 | 90.51 / 43.66 / 47.07 | 87.25 / 43.96 / 46.65 |

### 固定阈值与配对排序

单元格依次为 **FPR / TPR / 同条件对内排序率**，单位为 %。对内分数平局计半。

| 方法 | E→E | E→M | E→L |
| --- | ---: | ---: | ---: |
| TorClue（27 维） | 0.00 / 100.00 / 100.00 | 49.09 / 96.38 / 96.38 | 14.08 / 92.96 / 97.18 |
| 逻辑回归（13 维） | 0.00 / 100.00 / 100.00 | 68.21 / 93.96 / 83.50 | 34.41 / 88.93 / 90.34 |
| Random Forest（13 维） | 0.00 / 100.00 / 100.00 | 0.00 / 1.01 / 97.79 | 0.00 / 0.80 / 98.59 |
| LightGBM（13 维） | 0.00 / 100.00 / 100.00 | 0.00 / 0.20 / 50.10 | 0.00 / 0.00 / 50.00 |
| LightGBM（27 维） | 0.00 / 100.00 / 100.00 | 0.00 / 0.20 / 61.87 | 0.00 / 0.00 / 61.97 |
| NestTor PAST 均值 + HGB | 0.00 / 100.00 / 100.00 | 0.60 / 1.01 / 50.20 | 0.80 / 0.40 / 49.80 |
| ET-BERT 冻结均值 | 75.45 / 82.49 / 49.70 | 78.87 / 87.32 / 50.50 | 81.69 / 81.49 / 45.67 |
| TrafficFormer 冻结均值 | 67.00 / 73.24 / 50.91 | 69.82 / 55.94 / 34.21 | 73.64 / 54.12 / 28.77 |
| YaTC 冻结均值 | 43.66 / 77.87 / 68.41 | 26.76 / 92.96 / 91.55 | 24.35 / 93.56 / 92.15 |
| NetMamba 冻结均值 | 43.26 / 78.27 / 67.40 | 32.19 / 95.37 / 82.29 | 28.77 / 97.59 / 83.70 |
| TFE-GNN 窗口监督 | 0.60 / 98.59 / 99.80 | 1.81 / 14.49 / 88.93 | 2.01 / 14.08 / 85.92 |

## 结果判断

- **E→E 已饱和。** TorClue、13 维逻辑回归、Random Forest、两种 LightGBM 和 NestTor PAST 聚合在这批留出窗口上的 BER 均为 0%。TFE-GNN 的 BER 为 1.01%。
- **E→M 由 YaTC 和 NetMamba 取得较低的固定阈值 BER。** 两者分别为 16.90% 和 18.41%，TorClue 为 26.36%。YaTC 与 NetMamba 相对 TorClue 的配对 BER 差分别为 −9.46 和 −7.95 个百分点，站点聚类 95% 区间分别为 [−14.72, −4.01] 和 [−13.00, −3.00]。TorClue 的 AUROC 为 93.33%，固定阈值下的 FPR 为 49.09%。
- **E→L 中 TorClue 的 BER 最低，Random Forest 的 AUROC 最高。** TorClue BER 为 10.56%，YaTC 为 15.39%，差 4.83 个百分点，站点聚类 95% 区间为 [1.00, 8.60]。Random Forest 的 AUROC 为 97.22%，源阈值下的 TPR 为 0.80%。
- **新增两个深度对照呈现不同失效形态。** TFE-GNN 的早期识别很好，E→M 和 E→L 在源阈值下的 TPR 分别降到 14.49% 和 14.08%。ET-BERT 与 TrafficFormer 的冻结均值读出在 E→E 的 AUROC 分别为 50.22% 和 51.65%。该结果对应冻结骨干和窗口级线性头的配置。

## 运行与复核

远程运行目录为 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z`。原始分数和工作点见 `results-final/predictions.csv.gz` 与 `results-final/workpoints.csv`，分承载结果见 `results-final/by-carrier.csv`，文件摘要见 `results-final/receipt.json`。验证了 32,802 条预测中各方法样本身份完全相同，55 组训练与校准身份摘要一致，并独立重算了 33 组 AUROC、BER、Macro-F1、FPR、TPR 与对内排序。所有正式执行阶段使用 Conda 隔离环境和 tmux，PCAP 读取使用 uv 固定的 Scapy 2.6.1。

协议 SHA-256 为 `e622615f3a788684d7f0e87c7819b6fd64cf1f6bff039bd1edea1ca6c44681b1`，逐窗预测文件 SHA-256 为 `86b920b4ecf86c16914d0ef05f12c8aaae50bc6d7745667cc98ef8ed1557f142`。

仓库保留可直接核对的汇总指标、分承载指标、工作点和协议回执。[汇总指标](../../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/metrics.csv) · [分承载指标](../../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/by-carrier.csv) · [工作点](../../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/workpoints.csv) · [运行回执](../../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/receipt.json)

执行脚本见[外层输入重建](../../../code-results/code/data-processing/paper3_compare_w4m_inputs.py)、[预训练表示](../../../code-results/code/evaluation/paper3_compare_window_encoders.py)、[TFE-GNN](../../../code-results/code/evaluation/paper3_compare_tfegnn_windows.py)、[NestTor](../../../code-results/code/evaluation/paper3_compare_nesttor_windows.py)和[统一评分](../../../code-results/code/evaluation/paper3_compare_w4m_evaluate.py)。
