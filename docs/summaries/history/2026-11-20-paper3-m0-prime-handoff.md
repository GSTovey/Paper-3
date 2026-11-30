---
type: paper3-workstream-handoff
stage: M0-prime
created: "2026-11-20"
status: blocked_at_ssh_authentication
remote_root: "/mnt/data/zcx/paper3"
---

# M0′ 交接：本地准备完成，远程未启动

**状态：** SSH 能到达 `das@192.168.34.15`，但账号认证未通过。没有远程快照、`tmux` session、训练或评分结果；C6 与 S0/S1 未读取。解除阻塞后先验证远程入口，再执行[冻结和对照规格](../../ideas/history/2026-11-20-paper3-m0-prime-execution-spec.md)。

| 已就绪 | 证据 |
|---|---|
| 数据与隔离规则 | [2026-11-20 15:52 采集结项](2026-11-12-paper3-c5c6-capture-execution.md)；C2 共享 W2 710（其中 96 次复用）、C5 W2 480、C5 W4m 1,993。数字是采集验收数，并非模型输入覆盖率。 |
| 新增训练清单预检 | [`paper3_m0_prime_preflight.py`](../../../code-results/code/evaluation/paper3_m0_prime_preflight.py) 检查结项清单来源、SHA-256、配对一致、折冲突和重复引用。不读 PCAP 或封存清单。 |
| 本地验证 | 新增预检测试通过；用的是合成清单，远程实采清单尚未验证。 |
| 复用入口 | [M0 handoff](2026-11-12-paper3-m0-handoff.md) 的 `prepare_m0_development.py`、`run_m0_baselines.py`，以及 [WS6](2026-11-12-paper3-ws6-handoff.md) 的 observer segment 与评分代码。远程文件版本、设备和可用资源待现场检查。 |

## 恢复入口

在本机终端建立可复用连接；由终端接收认证输入，不在聊天中发送密码。

```sh
ssh -fNM -S /tmp/paper3-m0-prime-20261120.sock -o ControlPersist=30m 192.168.34.15_das
```

接续时先短连核查该连接及运行环境，以结项清单通过预检作为第一关。`tmux` 只在快照构建和训练入口验证后启动，保留会话名、运行目录、最近一条日志及 PID。后台队列须在运行结束后落盘指标和实测 handoff；只有结果收据和汇总齐全才能做 M1 分支判断。
