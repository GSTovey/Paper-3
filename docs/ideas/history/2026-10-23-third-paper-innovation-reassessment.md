---
type: research-design
status: candidate-direction
created: "2026-10-23"
title: "第三篇小论文创新重审：从 ToP 检测转向嵌套承载下的内层 Tor 可推断性"
scope: "Tor-over-Proxy / complex-carrier traffic under unilateral observation"
---

# 第三篇小论文创新重审

## 判断

当前最值得继续的方向仍然是 Tor/ToP，但论文的核心不能是“再做一个更强的 Tor 分类器”，也不能是“把 SSM、状态过滤、未知类拒识或损伤增强组合到 Tor 上”。这些组件已有明确先例，单独不足以构成实质性突破。

建议把第三篇改成一个**问题与机制同时创新**的工作：

> 在外层 wrapper 是干扰因素、内层 Tor 是目标变量、观察者只能看到单向且可能受损的外层流量时，内层 Tor 证据是否可辨识、如何迁移、何时不可辨识？

暂名 **CNO-Tor（Counterfactual Nested Observation for Tor-over-Proxy）**。这里的重点不是名称，而是把研究对象从“流量标签分类”改为“嵌套承载下的条件证据推断”。

这个方向具备实质创新的前提是：论文必须同时交付一个新的可检验问题、一个可复用的 paired observation protocol、一个解释内外层证据分离的机制，以及一个可能得到负结果的 detectability frontier。若最后只剩一个分类模型和一张 F1 表，创新强度不够。

## 与前两篇的明确分工

| 论文 | 已解决的问题 | 第三篇不能重复的部分 |
|---|---|---|
| NestTor（TNSM，已录用） | 将 `ToP = ProxyPresent ∧ TorInside` 写成复合目标，在完整双向流上用门控与内层决策检测 ToP | 不再重复完整双向 flow、阶段统计、AND 规则和普通代理留出 |
| TorVerse（WWW 2027，当前版本） | 证明匹配条件下的行为排序不等于异构背景中的可靠低 FPR 告警，并分析校准覆盖与背景尾部 | 不再重复 bag-level open-world calibration、ECH coverage intervention 和同一告警协议 |
| CNO-Tor（候选） | 研究外层 wrapper 与内层 Tor 的可辨识性，以及单向受损观测下内层证据能否跨 wrapper 迁移 | 必须改变观测边界、主要负类、研究问题和核心指标 |

NestTor 说明“复合目标存在”；TorVerse 说明“静态分数不能直接变成全球告警”；CNO-Tor 应进一步问“当复合目标被嵌套在不同承载和受损观测中时，内层证据本身还能否被恢复”。这是三篇之间最自然的科学递进。

## 真正的创新锚点

### 1. 新的研究对象：nested observation，而不是一般隧道分类

定义三个变量：

- $W$：外层 wrapper、代理协议、封装与采集条件；
- $T$：内层是否承载 Tor 及其行为状态；
- $O_{1:t}$：观察者在单侧、受损外层链路上看到的事件序列。

研究目标不是直接学习 $p(\mathrm{ToP}\mid O)$，而是估计在外层条件下的内层证据：

\[
\Lambda_t = \log \frac{p(O_t\mid T=\mathrm{Tor},W,R_t)}{p(O_t\mid T=\mathrm{Pure},W,R_t)},
\qquad
S_t=S_{t-1}+w(R_t)\Lambda_t.
\]

其中 $R_t$ 是观测可靠性，$w(R_t)$ 只负责处理观测质量变化，不能被写成一个泛化的“鲁棒性模块”。

### 2. 反事实对照：同一 wrapper 下的 ToP/Pure Proxy

主要负类应是同一 wrapper 承载普通流量的 Pure Proxy，而不是先把 Ordinary、VPN、ECH 等异质背景混成一个负类。需要尽量固定：

- wrapper 与版本；
- 客户端、站点或请求脚本；
- 采集活动和时间窗口；
- 观察点与字段清洗规则。

这样模型回答的是“同一外层承载中是否存在 Tor”，而不是“这个样本是否像训练集中的 ToP”。如果没有足够严格的配对，只能写 `matched-condition invariance`，不能写严格因果分解。

### 3. 新的证据输出：inner-Tor evidence process

模型应输出随包或随时间变化的内层证据轨迹，并报告：

- 证据方向是否在不同窗口保持一致；
- wrapper 表征是否泄漏到内层证据；
- 何时达到固定 FPR 的上阈值；
- 何时因观测损伤进入不可判定区间。

这使论文可以贡献一个可解释的“证据迁移”结论，而不是只比较最终分类准确率。

### 4. 负结果也是贡献：detectability frontier

如果在严格的同 wrapper ToP/Pure 对照、SII 清洗和留出 wrapper 条件下，内层证据不能稳定超过困难负类，论文应报告：

> 在给定观察点和承载组合下，内层 Tor 不具备可可靠恢复性。

这比用更大的模型制造高分更有研究价值，也能直接服务监测部署决策。论文必须预先写好这个停止条件。

## 与近期方向的边界

下列内容不能再作为主创新：

