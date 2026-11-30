---
type: execution-guide
status: draft-for-user-review
created: "2026-11-06"
title: "Paper#3 补采执行指南（v3）"
scope: "因果干预、Pure 负样本扩充、承载族扩充、常驻 Tor 会话"
base_campaign: "d1-formal-20261104"
---

# Paper#3 补采执行指南（v3）

## 0. 这次补采要回答什么

前几轮诊断把问题收窄到四点，本次补采逐一对应：

| 已观察到的问题 | 补采活动 | 拿到数据后要回答的问题 |
|---|---|---|
| AnyTLS 上行误报，首次告警事件中位数 7、触发载荷中位数 552 字节 | C1 因果干预 | 误报是否由 AnyTLS 的 padding 方案引起 |
| Hysteria2 误报集中在小 UDP 包，均值/方差替换无效 | C1 因果干预 + 现有数据分析 | 误报来自 QUIC 控制包、混淆层，还是拥塞控制节奏 |
| 每个承载的校准池只有 28–42 条 Pure，1% 尾部和低基率网格做不出来 | C2 Pure 负样本扩充 | 1% 工作点能否被正式验证；低基率校准是否成立 |
| 只有 6 个承载、UDP 只有 1 个，无法做族内留一 | C3 承载族扩充 | 同族未见承载能否迁移；未见族能否被识别为"不支持" |
| 每次访问重建 Tor 进程，前缀总包含 bootstrap | C4 常驻 Tor 会话 | 中途接入长连接的观察者能做到什么程度 |

优先级：C1 > C2(W1) > C3 > C2(W2–W5) ≈ C4。C1 数据量小，拿到后就可以用冻结的检查点直接分析，不必等其他活动完成。

## 1. 全局不变量

以下规则对所有活动生效，与 `d1-formal-20261104` 保持一致：

1. **同一套基础设施**：同一台 Linux 采集端（`das@192.168.34.15`）、同一台 VPS（`216.128.147.81`）、同一套四观测点（`pre`、`client_outer`、`vps_ingress`、`vps_egress`）、同一组质量检查。
2. **固定版本**：沿用当前 sing-box 与 Tor 版本，开始前写入 manifest。如果因为某个协议或参数（例如 Hysteria2 的 `gecko`）必须升级 sing-box，所有现有承载都要在新版本下补一组锚点（见 1.4），不能静默升级。
3. **并发保持 1**：已验证的是单并发。VPS 只有 1 vCPU / 1 GB，提高并发会改变时序特征，不在本轮改动。
4. **网卡卸载**：物理网卡继续关闭 TSO/GSO/GRO 与 UDP 分段，结束后恢复，并写入 `offloads.jsonl`。
5. **ToP/Pure 相邻配对**：除 C2 中明确为"Pure 单侧"的部分外，每个 `(site, carrier, round)` 相邻执行 ToP 与 Pure，先后随机决定。
6. **原始数据不覆盖**：新建 `recapture-v3/` 目录，不写入 `d1-formal-20261104/`。失败任务保留 `result.json`、日志和 Tor 控制事件，沿用当前"失败任务丢弃临时 PCAP"的策略。
7. **模型输入隔离**：任何派生表都不能把 `campaign_id`、`arm_id`、`carrier_id`、端口或站点作为模型输入。

### 1.1 目录

```text
/mnt/data/zcx/Tor_crawl/data/recapture-v3/
├── registry/
│   ├── site_partition_v3.json        # 采集前冻结，含哈希
│   ├── carrier_registry_v3.json      # 承载/配置变体/端口/族
│   └── arm_registry_v3.json          # C1 干预臂定义
├── c1-intervention/
├── c2-pure-expansion/
├── c3-carrier-family/
├── c4-steady-session/
├── anchors/
└── reports/
```

每个活动目录内部沿用 `configs/`、`metadata/{manifest,schedule,events,attempts,offloads}`、`raw/<attempt_id>/` 的现有结构。

### 1.2 站点分区（采集前冻结）

