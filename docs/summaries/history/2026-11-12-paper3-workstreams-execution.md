---
type: paper3-workstreams-execution
created: "2026-11-12"
status: completed_ws0_ws1_ws2_ws3_m0_ws5_ws6_m1_code_prepared
remote_root: "/mnt/data/zcx/paper3"
---

# Paper#3 并行工作流执行记录

## W4 排序与形态诊断接续

已完成读取现有 W4 分数的零训练诊断。BCE 流级 AUROC 为 up 0.8717、down 0.8463，固定源阈值高误报与仍可用的排序并存。计数/时间形态基线和组件对照已完成。结果见 [W4 诊断 handoff](2026-11-12-paper3-workload-shortcut-handoff.md)，后续 M0′、M1 的顺序与负载方向见 [负载泛化开发计划](../../ideas/history/2026-11-12-paper3-workload-generalization-development-plan.md)。

## 2026-11-12 后续开发入口

M0 全量开发数据基线重训、Pure 站点曲线和 WS5/WS6 接续评估均已完成。研究主线调整为承载和站点同时偏移下的序贯工作点稳定性，事件语义规则转为输入消融项。完整机器结果见 [M0 summary.json](../../../code-results/results/main-experiments/paper3-m0-20261112/summary.json)，解释与溯源见 [M0 handoff](2026-11-12-paper3-m0-handoff.md)，冻结协议见 [M0 研究与实验计划](../../ideas/history/2026-11-12-paper3-m0-baseline-development-plan.md)。M1 当前已完成代码和测试，后续研究决定由用户作出。

## 独立 handoff 文档

- [WS0 统一数据底座](2026-11-12-paper3-ws0-handoff.md)
- [WS1 C1 误报机制](2026-11-12-paper3-ws1-handoff.md)
- [WS2 工作点与低基率校准](2026-11-12-paper3-ws2-handoff.md)
- [WS3 跨地区泛化](2026-11-12-paper3-ws3-handoff.md)
- [WS4 方法主线准备](2026-11-12-paper3-ws4-handoff.md)
- [WS5 承载族泛化](2026-11-12-paper3-ws5-handoff.md)
- [WS6 现实性压力测试](2026-11-12-paper3-ws6-handoff.md)
- [M0 全量基线结果](2026-11-12-paper3-m0-handoff.md)
- [Pure 站点多样性曲线](2026-11-12-paper3-m0-pure-site-curve-handoff.md)
- [M1 代码准备](2026-11-12-paper3-m1-preparation-handoff.md)

## 结果入口

统一数据底座：

- `data/results/diagnostics/paper3-workstreams-20261111/ws0-physical-input/`
- 任务 38,819；活动任务 29,924；封存任务 8,895。
- 逐连接流 56,280；事件文件 29,924。
- 承载族由每条连接的实际传输层和握手证据推导：TCP TLS 可见 34,125、UDP QUIC 可见 9,784、TCP opaque 8,762、UDP opaque 3,609。
- 首个 TCP SYN / 首个 UDP 客户端数据报必须为物理上行；无效方向流保留为 `invalid_direction`，不进入评分。
- S0、S1、confirmation 均封存；封存任务没有进入流清单或评分。开发站点折已冻结为 0–4，seed 42。
- AnyTLS 目标连接按 `warmup_closed` 后的 `target_lifetime` 处理。事件保持抓包顺序，request/offset32 的首个 IAT 在评分器中重置为零。

### WS1：C1 误报机制

结果：

- 入口：`ws1-physical-input-fixed3/`
- 固定检查点评分：`ws1_scores_physical_fixed3.jsonl`
- 主设置：request_offset32、256 事件、ever-alert、generative GRU、seeds 42/43/44；原始 wrapper_metrics 阈值固定复用。
- 4,317 个 C1 合格任务、8,553 条候选流，按地区、站点、轮次、条件和承载匹配，并同时报告流级和任务任一流告警。

判定：

- AnyTLS 的 `pad-off` 上行误报下降幅度不足以达到预登记的三分之一规则；`pad-shift` 上行误报在三地均高于 default。当前数据不支持“padding 是主要误报原因”的预登记判定。
- Hysteria2 的 salamander 上行误报低于 base，cc-alt 高于 base；该结果保留为差值证据，不写成显著性结论。
- 物理下行已有评分，但不改变上述主机制判定。

