# TorClue 比较方法与评测口径

2026-12-14 · [英文稿](../../paper-writing/latex/paper3.pdf) · [中文实验设置](../../paper-writing/latex/paper3-zh-experiments.tex) · [中文结果](../../paper-writing/latex/paper3-zh-results.tex)

## 比较由研究问题决定

| 要回答的问题 | 比较对象与输入 | 论文位置 |
|---|---|---|
| 同一长度的窗口后移，哪些表示仍然有效？ | 仅用前缀、NestTor、ET-BERT、YaTC、TrafficFormer、NetMamba、TFE-GNN、LightGBM。早段拟合和选阈值，中段和后段不重训。四种预训练编码器的权重固定，使用访问级分类器。 | Table II |
| 两种粒度各自解决哪些错误？ | 在相同事件与确认帧上比较不同聚合方式，再逐访问核对前缀和交换的判决。三项消融分别为仅用前缀、仅用交换和前缀检查。 | Tables III、IV、VI |
| 允许针对观察时长训练时，谁能更早决定、代价多大？ | 各图表均依次展示 TorClue、置信度级联、NestTor、ET-BERT 和 ECHO。比较单次回放、七档时限、六向负载迁移、未决率、处理耗时和吞吐率。 | Figs. 7–10、Tables V、IX、XIII |

Table II 的早、中、晚十秒窗口实验不提供 NetMamba 或 YaTC 的两秒提前退出性能。Table V 的三个外部方法使用访问级适配。NestTor 逐预算重新训练 HGB，ET-BERT 逐预算重新拟合逻辑回归，ECHO 每个检查时刻都有分类器。默认 TorClue 跨预算复用两个阈值，设计阶段使用了本项目的开发数据。源侧校准结果独立列出，目标侧 FPR 据实计算。

## 本地原文范围

在 Traffic_Papers 的原文目录中确认了 [ET-BERT](../../../Traffic_Papers/00-inbox/PDFs/2022-WWW-ET-BERT__A_Contextualized_Datagram_Representation_with_Pre-training_Transformers_for_Encrypted_Traffic_Classification.pdf)、[YaTC](../../../Traffic_Papers/00-inbox/PDFs/2023-AAAI-Yet_Another_Traffic_Classifier_a_Masked_Autoencoder_Based_Traffic_Transformer_With_Multi-level_Flow_Representation.pdf)、[NetMamba](../../../Traffic_Papers/00-inbox/PDFs/2024-ICNP-NetMamba__Efficient_Network_Traffic_Classification_via_Pre-training_Unidirectional_Mamba.pdf)、[TrafficFormer](../../../Traffic_Papers/00-inbox/PDFs/2025-S&P-TrafficFormer_An_Efficient_Pre-trained_Model_for_Traffic_Data.pdf)、[NestTor](../../../Traffic_Papers/00-inbox/PDFs/2026-myPaper-TNSM-NestTor_Detecting_Tor-over-Proxy_Traffic_with_Factorized_Decisions.pdf) 和 [ECHO](../../../Traffic_Papers/00-inbox/PDFs/2025-ICNP-Non-uniformity_is_All_You_Need__Efficient_and_Timely_Encrypted_Traffic_Classification_With_ECHO.pdf)。未在库中定位到 TFE-GNN 和 LightGBM 的独立原文，本轮沿用已有表格结果，没有为它们运行复现实验。仅有他文引述不视为本地已有原文。

库内 ECHO 之外另有三份解析文本在参考文献中直接列出该标题。出现引用不代表用作比较基线。ECHO 在本文承担定时置信度退出对照，不作为其他任务的统一标准。现有适配已经足够，无需额外开展分箱搜索或重新训练。

## 既有定时退出结果的独立核对

对照 ICNP 2025 原文第 7 节和[作者实现](https://github.com/echo-traffic/ECHO_traffic_classification/tree/3d2de27445bf15342761f2a2fc58d353635b3e92)，本项目采用方向分布和逻辑回归。原实现按流评测，本文按访问聚合外层可见事件，使用统一的 SYN 起点、站点隔离和七个检查时刻。每折以五秒源侧前缀选取帧长分箱，共 200 次搜索，五折中有两折选中了均匀分箱。默认退出置信度取源侧校准折均匀参照的准确率减 0.05 后保留两位小数。源侧 1% 和 5% 约束是项目统一校准协议。

使用[只读脚本](../../code-results/code/evaluation/torclue_scheduled_exit_audit.py)核对[归档参数和决策](../../code-results/results/diagnostics/torclue-scheduled-exit-audit.json)，用 35 组系数恢复 994 次 RR 访问、七个时限和三个设置，共 20,874 条判决及对应时间，全部一致。默认两秒时，763 次在一秒退出，166 次在 1.5 秒退出，61 次在两秒判决，4 次未决。原始站点留出脚本以远端回执为准，本地同名旧文件的内容对应远端跨负载多进程脚本。

以下只用于判断是否还需要进一步复现，不计入论文主结果。

- 取消提前退出，固定两秒输入和默认末端阈值。分别使用在 1、1.5、2、3、4、5、10 秒训练的单个分类器，召回率为 94.37%、98.59%、97.99%、94.16%、81.49%、58.75%、2.01%。这项检验改变了判决机制。十秒分类器直接读两秒特征的退化不能当作完整 ECHO 失效的证据。
- 两秒时可评分的纯代理与 ToP 访问，事件数中位数各为 16 和 38。在三个检查时刻双方均可评分的 438 对上，将各时刻两条记录的直方图总量各自缩放到配对均值，保留每条记录的相对分布。原判决规则的准确率由 99.09% 变为 94.06%。这是合成输入敏感性检查，不能据此断定采集环境是主要原因。
- [NestTor 的对应诊断](torclue-nesttor-prefix-audit.md)表明其十秒训练模型直接读两秒输入也有明显退化。原始全流模型、固定时长分类器和按预算训练的分类器必须分开解释。

## 可支持的优势

1. 在固定十秒早段窗口，前缀规则 BER 为 3.22%，低于四种固定编码器的访问级适配。窗口移至后段，YaTC 与 NetMamba 反超。
2. 两秒内完整 TorClue 与按预算重训的 NestTor 共同判对 466 次 ToP。TorClue 提前判定其中 453 次，全部共同正确样本的中位节省为 0.619 秒。NestTor 的整体召回率更高，误报率更低。
3. 五秒六向跨负载中，完整 TorClue 的平均正确覆盖率在六个方向均超过冻结编码器的 ET-BERT，在两个方向超过 NestTor。PL 到 RR 时，TorClue 和 NestTor 均识别出全部 397 次 ToP，分别误报 31 和 246 次。仅用前缀的成绩另列。
4. 在 100 次两秒 RR 前缀的单线程测量中，TorClue 从端点已确定的 TCP 帧到判决计算的中位耗时为 0.156 ms，低于三个外部限时方法及置信度级联。这不含等待数据到达的时间。
