---
type: paper3-workstream-handoff
workstream: W4-score-and-morphology-diagnosis
created: "2026-11-12"
status: completed
run_id: paper3-workload-shortcut-20261112
remote_root: "/mnt/data/zcx/paper3"
model_training_runs: 0
permitted_use: diagnostic_only
---

# W4 排序、阈值与连接形态诊断交接

## 结果判断

W4 的高 FPR 与仍然可用的排序同时存在。BCE 在 W4 内部区分 Pure/ToP 的流级 AUROC 为上行 0.8717、下行 0.8463，固定 W1 源阈值 FPR 为 99.75% 和 87.77%。现有证据直接支持工作点迁移失稳。仅用观察时长的评分可以复现相近的高误报，进一步支持连接形态敏感的解释。

固定的计数与时长等权联合基线呈现另一组取舍，其上行 FPR 为 10.57%、Recall 为 37.72%，下行 FPR 为 0.46%、Recall 为 49.57%。这些结果支持继续做多负载训练对照，协议特定证据与形态特征各自的贡献仍需 M0′ 和后续消融分析。

## 远程产物与输入

结果目录为 `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workload-shortcut-20261112/`，代码入口为 `/mnt/data/zcx/paper3/code/evaluation/analyze_w4_shortcut.py`。源代码快照位于结果目录的 `source/`。

本轮读取 M0 的 WS6 固定分数、M0 的 W1 校准划分和已缓存的事件计数/IAT 数组，覆盖 W4 的六个现有承载。数据为 350 个 Pure 任务、334 个 ToP 任务，分别对应 350 条和 626 条外层候选流。神经模型包含每承载、方向的五折 × 三种子评分，统计 LR 为五折。重复模型规格共享同一批任务。

S0/S1 保持封存，W4 保持 evaluation_only。本轮新增分类器拟合和模型训练运行数均为 0。

本地结果入口为 [summary.json](../../../code-results/results/diagnostics/paper3-workload-shortcut-20261112/summary.json)，代码副本为 [analyze_w4_shortcut.py](../../../code-results/code/evaluation/analyze_w4_shortcut.py)。

## 固定分析协议

- 工作点沿用 request_offset32、物理单向、最多 256 个事件和 ever-alert。既有神经模型与统计 LR 沿用各自 M0 固定阈值。
- AUROC 在可评分流上计算，并保留 Pure/ToP 各自覆盖率。固定阈值的 FPR、Recall 分母覆盖全部 W4 候选。
- 任务级侧表取同任务内可评分流的最高分。主结论仍使用流级指标。
- 每个承载先平均其冻结模型规格，再对六个承载做宏平均。
- AUROC 区间按 task_uid 做 500 次 bootstrap，seed 42，相同任务重采样共享于各模型折和种子。

## 现有分数的 W4 结果

| 方法 | 方向 | 流级 AUROC | 任务级 AUROC | 源阈值 FPR | 流级 Recall |
|---|---|---:|---:|---:|---:|
| BCE GRU | up | 0.8717 | 0.9810 | 99.75% | 67.89% |
| BCE GRU | down | 0.8463 | 0.9972 | 87.77% | 78.42% |
| Generative GRU | up | 0.8210 | 0.9400 | 21.36% | 40.61% |
| Generative GRU | down | 0.8143 | 0.9936 | 4.70% | 36.12% |
| TANDEM order-1 GRU 适配 | up | 0.8349 | 0.9666 | 96.48% | 65.08% |
| TANDEM order-1 GRU 适配 | down | 0.8561 | 0.9992 | 34.20% | 68.92% |
| 统计 LR | up | 0.9040 | 0.9829 | 16.67% | 25.56% |
| 统计 LR | down | 0.7351 | 0.8636 | 88.97% | 79.43% |

BCE 在 Hysteria2 的 W4 上行 AUROC 为 0.9989，95% 任务 bootstrap 区间约为 [0.9964, 1.0000]，同一工作点的 FPR 为 100%。AnyTLS 的上行 AUROC 为 0.8084，下行为 0.7508，各承载排序困难程度仍有差异。

上行 Pure/ToP 可评分覆盖率分别约为 100% / 70.80%，下行为 89.50% / 82.38%。这些覆盖率随固定事件输入定义解释。逐承载、方向的区间与整数分母保存在 w4_by_carrier.csv 和 w4_per_spec.csv。

## 时间与计数形态基线

主形态评分为 `z(log1p(event_count)) + z(log1p(observed_span_ms))`，两个系数固定为 1。尺度与 1% 阈值仅由对应 M0 非留出承载的 W1 Pure 校准折确定。包长及载荷长度列未进入评分。事件计数单项和观察时长单项在运行前登记为组件对照。

| 评分 | 方向 | 流级 AUROC | FPR | Recall |
|---|---|---:|---:|---:|
| 计数与时长等权联合 | up | 0.8110 | 10.57% | 37.72% |
| 计数与时长等权联合 | down | 0.8844 | 0.46% | 49.57% |
| 仅观察时长 | up | 0.8306 | 99.89% | 68.92% |
| 仅观察时长 | down | 0.9172 | 87.10% | 79.80% |
| 仅事件计数 | up | 0.7926 | 0.00% | 0.00% |
| 仅事件计数 | down | 0.8453 | 0.00% | 0.00% |

计数单项受到 256 个事件上限的并列分数影响，源校准阈值位于计数上限之外，当前工作点同时产生零告警和零召回。观察时长单项的结果表明，W1→W4 的时长变化已足以产生接近 BCE 的高误报。联合基线的较低 FPR 同时伴随召回变化，需要共同报告。

## 已完成验证

任务加权 AUROC 的实现已与 sklearn 一致性核对。改变包长列后，形态特征输出保持一致。M1 原型环境默认轴已按新方向改为 carrier_id × workload_type，三项测试通过，M1 仍处于代码准备阶段。

## 接续范围

第 1 步已完成。后续训练级 W2/W4 数据采用新的采集批次与完整 Pure/ToP 配对，旧 evaluation_only 快照继续用于评估。M0′ 先测多负载数据本身的收益，再依据结果评估 M1。新的补采规格、数量和整类留出负载尚待确定。
