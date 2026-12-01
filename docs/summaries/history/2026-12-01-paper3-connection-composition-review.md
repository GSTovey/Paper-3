---
type: evidence-review
status: completed
date: 2026-12-01
scope: A1 closeout
---

# Paper#3 · ToP/Pure 通信连接组成核查

**A1 及补充实验正式结项。** W4m 的连接数差异有明确的路径来源。ToP 的有载荷外层 TCP 连接通向多个实际的 Tor 接入端点，Pure 的同站点交互任务大多复用一条应用代理连接。两种行为叠加在当前受控任务下，形成了接近确定的计数差。**差异方向随负载改变**，共享 W2 中反而是 Pure 常有更多外层连接。现有证据支持把 W4m 的结果作为任务条件下的机制现象。 [A1 执行报告](2026-12-01-paper3-A1-stage-dependence-report.md) · [判别证据复盘](2026-12-01-paper3-A1-discriminative-evidence-review.md)

## 一、ToP 的两条或三条外层连接对应什么

沿用 A1 的五种 TCP 配置和 497 次 ToP 运行。使用已生成的连接摘要，先以唯一 TCP SYN/SYN-ACK 序号对关联 `client_outer` 与 NAT 后的 `vps_ingress`。再以服务端连接编号关联入站源端口和出站目标。出站目标同时须出现在客户端 SOCKS 代理日志及 `pre` 端点中，并在 `vps_egress` 中有可核对的载荷流。Tor 角色由实采 SOCKS 代理配置与 `ORCONN` 控制事件共同核实。

| A1 窗口 | 有单条连接的 ToP 运行 | 两条连接运行 | 三条连接运行 | 两条或三条均可归到各自不同的 Tor 接入端点 |
| --- | ---: | ---: | ---: | ---: |
| E | 0 | 445 | 52 | 497/497 |
| M | 1 | 446 | 50 | 496/496 |
| L | 1 | 446 | 50 | 496/496 |

完整摘要与窗内连接数一致时，可由既有记录直接确定窗内角色。M、L 中直接核对的 494 次多连接运行里，492 次的所有已归属外层连接均在应用请求开始前已有记录。另两次芝加哥 VLESS + REALITY 运行在 E 有三条、M/L 各只有两条。对 `W4-vless-reality-u060-top-a01` 和 `W4-vless-reality-u078-top-a01` 按 A1 摘要核对后，仅复读了这两次的客户端外层、VPS 入口与出口 PCAP。两次均确认 E 的三条和 M/L 的两条分别通向不同 Tor 端点。 A1 逐窗账本（工作区路径 `code-results/results/diagnostics/paper3-a1-stage-dependence-20261130T172902Z/window-audit.jsonl.gz`）