- **已有的 200 个站点**沿用现有分区：95 train、30 calibration、30 S0 confirmation，其余为不合格站点。S0 confirmation 站点在本轮所有活动中只采集、不打开分析。
- **新站点**来自固定日期的 Tranco 列表（记录 list ID）。排除已有 200 个站点后按排名取候选，按可注册域名去重。
- **新站点分区**在任何正式采集之前一次性完成，seed 固定为 42：70% 进入 dev（之后再细分 train/cal），30% 进入新的确认集 S1。分区文件写入哈希，之后不得修改。
- S1 与 S0 一样，在方法冻结前不打开。

### 1.3 站点预检

正式运行报告记录的 HTTP 失败约占 33%，主要是 403、超时和 400。新站点进入调度前先预检一次：

- 用 Shadowsocks 承载，每个候选站点各做一次 Pure 和一次 ToP 访问，请求头、超时与正式任务一致。
- 记录两种条件的结果。Pure 成功的站点可进入 C2；两种条件都成功的站点才可进入需要配对的活动（C1、C3、C4）。
- 预检规则、结果和站点通过率写进 `reports/site_prescreen_v3.json` 并冻结。论文中要报告这一步带来的站点选择效应。
- 预检流量不进入任何训练或评估集。

### 1.4 时间漂移锚点

每个活动开始和结束时各跑一组锚点：Shadowsocks 与 Trojan，从 train 分区取 20 个站点，每站 1 轮，ToP/Pure 配对，共 80 次尝试。用于检查不同活动之间是否存在时间、网络或版本漂移。

### 1.5 新增元数据字段

在现有任务表基础上增加：

```text
campaign_id               # c1 / c2 / c3 / c4 / anchor
arm_id                    # 仅 C1，否则 null
carrier_id                # wrapper + 配置变体，例如 anytls-pad-default
carrier_config_sha256
inbound_port
observable_family         # 从 PCAP 推导，不从配置读取，见 4.2
workload_type             # W1–W5
session_mode              # fresh / steady
session_id_steady         # 仅 C4
visit_index_in_session    # 仅 C4
tor_process_uptime_s      # 访问开始时 Tor 进程已运行的时间
site_partition            # train / cal / confirm_S0 / dev_v3 / confirm_S1
prescreen_status
padding_scheme_sha256     # 仅 AnyTLS
anytls_session_reuse      # 本次外层连接是新会话还是复用会话
hy2_obfs                  # none / salamander / gecko
hy2_cc                    # brutal / bbr
```

### 1.6 提取器修正（采集前就要修好）

按 11-06 的方向勘误，新提取器必须把客户端设为 `local_endpoint`。在流提取脚本中加两条硬性测试：

- TCP：每条外层连接的第一个 SYN 必须标为 `up`；
- UDP：每条外层连接的第一个客户端数据报必须标为 `up`。

任一测试失败就停止提取。

## 2. C1 因果干预（最优先）

### 2.1 AnyTLS padding

