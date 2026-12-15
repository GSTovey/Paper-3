# TorClue

**研究方向已确定为跨承载行为一致性与 Tor 存在性识别。** 在观察者不知道代理状态的情况下，研究哪些行为差异在直连和不同代理承载下仍然有效。

[研究方案与验证标准](docs/ideas/2026-12-15-torclue-cross-carrier-framework.md) · [方法登记](docs/ideas/torclue-method-registry.json) · [操作日志](./docs/summaries/2026-12-15-torclue-archive-and-direction.md) · [历史材料入口](history/README.md)

## 当前工作

同一应用任务下，分别比较直连 Tor 与普通直连、Tor-over-Proxy 与纯代理。即使两组内都能把 Tor 排在前面，跨组时仍可能把纯代理排在直连 Tor 之前。TorClue 拟用同任务四类对照学习一个共享分数，并检验它在未见承载和未见来源上能否保持判别能力。

训练时可以使用匹配关系，推理只读取一份给定的受控流量记录。主研究不要求早期判决，不以 SYN 选择样本、对齐窗口或形成输入。数据按可验证的观测条件选择。首项工作是核实四类记录在采集阶段和任务上的共同支持。

## 博士论文主线

| 研究 | 要解决的问题 |
|---|---|
| NestTor | 如何从外层流量判断是否存在代理承载的 Tor？ |
| TorClue | 哪些行为能够跨直连和代理路径指向 Tor？ |
| TorVerse | 在异构非 Tor 背景中，行为差异能否转化为可信告警？ |

正式名称沿用 **TorClue: When Can Proxy Traffic Reveal the Presence of Tor?**。当前为框架设计阶段，未产生新模型指标或新稿。原早期识别论文和对应实验只保留在历史区。

## 工作区

- [研究设计](docs/ideas/)和[阶段记录](docs/summaries/)保存当前定义和决定。
- [实验代码](code-results/code/)和[结果](code-results/results/)仅登记新方向的实现与核查记录。
- [论文源文件](paper-writing/latex/)、[绘图](paper-writing/figures-drawing/)和[手绘素材](paper-writing/hand-drawn/)供新稿使用。
- [历史区](history/README.md)保留此前各阶段的证据归属。