**控制面证据指向了具体的 Tor 行为。** 497 次 ToP 的日志记录版本均为 Tor 0.4.9.15，均出现用途为 `CONFLUX_UNLINKED` 的已建电路。494 次可见同一 `CONFLUX_ID` 的已建电路使用不同首跳。应用开始后的成功 SOCKS5 流所关联电路，在 493 次运行里只记录到一个首跳，另 4 次记录到两个。Conflux 的预建设计与这组多入口现象吻合。原始记录提供了物理连接到接入端口、控制事件到中继身份两套关联，缺少可靠的端口与身份一一绑定。具体哪条外层连接承载网页数据、预建或维护事件，以及实际网页流是否在多个路径间分流，均保留为未决。 [Tor 通道规范](https://spec.torproject.org/tor-spec/channels.html) · [Tor 控制协议事件](https://spec.torproject.org/control-spec/replies.html) · [Conflux 设计，第 2 节与第 2.4 节](https://spec.torproject.org/proposals/329-traffic-splitting.html)

Hysteria 2 提供了观察单位的参照。在全程仅有一个外层 UDP 会话、且可核对端点的 78 次 ToP 运行中，71 次对应两个 Tor 接入目标、7 次对应三个。A1 的 Hysteria 2 中、后段均见单一外层会话。同样的多目标转发可映射到不同数量的外层连接。 [实采承载范围](../../ideas/history/2026-12-01-paper3-carrier-scope-reassessment.md)

## 二、Pure 为什么大多只有一条外层连接

W4m 交互客户端在一个持久 HTTP 会话中反复读取同一目标，记录每次成功响应的本地套接字，并允许连接关闭后的重试。每类各 497 次运行中，**Pure 与 ToP 均各有 486 次**的全部请求记录在同一应用侧套接字。Pure 的应用侧套接字接本地代理，ToP 的应用侧套接字接 Tor SOCKS 端口。采集程序在每个 ToP 任务内启动 Tor 进程，等引导完成再发起应用请求，活动与地区的 Tor 缓存目录可跨任务复用。 [W4m 客户端](../../../code-results/code/data-processing/paper3_interactive_workloads.py) · [采集程序](../../../code-results/code/data-processing/paper3_regional_capture.py)

尽管应用端的复用数量接近，代理外层的组成不同。Pure 在 M、L 分别有 492、493 次只有一个有载荷外层连接，两窗各有 481 次能把该连接完整关联到同一条应用代理路径及请求套接字。M 的 5 次、L 的 4 次两连接例外均有应用重连或重试记录。这里的单连接来自 W4m 的同目标、持久会话及其实测复用行为。ToP 的多个外层目标对应该运行中彼此不同的 Tor 接入端点。 [采集数据交接](2026-11-11-paper3-capture-data-handoff.md)

## 三、W1、W2 是否有相同差异

为统一计数，从各自完整记录的 `client_outer` 摘要中统计有载荷的、指向登记代理端点的 TCP 连接。表中是**全程**同条件类别对，和 A1 的单个 10 秒窗口各有自己的分母。W1 用已有开发配对中的四种基础 TCP，W2 和 W4m 加入 VLESS + REALITY。

| 负载 | 类别对 | Pure / ToP 中位连接数 | ToP 更多 | 相等 | Pure 更多 |
| --- | ---: | ---: | ---: | ---: | ---: |
| W1 | 1,267 | 2 / 2 | 433（34.2%） | 634（50.0%） | 200（15.8%） |
| W2 | 296 | 11 / 2 | 3（1.0%） | 15（5.1%） | 278（93.9%） |
| W4m | 497 | 1 / 2 | 481（96.8%） | 9（1.8%） | 7（1.4%） |

W1 的 1,218/1,267 次和 W2 的 290/296 次 ToP，可把全程有载荷外层连接逐条归到不同的 Tor 接入端点。同类多目标转发在这两批新启任务中也可见。W1 的 Pure 可在同一文档任务中跟随重定向，单个应用任务也可产生多条代理连接。W2 的网页任务为资源分别建立子会话，允许同源资源并行获取。其 296 次 Pure 均能从客户端及代理日志对上应用转发路径。只看三负载共有的四种 TCP，W2 的 236 对中有 222 对是 Pure 更多，W4m 的 397 对中有 384 对是 ToP 更多。两者的方向差异在相同承载组中仍然存在。 [W1/W2 请求实现](../../../code-results/code/data-processing/paper3_workload_client.py) · 既有开发配对与可用范围（工作区路径 `code-results/results/main-experiments/paper3-budgeted-transfer-rq1-20261130T155743Z/scope-summary.json`）

进一步取芝加哥同承载、同实际注册域在三负载均有合格记录的 8 个组合。保留各负载原配对，W1 部分组合有重复访问。

| 负载 | 原类别对 | ToP 更多 | 相等 | Pure 更多 |
| --- | ---: | ---: | ---: | ---: |
| W1 | 14 | 7 | 7 | 0 |
| W2 | 8 | 0 | 0 | 8 |
| W4m | 8 | 8 | 0 | 0 |

共同站点的小样本也出现 W2 与 W4m 的方向翻转。由于这些仍是不同批次，这支持差异依赖任务条件的判断，单个生成变量的独立效应仍无法由此估计。W4m 的计数判别力也只解释这一任务上的高分，既有 W1 与其他轮次应按各自输入和队列解释。 [A1 判别证据复盘](2026-12-01-paper3-A1-discriminative-evidence-review.md)

## 四、C4 常驻会话的历史证据

C4 在同一代理／Tor 进程内连续访问 12 站。G3 已评价 212 个会话，四种基础 TCP 为 157 个。其中 60 个 ToP 会话对应 139 条候选流，97 个 Pure 会话对应 2,393 条，折合每会话 2.32 与 24.67 条。这里的流级分母含有在第七次请求锚点前已经结束或随后无法评分的候选流。Stage 3 的历史逐会话材料则是按空闲间隔切出的活动组，只保留起止、字节和请求重叠等字段。两份材料都缺少同一时长窗口内的有载荷连接计数及连接角色。因此，**C4 只能提供会话级候选流方向相反的历史参照，当前记录不足以判断 A1 的 10 秒窗口现象在常驻状态下是否复现。** C4 的其余 261 个会话属于保护范围。 [G3 流级分母](../../../code-results/results/diagnostics/paper3-m1-20261123T090709Z-g3-r1-m0-prime/main_flow_metrics.csv) · [C4 历史会话与活动组](2026-11-30-paper3-carrier-transformation-stage3-report.md)

## 证据范围与结项判断

连接差的两端现在均有独立证据。W4m 中额外的 ToP TCP 流是真实的 Tor 接入转发，Pure 的常见单流由该任务的持续同目标会话保留下来。Conflux 电路活动是已观察到的机制线索。计数方向在 W2 和 W4m 之间翻转，对常驻同口径的证据仍不足。因此，现有高可分性适用于这批 W4m 条件，跨负载或跨状态的通用 ToP 指纹主张需要对应的独立证据。A2、A3 暂缓，Hysteria 2 现象随 A1 保留。

核查共使用 4,300 份既有授权运行记录。W1 为 RQ1 已冻结的 `coverage/allowed-pairs.jsonl.gz`，SHA-256 为 `1b0f4d9b4bb2872184df56084759a3a7d04cc67aed43c60bb68fefa9dac494ba`。W2 为已验收的 C2/C5 共享 W2 开发队列 `c2-w2-site-coverage/metadata/eligible_cohort.json`，SHA-256 为 `1b9ce7fb1b2d695fae5b3d707ba681f4af9126642c425b6e630b9318d9c65567`。W4m 的 1,174 次运行取自 A1 共同样本账本，SHA-256 为 `5de6dcb7b43151d64de033640e446a697fa178c2bafeb184f0c9ff86f0657952`。按原运行身份查阅 `result.json`、两端代理日志、应用结果与已录 Tor 控制事件。帧级核验限于第一节两个例子的六份视角文件。 A1 冻结协议与运行收据（工作区路径 `code-results/results/diagnostics/paper3-a1-stage-dependence-20261130T172902Z/receipt.json`）
