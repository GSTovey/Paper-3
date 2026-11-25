---
type: capture-execution-record
created: 2026-11-04
status: running
linux_root: /mnt/data/zcx/Tor_crawl
dataset: d1-formal-20261104
---

# 正式采集启动记录

2026-11-04 11:48:49（北京时间），Linux 后台服务 `paper3-formal-capture-20261104.service` 成功启动，已验证首个正式 ToP 访问通过全部检查并落盘。采集尚未完成；当前状态以服务器服务状态、逐次结果和事件日志为准。

11:43 的首次启动在读取 Git 版本时退出，未执行网站访问；已修正 systemd 与 sudo 用户环境差异，并核对、复用已创建的相同配置和调度，没有删除或覆盖试采数据。

11:52:03 核验快照：服务仍在运行，已完成 8 次正式访问，其中 6 次合格，2 次应用访问失败；8 次均通过四个观测点的采集/传输检查。快照保存在远程 `reports/formal-capture-start-20261104.json` 和本地 `code-results/results/diagnostics/2026-11-04-paper3-formal-capture-start.json`。

## 固定采集计划

| 项目 | 执行设置 |
|---|---|
| Linux | `das@192.168.34.15` |
| VPS | `216.128.147.81`，单台，1 vCPU / 1 GB RAM |
| 数据目录 | `/mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104/` |
| 协议 | Shadowsocks、Trojan、VLESS、VMess、AnyTLS、Hysteria2 |
| 网站 | 原仓库列表按顺序去重后的前 200 个网站 |
| 轮次 | 每站、每协议 5 轮，每轮相邻执行 Pure 与 ToP |
| 总计划 | 6 × 200 × 5 × 2 = 12,000 次访问尝试 |
| 调度 | seed 42；每轮打乱网站/协议组合；每对随机决定 Pure/ToP 先后 |
| 并发 | 同时 1 次访问；四个观测点同步采集，四份 PCAP 并行验证 |
| 访问工作负载 | 单个 HTTPS 文档，跟随重定向；2 MiB 响应体上限；整体 45 秒超时 |
| 客户端 | 相同 requests 实现、请求头、证书校验、超时与响应体上限；不渲染网页、不加载浏览器子资源 |

12,000 是访问尝试数，成功访问数与独立流数在结果中另行统计。失败访问不自动换网站。调度验证：6,000 对任务中，Pure 先执行 3,014 对，ToP 先执行 2,986 对。

## 路径与观测点

Pure：`应用 → Linux wrapper → VPS wrapper → 网站`。

ToP：`应用 → Linux Tor → Linux wrapper → VPS wrapper → Tor 入口 → Tor 网络 → 网站`。

同一协议的 Pure/ToP 读取同一份客户端配置，使用同一认证信息、服务端口和 VPS。TLS 协议启用证书验证，显式信任该 VPS 证书。VPS wrapper 路由为 direct，VPS Tor 服务保持停用。

每次访问保留：

- `pre.pcap`：Linux loopback 上进入本地 wrapper 的连接；该虚拟观测点保留自身分段形态。
- `client_outer.pcap`：Linux 物理网卡与固定 VPS wrapper 端口之间的流量。
- `vps_ingress.pcap`：VPS 物理网卡上与本次 Linux 公网出口、wrapper 端口匹配的流量。
- `vps_egress.pcap`：VPS 外连验证流量；排除 SSH、DNS 和 wrapper 监听端口。通过连接日志、socket 采样、Tor 控制事件进一步识别具体连接。

VPS 上的 tcpdump 通过 SSH 将二进制数据直接写入 Linux，未创建 VPS PCAP 文件。四个抓包进程全部确认就绪后才启动本次客户端；先结束 Tor/wrapper，再关闭抓包流，以保留连接生命周期。记录抓包就绪、Tor 启动/引导完成、请求开始/结束、关闭阶段时间。Tor 缓存按批次复用，进程和连接逐次重建；不把同一 guard 或 circuit 的重复访问视为独立网络路径。

物理网卡采集期间关闭 TSO/GSO/GRO、UDP 分段与硬件 GRO 等实际启用的卸载项，保留原始状态，正常结束/停止时恢复。loopback 不受此设置影响。物理 PCAP 的帧长上限也作为逐次质量检查，防止合并大包再次进入合格集合。

## 逐次质量检查与保留方式

每个完成的尝试立即写入独立 `result.json` 和追加式 `metadata/attempts.jsonl`；开始事件先写入 `events.jsonl`。结果写入后刷新到磁盘。使用进程锁避免重复启动；续跑跳过已有完成记录，并为中断尝试使用新的 attempt ID，保留原文件。

