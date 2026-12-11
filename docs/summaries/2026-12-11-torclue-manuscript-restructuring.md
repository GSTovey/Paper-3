# TorClue 稿件重构摘要

2026-12-11。以 [704ae3c](https://github.com/GSTovey/Paper-3/tree/704ae3c6e58719f0405a302cd6c015ae818967d9/paper-writing) 为对照。当前交付为 [英文 PDF](../../paper-writing/latex/paper3.pdf)、[英文 LaTeX](../../paper-writing/latex/paper3.tex)、[中文 LaTeX](../../paper-writing/latex/paper3-zh.tex) 及 [图表与构建入口](../../paper-writing/latex/README.md)。

## 主线与术语

正文依次为 Introduction、Background、Methodology、Experimental Setup、Evaluation 和 Conclusion，附录继续提供复现细节与统计区间。方法的任务设定写入框架概览，原 Discussion 的解释并入三个 RQ，部署条件置于 Evaluation 末尾。正文按通信条件、行为组织及有限时间内的识别组织证据。

NestTor 在混合流量的单条外层 TCP 流上分别判断代理和 Tor，其文献描述保留完整流和固定包数前缀两种输入。TorClue 以已知代理承载下的应用访问为单位，用方向长度编码（Directional Length Code，DLC）表达跨连接前缀和单条连接上的双向交换。早期识别取决于交换何时确认以及前缀何时达到观察预算。四个模块为 Directional Encoding（方向编码）、Prefix Modeling（前缀建模）、Exchange Modeling（交换建模）和 Early Identification（早期识别）。TorClue-Global、TorClue-Local、TorClue-Confirm 仍用于首次定义、图例和对照表。

| 归档标识 | 论文名称 | 中文 |
| --- | --- | --- |
| W1 | Single Request（SR） | 单文档请求 |
| W2 | Page Load（PL） | 页面加载 |
| W4m | Repeated Requests（RR） | 重复请求 |

## 基线与图表

- Fig. 5 保留四面板。(a)–(b) 的 978 和 990 次访问上，已有同协议结果覆盖 TorClue-Global、ECHO 和 NestTor。(c)–(d) 的同一批 627 次访问另含 Length Statistics。其他已归档横评基线使用各位置 994 个固定十秒窗口，访问支持、窗口和源侧工作点与 Fig. 5 不同。本文沿用已有的同协议方法。 [起点与位置结果](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv) · [固定窗口横评协议](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/protocol.json)
- Table II 仍为通栏，保留三个位置、八种方法、五项指标，统一指标表头和小数点对齐，逐列标记最优及并列值。120 个单元格与冻结结果一致。 [前缀结果](../../code-results/results/diagnostics/paper3-torclue-strengthening-20261208T082902Z/ten-second-global.csv) · [外部基线结果](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/metrics.csv)
- Fig. 4 用单栏左右两图展示特征代入与配置干预。Fig. 6 在单栏内分为两排，上排并列展示两个起点的编码分布，下排以横轴列出四视角，用竖柱展示配对效应。Fig. 7 以单栏两排呈现方向均长和前缀组成，Fig. 10 分两排呈现单线程耗时与状态。Fig. 5、8、9 在两份 LaTeX 中均以 6.4 英寸宽度居中，图高也相应缩短。Fig. 3 补充 DLC 标记，Fig. 9 使用 SR、PL、RR，附录热图区分零频数和无效格。 [绘图代码与图源](../../paper-writing/latex/README.md#data-behind-the-figures)

## 构建与作者图稿

英文稿以 XeLaTeX 构建为 15 页，含 13 张矢量图、14 张编号表和 37 条参考文献。已逐页检查双栏、图表、公式、书签及字体，未见未定义引用、缺字或溢出。日志有一条首页纵向填充提示，页面元素完整。两份源码的编号公式、算法条件、表格数值及引用已静态核对。中文本轮仅交付同步后的 LaTeX，既有中文 PDF 保留为 704ae3c 的历史构建。

Fig. 1 和 Fig. 2 保留原图，待作者手绘替换。Fig. 1 需标出 Pure Proxy、Tor-over-Proxy（ToP）及共同的客户端到代理观察链路。Fig. 2 采用 Directional Encoding、Prefix Modeling、Exchange Modeling、Early Identification 四个标签，并表示前缀和交换先各自选取事件集合，再调用相同的 DLC 编码，最终由确认时刻与截止时间决定标签。 [现用 Fig. 1](../../paper-writing/figures-drawing/torclue-motivation.pdf) · [现用 Fig. 2](../../paper-writing/hand-drawn/torclue-pipeline.pdf)