**依据**：sing-box 文档写明 AnyTLS 的默认 padding 方案为 `stop=8`，即只处理前 8 个包，其中第 2–7 个包的填充区间是 400–1000 字节（[sing-box AnyTLS inbound](https://sing-box.sagernet.org/configuration/inbound/anytls/)）。协议文档说明，padding 由客户端施加在发往服务端的写入上。客户端第一次建立会话时使用默认方案；收到服务端的 `cmdUpdatePaddingScheme` 后，之后新建的会话才使用服务端下发的方案。客户端还必须实现会话复用，例如空闲会话 60 秒后清理（[AnyTLS 协议文档](https://github.com/anytls/anytls-go/blob/main/docs/protocol.md)）。这与观察到的现象吻合：误报出现在物理上行，首次告警在第 7 个事件，触发载荷 552 字节。

**关键约束**：当前每次任务都重建客户端进程，所以每次测到的都是"第一次会话"，用的总是内置默认方案。只改服务端 `padding_scheme` 是无效的。

**实现方式（首选：预热会话）**：

1. 在 VPS 上为每个干预臂开一个独立的 AnyTLS inbound（不同端口），分别设置 `padding_scheme`。
2. 每次任务启动客户端后，先通过该承载访问一个固定的非目标地址作为预热，让客户端收到服务端方案。
3. 客户端 outbound 设置 `min_idle_session: 0`、较短的 `idle_session_timeout`（例如 5 秒）。预热结束后等待超过"超时 + 检查周期"，确认预热会话已关闭。
4. 然后开始正式访问。正式访问必须新建会话，用的才是服务端下发的方案。
5. 抓包从预热之前开始。预热连接在 `connection_role` 中标为 `warmup`，不进入模型输入。

**干预臂**（所有臂使用完全相同的预热流程，只有服务端方案不同）：

| arm_id | 服务端 padding_scheme | 用途 |
|---|---|---|
| `anytls-pad-default` | 与文档默认值完全一致 | 对照组，排除"预热流程本身改变了流量"的解释 |
| `anytls-pad-off` | `["stop=0"]` | 关闭 padding。文档没有明确给出关闭方式，必须在 pilot 中验证 |
| `anytls-pad-shift` | 保持 `stop=8` 结构，把 400–1000 区间整体移到 1100–1400 | 剂量对照：只把填充长度移出 Tor cell 附近区域 |

**备选**：如果预热方案无法稳定让正式访问用上新方案，就改为在客户端源码中修改默认方案并单独编译，在 `carrier_config_sha256` 中写入二进制哈希。这条路改动更大，只在首选失败时使用。

**Pilot 验证（必须通过）**：每个臂 Pure 5 次。检查正式访问外层连接上行前 8 个 TLS record 的长度：

- `default`：有落在 400–1000 区间的 record，并且不随网站内容变化；
- `off`：前 8 个 record 的长度随应用数据变化，没有固定区间的填充；
- `shift`：填充 record 落在 1100–1400。

同时核对 `anytls_session_reuse`，确认正式访问没有复用预热会话。

### 2.2 Hysteria2 混淆层与拥塞控制

**依据**：sing-box 的 Hysteria2 inbound 文档说明：
- `obfs` 支持 `salamander` 和 `gecko`，留空即关闭；`gecko` 另有 `min_packet_size`/`max_packet_size`，默认 512/1200 字节。
- 未设置 `up_mbps`/`down_mbps` 时，服务端会让客户端使用 BBR；设置后则不允许使用 BBR（[sing-box Hysteria2 inbound](https://sing-box.sagernet.org/configuration/inbound/hysteria2/)）。

**开始前**：从 `d1-formal-20261104/configs/` 读取当前的 Hysteria2 配置，确认当前的 `obfs` 和拥塞控制状态，以此作为 `hy2-base`。

| arm_id | 改动 | 用途 |
|---|---|---|
| `hy2-base` | 与正式采集一致 | 对照组 |
| `hy2-salamander` | 开启 `salamander` | 去掉可见的 QUIC 头部，检验误报是否依赖 QUIC 头部结构 |
| `hy2-cc-alt` | 切换到当前没在用的那种拥塞控制（BBR ↔ Brutal） | 检验误报是否来自发送节奏 |
| `hy2-gecko`（可选） | `gecko`，使用默认包长范围 | 当前 sing-box 版本支持时才做，作为 Hysteria2 的"填充"类比；不支持就不做，不为此升级版本 |

每个臂使用独立的 inbound 端口，可以在调度中随机交错执行，不需要重启服务。

**Pilot 验证**：每个臂 Pure 5 次。`salamander` 下 `client_outer` 上应看不到可解析的 QUIC 长头部；`cc-alt` 的配置或服务端日志中要能确认拥塞控制确实切换了。

### 2.3 规模与调度

- 站点：从已有的 train 分区取 40 个站点（已知可达，不消耗新站点）。
- 每个臂：40 站 × 3 轮 × ToP/Pure = 240 次尝试。
- 臂数：AnyTLS 3 个 + Hysteria2 3 个 = 1,440 次尝试；加 `gecko` 则为 1,680 次。
- 调度：每个 `(site, round)` 内，同一 wrapper 的各个臂按随机顺序依次执行，避免臂与时间段混在一起。

按正式运行约 108 次/小时的平均速度，C1 大约需要 14–16 小时。实际速度以 pilot 实测为准。

### 2.4 预先登记的判定规则

用 AnyTLS/Hysteria2 各自留出的冻结检查点评分，不重新训练，阈值使用原源阈值。

- **AnyTLS padding 是主因**：`off` 臂上行 Pure 的 FPR 相对 `default` 至少下降 2/3，且 `shift` 臂同样下降。如果只有 `off` 下降而 `shift` 不降，说明是"有没有填充"而不是"填充长度落在哪里"在起作用，需要分开写。
- **Hysteria2**：分别比较 `salamander` 与 `cc-alt` 相对 `base` 的 FPR 变化。两者都不改变 FPR，就把排查重点转到 QUIC 控制包（见 2.5）。
- 每个臂都报告 ToP Recall，排除"FPR 降低只是因为整体分数降低"的情况。

### 2.5 不需要采集的并行分析

Hysteria2 下行误报的触发 UDP 载荷中位数为 37 字节。可以直接在现有数据上检验它是否是 QUIC 的 ACK 类控制包：统计小包长度的众数，以及这些包与反方向数据包之间的时间关系。这一步与 C1 并行做，不占采集时间。

## 3. C2 Pure 负样本扩充

### 3.1 W1：与现有任务同构（主体）

- **工作负载**：与正式采集完全一致，即单个 HTTPS 文档、跟随重定向、2 MiB 响应体上限、45 秒超时、相同的 requests 实现与请求头。
- **站点**：新的 dev_v3 与 S1 站点（经 1.3 预检，Pure 成功）。目标是至少 500 个通过预检的新站点，按 1.2 的比例分区。
- **规模**：6 个现有承载 × 500 站 × 2 轮 Pure = 6,000 次 Pure 尝试。
- **ToP 锚定**：同一批站点中，每个承载随机抽 10% 的 `(site, round)` 同时做 ToP，约 600 次。目的有两个：
  1. 避免"活动批次"与类别完全一致，否则批次本身就成了可学习的捷径；
  2. 让低基率校准池具备真实的混合组成。
- **预期**：现有数据大约每个任务 1.8 条外层流，每个承载大约能得到 1,500 条以上的新 Pure 流，覆盖 500 个独立站点。这样 1% 工作点就有了按站点聚类计数的验证基础：0 次误报时 95% 上界约为 \(3/n\)，\(n\) 要按独立站点数算。

**低基率网格的现实预期**：
- 1% 网格在单个承载内可以做；
- 0.1% 网格在单个承载内仍然只能放进 1–2 个 ToP 任务，只适合在全局池（约 9,000 条 Pure）上做；
- 这一点要在报告里如实写明。

### 3.2 W2–W5：负类工作负载压力测试

当前的负类只有"单文档网页访问"，比现实中经过代理的背景流量简单得多。W2–W5 用来检验检测器会不会在别的 Pure 应用上误报。

| 类型 | 内容 | 目标地址 |
|---|---|---|
| W2 多资源页面 | 取 HTML，再并发 4 路抓取最多 10 个同源子资源 | 新站点（dev_v3） |
| W3 大文件下载 | 下载 10 MiB 固定文件 | 自建目标机 |
| W4 交互式长连接 | 60 秒会话，每 2–5 秒随机间隔发送一次小请求（保持连接或 WebSocket） | 自建目标机 |
| W5 节奏流媒体 | 每秒一次 256 KiB 的 Range 请求，持续 60 秒 | 自建目标机 |

**自建目标机**：使用一台独立的小 VPS 或静态文件服务，不能是代理 VPS 本身，否则 `vps_egress` 和回环流量会混在一起。地址与内容哈希写入 manifest。

**规模**：每个现有承载、每类负载 60 次 Pure，共 6 × 4 × 60 = 1,440 次。另外为 W2 和 W4 每个承载各做 30 次 ToP（共 360 次）。W3/W5 走 Tor 太慢且对 Tor 网络负担大，不做 ToP。

**使用规则（先写死）**：W2–W5 的 Pure 只用于评估 FPR，不进入训练与校准。只有存在对应 ToP 的 W2/W4，才可以在之后讨论是否用于训练。否则"工作负载类型"会变成一条类别捷径。

### 3.3 磁盘与抓包长度

当前 W1 约 0.65 MB/任务（1,633 个合格任务约 1.05 GB），W1 的扩充不构成压力。W3/W5 四个观测点各记录约 10–15 MiB，1,440 次 Pure 中涉及 W3/W5 的约 720 次，总计约 30–45 GB。

- 优先保持全长抓包。
- 如果空间不足，只对 W3/W5 的物理观测点降低 snaplen（例如 256 字节），并把跨点匹配改成"头部 + 载荷前 N 字节哈希"。改动前先在 pilot 中验证匹配器仍然能通过。snaplen 写入 manifest。
- 沿用"剩余空间不足 50 GiB 就停止"的规则。

## 4. C3 承载族扩充

### 4.1 新增承载

以下协议都在 sing-box 的 inbound 和 outbound 列表中（[sing-box inbound](https://sing-box.sagernet.org/configuration/inbound/)、[sing-box outbound](https://sing-box.sagernet.org/configuration/outbound/)）。

| 预期族 | 现有 | 新增（优先级从高到低） |
|---|---|---|
| UDP/QUIC | Hysteria2 | `tuic`（v5）、`hysteria`（v1） |
| TCP + 可见 TLS | Trojan、AnyTLS、VLESS/VMess（以实际配置为准） | `shadowtls`（v3，内层用 Shadowsocks）、VLESS + Reality |
| TCP 全加密 | Shadowsocks、VMess（若未启用 TLS） | 可选：Shadowsocks 2022 与当前加密方式的对照 |
| 可选 | — | `naive`：sing-box 的 naive outbound 可能需要特定构建，联调成本高时跳过 |

目标是 UDP 族和 TLS 族各至少 3 个成员，这样才能做族内留一。

### 4.2 承载族由观测推导

`observable_family` 只能从 `client_outer` PCAP 推导，不能读取配置：

- 传输层是 TCP 还是 UDP；
- 外层是否能解析出 TLS ClientHello；
- UDP 上是否能解析出 QUIC 长头部；
- 都不满足的，标为"全加密"。

推导规则写成脚本并冻结。推导结果与配置不一致的承载单独列出（例如开了 `salamander` 的 Hysteria2 很可能会被归为"UDP 全加密"），这本身就是承载族划分要报告的内容。

### 4.3 规模

每个新增承载：

- 已有 125 个 dev 站点 × 2 轮 × ToP/Pure = 500 次；
- dev_v3 站点 300 个 × 1 轮 Pure = 300 次（与 C2 一致的负类扩充）；
- S0 + S1 确认站点 × 1 轮 × ToP/Pure（只采集、不分析）。

4 个新增承载大约 4,000–4,500 次尝试。每个新承载先做单站点联调，再做 10 次 Pure/ToP pilot，通过四观测点检查后才进入正式调度。

## 5. C4 常驻 Tor 会话

**目的**：现实中 Tor 客户端常驻，guard 连接寿命很长。现有数据每次访问都重建进程，每条 ToP 外层流都从链路握手和 bootstrap 开始。

**会话结构**：
1. 启动 wrapper 客户端和 Tor，完成 bootstrap；
2. 在同一 Tor 进程中依次访问 12 个站点，访问间隔在 5–30 秒之间随机；
3. 整个会话连续抓包，结束后再关闭进程。
- Pure 会话结构相同，只是没有 Tor。
- Tor 的 `MaxCircuitDirtiness` 等参数保持默认并记录。通过 Tor 控制端口记录 STREAM/CIRC/ORCONN 事件和时间，用于事后标注每次访问对应的时间段。
- AnyTLS 在常驻模式下会复用会话，要记录 `anytls_session_reuse`。

**规模**：Shadowsocks、Trojan、VLESS、VMess、Hysteria2 共 5 个承载，每个承载每种条件 20 个会话，共 200 个会话、2,400 次访问。按每个会话约 6 分钟估算，约 20 小时。

**评估用途**：只用"bootstrap 完成之后"的片段，模拟中途接入的观察者。这部分数据只用于评估，不进入训练，除非之后单独决定。

## 6. 执行顺序与时间估计

| 阶段 | 内容 | 尝试次数 | 估计时间 |
|---|---|---:|---:|
| P0 | 冻结站点分区、预检新站点、配置各臂和新承载、各项 pilot | 约 1,200（预检）+ 约 200（pilot） | 0.5–1 天 |
| P1 | C1 干预 + 前后锚点 | 约 1,600 | 约 16 小时 |
| P2 | C2 W1 + ToP 锚定 | 约 6,600 | 2–3 天 |
| P3 | C3 新承载 | 约 4,500 | 约 2 天 |
| P4 | C2 W2–W5 与 C4 常驻会话 | 约 1,800 + 200 个会话 | 2 天 |

时间按 11-04 至 11-05 正式运行的平均速度（约 108 次/小时，ToP/Pure 混合）估算。Pure 单侧任务不需要 Tor bootstrap，速度可能更快，以 P0 实测为准。全部完成大约需要 1–1.5 周。

P1 完成后就可以开始 C1 分析，与 P2 及之后的采集并行。

## 7. 质量关口

### 7.1 每次尝试

沿用现有六项合格检查（四份 PCAP 完整、零内核丢包、帧长符合 MTU、握手与负载完整、跨点包证据、转发日志与 Tor bootstrap、HTTP 成功），另加：

- C1：干预臂的实际效果符合 2.1/2.2 的 pilot 验证标准（逐次抽检长度特征）；
- C4：会话内每次访问都能从 Tor 控制事件中定位到时间段。

### 7.2 每个活动结束后

1. **活动漂移检查**：对同一站点、同一承载，用模型输入特征训练一个"旧 Pure 与新 Pure"的区分器，AUROC 要接近 0.5–0.6。超出就把该活动当作漂移数据单独报告，不并入主评估集。
2. **锚点对比**：前后锚点与 `d1-formal-20261104` 同配置数据之间的分布差异。
3. **失败结构**：按条件、承载、站点分别报告失败率，检查是否集中在某个臂或某个承载。

### 7.3 停止条件

沿用现有规则：连续三次采集或传输失败、剩余空间不足 50 GiB、发现配置变化。另外：C1 任一臂的 pilot 验证没有通过，就停止该臂，不要带着未生效的干预继续采集。

## 8. 不要做的事

- 不把新数据并入 `d1-formal-20261104` 重算旧结果；新旧数据用 `campaign_id` 区分，合并必须在漂移检查通过之后。
- 不在采集过程中改变站点分区、预检规则或干预臂定义。
- 不打开 S0 和 S1 确认集。
- 不用重复抽样或复制流量去凑低基率网格。
- 不让 W2–W5 的 Pure 在没有对应 ToP 的情况下进入训练。
- 不在 VPS 上运行第二个 Tor 客户端，也不让代理 VPS 充当 W3–W5 的目标机。

## 9. 交回时需要的产物

每个活动交回：

1. `manifest.json`、`schedule.json`、`attempts.jsonl`、站点分区与承载注册表的哈希；
2. 预检报告与站点通过率；
3. 各 pilot 的验证记录（AnyTLS 前 8 个 record 的长度、Hysteria2 的混淆和拥塞控制确认）；
4. 合格任务清单（从 `attempts.jsonl` 与 `result.json` 重建，不依赖中途快照）；
5. 活动漂移检查与锚点对比结果；
6. 失败结构表。

拿到这些之后，进入下一阶段：先做 C1 的因果判定，再根据结果决定事件语义规范化层的具体设计。