| 方向 | 已有覆盖 | CNO-Tor 的必要差异 |
|---|---|---|
| 单向加密流分类 | ODENet 等已用单向包长与时间特征分类 | 目标必须是 wrapper 内层 Tor 条件，不是普通应用标签 |
| 丢包、乱序和少包鲁棒性 | POC-FPC 等已有顺序放宽和多视图一致性 | 损伤只能作为 observation channel，服务于内层证据可辨识性 |
| 隧道语义解耦 | DecETT 已研究隧道与应用语义分离 | 不识别 app，不依赖 plaintext parallel TLS 作为推理锚点 |
| 未知类、在线扩类、EVT 拒识 | OHCE、HyperVision 和近期 open-world 工作已覆盖 | 不做通用未知类系统，只做 wrapper-conditioned inner evidence |
| 代理导致的 WF 漂移 | PA3 等近期工作直接处理未见 proxy 协议的网站指纹漂移 | 不把网站识别的跨协议泛化改名为内层 Tor 推断 |
| SSM/HMM/状态过滤器 | 已有 Tor 状态建模与流量 SSM 工作 | backbone 不是贡献，贡献必须落在任务、对照和证据机制上 |

参考：[ODENet](https://www.sciencedirect.com/science/article/pii/S0140366422000408)、[DecETT](https://doi.org/10.1145/3696410.3714643)、[PA3](https://arxiv.org/abs/2608.20692)。

## 最小方法方案

### 输入与监督

- 主输入：客户端到外部 wrapper 的单向外层事件流；字段只保留包长、方向、相对时间、可见记录/标志和清洗后的分段信息。
- 禁止输入：IP、MAC、绝对端口、域名、SNI、source ID、绝对时间、内层日志、下行 ACK-response coupling。
- 主监督：同 wrapper 的 ToP/Pure paired conditions。
- 扩展负类：Direct Tor、Ordinary、VPN、QUIC/ECH 只用于外部压力测试，不替代主要反事实负类。

### 方法模块

1. `wrapper state`：估计外层承载和观测条件，但不直接作为 ToP 标签捷径。
2. `inner evidence head`：在给定 wrapper 条件下估计 ToP/Pure 的证据比。
3. `reliability state`：估计当前窗口是否受损，只调节证据累积权重。
4. `sequential decision`：达到上阈值才提前告警，进入中间区间则继续收集事件。

模型可以用简单序列编码器或轻量状态模型实现。若去掉复杂模块后结果不变，应保留简单模型；不能把复杂度本身写成创新。

## 最小实验矩阵

### Gate 1：可辨识性

在至少一个 wrapper 上比较：完整双向、单向 clean、单向受损。主问题是同 wrapper ToP/Pure 是否可分，而不是总体 accuracy。

### Gate 2：结构必要性

消融：

- 直接 ToP classifier；
- 无 wrapper state；
- 无 matched-condition constraint；
- 无 inner evidence head；
- 无 reliability state；
- 仅 domain adversarial；
- 仅阈值校准。

只有去掉嵌套条件后在 wrapper holdout 或固定 FPR 下显著退化，才能声称结构必要。

### Gate 3：观测损伤

分别测试 loss、delay、reorder、resegmentation，先做单项，再做少量组合。必须验证可靠性状态能解释性能退化，不能只报告增强后的平均分。

### Gate 4：承载迁移

训练若干 wrapper，留出一种 wrapper 或版本。若没有真实未见 wrapper，只能写 `same-wrapper robustness`，不能写 wrapper-invariant。

### 主指标

- ToP Recall@固定 FPR（先报告 0.1%，再报告可解释的较宽预算）；
- Pure Proxy FPR 与异质背景 FPR；
- matched pair ordering；
- wrapper-held-out performance drop；
- detection delay 与 bytes/packets-to-decision；
- impairment-conditioned calibration error；
- inner evidence 与 wrapper representation 的泄漏度。

## 三个候选路线的取舍

| 路线 | 核心贡献 | 新颖性 | 与已有工作重叠 | 可行性 | 判断 |
|---|---|---:|---:|---:|---|
| A. CNO-Tor | 配对观测协议 + 条件内层证据 + 序贯决策 | 高 | 中 | 中 | 推荐，作为主路线 |
| B. Nested detectability frontier | 以可辨识性边界和负结果为主，方法从属于测量协议 | 高 | 低 | 中高 | 若 Gate 1/2 不稳定，转为主路线 |
| C. Wrapper-aware WF attack/defense | 研究代理变换下 WF 攻防与迁移 | 中 | 高，PA3 与近期 drift/WF 工作密集 | 中 | 不推荐作为第三篇主线 |

“意外”的结果应来自 B：**某些承载组合下，内层 Tor 不是“难分类”，而是在给定观察边界内不可可靠识别。** A 负责提出解决机制，B 保留科学边界；两者不是两篇论文，而是同一论文的成功与失败解释。

## 立项停止条件

- Gate 1 不成立：停止“内层推断”叙事，转为报告不可辨识边界。
- Gate 1 成立、Gate 2 不成立：删掉 latent/counterfactual 叙事，收窄为 same-wrapper 单向检测。
- Gate 1/2 成立、Gate 3 不成立：删掉 reliability 模块，只保留 wrapper-conditioned inner inference。
- 没有真实 wrapper holdout：删除 wrapper-invariant 和 protocol evolution 声称。

## 当前结论

CNO-Tor 值得继续，但目前仍是候选研究问题，不是已经证明的新颖算法。正式进入实验前，必须先完成同 wrapper ToP/Pure 配对数据审计和 Gate 1 小规模验证。第三篇的论文标题、贡献和故事都应围绕“嵌套承载下内层 Tor 的可推断性”展开，而不是围绕某一种神经网络结构展开。

相关设计底稿：`docs/ideas/history/2026-10-13-Tor第三篇论文重构版-嵌套观测推理.md`。
