# TorClue 投稿前 P0–P2 修改摘要

2026-12-11。对照基准为 [f6b817d](https://github.com/GSTovey/Paper-3/commit/f6b817de7575df082fd277df2465eb1001fbe33b)。交付入口包括 [15 页英文 PDF](../../paper-writing/latex/paper3.pdf)、[英文 LaTeX](../../paper-writing/latex/paper3.tex) 和 [中文 LaTeX](../../paper-writing/latex/paper3-zh.tex)。

## P0 叙事与交换构造

摘要和引言围绕已知代理上的有限时间识别展开。方法先定义方向长度编码，再说明前缀和交换各自怎样组织事件，最后集中描述截止规则与确认规则。引言中的上游代理配置场景依据 Tor Browser 官方说明。[Tor Browser 文档](https://support.torproject.org/tor-browser/getting-started/first-launch/#other-options)

Fig. 3 比较了单栏方向事件带与真实字节柱两种样稿，采用前者。上层标出跳过的首段、两个交换和两次确认，下层列出同一对真实访问的前缀、交换和最小编码。根据该样本的完整归档事件复算，ToP 的结果为 3、(3, 0)、0，纯代理为 2、(3, 1)、1。两次确认均与对应方向段的首个事件一致。[Fig. 3 矢量图](../../paper-writing/hand-drawn/torclue-evidence-construction.pdf) · [绘图代码](../../paper-writing/hand-drawn/torclue_evidence_figures.py) · [配对样本](../../paper-writing/figures-drawing/torclue-matched-example.json)

## P1 图表与基线

- Fig. 4、6、7、10 在单栏内按最终尺寸检查。Fig. 6 比较了左右布局与两排布局，保留作者确认的上排并列 (a)、(b) 和下排通宽 (c)，四视角仍位于横轴。Fig. 5、8、9 沿用紧凑通栏尺寸。Fig. 8 的放大区保留原始数据坐标，附录累计判决图保留单次回放的阶梯。
- 十张结果图的绘制数值、掩码和统计区间与基准逐项比对。正文 Table II 的 120 项指标及最优标记与固定十秒窗口归档一致，Table III 将观察预算和访问数分行标出。[绘图与结果索引](../../paper-writing/latex/README.md#data-behind-the-figures)
- Fig. 5 的起点比较保留 TorClue-Global、ECHO 和 NestTor，窗口位置比较另含 Length Statistics。同协议结果分别覆盖 489 对、495 对和 627 次访问。额外横评结果使用每位置 994 个固定十秒窗口，因访问集合、窗口与阈值协议不同而未合并。[起点与位置结果](../../code-results/results/diagnostics/paper3-torclue-refinement-20261207T030304Z/mechanism/mechanism-metrics.csv) · [十秒横评协议](../../code-results/results/main-experiments/paper3-w4m-horizontal-comparison-20261202T021206Z/protocol.json)

## P2 双语与出版验收

按 RQ 校准实验与结果的对应关系，写清排序方向与阈值性能、源侧误报约束与目标侧实测误报，以及处理耗时与观察时延的区别。中英文两份 LaTeX 的六条编号公式、算法伪代码、14 张表的数值、13 张图引用及 37 项引用均已核对。中文本轮交付同步后的源码，既有中文 PDF 为历史构建。

参考文献之后接附录，末页按模板连续排版。英文稿用 XeLaTeX 构建，逐页检查了 15 页版面，图为矢量，字体均已嵌入。编译日志无缺字、悬空引用或排版溢出。Fig. 1、2 沿用现有插图，待作者手绘替换。
