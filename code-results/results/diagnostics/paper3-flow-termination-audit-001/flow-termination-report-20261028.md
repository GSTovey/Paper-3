# Candidate flow 终止状态审计

## 审计范围

对 99,710 个 PCAP 中的 637,930 条 candidate stream 读取 TCP FIN/RST 标记。结果仍属于 user-confirmed operational scope，事件顺序仍是 capture order。

## 全量结果

| 状态 | 流数量 | 比例 |
|---|---:|---:|
| `fin_seen` | 319,667 | 50.1% |
| `rst_seen` | 20,925 | 3.3% |
| `fin_and_rst` | 172,279 | 27.0% |
| `termination_unknown` | 125,059 | 19.6% |

另有 129,309 条 candidate stream 没有 payload packet。

## 解释边界

- `fin_seen` 只能说明捕获中观察到 FIN，不能证明这是应用层正常结束；
- `rst_seen` 只能说明观察到 TCP reset；
- `fin_and_rst` 可能包含重传、关闭竞争或异常终止，不能自动归类为正常结束；
- `termination_unknown` 不能区分流仍然开放、抓包提前结束、超时或缺失终止包；
- 当前没有真实 arrival-order、抓包停止原因或 per-capture 连接日志。

因此，在线评估可以把 FIN/RST 作为显式状态输入，但不能把没有 FIN/RST 的 PCAP 文件结束直接视为正常流结束。

## 对在线评估的处理

下一版统一评估应同时报告：

1. `termination_observed`：FIN/RST 已观察到；
2. `termination_unknown`：没有可确认终止事件；
3. `budget_unreached`：预算未达到；
4. `evidence_insufficient`：终止或截断状态已知，但当前证据不足。

这四种状态不能合并为一个未决类别后直接比较算法性能。

## 来源

- 远程结果目录：`/mnt/data/zcx/Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/paper3_flow_termination_audit_full_001/`
- 本地汇总：[full_summary.json](./full_summary.json)
- pilot 汇总：[pilot_summary.json](./pilot_summary.json)