### WS2：低基率工作点

结果：

- 入口：`ws2-physical-input-final/`
- 固定评分：`ws23_scores_72spec_fixed3.jsonl`
- cohort：C2 W1、dev_v3、W1、fresh；347 个独立站点；72 个固定检查点规格；五折 seed 42。
- `beta=0.01`；`pi={0.001,0.01,0.05}`，0.001 只做 global；不复制流量；OOF 与 fixed source threshold 分开报告。

固定 source threshold 的全体汇总：

| 方法 | 物理方向 | Recall | FPR | 覆盖率 |
|---|---:|---:|---:|---:|
| BCE GRU | up | 0.463 | 0.104 | 0.504 |
| Generative GRU | up | 0.542 | 0.078 | 0.504 |
| BCE GRU | down | 0.566 | 0.026 | 0.534 |
| Generative GRU | down | 0.397 | 0.049 | 0.534 |

Generative GRU 的 global OOF 混合校准结果（按站点交叉拟合）：

- up：pi 0.001 / 0.01 / 0.05 的 Recall-FPR 为 0.418-0.011、0.360-0.005、0.117-0.000。
- down：分别为 0.264-0.009、0.225-0.007、0.128-0.003。

这些是交叉拟合程序结果，不能写成单一全量阈值已被独立验证，也不能升级成稳定的 1% 保证。零事件上界的独立负类单位是站点级任一告警，不是流 IID。

### WS3：跨地区泛化

结果：

- 入口：`ws3-physical-input-final/`
- 固定公平键：registered_domain、carrier_id、repeat、condition、workload_type、session_mode。
- 仅使用 C2 dev_v3；Chicago 为参考，Tokyo/Singapore 为测试；确认集、evaluation_only、pilot、warmup 和无效方向流排除。

Generative GRU 区域结果：

| 方向 | Chicago Recall/FPR | Tokyo Recall/FPR | Singapore Recall/FPR |
|---|---:|---:|---:|
| up | 0.763 / 0.032 | 0.788 / 0.039 | 0.797 / 0.039 |
| down | 0.422 / 0.013 | 0.499 / 0.040 | 0.501 / 0.036 |

这组结果只能说明当前匹配 cohort 下的地区差异，不能把三地差异直接解释成承载因果效应。

## WS4–WS6 前期准备记录

已远程完成并通过针对性测试：

- `code/main-model/event_semantics.py`：TCP 零载荷 ACK、padding 窗口和加密 QUIC 小包只保留候选标记；QUIC 控制帧真值不由长度推断。
- `code/evaluation/prepare_family_generalization.py`：承载族留一，unknown/unsupported 输出未决并排除训练和评分。
- `code/evaluation/run_workload_observer_stress.py`：W2–W5/C4 保持 evaluation_only；C4 从 Tor bootstrap 后切段，按 session 聚类，不把十二次访问当 IID。
- `code/evaluation/ws0_activity_drift.py`：完成活动漂移与锚点比较脚本。结果入口：`ws0-activity-drift-physical-fixed/`；共 290 个活动比较行、48 个锚点比较行。缺少共同站点时标记 `missing_common_site_control`，AUROC 超过 0.60 时标记 `separate_from_main_pool`。
- WS5 准备输出：`ws5-family-physical`。已形成三类已知族的留一协议，unknown policy 为未决。
- WS6 准备输出：`ws6-stress-physical`。当前没有对应 evaluation_only 的固定模型分数，因此结果明确记录为空组；脚本和 C4 observer protocol 已就绪，未把开发 cohort 分数冒充压力测试结果。

## 运行与证据约束

- WS1–WS3 没有重新训练，均复用冻结检查点。
- 没有读取或评分 S0/S1。
- 代码、数据处理和模型评分均在远程服务器完成。
- 此前由旧字段、旧方向或旧评分器产生的 `ws0-unified-data`、`ws0-scores-*`、`ws1/`、`ws2-seed42/`、`ws3-seed42/` 结果不作为本轮结论入口。

