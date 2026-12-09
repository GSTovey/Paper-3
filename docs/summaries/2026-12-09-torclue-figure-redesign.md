# TorClue 实验图重绘与原图对照

2026-12-09。以 `7860739` 为对照稿。先绘制 Fig. 7、Fig. 9 和 Fig. 4 三张样板，在论文实际插图尺寸核对后，将统一的线型、标记、字号和配色用于 Fig. 3–12。Fig. 1 和 Fig. 2 的矢量文件校验值与对照稿相同。 [对照版本](https://github.com/GSTovey/Paper-3/tree/78607392a4b317231c4d88b178497b1581d3c828/paper-writing) · [重绘后的论文 PDF](../../paper-writing/latex/paper3.pdf)

## 逐图对应关系

核对了知识库摘图和原始论文 PDF。Tracegram 热力图摘图的文件名标作 Figure 3，下表采用正式 PDF 的编号 Fig. 4。

| TorClue 图 | 学习的原图 | 用在本次重绘中的画法 |
| --- | --- | --- |
| [Fig. 3](../../paper-writing/hand-drawn/torclue-evidence-construction.pdf) 真实轨迹 | Cross-layer RTTs Fig. 3，Encapsulated TLS Handshakes Fig. 3 | 对齐两种通信案例，用轻色区分交换区间。保留原始载荷竖线和确认点，并放大 ToP 在 0.521–0.541 s 的事件簇。 |
| [Fig. 4](../../paper-writing/figures-drawing/torclue-condition-dependence.pdf) 观察跨度与干预 | Encapsulated TLS Handshakes Fig. 6，Holmes Fig. 9 | 离散配置采用独立标记。将两种 AnyTLS 干预分列为森林图，扩窗结果分行，并用实心和空心柱区分特征代入与实测结果。 |
| [Fig. 5](../../paper-writing/figures-drawing/torclue-window-comparison.pdf) 十秒窗口横评 | Tracegram Fig. 4 | 热力图用统一色阶呈现结构，只标每个承载的最低 BER。AUROC 和 BER 按相同的方法顺序逐行放置 Early、Middle、Late 三组标记。 |
| [Fig. 6](../../paper-writing/figures-drawing/torclue-alignment.pdf) 观测起点与位置 | Tracegram Fig. 3，Cross-layer RTTs Fig. 8 | 用两行小多图区分起点变化和位置变化。共享 BER 轴和图例，以不同线型和符号区分方法。 |
| [Fig. 7](../../paper-writing/figures-drawing/torclue-two-unit-states.pdf) 局部排序翻转 | Cross-layer RTTs Fig. 7，Tracegram Fig. 4 | 用边际分布和带置信区间的四视角配对效应解释方向翻转。下排保留完整二维状态分布，共用色条。 |
| [Fig. 8](../../paper-writing/figures-drawing/torclue-local-composition.pdf) 行为组成 | Cross-layer RTTs Fig. 7 | 将中心位置与离散程度放在同一行。前两个视角共享对数尺度，直接标出载荷均长的中位数和四分位区间。 |
| [Fig. 9](../../paper-writing/figures-drawing/torclue-decision-performance.pdf) 多预算性能 | Holmes Fig. 8，Encapsulated TLS Handshakes Fig. 6 | 用线型、标记和共享图例区分多条曲线，并用浅色标识重点区间。下排放大 3–10 s 的区间，共点采用原坐标上的嵌套标记。 |
| [Fig. 10](../../paper-writing/figures-drawing/torclue-transfer.pdf) 迁移 | Tracegram Fig. 4 | 矩阵共用一条色阶。将固定的 TorClue-Global 结果排为独立单行，承载结果改为横向配对点图。 |
| [Fig. 11](../../paper-writing/figures-drawing/torclue-efficiency.pdf) 效率与状态 | Tracegram Table 6，ECHO Tables 14–15 | 分列处理时间和存储成本，相同方法横向对齐。图例区分事件处理、TCP 重放、行为状态和原生缓冲。吞吐精确值沿用附录 Table XI。 |
| [Fig. 12](../../paper-writing/figures-drawing/torclue-cumulative-decisions.pdf) 累计正确决定 | ECHO Fig. 9 | 沿时间轴呈现累计决定比例。沿用已有阶梯数据，用参考线标出两秒定时终点，并放大两个临近端点。 |

十秒横评表的分组表头和精确数值排版参考 SoK 的 Tables 4–5。调整了主文和附录部分数值表的小数点对齐。 [SoK 原文](https://arxiv.org/abs/2503.20093)

## 原文入口与验收

- Holmes Fig. 8–9 位于知识库原文的印刷页 2006。 [Holmes 原文](https://arxiv.org/abs/2407.00918)
- Cross-layer RTTs Fig. 3、7–8 分别在 PDF 第 4 和第 9 页。 [NDSS 正式 PDF](https://www.ndss-symposium.org/wp-content/uploads/2025-966-paper.pdf)
- Encapsulated TLS Handshakes Fig. 3 和 Fig. 6 分别在印刷页 2692 和 2698。 [USENIX 原文](https://www.usenix.org/conference/usenixsecurity24/presentation/xue-fingerprinting)
- Tracegram Table 6 在印刷页 6136，Fig. 3–4 在印刷页 6138。 [USENIX 原文](https://www.usenix.org/conference/usenixsecurity26/presentation/qu)
- ECHO Fig. 9 和 Tables 14–15 分别在知识库作者版 PDF 的第 11 页和第 19–20 页。 [ECHO 作者版](https://arxiv.org/abs/2406.01852)

以冻结 CSV 和轨迹 JSON 绘制并复核各图。对照了 Fig. 7 的四个联合分布及其边际统计、Fig. 9 的完整性能曲线、Fig. 12 的阶梯数据和全部 14 张表的数值。10 张重绘图通过画布边界和文字碰撞检查，并完成灰度、绿色弱模拟和双栏 PDF 逐页复核。XeLaTeX 输出 15 页，包含 12 张矢量图和 36 条参考文献，字体已嵌入。 [构建与绘图源码入口](../../paper-writing/latex/README.md)
