---
type: execution-guide
status: vps-access-verified-client-location-pending
created: "2026-11-03"
updated: "2026-11-03"
title: "Paper#3 VPS 受控 ToP/Pure 重抓执行文档"
scope: "Topology-aligned recapture, provenance, cleaning, RQ1/RQ2/RQ3 data interfaces"
---

# Paper#3 VPS 受控 ToP/Pure 重抓执行文档

## 1. 执行目标

本轮重抓的目的不是继续扩充旧数据，而是建立一套可以直接支撑 Paper#3 的受控核心数据集：

- ToP 和 Pure 同时重抓；
- 两类使用同一 wrapper、同一 VPS、同一端口、同一配置、同一客户端和同一网站任务；
- 两类唯一差异是是否经过 Tor；
- 主模型输入是客户端物理出口到 VPS 之间的单向外层流；
- 每条外层连接都有任务日志和连接日志可以追溯；
- pre/post 双视角作为额外资产保留，但不强制成为 RQ1 主训练条件。

旧 `dataset_2610` 不删除，也不与新数据拼接成 RQ1 主评估集。旧数据保留三种用途：

1. Pairs pre/post 表示和封装机制分析；
2. AnyTLS/Hysteria2 的历史外部环境参考；
3. 拓扑混杂和评估协议动机证据。

## 2. 协议范围

### 2.1 核心 wrapper

核心研究范围固定为：

- Shadowsocks
- Trojan
- VLESS
- VMess

它们用于主要 RQ1 训练、wrapper leave-one-out 和算法结论。

### 2.2 边界 wrapper

保留但不参与主算法调参：

- AnyTLS：困难 TCP wrapper；
- Hysteria2：UDP/QUIC 跨传输边界。

AnyTLS 和 Hysteria2 使用同样的任务和采集规则，作为冻结模型后的扩展测试。不能为它们单独增加归一化、阈值或模型分支。

