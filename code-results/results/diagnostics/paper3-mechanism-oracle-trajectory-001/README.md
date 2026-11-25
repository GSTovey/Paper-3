# Trojan 机制发现：oracle/迁移阈值与分数轨迹

本目录保存三类诊断：

- 目标 wrapper oracle 阈值与源 wrapper 迁移阈值的分离；
- Trojan 上行和下行的前缀分数轨迹；
- 经验 FPR、排序能力和时间反转的机制判断。

oracle 阈值只用于机制分析，不能作为正式泛化性能。事件顺序为 capture order，标签仍是 user-confirmed operational scope。

详细结论见 [mechanism-discovery-report-20261027.md](./mechanism-discovery-report-20261027.md)。
