# TorClue · 行为判别依据的稳定性与机制溯源

2026-12-03 · paper3-torclue-behavioral-evidence-20261203T053437Z

W4m 中后段双单连接短窗的高可分性，可以由双向载荷长度的四项统计解释。上行均长差在本地代理入口已经出现，经过五种 TCP 承载后仍大体保留判别方向，封装与传输改变了具体可见长度。**可迁移的行为量取决于观察位置。** 双向相对量能明显改善三个负载之间的起始窗迁移，而中后段的稀疏观测仍更受益于绝对长度。本轮结果支持把双向长度关系作为起始窗的后续候选，论文主方法继续待定。[研究计划](../../ideas/history/2026-12-03-torclue-behavioral-evidence-stability-plan.md)

## 1. 最小判别信息

### 载荷长度的含义

每个 TCP 事件的长度是该帧在**当前窗口、当前连接及方向**上新增的 TCP 序列空间字节数，单位为 B。同一窗中重复覆盖的字节扣除，完全重复的帧贡献零事件。长度均值是逐事件先算 $\log(1+\ell)$ 再取均值，长度离散度是这些值的总体标准差。只有一个事件时标准差为零。方向无事件时基础均值和标准差都编码为零。方向支持分析另以实际上、下行事件数确定分母。TCP 的分段及 Tor 通道在 TLS 上的记录边界处于不同协议层，特征的物理粒度由捕获到的 TCP 帧和窗口内序列覆盖决定。[特征实现](../../../code-results/code/evaluation/paper3_structure_feasibility.py) · [窗口事件实现](../../../code-results/code/data-processing/paper3_a1_stage_data.py) · [RFC 9293](https://www.rfc-editor.org/rfc/rfc9293.html) · [Tor 通道 cell 规范](https://spec.torproject.org/tor-spec/cell-packet-format)

原五折覆盖 100 站和 497 个真实对，拟合、验证、测试按站点为 60/20/20。V3 的每次访问总权重为 1。单阈值方向由拟合站点确定，工作点由源验证确定。AUROC 在折内计算后按可比较的正负样本对数加权，配对胜率只比较同一真实类别对，平局计半。表中每格为 **AUROC / BER**，单位为 %。[逐窗范围与工作点](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/minimal/receipt.json) · [完整最小模型表](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/minimal/metrics.csv)

| 表示 | 5 秒 M 双单连接，102 对 | 5 秒 L 双单连接，95 对 | 5 秒 M 全部，994 窗 | 5 秒 L 全部，993 窗 |
| --- | ---: | ---: | ---: | ---: |
| F0 · 仅连接数 | 50.00 / 50.00 | 50.00 / 50.00 | 89.45 / 10.56 | 90.23 / 9.78 |
| F1 · 上行均长单阈值 | 85.65 / 14.22 | 80.49 / 17.89 | 81.49 / 15.29 | 81.98 / 15.09 |
| F1 · 上行均长 L2 LR | 85.65 / 14.22 | 80.49 / 17.89 | 81.49 / 15.29 | 81.98 / 15.09 |
| F1 · 上行均长树 | 95.33 / 13.73 | 90.22 / 16.32 | 93.93 / 15.19 | 94.25 / 14.79 |
| F2 · 双向均长 | 97.93 / 6.37 | 92.01 / 14.21 | 94.95 / 9.96 | 94.94 / 10.07 |
| F3 · 双向均长及离散度 | **99.77 / 1.47** | **97.57 / 2.63** | 98.88 / 3.02 | 98.93 / 2.82 |
| F4 · F3 加字节量和事件数 | 99.17 / 1.96 | 98.47 / 3.68 | 98.93 / 3.42 | 99.03 / 2.92 |
| F5 · D3 去四个绝对长度统计 | 98.07 / 15.69 | 97.94 / 13.68 | 98.15 / 12.68 | 97.78 / 12.09 |
| F6 · F5 再去双向总字节量 | 69.09 / 37.75 | 65.89 / 41.58 | 87.78 / 25.65 | 88.61 / 25.50 |
| F7 · 冻结 D3 | 99.26 / 8.33 | 99.05 / 10.00 | 99.14 / 6.24 | 99.28 / 6.45 |
| F8 · 冻结 D1 | 99.63 / 6.37 | 98.63 / 9.47 | 99.10 / 4.33 | 99.49 / 4.33 |

单变量树控制覆盖四个长度坐标。上行均长最强，另外三个坐标的单变量树在双单连接窗的 AUROC 最高为 72.75%。上行均长的真实配对胜率为 95.10% 和 96.84%，同窗内强方向与跨配对分布重叠同时存在。加入双向离散度后，F3 相对 D3 的 BER 差为 −6.86［−11.11，−3.06］和 −7.37［−11.58，−3.45］个百分点。AUROC 差为 +0.51［−0.16，2.94］和 −1.48［−4.46，0.13］个百分点，区间同时容许排序改进与损失。全体单连接窗的分母为 596 和 590，F3 的 BER 为 2.92% 和 2.42%。[单坐标树对照](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/single-length/single-tree-metrics.csv) · [按站点重采样差值](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/minimal/contrasts.csv)

在两类都恰有一个上行事件的 41、32 个真实对中，F3 的 BER 均为 0，单上行长度的树仍有 13.41% 和 14.06% BER。两类均至少有两个上行事件的对只有 14、16 个，两类均无上行或均为单方向的完整对均为零。F5 仍可从总字节量、事件数及相对长度识别个案，F6 保留事件量、间隔及相对边际，仍可能间接携带长度。F5 到 F6 的下降把双向字节规模确定为直接长度之外的重要替代来源。[事件支持与逐特征分布](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/minimal/feature-profiles.csv) · [稀疏子集](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/minimal/metrics.csv)

### 哪些数值被模型使用

5 秒 M 双单连接窗中，ToP 有 174 个上行事件，558、570 和 1072 B 共占 164 个（94.25%）。Pure 的 127 个上行事件中，最常见的 408 B 占 13 个。两类下行均大量出现在 1288 B，分别为 Pure 153/288 和 ToP 243/434。在五折中，F1 单阈值均为正向，边界落在对数尺度 6.043–6.085。F1 树每折五个最高增益上行分裂点的中位数为 6.05–6.08，D3 对应值为 6.31–6.32。首轮长度组归因解释了定位线索，各模型实际使用的边界还取决于其余输入。不同承载、窗口和长度带的频数及分裂点均有记录。[载荷频数](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/mechanism/payload-frequencies.csv) · [树分裂](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/minimal/length-splits.csv) · [源方向与阈值](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/minimal/source-workpoints.csv)

## 2. 跨条件稳定性

### 留一代理承载

W4m 的五种 TCP 承载中，5 秒双单连接 M/L 的上行均长方向均为 ToP 较大。单条上行长度的配对胜率范围在 M 为 90.48%–100%，在 L 为 94.74%–100%。留一承载时，训练和验证都排除目标承载，同时按原站点折排除测试站点。每种承载的可比对数较少，表内为折外点估计。D3 的 M/L BER 分别横跨 0–14.29% 和 3.12%–10.53%。[逐承载配对](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/minimal/feature-profiles.csv) · [留一承载完整指标](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/stability/metrics.csv) · [各留出拟合的分裂点](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/stability/carrier-length-splits.csv)

| 留出承载 | M / L 真实对 | F3 M AUROC / BER | F3 L AUROC / BER |
| --- | ---: | ---: | ---: |
| Shadowsocks | 22 / 15 | 100.00 / 2.27 | 100.00 / 0.00 |
| Trojan | 13 / 16 | 100.00 / 0.00 | 96.97 / 3.12 |
| VMess | 25 / 23 | 100.00 / 2.00 | 96.58 / 4.35 |
| VLESS | 21 / 22 | 97.98 / 2.38 | 96.23 / 4.55 |
| VLESS + REALITY | 21 / 19 | 100.00 / 2.38 | 100.00 / 0.00 |

### 负载及批次变化

三负载比较限 SS、Trojan、VMess、VLESS 的同起点 5 秒 E 窗。W1、W2、W4m 的可评分目标分别为 2,466、465、794 窗，真实对分别为 1,200、229、397。所有九个源到目标组合均按站点隔离。W4m→W1/W2 的 F1 单阈值在两目标仍有 99.90%/99.94% AUROC，真实对的原始上行均长胜率为 99.83%/100%。E 窗 Pure 上行对数均长中位数在 W1/W2/W4m 分别为 5.37、5.46、5.65，ToP 为 6.16、6.16、6.15。阶段进入 M/L 后，W4m 双单连接 ToP 对应中位数为 6.33。原始均长方向与固定多变量分数的稳定性可以不同。[跨负载分布](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/stability/feature-profiles.csv)

| 源 → 目标 | F1 单阈值 BER | F3 AUROC / BER | D3 AUROC / BER |
| --- | ---: | ---: | ---: |
| W1 → W1 | 0.50 | 100.00 / 0.25 | 100.00 / 0.21 |
| W1 → W2 | 1.73 | 100.00 / 0.43 | 100.00 / 0.87 |
| W1 → W4m | 6.17 | 99.99 / 0.76 | 100.00 / 0.50 |
| W2 → W1 | 0.32 | 99.96 / 0.49 | 99.99 / 0.12 |
| W2 → W2 | 0.85 | 99.93 / 0.65 | 99.94 / 0.65 |
| W2 → W4m | 1.26 | 100.00 / 1.01 | 100.00 / 1.13 |
| W4m → W1 | 5.01 | 94.59 / 38.05 | 99.80 / 27.09 |
| W4m → W2 | 7.84 | 94.53 / 33.32 | 98.25 / 43.67 |
| W4m → W4m | 6.80 | 99.94 / 2.27 | 99.98 / 0.13 |

W4m→W1/W2 的 F3 原工作点 FPR 为 73.07%/61.14%，诊断性目标最优 BER 为 5.00%/5.69%。D3 在两目标的诊断性最优 BER 为 1.24%/2.53%，原工作点的 FPR 为 54.18%/87.34%。此前五承载源训练的 D1 同样保留 99.75%/99.45% 的 AUROC，原工作点 BER 为 35.50%/48.25%。因此，D1/D3 的主要失败是分数相对源阈值偏移，F3 同时损失一部分排序。放到严格完整预算窗，W4m→W1/W2 的 F3 BER 为 41.00%/33.31%，偏移持续存在。W2 和 W4m 的比较对应负载和批次的共同变化。[固定及诊断工作点](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/stability/metrics.csv) · [原 D1 迁移](2026-12-03-torclue-structure-conditioned-behavior-report.md)

双单连接跨负载主要缺口在支持。W1/W2 的 1 秒 E 有 66/15 对，2 秒 E 只剩 5/3 对，5 秒及 10 秒 E 的单连接 ToP 均为零。两负载中，现有 Pure 记录也没有可覆盖从 30 秒和 50 秒开始的完整 5 秒窗。因此跨负载结果适用于起始窗的可评分队列。W4m 中后段双单连接的同口径迁移仍未验证。[按负载、承载、时长的分母](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/stability/support.csv) · [实际捕获时距](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/stability/window-availability.csv)

### 起点与时长

W4m 固定 5 秒窗的 F3 在 E、13 秒、24 秒、43 秒起点 BER 分别为 1.01%、3.42%、3.02%、3.32%，对应 AUROC 为 99.97%、98.89%、99.09%、98.85%。2、5、6、8、10 秒的嵌套比较只取五种时长均可评分的同一批访问，M 为 656 窗，L 为 646 窗。表内为 BER（%）。[起点与嵌套指标](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/stability/metrics.csv)

| 起点／表示 | 2 秒 | 5 秒 | 6 秒 | 8 秒 | 10 秒 |
| --- | ---: | ---: | ---: | ---: | ---: |
| M · F3 | 6.12 | 2.74 | 2.45 | 2.61 | 3.59 |
| L · F3 | 6.73 | 3.22 | 3.08 | 3.29 | 34.43 |
| M · 连接数 F0 | 32.45 | 8.45 | 4.18 | 0.78 | 0.63 |
| L · 连接数 F0 | 30.67 | 7.84 | 4.48 | 0.77 | 0.49 |

延长至 8 秒后，新增连接带来的结构证据使 F0 明显改善。F3 的 L 窗从 5 到 10 秒 BER 增加 31.21［28.17，34.01］个百分点，AUROC 减少 4.63［2.28，7.46］个百分点，FPR 达 68.86%。在五种时长连接数均相同的 409 个 L 窗中，F3 同样从 3.37% 升至 34.32% BER。全分母的 10 秒 M/L 各有 994 窗，F3 的 AUROC 为 99.45%/93.91%，BER 为 3.72%/35.81%。同期正式 10 秒与同起点提取的固定 10 秒窗，字节、事件数、连接数和窗末边界一致，统计坐标的最大数值差为 $1.8\times10^{-15}$。[预算差值](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/stability/contrasts.csv) · [同访问计数与方向支持变化](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/stability/nested-change.csv)

## 3. 通信机制溯源

### 同访问四视角

对原 994 次访问重放登记的 E/M/L 5 秒和 10 秒，核验 5,963 个可评分外层窗。pre 与 client_outer 共用客户端时钟。VPS 视角以外层唯一 TCP 签名给出的时钟偏移区间进行保守对齐。ToP 出口用已有 SOCKS 代理端口、Tor 接入和 VPS 路由证据归属。Pure 的 VPS 日志记录目标域名，另用已验收的应用请求套接字从 pre 抽取双向 TCP 字节前缀，与 VPS 出口逐流进行唯一性匹配，497 次 Pure 均获得双向前缀证据。连接归属使用的是传输字节流，长度效应比较的单位仍是同访问的方向和时间窗。[四视角覆盖](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/egress/view-coverage.csv) · [Pure 出口归属](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/egress/egress-support.csv) · [VPS 对钟](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/mechanism/clock-support.csv)

下表采用**双单连接真实对、四视角均有对应方向事件**的共同支持。均值至少有一个事件，离散度至少有两个。$D=2\theta-1$ 为带方向的配对效应。正值表示该视角中 ToP 通常更大，每行的四格使用同一组真实对。[四视角同对效应及区间](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/egress/cross-view-effects.csv)

| 5 秒窗口 / 行为 | 共同对 | pre | client_outer | vps_ingress | vps_egress |
| --- | ---: | ---: | ---: | ---: | ---: |
| M 上行均长 | 99 | +0.980 | +0.960 | +0.960 | +1.000 |
| L 上行均长 | 92 | +1.000 | +0.957 | +0.957 | +0.978 |
| M 下行均长 | 99 | +0.394 | +0.091 | +0.091 | +0.475 |
| L 下行均长 | 89 | +0.393 | +0.124 | +0.124 | +0.618 |
| M 下行离散度 | 16 | +0.500 | +0.375 | +0.375 | −0.313 |
| L 下行离散度 | 16 | +0.750 | +0.438 | +0.438 | −0.250 |

上行均长的两类差异在进入外层前已经很强。五种承载各自的 pre 上行 $D$ 在 M 为 +0.905 至 +1.000，在 L 均为 +1.000。client_outer 相对 pre 的 $D$ 差在 M/L 分别为 −0.020［−0.064，0.000］、−0.043［−0.114，0.000］。下行均长的 M 差值为 −0.303［−0.571，−0.056］，说明承载视角会显著削弱部分行为的可见性。下行离散度的四视角共同支持只有 16 对，方向变化适用于这组访问。E 只有 2 个双单连接同方向对，启动阶段另看全分母。[共同支持及阶段对照](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/egress/cross-view-effects.csv)

双单连接 M/L 的 ToP 上行在 pre 以 536 和 1050 B 为主要众数，在外层以 558、570 和 1072 B 为主要众数。对 15 个地区×承载组合各取首个排序真实对检查 SYN，共 30 次访问。两类均观察到客户端宣告 MSS 1460、VPS 宣告 1300，以及 TCP 时间戳选项。1288 B 同时集中于 ToP 和 Pure 下行，具有共享分段条件的实测依据。四个抓包视角登记为全长抓包，解析会拒绝截断传输帧。全程原始载荷与新增载荷差额按承载和视角留档。当前记录允许对分段、重复字节与捕获位置进行核对，网卡卸载及代理缓冲的独立贡献仍待测定。[长度频数](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/mechanism/payload-frequencies.csv) · [传输诊断](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/mechanism/transport-profile.csv) · [TCP 分段规范](https://www.rfc-editor.org/rfc/rfc9293.html#name-segmentation)

在上行只有一个事件的 5 秒 M/L ToP 窗中，558、570 或 1072 B 的 279 个事件都晚于应用请求开始，且在事件前后 250 ms 内均未见已记录的 CIRC、ORCONN 或 STREAM 事件。这些长度更符合持续通信阶段的可见行为。既有控制面记录和连接归属支持多条外层流通向不同 Tor 接入点。具体外层事件对应的 Tor cell、TLS 记录、应用响应或维持活动仍未确定。[Tor 控制时间统计](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/mechanism/tor-timing.csv) · [已核对的连接角色](2026-12-01-paper3-connection-composition-review.md)

### 真实代理配置

C1 使用新启 W1 的目标连接全程。匹配按地区、站点和轮次，AnyTLS 排除预热连接。每个配置比较下，默认臂在独立源站点拟合和选点，再用同一规则评价基准臂及干预臂。下表为真实对胜率及固定源 BER（%）。C1 的窗口跨度及连接组织与 W4m 短窗不同，两组结果各按原任务解释。[C1 响应](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/configuration/configuration-effects.csv) · [C1 固定源评分](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/configuration/configuration-metrics.csv)

| 干预 | 匹配块 | 上行均长胜率，前 → 后 | 上行相对短载荷占比胜率，前 → 后 | F3 BER，前 → 后 | P2 BER，前 → 后 |
| --- | ---: | ---: | ---: | ---: | ---: |
| AnyTLS 关闭填充 | 360 | 100.00 → 100.00 | 97.22 → 24.44 | 0.69 → 7.22 | 2.78 → 23.75 |
| AnyTLS 调整填充长度 | 359 | 100.00 → 99.44 | 97.21 → 87.60 | 0.70 → 8.50 | 2.37 → 14.90 |
| Hy2 Salamander，保留 BBR | 359 | 99.72 → 99.72 | 0.84 → 0.28 | 13.79 → 19.08 | 6.13 → 6.41 |
| Hy2 Brutal + 10 Mbps | 359 | 99.72 → 99.72 | 0.84 → 0.56 | 13.79 → 14.07 | 6.13 → 6.55 |

AnyTLS 关闭填充后，Pure 上行恰为 1288 B 的事件从 585/6,664 增至 1,108/5,955，调整填充后为 1,912/7,600。ToP 的 565 B 仍是三组上行最常见取值。固定 F1 在两组变化后的 AUROC 仍为 100.00%/99.80%，但召回为 82.78%/77.72%，表现为工作点失配。F3 的排序也有下降，完整 D3 在这四个全程干预中仍为 0 BER。AnyTLS 的相对长度组成响应确实发生了反转，双向均长比例在相同配置块内的配对胜率仍为 100%。Hy2 观察量是外层 UDP 数据报有效载荷，Brutal 对照同时改变了拥塞控制和带宽。[AnyTLS 事件长度](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/configuration/configuration-lengths.csv) · [四臂干预及参数解释](2026-12-01-paper3-direction-A-mechanism-validation-report.md#2-c1-配置干预)

## 4. 绝对长度与相对关系

P1 复用 F3。P2 有四项相对量，即上行字节占比、上下行算术均长的对数比、两方向各自低于该方向均长的事件比例。双向量要求两个方向都有事件，方向内比例至少需要同方向两个事件。P3 为 P1 与 P2 的组合。在配对的两侧均至少有两个上行事件时，中后段双单连接仅有 14、16 对。两组上行相对短载荷占比的配对胜率皆为 50%。上、下行均长比例在双方向可用的 98、91 对中胜率为 86.73% 和 82.42%。[相对量和共同支持](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/relative-components/component-effects.csv)

| 5 秒条件 | F3 AUROC / BER | P2 AUROC / BER | P3 AUROC / BER |
| --- | ---: | ---: | ---: |
| W4m M 双单连接 | 99.77 / 1.47 | 87.05 / 32.84 | 99.95 / 1.96 |
| W4m L 双单连接 | 97.57 / 2.63 | 89.87 / 26.32 | 98.70 / 5.26 |
| W4m → W1 E 全部 | 94.59 / 38.05 | 99.92 / 1.44 | 98.59 / 4.96 |
| W4m → W2 E 全部 | 94.53 / 33.32 | 99.37 / 2.54 | 98.36 / 2.79 |

W4m→W1/W2 的 P2 相对 F3 分别降低 36.60［35.00，38.18］和 30.78［27.76，33.68］个百分点 BER。严格完整 5 秒预算下，P2 在 W1/W2 仍为 2.55%/2.54% BER。单独保留两个双向量，在两目标得到 99.97%/99.78% AUROC 和 2.15%/3.18% BER。方向内组成单独使用时，BER 为 9.00%/17.39%。三个负载 E 窗的原始均长对数比在 1,199、229、397 个共同支持对中，ToP 配对胜率均为 100%。初段优势主要可由双向关系重现。[相对表示和配对差值](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/relative/contrasts.csv) · [双向与方向内拆分](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/relative-components/component-metrics.csv)

同一 P2 在 W4m 5 秒 M/L 的逐承载留出双单连接 BER 分别为 25.00%–36.00% 和 15.91%–37.50%。只看两类均有双向事件的全部 W4m M/L 窗，P2 BER 仍为 24.74%/24.32%，对应 F3 的 2.89%/2.71%。P3 在 M 双单连接相对 F3 的 BER 差为 +0.49［−2.06，3.00］个百分点，在 L 为 +2.63［0.00，6.11］。相对信息有条件地提高了迁移稳定性，稀疏中后段和 AnyTLS 的干预结果界定了它的适用范围。[共同支持及留一承载](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/relative/metrics.csv)

人工敏感性使用同一批原始载荷事件，将 32 B、128 B 量化、0.75 倍缩放或加 32 B 后重算派生特征，继续使用冻结源模型。F3 的 32 B 量化让中后段双单连接 BER 从 1.47%/2.63% 升至 34.31%/37.37%，0.75 倍缩放升至 49.02%/46.84%。加 32 B 后的 AUROC 仍为 98.30%/97.78%，BER 升至 9.80%/6.84%。这使精确数值依赖和固定阈值敏感性可分别观察。真实配置变化按上一节的匹配干预解释。[冻结输入扰动与差值](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/mechanism/sensitivity.csv) · [扰动配对区间](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/mechanism/sensitivity-contrasts.csv)

## 5. 研究判断与方法决策

| 行为依据 | 可分性和稳定性 | 机制证据与适用范围 |
| --- | --- | --- |
| 连接数量 | W4m 延长至 8–10 秒后很强，双单连接中没有区分力。完整 W2 中 Pure 往往更多。 | 已归到不同 Tor 接入端点与 Pure 请求路径复用，负载和采集批次会改变计数关系。 [连接组成](2026-12-01-paper3-connection-composition-review.md) |
| 绝对长度 | 四项统计解释 W4m 中后段的大部分树模型可分性。对同负载的 TCP 承载留出有效，对部分跨负载、延长窗和量化变化敏感。 | 上行差异在 pre 可见，实际众数随视角和配置变化。支持条件化的长度依据，具体协议消息来源未决。 |
| 方向内相对组成 | 起始窗可分，中后段常缺事件支持。AnyTLS 关闭填充使上行组成方向反转。 | 行为会随真实封装配置改变，目前缺少独立迁移优势。 |
| 双向关系 | 在多个负载的 5 秒 E 保持方向与较好的源工作点，M/L 双单连接的区分能力较弱。 | 方向间规模和均长比例稳定于本轮共同支持的起始窗。启动活动、应用交换和承载分别贡献多少，仍待分解。 |

H1 在冻结数值上的敏感性成立。H2 和 H3 可以并存，代理入口已存在上行差异，外层视角与填充配置会改变其可见形态。H4 在共同支持的起始窗得到正向证据，四项相对量的收益主要来自双向关系。综合结果同时呈现条件依赖（情形 D）和排序强于固定工作点（情形 E）。下一阶段可保留 F3 作为短窗绝对长度参照，把双向字节占比和均长比例集中用于**起始窗的独立检验**。跨负载中后段、常驻与保护队列仍缺少同口径独立证据。当前完成的是开发队列科研验证，稿件主方法选择留待上述证据具备后处理。

## 6. 复现

权威运行位于 Linux 的 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-torclue-behavioral-evidence-20261203T053437Z/`。各回执登记了冻结输入及代码哈希、五折角色、运行参数与产物校验和。原 D1/D3/C0 的 5,963 窗分数逐条复现。另独立核算了 121 个分母格的混淆矩阵和折内 AUROC，最小实验与稳定性实验共有的 35,778 条分数，以及不扰动条件的 9,935 条分数完全一致。P2、P3 与 F3 的 66,068 个同条件评分身份逐项匹配。模型、源阈值、逐窗分数与数据索引保存在远端，表格和回执保存在本地。[结果与回执](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/) · [复现命令与校验清单](../../../code-results/results/diagnostics/paper3-torclue-behavioral-evidence-20261203T053437Z/reproduction.json) · [最小信息代码](../../../code-results/code/evaluation/paper3_torclue_behavioral_evidence.py) · [跨条件与相对关系代码](../../../code-results/code/evaluation/paper3_torclue_behavioral_transfer.py) · [四视角代码](../../../code-results/code/evaluation/paper3_torclue_behavioral_mechanism.py) · [Pure 出口核对代码](../../../code-results/code/evaluation/paper3_torclue_behavioral_egress.py) · [配置代码](../../../code-results/code/evaluation/paper3_torclue_behavioral_configuration.py)
