---
type: paper3-ws1-handoff
workstream: WS1
created: "2026-11-12"
status: completed
remote_root: "/mnt/data/zcx/paper3"
---

# WS1 C1 误报机制交接

## 目标

使用 C1 三地六干预臂和冻结检查点，判断 AnyTLS padding、Hysteria2 混淆与拥塞控制对误报的影响。

## 远程产物

- `/mnt/data/zcx/paper3/code/evaluation/ws_frozen_scoring.py`
- `/mnt/data/zcx/paper3/code/evaluation/ws1_interventions.py`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws1-physical-input-fixed3/`
- `/mnt/data/zcx/paper3/data/results/diagnostics/paper3-workstreams-20261111/ws1_scores_physical_fixed3.jsonl`

## 冻结协议

- 主工作点为 `request_offset32 / 256 events / ever-alert / generative_gru`，seeds 42/43/44。
- up/down 分别构造单向事件序列；request offset32 的首个 IAT 置零；不重新训练。
- 原 `wrapper_metrics.csv` 阈值固定复用，不在 C1 重校准。
- 匹配单位为 region、registered_domain、repeat、condition、wrapper；同时输出流级和任务任一流告警；站点 bootstrap seed 为 42。
- AnyTLS 判定为 `off FPR <= default/3` 且 `shift FPR < default`；default 为零时不可判定。Hysteria2 只报告差值，不写显著性结论。

## 已完成证据

- 4,317 个合格 C1 任务，8,553 条候选流，三地区、两物理方向和三种子完成评分。
- AnyTLS：pad-off 的上行误报下降不足 default 的三分之一；pad-shift 三地上行误报均高于 default，预登记 padding 主因判定未通过。
- Hysteria2：salamander 上行误报低于 base，cc-alt 高于 base；保留为机制差值。

## 限制

结论只适用于当前 C1 cohort、固定原始阈值和主工作点，不能外推为部署 FPR 保证。WS1 未打开 S0/S1，也未使用 W2–W5/C4。

## 下一接手动作

将 WS1 结论交给 WS4 事件语义规范化设计；padding 或 QUIC 控制帧规则必须保持候选标记与确证类型的区分。旧 `ws1/`、`ws1-frozen/` 和旧 score 文件不作为当前入口。

