---
type: development-execution-record
status: prototype-complete-neural-integration-pending
created: "2026-11-04"
title: "Paper#3 条件事件证据机制原型执行记录"
---

# 已完成

- 新增 `ConditionalEventEvidenceModel`：分别拟合 ToP/Pure 的条件事件分布，并输出逐事件对数似然比与累计证据。
- 新增单向事件记录到五维因果特征的适配函数，保持当前 capture-order replay 语义，不读取反向事件或未来事件。
- 新增忽略历史的边际事件模型，作为最小绝对统计消融。
- 新增合成机制实验，覆盖跨环境缩放/平移、时序依赖破坏和未来事件追加测试。
- 新增与现有 prefix batch 接口对应的 PyTorch GRU 目标实现；该文件已完成静态编译检查，等待有 PyTorch 的训练环境执行。
- 新增机制单元测试，共 4 项通过。

# 合成结果

结果文件：`code-results/results/diagnostics/paper3-conditional-event-evidence-001/synthetic_results.json`

- 条件事件证据测试集 AUC：`1.0`
- 忽略历史的边际模型测试集 AUC：`0.38421875`
- 破坏时序依赖后的 AUC：`0.52046875`
- 前缀因果性最大差异：`0.0`

这些数值只证明原型在已知合成过程上实现了预设性质，不代表真实流量或 wrapper 泛化性能。

# 当前限制

本地 Python 环境没有 PyTorch，因此本轮没有执行 GRU 训练，也没有运行正式数据实验。条件事件目标已写成独立 PyTorch 模块，下一步是在可用训练环境中接入现有训练入口，并保持 BCE 基线、输入、前缀预算和校准规则一致。

# 哈希与校验

本轮新增代码、结果和记录未生成、读取或校验哈希，也未把哈希作为执行条件。