合格任务需要同时满足：

1. 四份 PCAP 可完整解析，抓包进程正常关闭，报告零内核丢包。
2. 没有 SSH 控制包；物理帧大小符合当前 1500 MTU 环境。
3. TCP 的 SYN、SYN/ACK、后续 ACK 和双向负载出现在同一连接；UDP/QUIC 使用双向负载和 QUIC 头证据，结合实际应用访问判断。
4. 客户端 outer 与 VPS ingress 存在相同包证据：TCP 原始序列/确认信息，或 UDP 负载哈希。
5. VPS 转发日志存在；ToP 完成 Tor bootstrap。
6. HTTP 应用访问成功。HTTP 错误、超时、传输失败分别记录，不将 HTTP 错误页面当作成功网页访问。

`eligible_task` 是任务级质量状态。PCAP 内所有连接的握手/负载情况均保留在流清单；尚未完成归因的连接不能直接继承“网站请求流”标签。Tor STREAM/CIRC/ORCONN、可用的首跳共识信息、VPS 连接日志与 socket 采样用于后续关联。

合格任务的四份 PCAP 保留在对应 `raw/<attempt_id>/`。从采集代码更新后开始，失败任务只保留 `result.json`、逐次元数据、错误日志、Tor 控制日志和 VPS 连接日志，临时 PCAP 在验证完成后丢弃。更新记录写入 `metadata/collector-updates.jsonl`。更新前已经存在的失败 PCAP 保持原样。连续三次采集/传输检查失败、剩余空间不足 50 GiB 或发现配置变化时停止并保留证据。普通 HTTP 失败单独计数。

## 2026-11-05 失败原因快照

截至 2026-11-05 10:13，已完成 2,442 次任务，其中 1,584 次合格、794 次 HTTP 应用访问失败、64 次抓包或传输检查失败。服务在连续三次采集/传输失败后停止，随后已从断点恢复。

HTTP 失败主要来自目标网站本身的访问策略。474 次返回 403，173 次超时，33 次返回 400，25 次返回 404，24 次目标证书主机名不匹配，24 次目标主机不可达，19 次返回 401，12 次返回 402，6 次返回 429，5 次返回 460。其余是少量 TLS EOF、连接超时和代理侧错误。这些状态表示网站拒绝、限流、站点失效、地区或路径限制，不能当作成功网页访问。

64 次采集或传输失败中，50 次未通过 VPS egress 或跨观测点检查，8 次 ToP Tor bootstrap 未完成，3 次 tcpdump 或 SSH 抓取流启动异常，2 次 VPS 连接日志不可用，另有少量客户端或物理网卡检查失败。它们反映采集链路质量，不能与网站 HTTP 失败混在一起。

代码更新后的新策略已经验证生效。新失败任务的 PCAP 数量为零，成功任务仍保留四个观测点 PCAP。旧失败任务的 PCAP 未作删除。

截至 2026-11-05 采集继续运行时的 PCAP 清单快照显示，已完成 2,506 次任务，其中 1,627 次合格。正式数据包含 6,508 份 PCAP，总大小约 1.05 GB。失败任务共 879 次，历史失败 PCAP 共 3,428 份，约 314 MB，已在 `metadata/pcap_exclusion.jsonl` 中明确排除，不能用于训练、验证、统计或图表。合格任务的四份 PCAP 全部齐全，质量检查不合格的合格任务为 0。正式清单位于 `metadata/pcap_retained.jsonl`，规则说明位于 `metadata/PCAP_USE_POLICY.md`。

最新清单快照 `metadata/pcap_inventory_20261105T025122Z.json` 已追加入清单。此时已完成 2,517 次任务，其中 1,633 次合格。正式数据为 6,532 份 PCAP，约 1.05 GB。失败任务为 884 次，排除清单中的历史失败 PCAP 为 3,428 份。后台采集仍在继续，数量会随新任务增加。

## 目标流量核验结论

当前合格任务可以进入初步核验和开发，但使用单位应先固定为 `eligible_task`，再从四个观测点中提取流级对象。

从合格任务的分层抽样看，客户端 outer 均连接到对应 VPS wrapper 端口，客户端 outer 与 VPS ingress 存在同一连接的握手和包证据。Pure 任务的 VPS 外连日志主要指向网站的 443 或 80 端口。ToP 任务的 VPS 外连日志主要指向 Tor relay 的 9001 或 9006 端口，说明 VPS 处于 wrapper 转发到 Tor 网络的观察位置，VPS 没有运行第二个 Tor 客户端。Hysteria2 的客户端 outer 使用 UDP/QUIC 双向负载，其他五种协议使用 TCP 握手和双向负载。