sing-box 当前官方配置文档列出 Shadowsocks、VMess、Trojan、VLESS、Hysteria2 和 AnyTLS 的 inbound/outbound 类型；Hysteria2 使用 QUIC/UDP，AnyTLS 为 TCP。正式采集前仍要固定实际 sing-box 版本并逐协议做联调。[sing-box inbound types](https://sing-box.sagernet.org/configuration/inbound/)、[sing-box outbound types](https://sing-box.sagernet.org/configuration/outbound/)、[Hysteria2 inbound](https://sing-box.sagernet.org/configuration/inbound/hysteria2/)、[AnyTLS inbound](https://sing-box.sagernet.org/configuration/inbound/anytls/)

## 3. 网络拓扑

### 3.1 Pure

```text
应用任务
  → 本地 sing-box/mihomo SOCKS
  → VPS 上固定 wrapper inbound
  → VPS 直接访问目标网站
```

### 3.2 ToP

```text
应用任务
  → 本地 Tor 客户端的 SOCKS 入口
  → 本地 sing-box/mihomo（承载 Tor 向入口中继发起的连接）
  → 同一 VPS 上的 wrapper 服务端
  → Tor 入口中继 → Tor 中间中继 → Tor 出口中继
  → 目标网站
```

ToP 中 VPS 解封装后连接的是 Tor 入口中继；访问网站的出口是 Tor 出口中继。Pure 中才由 VPS 连接网站。Tor 的 `Socks5Proxy` 指向本地 wrapper 客户端的 SOCKS 入口。主观测对象始终是客户端至 VPS 的外层连接。参考：[Tor-Crawl 的 ToP 说明](https://github.com/GSTovey/Tor-Crawl/blob/8908366cfc298763ed9ca388970da20d5864e00d/README.md)。

正式数据不使用 Clash Verge 作为中间转发层，不使用机场节点、公共节点池或未记录的自动 failover。Clash Verge 可以用于日常调试，但不能进入正式采集路径。

### 3.3 观测点

**主观测点：客户端物理出口网卡**

这是 Paper#3 的主模型输入，观察客户端到 VPS 的真实互联网外层连接。

**验证观测点：VPS 入口网卡**

用于确认双侧连接、丢包、时间差和 endpoint 映射，不直接替代客户端主输入。

**可选观测点：客户端 loopback**

保存 Tor→本地代理的 pre 视角，用于 Pairs 双视角分析和封装前后映射。

## 4. VPS 和客户端配置

### 4.1 VPS

至少需要一台可控 VPS：

- 固定公网 IP；
- 固定端口；
- root 或等价部署权限；
- sing-box 服务端配置权限；
- VPS 入口网卡抓包权限；
- 服务端连接日志；
- NTP 或等价时间同步；
- 禁用自动节点切换和未记录 failover；
- 固定 sing-box 版本、配置文件和配置哈希。

按用户 2026-11-03 的决定，本轮只使用一台 VPS。第二台不列入本轮采集任务；当前数据用于单一 VPS 环境下的 wrapper/网站/时间块研究，不据此评价跨 VPS 或跨地区泛化。

已通过 SSH 核验本轮 VPS：

| 项目 | 实测/来源 |
|---|---|
| 公网 IPv4 | `216.128.147.81` |
| 地区 | Chicago（用户控制台截图） |
| 系统 | Ubuntu 26.10，x86_64 |
| vCPU | 1 |
| 内存 | 949 MiB；检查时 available 608 MiB |
| 磁盘 | 根分区约 23 GiB，检查时剩余约 16 GiB |
| 网卡 | `enp1s0` |
| 时钟 | UTC，NTP 同步已启用 |
| 已有工具 | tcpdump、Python 3 |
| 待部署 | wrapper 服务端及采集日志服务 |

这些读数是部署前快照。VPS 仅承担协议服务端、转发和服务器侧抓包；Tor、访问任务和主要处理运行在另一台采集客户端。先以全局 2 个访问任务并发试采，再依据 CPU、内存、抓包丢包计数和请求耗时测试 4 个并发，不按六种协议各自无限并发。六种协议不要求同时施加负载。

25 GB 磁盘适合作为分段缓存。完成的 PCAP 分段和日志增量传回既有 `/mnt/data/zcx/paper3/data/` 归档；不使用自动覆盖的环形文件。试采实测每块大小后核算可容纳任务数，剩余空间低于 5 GiB 时停止调度新任务。传输完成不自动删除 VPS 上的文件，任何删除仍需用户单独授权。

### 4.2 客户端

固定以下组件和版本：

- Tor；
- sing-box 或 mihomo 客户端；
- 应用任务容器；
- tcpdump；
- 任务调度器；
- 连接日志收集器。

ToP/Pure 两类必须使用同一客户端镜像和同一客户端配置，任务之间只切换 Tor 是否位于链路中。

## 5. 任务和采集规模

### 5.1 Pilot

正式采集前先做一轮：

```text
2 个 wrapper
50 个网站
ToP/Pure 两类
AB/BA 顺序平衡
同一 VPS
```

Pilot 需要验证：

- ToP/Pure 是否确实使用同一 VPS endpoint；
- 两类是否使用同一 wrapper 配置；
- 连接是否从同样的生命周期起点开始；
- endpoint、节点、时间窗干扰特征分类 AUROC 是否接近 0.5–0.6；
- 失败是否集中在某一条件；
- pre/post 是否可以按 pair_id 对齐；
- TCP、UDP、QUIC 实际传输是否符合配置。

Pilot 不通过时，停止扩大规模，先修复调度和观测位置。

### 5.2 正式 D1

建议规模：

```text
每个 wrapper：
200 个共同网站
每个网站 5 次 ToP
每个网站 5 次 Pure
= 2,000 次任务

6 个 wrapper 合计约 12,000 次任务
```

每个 `(website, wrapper)` 必须尽量同时拥有 ToP/Pure 两类。若某个网站只成功一侧，保留为 single-side 记录，不伪造配对。

### 5.3 交错调度

调度单位为 block：

- 每个 block 使用固定网站子集；
- ToP/Pure 随机交错；
- AB/BA 顺序平衡；
- wrapper、网站、VPS、客户端和时间块交叉出现；
- 每个任务都生成唯一 `task_id`、`pair_id`、`session_id`、`capture_id`。

不能先完成全部 ToP，再开始 Pure。

## 6. 连接生命周期和连续抓包

tcpdump 按 session/block 连续运行，不再为每个 HTTP 请求单独启停抓包。

但是任务边界必须通过任务日志和连接日志确定。

主 D1 采用以下生命周期规则：

- 每个任务使用新的外层 connection epoch，或明确记录长连接的 epoch；
- ToP/Pure 使用完全相同的连接创建和截取规则；
- 两类都保留从 SYN 开始的连接，或者两类都使用同样的 warm-state 片段规则；
- 不允许 ToP 使用长连接中段而 Pure 使用新建连接；
- 连接重用、mux、预连接和辅助连接全部记录，不静默合并。

## 7. 抓包命令和观测接口

### 7.1 客户端主观测点

按 wrapper 固定 VPS endpoint 和端口，示例：

```bash
tcpdump -i eth0 -s 0 -U -n \
  -w client_outer/<capture_id>.pcap \
  'host <VPS_IP> and (tcp or udp) and not port 53'
```

正式配置中必须把 `<VPS_IP>`、端口、接口、snaplen、时间源写入 manifest，不使用未记录的宽泛抓包规则。

### 7.2 VPS 验证观测点

```bash
tcpdump -i eth0 -s 0 -U -n \
  -w vps_ingress/<capture_id>.pcap \
  '(tcp or udp) and not port 53'
```

VPS 侧 pcap 主要用于连接映射、丢包和到达顺序核验。

### 7.3 pre 视角

```bash
tcpdump -i lo -s 0 -U -n \
  -w pre/<capture_id>.pcap \
  'tcp and port <LOCAL_PROXY_PORT>'
```

pre 视角与 post/outer 视角共享同一 `pair_id`、`task_id` 和 `session_id`。

## 8. 必须保存的 provenance

### 8.1 任务表

```text
task_id
pair_id
session_id
campaign_id
block_id
condition                 # top / pure
wrapper
transport
website
website_rank
client_id
vps_id
server_id
config_id
config_sha256
tor_enabled
tor_version
singbox_version
mihomo_version
capture_start
capture_end
schedule_order
```

### 8.2 连接表

```text
task_id
session_id
outer_connection_id
flow_id
src_ip
src_port
dst_ip
dst_port
protocol
first_timestamp
last_timestamp
syn_seen
fin_seen
rst_seen
bytes_c2s
bytes_s2c
packet_count
connection_role
mapping_confidence
```

### 8.3 质量表

```text
capture_id
pcap_sha256
pcap_bytes
parse_status
http_status
body_length
capture_quality_status
failure_reason
truncated
clock_status
mapping_status
```

`condition` 只能来自任务调度、route config、Tor 状态和连接日志的组合，不能只来自 endpoint。

## 9. 数据目录

远程目录固定为：

```text
/mnt/data/zcx/paper3/data/recapture-v2/
├── pilot/
│   ├── pcaps/client_outer/
│   ├── pcaps/vps_ingress/
│   ├── pcaps/pre/
│   └── metadata/
├── d1-aligned/
│   ├── pcaps/client_outer/
│   ├── pcaps/vps_ingress/
│   ├── pcaps/pre/
│   ├── metadata/
│   ├── flow-manifest/
│   └── events/
├── d2-paired-views/
│   ├── metadata/
│   ├── pre-events/
│   └── post-events/
├── d3-drift/
│   ├── metadata/
│   ├── pcaps/
│   └── events/
├── quarantine/
├── reports/
└── checksums/
```

原始 pcap、失败样本和配置快照全部保留。清洗只生成派生表，不覆盖原始数据。

## 10. 初步清洗流程

### Step 1：文件完整性

- 校验文件存在、大小和 SHA256；
- 解析 classic pcap/pcapng header；
- 记录 linktype、snaplen、首末时间和包数；
- 失败文件进入 `quarantine/`，不删除。

### Step 2：连接解析

- 提取 TCP/UDP/QUIC 五元组；
- 记录 frame index、首末时间、包数、方向字节和 payload length；
- 识别 SYN、FIN、RST；
- 用连接日志映射 target/parallel/control/auxiliary。

### Step 3：标签确认

只有同时满足以下条件才进入 D1 主集：

- 任务 condition 明确；
- wrapper、transport、VPS 和配置哈希明确；
- 外层连接与 task/session 唯一映射；
- ToP/Pure 路由状态可核验；
- pcap 通过完整性检查。

其余记录保留为 `task_only`、`ambiguous` 或 `invalid`。

### Step 4：事件表

统一生成：

```text
event_id
capture_id
candidate_id
flow_id
task_id
pair_id
session_id
event_index
capture_timestamp
arrival_timestamp
direction
frame_length
payload_length
transport
fin_seen
rst_seen
order_mode
```

没有真实 arrival timestamp 时，统一标记：

```text
order_mode=capture_order_replay
arrival_timestamp=null
```

### Step 5：模型输入隔离

模型只能读取事件值和可观测传输字段，不能读取 condition、wrapper、website、server、pair 或 connection log 字段。

## 11. RQ 数据分工

### RQ1 主集

使用 D1：

- client outer 单向流；
- ToP/Pure 任务标签；
- 核心四 wrapper 主结论；
- AnyTLS/Hysteria2 边界测试；
- wrapper、website、time block 分组隔离；本轮 server_id 固定，跨服务器留出不适用。

### RQ2 数据

使用 D1 的逐事件序列、D2 pre/post 双视角和 D3 drift：

- 研究证据随事件到达如何更新；
- 研究截断、缺失和乱序；
- 不重新包装 RQ1 的表示学习为新的算法贡献。

### RQ3 数据

使用冻结后的 evidence model 和质量状态：

- 继续观察；
- 接受 ToP；
- 接受 Pure；
- 保持未决；
- 报告 decision cost、ever-alert FPR、unresolved rate。

## 12. 正式启动闸门

Pilot 通过标准：

1. ToP/Pure endpoint、VPS、wrapper 和 config 完全一致；
2. 保留主集的 connection mapping coverage 为 100%；
3. 同一任务规则下 ToP/Pure 的 SYN/lifecycle 处理一致；
4. 仅用 endpoint、node、time block 的 nuisance classifier AUROC 接近 0.5–0.6；
5. 失败和截断样本均有记录；
6. TCP/UDP/QUIC 实际类型与配置一致；
7. pre/post 能按 pair/session 映射。

Pilot 未通过时不进入 12,000 次正式采集。

## 13. 当前部署输入和仓库改动

VPS 地址与登录方式已经收到且验证成功。密码不写入本文件或代码仓库。网站清单、访问逻辑和容器基础来自用户仓库 `GSTovey/Tor-Crawl`；2026-11-03 检查的 HEAD 为 `8908366cfc298763ed9ca388970da20d5864e00d`。实际部署版本、端口、配置、任务清单和证书材料由实施脚本生成并记录，不要求用户逐项准备。

目前唯一必需的用户选择是：Tor-Crawl 在哪台客户端主机执行，以及该主机的访问方式。旧采集资料指向 Windows 的 `g:\Tor_Crawl`；既有 Linux 分析服务器也可以作为另一个采集端候选。采集客户端不能与本轮代理服务端放在同一台 VPS 上。若使用 Windows/Docker Desktop，必须另外定位宿主机物理出口抓包接口，容器 `eth0` 不能直接当作物理出口。

域名不是启动实验的必需条件：有域名时可采用受信任证书；没有域名时可为受控客户端部署实验 CA 和固定服务端名称，显式信任并校验证书，不能靠关闭 TLS 验证代替配置。

已读到的仓库代码表明，改动不止替换商用节点地址：

1. 固定直连本次 VPS 的协议配置，关闭节点池自动获取和 failover；移除正式路径对 Clash Verge 的依赖。
2. 复用网站清单和访问逻辑，调度改为 ToP/Pure 块内随机交错；保持任务参数和响应读取上限一致。
3. `docker/crawl_pcap.py` 与 `docker/recapture/capture.py` 仍有按请求启动/停止抓包的路径，需改为块级连续抓包并记录连接生命周期。
4. 上述脚本有自动删除旧文件、小文件或失败 PCAP 的代码路径。新采集入口需改为唯一文件名、保留失败与状态标注；不运行原清理逻辑。
5. 将客户端、VPS 和 pre 视角与任务/连接日志关联，保留双视角配对和实际外层传输信息。

以上为已核对的改动范围；本次只读取仓库并验证 VPS，没有部署代理服务或启动采集。

这套数据准备完成后，D1 支撑 RQ1，D2 支撑封装前后机制分析，D3 支撑漂移和在线更新，旧数据只作为历史与外部参考，不再与新 D1 混合成主评估集。
