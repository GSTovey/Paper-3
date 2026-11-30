---
type: paper3-workstream-handoff
workstream: M1-code-preparation
created: "2026-11-12"
status: code_prepared_tests_passed
remote_root: "/mnt/data/zcx/paper3"
---

# M1 多环境尾部风险目标代码交接

代码已提供 BCE 加最差环境 Pure 序贯最高分尾部分位数惩罚。默认环境已随负载偏移方向调整为 carrier_id × workload_type，先对有效事件取每流最高分，再在每个环境的 Pure 流中计算分位数，取最差环境。填充事件和正类序列在 Pure 尾部计算中被掩码排除。显式 axis=region 可复放早期地区分组原型。

远程模型入口为 `/mnt/data/zcx/paper3/code/models/m1_environment_tail.py`，提供 `environment_ids`、`pure_environment_tail` 和 `objective`。BCE 使用有效前缀的逐流平均损失，可接入任务/类别权重。尾部项采用 softplus(worst_quantile - margin)。默认候选配置为 quantile=0.99、margin=0、tail_weight=1，这些参数作为配置项保留，M1 训练配置在 M0 决策后冻结。

测试入口为 `/mnt/data/zcx/paper3/code/evaluation/test_m1_environment_tail.py`。调整默认环境轴后，三项测试通过，覆盖同承载同负载的跨地区合组、有效长度与正负类掩码、梯度、无 Pure 环境、流式回放一致性和未来追加不影响历史输出。

当前阶段完成代码准备及合成测试。后续先补齐训练级多负载数据并运行 M0′，再决定 M1 的开发训练和评估。成功标准为相对同主干 BCE 降低 FPR 且召回不降，具体接续见 [负载泛化开发计划](../../ideas/history/2026-11-12-paper3-workload-generalization-development-plan.md)。

M0、Pure 曲线与 WS5/WS6 的后续运行已完成，结果入口为 [M0 summary.json](../../../code-results/results/main-experiments/paper3-m0-20261112/summary.json)。M1 训练与评估运行数保持为 0。本地源码副本为 [环境尾部目标](../../../code-results/code/main-model/m1_environment_tail.py) 和 [单元测试](../../../code-results/code/evaluation/test_m1_environment_tail.py)。
