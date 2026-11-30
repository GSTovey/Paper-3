---
type: paper3-workstream-handoff
workstream: WS4
created: "2026-11-12"
status: input_ablation_skeleton
remote_root: "/mnt/data/zcx/paper3"
permitted_use: method-development-skeleton
---

# WS4 方法主线交接

## 2026-11-12 方向调整

根据本轮 C1、站点扩展和地区结果，主线转向承载与站点同时偏移下的序贯工作点稳定性。`event_semantics.py` 转为输入层面的消融项。先执行 M0 全量开发数据基线重训，再依据结果决定 M1 多环境尾部风险目标。执行协议见 [M0 研究与实验计划](../../ideas/history/2026-11-12-paper3-m0-baseline-development-plan.md)。

## 目标

建立事件语义规范化层和共享证据模型，并用相同规范化输入、预算、站点分区和采样规则对照 BCE。

## 已完成

- `/mnt/data/zcx/paper3/code/main-model/event_semantics.py` 提供 `normalize_events`、`annotate_event` 和可配置输入维度的 `SemanticBCEGRU`。
- 共享规范化输出为 8 维；第一条同向事件 IAT 为 0，只使用已观察历史。
- TCP 零载荷 ACK、padding 窗口和加密 QUIC 小包只保留候选标记；没有把候选标记当作真实控制语义。
- `quic_control_frame_truth` 保持未知；不依据长度直接标记 ACK/control frame。
- 证据模型可复用既有 `ConditionalEventEvidenceGRU(feature_dim, hidden)`；WS1–WS3 继续使用原五维冻结检查点。
- 规范化、family fold、C4 session 测试和 `py_compile` 已通过；没有训练、正式评分或 S0/S1 读取。

## 限制

这是方法骨架和输入契约，不是方法结果。padding 语义需结合 WS1；QUIC 控制帧仍无确证类型；新模型尚未训练或冻结。

## 下一接手动作

接手 M0 全量开发数据基线重训。输入规范化规则在后续消融中使用，M1 的主目标依据 M0 结果确定。S0/S1 在方法冻结后做一次确认评估。