这些结果确认了任务级目标路径和观测点。每个任务的 PCAP 仍包含一次访问期间的多个连接，包括 Tor bootstrap、重定向、失败连接和网站附属连接。当前 `eligible_task` 是任务级标签，不能直接把 VPS egress 中最大的连接当作网站请求流。正式流级提取仍需结合 sing-box 连接日志、Tor 控制事件、五元组和阶段时间，将网站请求相关连接与 bootstrap/background 连接分开。

降低失败率最有效的方式是先建立站点可达性筛选表。对每个候选网站使用相同的 wrapper、Pure/ToP 条件和请求头做一次预检，只把两种条件都达到 HTTP 成功且传输检查通过的网站放入正式主体集。这样可以减少 403、证书错误和长期超时，但会改变网站样本分布，预检结果和筛选规则必须冻结并单独报告。对瞬时超时可以增加一次有界恢复尝试并标记为恢复任务，不能把恢复尝试当作新的独立样本。当前批次继续使用既定 200 网站调度，不在中途改变样本集合。

## 目录与来源

```text
/mnt/data/zcx/Tor_crawl/
├── code/
│   ├── Tor-Crawl/                    # 原仓库与网站列表
│   ├── paper3_controlled_capture.py  # 正式采集入口
│   └── test_paper3_controlled_capture.py
├── data/recapture-v2/d1-formal-20261104/
│   ├── configs/                     # 固定配置与证书；凭据配置仅 root 可读
│   ├── metadata/
│   │   ├── manifest.json            # 代码、配置、网站列表哈希与运行参数
│   │   ├── schedule.json            # 12,000 次固定调度
│   │   ├── events.jsonl             # 运行/中断记录
│   │   ├── attempts.jsonl           # 逐次完成记录
│   │   └── offloads.jsonl           # 网卡设置、变更与恢复记录
│   └── raw/<attempt_id>/            # 四份 PCAP、连接日志、阶段时间、结果
├── logs/formal-capture-20261104.log
├── reports/                         # 小规模验证报告与本说明
└── runtime/d1-formal-20261104/tor-cache/
```

原仓库 commit：`8908366cfc298763ed9ca388970da20d5864e00d`。

初始正式采集代码 SHA-256：`f985f39bb7aa42e47a9adf1a618dc48cb657787d140208748c8239699933cd8b`。

2026-11-05 采集代码 SHA-256：`c9ac720137f10361120fbc5ae62091bbdd89941d3c926589e63bde58bece5d23`。

历史 `pilot/`、`d1-aligned/` 不并入本批正式数据。早期脚本存在 SSH 混入、元数据延迟落盘和未真正随机交错的问题；旧报告中的“138 有效任务”是旧验证器结果，不能替代本批质量检查。原文件保留。

## 已完成验证

- 六种协议共 12 次 Pure/ToP 探测访问全部通过四观测点检查；Tor 官方 IP 接口分别返回 Pure 非 Tor、ToP 为 Tor。
- 发现并关闭物理网卡卸载影响后，再对 Shadowsocks 和 Hysteria2 的 Pure/ToP 做 4 次验证，全部通过，包括物理帧长和 TCP/UDP 跨点匹配；网卡原状态恢复记录已写入。
- 七类小规模校验通过：调度数量/唯一性/确定性、配对相邻与顺序平衡、完整握手接受、缺失 SYN 拒绝、跨连接拼接握手拒绝、SSH 污染识别、截断 PCAP 拒绝。验证材料存于远程 `reports/capture-validator-physical-20261104/`。

探测访问与正式访问使用不同数据目录。探测阶段额外调用 Tor IP 接口；正式阶段只访问调度中的目标网站，避免把探测接口流量混入正式请求。

## 查看与停止

在 Linux 查看后台服务：

```bash
systemctl status paper3-formal-capture-20261104.service
```

查看逐次进展：

```bash
tail -n 5 /mnt/data/zcx/Tor_crawl/logs/formal-capture-20261104.log
```

需要停止时，结束服务会触发当前尝试的进程收尾和网卡状态恢复，不删除数据：

```bash
sudo systemctl stop paper3-formal-capture-20261104.service
```

服务属于本次启动的 systemd 临时单元，退出聊天不影响运行。服务器重启后，应核对逐次日志、代码和配置哈希再按原参数续跑；不要从头重复同一批次。
