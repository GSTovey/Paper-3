---
type: data-audit-report
status: topology-confounding-confirmed
created: "2026-11-03"
updated: "2026-11-03"
title: "Paper#3 RQ1 拓扑与采集阶段混杂核验"
scope: "Full target-flow endpoint, node, time-window, nuisance-feature, and topology-aligned subset audit"
remote_source: "das@192.168.34.15:/mnt/data/zcx/dataset_2610"
---

# Paper#3 RQ1 拓扑与采集阶段混杂核验

## 1. 结论

当前 Stage B Tail 目标不能直接作为主要算法问题继续优化。RQ1 的 ToP/Pure 数据确实混合了拓扑、节点、时间窗口和采集阶段差异。

干扰特征分类器在按网站分组的三折评估中已经获得很高 AUROC：

| wrapper | nuisance AUROC |
|---|---:|
| AnyTLS | 0.9578 |
| Hysteria2 | 0.9692 |
| SS | 0.9964 |
| Trojan | 0.9967 |
| VLESS | 1.0000 |
| VMess | 0.9969 |

干扰特征包括端点、节点、采集时间、HTTP/PCAP 规模和任务元数据派生字段，没有使用模型分数或 ToP/Pure 标签字段。这个结果足以说明当前 RQ1 划分无法把模型性能单独解释为 Tor 证据学习。

## 2. 全量分布事实

- ToP 目标流主要集中在 2026-10-29 10:22–15:07；
- Pure 数据跨越 2026-10-28–2026-10-31；
- ToP 仅覆盖 14–44 个域名/wrapper；Pure 覆盖数百个域名/wrapper；
- ToP VLESS/Trojan/SS/VMess 主要来自 `172.31.0.10` 本地 Xray 前置；
- Pure SS/Trojan/VMess 大量来自 `172.31.0.21` direct 前置；
- ToP VLESS 与 Pure VLESS 的外层端点也不同；
- AnyTLS、Hysteria2 使用相同公网节点的 ToP/Pure 条件，因此是当前最接近拓扑对齐的比较，但它们在 Stage A 中仍然是最困难的 wrapper。

## 3. 拓扑对齐候选集规模

| 候选集 | ToP/封装后流 | Pure 对照流 | domain+wrapper+index 交集 |
|---|---:|---:|---:|
| L：Pairs-post core vs Pure direct core | 19,582 | 13,033 | 1,426 条 flow |
| L：按 domain+wrapper 去重 | 1,977 keys | 1,435 keys | 171 keys |
| P：AnyTLS/Hysteria2 Pairs public vs Pure public | 807 | 10,000 | 686 条 flow |
| P：按 domain+wrapper 去重 | 84 keys | 1,184 keys | 82 keys |

因此，后续不能假设拓扑对齐子集拥有约 500 个共同网站；实际共同键规模需要按上表冻结。

## 4. 对 Stage B 的影响

- `stageB-tail-stable-002` 保留为开发失败结果，不作为 Tail loss 机制失败的单独证据。
- 当前不能在原始 RQ1 划分上继续比较 B1、B2 或增加新的归一化模块。
- 下一步应先建立拓扑对齐子集，并分别保留：
  - L：Pairs-post WebTunnel/direct 前置与对应 Pure direct 前置；
  - P：AnyTLS/Hysteria2 同公网节点条件；
  - VLESS：拓扑偏移压力测试。
- 对齐子集仍然需要按网站、节点、采集窗口和 wrapper 分组报告，不能把 domain overlap 自动当作独立配对真值。

## 5. 已保存证据

远程处理产物：

```text
/mnt/data/zcx/paper3/data/results/rq1-mechanism-001/
/mnt/data/zcx/paper3/data/results/stageA-gru-001/
/mnt/data/zcx/paper3/data/results/stageB-tail-stable-002/
```

本报告不删除或覆盖任何既有结果；当前研究方向保留，但 Stage B 目标冻结在拓扑对齐评估集生成之后再重新设计。
