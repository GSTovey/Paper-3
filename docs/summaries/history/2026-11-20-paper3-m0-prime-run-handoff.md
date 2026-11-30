---
type: paper3-workstream-handoff
stage: M0-prime
created: "2026-11-20"
status: detached_pipeline_running
run_id: "paper3-m0-prime-20261120T083542Z"
remote_root: "/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-prime-20261120T083542Z"
---

# M0′ 远程运行交接

**状态：** SSH 已通过密码认证。远程 `tmux` 会话 `paper3-m0-prime-20261120T083542Z` 已启动数据冻结进程（16:35:46 北京时间）；训练窗口已于 16:46:04 进入队列，等待冻结收据。当前无正式模型结果。会话不依赖本机 SSH 保持连接。

## 已核验

- 远程验收清单通过实采预检：C2 W2 710 次（355 对、96 次复用），C5 W2 480 次（240 对），C5 W4m 1,993 次（994 对）。原始验收清单和 SHA-256 记录在运行目录的 `capture_preflight.json`。
- C4 的 473 个结项会话中，261 个至少一次访问重定向到封存注册域，不读取这些会话的 PCAP；允许评估的 212 个均有第七次访问起点。压力表把 212 作为模型试验池、473 作为结项来源分母。W3/W5 均只有 Pure，召回和排序标 N/A。
- W1 复用 M0 已提取的序列，按真实重定向域重新核对封存隔离和站点折，因此 W1-only 重新训练、不直接引用旧 M0 检查点。原 M0 源码快照提供 BCE GRU、训练和源阈值实现。
- 实际 RTX 4090 上的合成端到端验证通过，覆盖 BCE、时间／固定前缀消融、汇总和 Markdown 交接。该验证不计入正式结果。
- C6 仅有应用验收日志的聚合质检（W6 1,185、W7 1,168），不读其封存清单、PCAP 或序列；S0/S1 不开封。前置锚点与核心库的同监听样本已通过解析抽查。

## 队列及交付

按[执行规格](../../ideas/history/2026-11-20-paper3-m0-prime-execution-spec.md)核验逐访、逐连接和事件哈希。矩阵共 144 个方向×划分上下文：站点 10、留负载 30、留承载及联合 100、W4 双向变体迁移 4。训练量匹配使用基础承载×标签×方向的可评分序列数，主对照共用合法 W1 校准池，单列全源校准敏感性；整类留出 W1 时不构造 W1-only。

| 远程文件（基于本次运行目录） | 内容 |
|---|---|
| `status.tsv`、`prepare.log`、`train.log` | 阶段、进程、退出码和最近进度 |
| `snapshot.json`、`split_plan.json`、`protocol.json` | 活动数据哈希、冻结划分、源代码和训练规格 |
| `capture_qa.json` | 锚点分布和失败结构；封存负载仅记录聚合 |
| `metrics.csv`、`comparison.csv`、`summary.json` | 分层整数、排序、形态控制及最差环境；成功完成后自动生成 |
| `handoff.md`、`complete.json` | 自动生成的实测判断、交接和完成哈希 |

训练窗口在快照完成后自动执行质检、划分验证、训练和汇总。只有远程 `complete.json` 与 `train.exit=0` 同时存在才算完成；M1 不在本次运行内。初次准备发现 Chicago C1 的历史源目录是指向既有 formal/raw 的登记软链接；新运行仅允许该已核验别名，旧尝试保留未覆盖。

```sh
ssh das@192.168.34.15 'cat /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-prime-20261120T083542Z/status.tsv; tail -n 5 /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-prime-20261120T083542Z/{prepare,train}.log'
```
