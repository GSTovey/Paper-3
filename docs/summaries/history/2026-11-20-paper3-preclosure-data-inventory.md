---
type: capture-data-handoff
created: "2026-11-11"
contract_basis: "当前采集器、冻结注册表、原始任务日志与既有派生清单"
remote_root: "/mnt/data/zcx"
statistics_snapshot: "/mnt/data/zcx/Tor_crawl/reports/capture-data-actuals-20261120T131257+0800.json"
---

# Paper#3 全部采集数据交接文档

本文覆盖第三篇工作涉及的早期 Vast ToP 归档、`dataset_2610` 历史自采库、已完成的受控核心库，以及多地区补充库。原始 PCAP 和逐次元数据以 Linux 服务器上的文件为权威来源。本地正文是当前可编辑交接源，远程 `Tor_crawl/reports/` 保存阅读副本。

第 2 节按实际留存的文件和已验收的采集单元统计。后续章节说明数据的采集路径、生成条件、标签、配对及使用范围。

C2 既有数据含 W1 网站访问和 W2–W5 多负载访问。C2 W2 共享站点清单含 710 个合格访问，其中 614 个为新采、96 个引用既有文件，共 355 个 Pure/ToP 配对。模型输入按实际目的注册域和冻结开发折归类，复用行保留原始 PCAP 路径。验收清单为 `recapture-v3/c2-w2-site-coverage/metadata/accepted_w2_cohort.json`。

C5 包含多站点交互 W4m 及四种新增承载上的 W2，供开发训练。C6 封存 2,353 个 W6 WebSocket 与 W7 RSS/Atom 访问，共 9,412 份 PCAP。两类 C6 数据的实际来源分别为纽约自建 WebSocket 服务和 S0/S1 网站订阅接口。[C2 W2、C5 与 C6 实采记录](/Users/tovey/Desktop/Paper#3/docs/summaries/2026-11-12-paper3-c5c6-capture-execution.md)按负载和代理地区列出数量、协议及原始文件入口。

用途以 `recapture-v3/registry/protocol_amendments.json` 为准：W2/W4 和 C5 属于开发训练，W3/W5/C4 用于压力评估，C6 与 S0/S1 按统一规则封存。C3 的 A4 样本来自实际开发站点，保留地区、承载、Pure/ToP 及供体来源字段。

## 1. 接手入口与完整资产目录

| 数据批次 | 远程原始数据目录 | 标签来源与当前用途 |
|---|---|---|
| 早期 Vast 五类库 | `/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/Tor-over-Proxy/` | 目录含 `normal`、`tor`、`tor_shadowsocks`、`tor_trojan`、`tor_vmess`，用于早期来源复核和历史对照 |
| 早期 Vast 代理族库 | `/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/Tor_proxy_family/` | `Pure_Proxy`、`Tor_over_Proxy`、`Traffic_Pairs` 原始标签及路径配对，保留早期实验来源 |
| 历史重抓库 | `/mnt/data/zcx/dataset_2610/pcap/` | 四类采集模式与完整 `capture_index.csv`，用于既有处理结果复核、观测点和拓扑对照 |
| 受控正式核心库 | `/mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104/` | 已完成，六种承载、同 VPS 的 Pure/ToP、每次访问四观测点，是当前正式核心数据来源 |
| 多地区补充库 | `/mnt/data/zcx/Tor_crawl/data/recapture-v3/regions/` | 三地的 C1、C2、C3、C4、跨地域参考和前后锚点，完成情况见统计快照 |
| 受控初始试采与验证 | `/mnt/data/zcx/Tor_crawl/data/recapture-v2/` 下其余活动，以及 `recapture-v3` 的 pilot、connectivity、validation 和早期源目录 | 用于采集器验证、版本追溯和干预生效检查，各目录用途见第 11 节 |

正式受控数据的统一入口由核心库和多地区补充库组成。历史库保留各自的拓扑、节点和采集时期字段，跨库分析时显式保留数据来源。

远程职责目录如下。

```text
/mnt/data/zcx/
├── Vast_World_Traffic_Dataset/
│   ├── Raw_Pcap/Tor-over-Proxy/         早期五类原始归档
│   ├── Raw_Pcap/Tor_proxy_family/       早期代理族原始归档
│   ├── Vast_World_Traffic_Feature_Set/   早期 Darkflow 等派生特征
│   └── Tools/darkflow/                  已有流提取工具
├── dataset_2610/
│   ├── pcap/                           历史重抓原始文件
│   └── metadata/                       文件清单、条件、节点和采集来源
├── Tor_crawl/
│   ├── code/                           受控采集与数据清点代码
│   ├── data/recapture-v2/               核心库及其初始验证
│   ├── data/recapture-v3/               多地区补采及注册表
│   ├── reports/                        交接副本和统计 JSON
│   ├── logs/                           调度、恢复和运行日志
│   └── runtime/                        进程锁、SSH 控制和 Tor 缓存
└── paper3/
    ├── code/                           已有前处理、归因和实验代码
    └── data/                           既有流清单、事件和实验派生结果
```

## 2. 当前统计快照

<!-- CAPTURE_STATS_BEGIN -->

统计核验时间为 2026-11-20T13:12:57+08:00。

| 原始数据目录 | PCAP 路径数 | 物理唯一 PCAP | 文件字节 GB |
|---|---:|---:|---:|
| `/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/Tor-over-Proxy` | 9,022 | 9,022 | 45.011 |
| `/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/Tor_proxy_family` | 278,173 | 278,173 | 56.774 |
| `/mnt/data/zcx/dataset_2610/pcap` | 78,899 | 78,899 | 19.923 |

| 历史 Traffic_Pairs 来源 | 已存文件形态 | 数量 |
|---|---|---:|
| `/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/Tor_proxy_family` | 完整 pre/post 对 | 68,978 |
| `/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/Tor_proxy_family` | 仅 pre 文件 | 14 |
| `/mnt/data/zcx/Vast_World_Traffic_Dataset/Raw_Pcap/Tor_proxy_family` | 仅 post 文件 | 253 |
| `/mnt/data/zcx/dataset_2610/pcap` | 完整 pre/post 对 | 21,027 |

| 受控采集资产 | 已保留 PCAP | 文件字节 GB |
|---|---:|---:|
| 已完成正式核心库 | 12,000 | 1.982 |
| 多地区补采正式库 | 197,200 | 86.036 |
| 补采早期记录与技术验证 | 2,624 | 1.719 |
| 受控正式库合计 | 209,200 | 88.018 |

W2 开发站点验证保留 45 个合格访问，按 `dev_train` 单列。

另有 6 个早期锚点访问归入追溯资料。

C2 W2 共享站点清单包含 710 个访问，其中 96 个引用既有 PCAP；物理文件计数只新增新采访问对应的文件。

| 初始试采目录 | 目录内原始 PCAP 路径数 |
|---|---:|
| `/mnt/data/zcx/Tor_crawl/data/recapture-v2/pilot` | 143 |
| `/mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-aligned` | 600 |

| 补采活动 | 实采合格单元 | 已保留四视角 PCAP |
|---|---:|---:|
| C1 干预 | 4,317 | 17,268 |
| C2 W1 网站扩展 | 19,511 | 78,044 |
| C3 新承载 | 11,978 | 47,912 |
| C2 W2–W5 | 4,750 | 19,000 |
| C4 稳态会话 | 473 | 1,892 |
| 跨地域参考 | 1,440 | 5,760 |
| 前置锚点 | 174 | 696 |
| 后置锚点 | 240 | 960 |
| C5 训练负载 | 2,420 | 9,680 |
| C6 封存负载 | 2,353 | 9,412 |
| C5/C6 前置锚点 | 228 | 912 |
| C3 开发池追加 | 790 | 3,160 |
| C5/C6 前置锚点替换目标 | 12 | 48 |
| C2 W2 共享站点定向补采 | 614 | 2,456 |
| 补采合计 | 49,300 | 197,200 |

`Tor_crawl` 目录实测存储占用为 98.438 GB。

C4 的采集单元为十二站会话，其他正式活动以一次访问或负载运行计。合计的物理 PCAP 按设备和 inode 去重。

<!-- CAPTURE_STATS_END -->

表中归档库的单位为文件清点数。受控正式库的有效数量来自保留成功记录和实际四份文件。设备号与 inode 用于消除软链接、硬链接产生的重复计数。

## 3. 各批次的分类与标注

### 3.1 早期 Vast 归档

五类库的 `normal` 表示早期普通流量来源，`tor` 表示直接 Tor 来源，三个 `tor_*` 目录表示对应代理承载的 Tor 来源。源目录标签用于追溯采集方式，流级标签和采集条件需结合当时的清单或实验材料读取。

代理族库保留七个历史协议目录，其中包括 Mieru。当前受控任务的承载清单见第 6 节，Mieru 文件作为历史资产保留。

早期代理族库的 `Pure_Proxy` 与 `Tor_over_Proxy` 存在 69,950 个共同路径键，已有审计记录了其分组和划分一致性。`Traffic_Pairs` 的 `_pre`、`_post` 使用另一层观测点配对关系。既有 v5 清单曾对部分记录写入 `label_scope=unmapped`，该字段描述当时的清单标签状态，目录中的配对文件及来源关系仍应保留。

已有全量传输审计记录，早期代理族库中被检查的 Hysteria2 Pure/ToP 文件为 TCP 观测。各批次的传输层字段按各自观测点解释，正式受控 Hysteria2 的外层为 UDP/QUIC。

该次旧库审计覆盖 139,950 份 Pure/ToP 文件，记录 139,949 份解析成功和 1 份解析错误。逐文件状态保存于 `Vast_World_Traffic_Dataset/Experiments/paper3_min_validation_001/results/paper3_stage1_transport_audit_001/pcap_transport_audit.csv`。旧 `Traffic_Pairs` 的完整文件对与单侧成员数量见统计区，配对分析读取两侧键的交集。

### 3.2 `dataset_2610` 历史重抓库

| 原始模式 | 原始目录 | 标注含义与统计单位 |
|---|---|---|
| `pure` | `Pure_Proxy/<protocol>/<domain>/<index>.pcap` | Pure Proxy 访问，一份文件为一个采集单元 |
| `top` | `Tor_over_Proxy/<protocol>/<domain>/<index>.pcap` | ToP 访问，一份文件为一个采集单元 |
| `pairs` | `Traffic_Pairs/<protocol>/<domain>/<index>_pre.pcap` 与 `_post.pcap` | 同一次访问的封装前后观测，一对文件为一个单元 |
| `nontor` | `Tor_Direct/NonTor/<domain>/<index>.pcap` | 普通直连参考，一份文件为一个单元 |

该库的最终登记为 57,872 个采集单元和 78,899 份 PCAP。其中 Pure 为 30,505 个单元，ToP 为 1,340 个，Pairs 为 21,027 对，NonTor 直连为 5,000 个。

详细标签由 `/mnt/data/zcx/dataset_2610/metadata/capture_index.csv` 保存。

| `condition` 实际值 | 解释 |
|---|---|
| `pure_public_node` | 公网代理节点上的 Pure |
| `pure_selfhost_local` | 自建本地前置条件的 Pure |
| `pure_selfhost_direct` | 自建 direct 前置条件的 Pure |
| `top_public_node` | 公网节点上的 ToP |
| `top_selfhost` | 自建前置条件的 ToP |
| `pairs_public_obfs4` | 公网节点条件的 obfs4 封装前后配对 |
| `pairs_webtunnel` | WebTunnel 条件的封装前后配对 |
| `pairs_selfhost_local` | 自建本地前置条件的配对 |
| `nontor_direct` | 普通直连参考 |

`tor_layer` 保存 `none`、`obfs4`、`webtunnel` 等生成条件，`file_role` 保存 `single`、`pre`、`post`。旧库存在节点、拓扑和采集窗口差异，复用时按这些字段保留分层信息。

该库 Hysteria2 的 Pure、ToP 外层已观察到 UDP，Pairs 的 pre 侧为本地 TCP，post 侧以 UDP 为主。Pairs 文件配对已核验为完整 21,027 对。

### 3.3 受控正式核心库

核心库的路径为 `/mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104/`。最终完成 3,000 个成功任务、12,000 份四观测点 PCAP。生成工作负载为单个 HTTPS 文档，跟随重定向，响应体上限 2 MiB，整体请求上限 45 秒。

成功任务中 Pure 为 1,658 个，ToP 为 1,342 个。按原始调度的类别配对键统计，两侧均成功的类别配对有 1,287 对。主数据入口可以使用全部合格任务及其派生候选，配对分析读取实际双侧成功子集。

核心库六个承载为 Shadowsocks、Trojan、VLESS、VMess、AnyTLS、Hysteria2。Pure 与 ToP 使用同一台芝加哥 VPS、同一承载配置和端口。Tor 客户端运行在 Linux，访问数据记录在 `raw/<attempt_id>/`。

### 3.4 多地区正式补充库

| 活动目录 | 已留存样本的生成条件 | 计量单位 |
|---|---|---|
| `c1-intervention` | 六种干预配置下的开发站点 Pure/ToP | 访问 |
| `c2-pure-w1` | 新站点 W1 Pure 访问及 ToP 对照 | 访问 |
| `c2-workload-stress`、`c2-w2-site-coverage` | 基础六承载的旧 W2–W5 与共享站点 W2；固定负载服务位于纽约 | 负载运行 |
| `c3-carrier-family`、`c3-success-fill` | 四个新增承载；开发、确认站点按实际注册域和来源标注，A4 为单独的开发样本 | 访问 |
| `c4-steady-session` | 五个承载的 Pure/ToP 常驻会话，每个会话访问 12 站 | 会话 |
| `cross-region-reference` | 三地共同网站上的六承载 Pure/ToP | 访问 |
| `anchor-before`、`anchor-after`、`c5c6-anchor-before`、`c5c6-anchor-target-before` | 开发站点上的 SS/Trojan Pure/ToP 参考访问 | 访问 |
| `c5-workload-train` | 开发站点 W4m 与新增承载 W2 | 负载运行 |
| `c6-heldout-workload` | 纽约 W6 WebSocket 与 S0/S1 订阅源 W7 | 封存负载运行 |

正式访问及会话数量见第 2 节。A4 所获开发样本按地区标注：芝加哥 188、东京 304、新加坡 298。站点资格验证与 pilot 单列为技术来源。

## 4. 原始目录、观测点与访问路径

每个受控活动采用以下目录结构。

```text
<campaign>/
├── metadata/
│   ├── schedule.json               冻结任务表
│   ├── manifest.json               采集参数和来源
│   ├── attempts.jsonl              逐次结果
│   ├── events.jsonl                开始、结束、中断等事件
│   ├── status.json                 补采活动当前计数与运行状态
│   └── runner_versions.jsonl        接续进程的版本记录，按活动存在
├── configs/                        该活动使用的客户端配置
├── logs/
└── raw/<attempt_id>/
    ├── pre.pcap
    ├── client_outer.pcap
    ├── vps_ingress.pcap
    ├── vps_egress.pcap
    ├── result.json
    ├── client.log
    ├── vps-connections.log
    ├── *.capture.log
    └── tor.log、tor-control.jsonl、torrc   ToP 任务按实际产生
```

| PCAP 视角 | 所在位置 | 对应流量 |
|---|---|---|
| `pre` | Linux loopback，本地 wrapper 入口 | Pure 为进入 wrapper 的应用连接，ToP 为 Linux Tor 进入 wrapper 的连接 |
| `client_outer` | Linux 物理网卡 | Linux 与 VPS 之间的代理外层连接，是单向外层判别的主要原始入口 |
| `vps_ingress` | VPS 物理网卡 | 同一代理连接在 VPS 收到的形态，客户端地址经过 NAT 后以任务元数据为准 |
| `vps_egress` | VPS 物理网卡 | wrapper 向网站或 Tor 入口转发的外连，同时可能包含引导、握手和其他附属连接 |

Pure 访问路径为 `应用 → Linux wrapper → VPS wrapper → 网站`。

ToP 访问路径为 `应用 → Linux Tor → Linux wrapper → VPS wrapper → Tor 入口 → Tor 网络 → 网站`。

四个视角使用同一个 `attempt_id` 关联。`client_outer` 与 `vps_ingress` 结合 NAT 地址和包签名对应，TCP 使用原始序列、确认、长度与标志，UDP 使用原始 UDP 长度及前 32 字节捕获载荷的签名。

`vps_egress` 的连接用途由阶段时间、代理连接日志、socket 采样和 Tor STREAM/CIRC/ORCONN 事件共同关联。既有解析器保存所有候选、证据和映射状态。

## 5. 地区、节点与固定目标

| 元数据地区值 | VPS 地址 | 角色 |
|---|---|---|
| `chicago` | `216.128.147.81` | 代理节点，受控核心库及补采 |
| `tokyo` | `167.179.76.55` | 代理节点，补采 |
| `singapore` | `139.180.222.118` | 代理节点，补采 |
| `us-new-york` | `64.176.214.176` | 固定文件、ping、Range 服务，同时供 ShadowTLS/Reality 的握手配置使用 |

Linux 采集端为 `das@192.168.34.15`，四视角 PCAP 全部存放在 Linux。远端采包使用 RAM 缓冲和 SSH 回传，每个远端视角缓冲上限为 64 MiB。三地区的代理采集通道最多各运行一个访问任务。

2026-11-18 起，远端每个视角按 128 KiB/s 回传，同次访问的两份远端 PCAP 共用一个回传名额，总速率上限为 256 KiB/s。该名额可与其他地区的应用访问并行。逐次记录的 `collector_sha256` 与 `remote_capture_transport` 提供实际实现和限速来源，部署前后的采集阶段耗时及质检记录位于 `Tor_crawl/reports/capture-throughput-diagnosis.json`。

纽约地址在元数据中可能对应负载服务，也可能对应新承载的握手用途。连接角色需结合活动和日志解释。节点 IP、端口、地区等字段用于来源关联。

## 6. 承载、传输层与干预臂

### 6.1 基础与新增承载

| `carrier_id` | 名称 | VPS 外层监听端口 | 外层传输 |
|---|---|---:|---|
| `ss` | Shadowsocks | 10080 | TCP |
| `trojan` | Trojan | 10081 | TCP |
| `vless` | VLESS | 10082 | TCP |
| `vmess` | VMess | 10083 | TCP |
| `anytls` | AnyTLS | 10084 | TCP |
| `hysteria2` | Hysteria2 | 10085 | UDP/QUIC |
| `tuic` | TUIC v5 | 10200 | UDP/QUIC |
| `hysteria1` | Hysteria v1 | 10201 | UDP/QUIC |
| `shadowtls3` | ShadowTLS v3，内层 SS | 10202 | TCP |
| `vless-reality` | VLESS + Reality | 10204 | TCP |

基础六项用于核心库、C2 和参考活动，新增四项用于 C3。C4 使用 `ss`、`trojan`、`vless`、`vmess`、`hysteria2` 五项。

### 6.2 C1 六个实际干预臂

| `arm_id` / `carrier_id` | 基础协议 | 端口 | 登记的干预 |
|---|---|---:|---|
| `anytls-pad-default` | AnyTLS | 10110 | 默认 `stop=8` padding 方案 |
| `anytls-pad-off` | AnyTLS | 10111 | `stop=0` |
| `anytls-pad-shift` | AnyTLS | 10112 | 第 1 次写入区间为 100–400，后续对应填充窗口移到 1100–1400，`stop=8` |
| `hy2-base` | Hysteria2 | 10113 | 无 obfs，BBR |
| `hy2-salamander` | Hysteria2 | 10114 | salamander，BBR |
| `hy2-cc-alt` | Hysteria2 | 10115 | 无 obfs，Brutal，登记带宽 10 Mbps |

权威定义为 `recapture-v3/registry/arm_registry_v3.json`。C1 结果的 `wrapper` 会回写为基础协议，干预分析使用 `carrier_id` 和 `arm_id` 区分各臂。

AnyTLS 三臂均先完成预热以接收服务器方案，再等待预热会话关闭，随后建立目标会话。PCAP 从预热前开始记录，`warmup_started`、`warmup_closed` 与 `outer_evidence.connections[].connection_role` 用于定位目标片段。`anytls_session_reuse` 在不同版本中可能是布尔值或证据对象，读取对象内的 `warmup_to_target` 与 `intra_task_reuse_detected` 分别描述两种复用关系。

### 6.3 可见承载形态

现有 `observable_family` 取值为 `tcp_tls_visible`、`tcp_opaque`、`udp_quic_visible`、`udp_opaque`，由 PCAP 解析证据生成。原始协议名、配置变体与当前视角的可见形态分别保存。

解析字段包括 `tls_client_hello_observed`、`quic_long_headers` 和连接方向证据。读取可见性时同时读取该文件的 `capture_snaplen`。承载族的对照依据来自完整握手验证记录及当前解析结果。

## 7. 工作负载与会话语义

| 字段值 | 生成方式 | 成功条件及来源 |
|---|---|---|
| `W1` | 单个 HTTPS 文档，跟随重定向，上限 2 MiB | HTTP 应用成功及四视角检查 |
| `W2` | HTML 加最多 10 个同源资源，最多 4 路资源并发 | 当前代码要求主页面成功、资源列表非空、所选资源访问成功 |
| `W3` | 固定 10 MiB 文件下载 | 字节数与既有内容校验值匹配 |
| `W4` | 交互会话按随机间隔发送 HTTPS 小请求；`ny_fixed` 对应纽约固定服务，`multi_site` 对应公共开发站点 | 小请求成功、返回内容核对；多站点版本记录同注册域及连接复用证据 |
| `W5` | 每秒一个 256 KiB Range 请求，持续 60 秒 | 60 个请求，206 状态、长度和逐次成功证据 |
| `W6` | 纽约固定 WebSocket 服务上的长连接 | 消息确认、推送及会话质检；封存清单标记 `sealed_heldout_workload` |
| `W7` | 封存站点的 RSS/Atom 接口轮询 | 同注册域接口返回有效订阅内容，保留逐次应用结果；封存清单标记 `sealed_heldout_workload` |
| `steady` | 同一 wrapper/Tor 进程顺序访问 12 站，间隔 5–30 秒 | C4 当前要求 12 次访问全部成功，记录各次开始和结束 |
| `probe` | 探测出口 IP 及 Tor 状态 | 用于 connectivity 等技术验证 |

W3、W4 `ny_fixed` 和 W5 使用纽约固定服务。正式 W3/W5 为 Pure；W2 与 W4 的实际 Pure/ToP 分类由各自清单给出。W2/W4 按 A1 归入开发训练，W3/W5 和 C4 为压力评估，W6/W7 为封存留出。

`session_mode=fresh` 表示逐任务重建 wrapper/Tor 进程，C1 还包含其预热过程。Tor 缓存目录可以跨任务复用，网络路径关系由控制日志记录。`session_mode=steady` 表示一个会话中持续使用同一进程。

C4 的 `domain` 通常是首个站点，完整站点列表读取 `visit_sites` 和 `http.visits`。`session_id_steady`、`visit_index_in_session` 和 `tor_process_uptime_s` 用于后续建立访问时间段。C4 一个成功任务保留四份 PCAP，内部含十二次访问。

ToP 常驻会话评估使用 `tor_bootstrapped` 定位引导完成后的片段，并结合各次访问时间保留会话连续状态。

## 8. 标签、主键与配对契约

### 8.1 任务标签与字段

受控库以 `condition=pure` 表示 Pure Proxy，以 `condition=top` 表示 ToP。现有二分类实现采用 `int(condition == 'top')`，即 Pure 为 0、ToP 为 1。

| 字段 | 稳定含义 |
|---|---|
| 数据来源路径 | 数据批次及语义范围，跨库索引的组成部分 |
| `campaign_id` | 采集活动 |
| `region`、`proxy_ip` | 代理环境 |
| `task_id` | 采集任务标识；实际访问用 `attempt_id` 区分 |
| `attempt_id` | 一次实际尝试，受控库通常带 `-aNN` 后缀 |
| `condition` | 任务生成方式 Pure/ToP |
| `protocol`、`wrapper` | 记录的基础协议或当前承载名称 |
| `carrier_id` | 含配置变体的承载标识 |
| `arm_id` | C1 干预臂 |
| `workload_type`、`session_mode` | 负载形态和进程使用方式 |
| `site_partition` | 站点注册表中的角色，受控核心库通过源注册表关联 |
| `eligible`、`pcap_retained`、`status` | 任务质检及保留结果 |
| `capture_snaplen` | 每个视角的抓包长度配置 |
| `outer_evidence`、`quality_checks` | 外层解析和质检证据 |
| `sampling_amendment`、`fills_original_task_id` | A4 开发样本的来源与采集关联字段 |
| `original_domain`、`original_site_partition`、`original_pair_id` | A4 关联元数据；分析标签读取样本自身的 `domain`、`site_partition` 和 `condition` |
| `donor_source_attempt_id`、`pairing_status` | 实际开发供体的来源，`single_condition_count_fill` 表示单侧访问 |
| `shared_w2_slot`、`shared_w2_generation` | C2/C5 共享 W2 站点单元及当前目标代次 |
| `shared_w2_pair_run` | 同一代次内连续执行的 Pure/ToP 配对批次，当前合格清单要求同批双侧成功 |
| `reused_capture`、`source_task_id`、`source_attempt_id` | 既有合格配对的来源引用，新采计数单列实际新增访问 |
| `application_endpoint_correction` | W7 的原接口、实际接口及双侧资格来源，仅用于采集追溯 |
| `model_input_eligible` | 元数据阶段生成的模型输入资格，结合真实目的域、冻结分区与当前成对清单使用 |

历史 `capture_index.csv` 的 `task_id` 如 `pure__anytls` 是采集作业名，文件级索引使用 `capture_id`。`session_id_derived` 是派生关联键。受控库的跨批次索引使用来源目录、`attempt_id`、视角组合。

V3 任务中的 `ordinal` 和 `rank` 都可表示调度序号。原始 Tranco 排名从站点注册表的 `rank` 关联，保留 `domain` 与 `registered_domain` 两个层次。

### 8.2 两层配对关系

| 配对对象 | 对应关系 | 可靠关联键 |
|---|---|---|
| 历史 `Traffic_Pairs` | 同次访问的 `_pre` 与 `_post` | 原路径的协议、域名、序号及 `capture_index.pair_id` |
| 受控四视角 | 同次访问的 pre、client_outer、ingress、egress | 来源目录及 `attempt_id` |
| 受控 Pure/ToP 类别配对 | 同站点、承载、轮次的两种生成条件 | 原始 `schedule.json` / `result.json` 的 `pair_id`，并结合 `carrier_id` |
| 跨地区条件匹配 | 三地独立执行相同站点、承载、轮次 | 站点、承载、轮次与活动，保留地区和实际时间 |

部分派生核心 manifest 的 `pair_id` 为空，另一些历史输入将其写成单侧任务 ID。类别配对优先回查冻结调度，派生输入中的 `pair_group` 可用于关联。

配对分析读取实际双侧均通过质检的记录。两次访问的时间邻近性取 `start_epoch`、`end_epoch` 及阶段时间。

A4 追加样本仍有同次访问的四观测点关联，但不能凭 `fills_original_task_id` 或 `original_pair_id` 与另一原站点样本构造 Pure/ToP 配对。实际 `domain`、`site_partition`、`condition` 及 `pairing_status` 决定其分析用途。

### 8.3 流和候选的标注层次

`eligible_task` 表示任务级质检通过。流级记录继续保存端点、传输层、握手、双向负载、阶段、角色和归因证据。

`candidate_id` 在现有核心输入中常为 `<attempt_id>__<flow_id>`。`flow_id` 如 `tcp:0` 是某份 PCAP 内的解析编号，跨视角使用来源目录、`attempt_id`、`view`、`flow_id` 共同索引。

`mapping_status` 使用 `resolved`、`ambiguous`、`unresolved`。映射记录保留 `mapping_scope`、`links`、`target_count` 和关联的 ingress 流。一个已解析候选也可以关联多个目标连接，后续分析按实际记录使用其关系。

## 9. 站点分区与可用范围

| 站点来源 | 实采样本的分区读取方式 |
|---|---|
| 受控核心库 | 155 个实际站点；按核心派生清单读取训练、校准与确认分区 |
| C1、C4 与锚点 | 以 `registry/c1_sites.json` 和逐次访问的实际注册域关联开发站点 |
| C2 W1、C3 新站点 | 以 `registry/site_partition_v3.json` 和实际注册域关联 `dev_v3`、`confirm_S1`；来源为 2026-11-05 的 Tranco `K9YYW` 注册域表 |
| C2/C5 W2 与 C5 W4m | 按验收清单或逐次结果中的实际域名、开发折和用途归类 |
| C6 W7 | 以封存清单和 `w7_sites.json` 关联已采订阅接口与 S0/S1 分区 |

S0/S1 用于确认阶段。采集预检与文件质检按既定规则进行，方法选择沿用已冻结的开发范围。`dev_v3` 是开发池标记，具体训练和校准划分由后续对应实验 manifest 显式记录。`controlled_target` 标记纽约固定服务。

核心派生清单的 `site_split` 使用 `train`、`calibration`、`confirmation`，补采注册表对应使用 `train`、`cal`、`confirm_S0`。合并时按来源记录这组映射关系。

派生数据的 `model_feature_exclusions` 已列出活动、干预、承载 ID、地区、地址、端口、站点和绝对时间等元数据。模型输入采用对应实验规定的包长、时间和因果序列特征，标签与来源字段用于监督、分组和核验。

## 10. 方向、窗口与已有派生数据

### 10.1 方向定义与既有勘误

`client_outer` 的物理上行为 Linux 客户端发往 VPS，物理下行为 VPS 发回客户端。新补采外层提取以客户端为 `local_endpoint`，以首个客户端 SYN 或数据报验证上行。

2026-11-06 的核心全量事件版本曾使用 VPS 作为 `local_endpoint`。该版本的旧 `up` 对应物理下行，旧 `down` 对应物理上行。复用这些事件或检查点时应用方向勘误中的转换，并保留原方向字段和转换来源。其他视角按各自端点及连接角色解释。

原始网络视角对应 `pre`、`client_outer`、`vps_ingress`、`vps_egress`。部分旧模型输入的 `observation_view` 使用 `start`、`request`、`request_offset32`，表示同一外层连接的观测起点。协议前缀预算按事件数记录，短流和达到预算的覆盖率由派生清单报告。

事件排序采用 `capture_order_replay`，反映 PCAP 记录顺序。独立于抓包时钟的到达记录按 `unknown` 字段状态保留，时延计算使用对应结果已登记的时间字段。

### 10.2 已完成的处理产物

| 派生资产 | 远程路径 | 来源及当前状态 |
|---|---|---|
| 历史库 Darkflow 输出 | `/mnt/data/zcx/paper3/data/darkflow/` | `dataset_2610` 对应的已有输出 |
| 历史全量流与事件 | `/mnt/data/zcx/paper3/data/flow-manifest/`、`data/events/` | 已登记 140,848 个流记录和 18,483,837 个事件，来源为 `dataset_2610` |
| 历史 payload 对齐与 RQ1 输入 | `data/flow-manifest/payload_alignment.csv`、`payload_sequences.jsonl.gz`、`data/manifests/rq1_target_outer/` | 原始 Darkflow 序列的 payload 长度曾标为 unknown，对齐后的 RQ1 清单标记 `pcap_exact` |
| 核心最终有效任务表 | `data/results/diagnostics/paper3-final-eligible-manifest-20261106/` | 从最终 attempts、result 和实际四视角文件重建的 3,000 个任务 |
| 核心全量流提取 | `data/results/diagnostics/paper3-final-flow-extraction-parallel-20261106/` | `flow_candidates.jsonl`、`attempt_summaries.jsonl`、`tor_user_streams.jsonl` |
| 核心外层映射 | `data/results/diagnostics/paper3-final-mapping-parallel-2-20261106/` | 5,484 个外层候选映射记录，4,901 resolved、407 ambiguous、176 unresolved |
| 核心开发输入 | `data/results/diagnostics/paper3-final-model-input-full-20261106/` | 候选 manifest 4,485 行，其中 resolved 且传输有效的开发候选为 3,989，分区文件为 `site_partition.json` |

上表相对路径均基于 `/mnt/data/zcx/paper3/`。补采的任务级元数据已持续生成，补采全量的跨视角流映射和模型事件输入在采后处理阶段生成。

现有流提取入口为 `/mnt/data/zcx/paper3/code/evaluation/formal_flow_extractor.py`，并行版本为同目录的 `parallel_formal_flow_extractor.py`，核心外层连接归因为 `parallel_final_outer_mapping.py`。事件入口包括 `build_formal_outer_event_pilot_v3.py`。这些代码的既有核心接口以对应结果目录的 source/selection 记录为依据。

补采全量提取的适配项包括按 `region` 读取 VPS 端点、按 `carrier_id` 与注册表读取新增承载和干预端口，以及读取 W3/W5 的截取长度。Tor 首跳关联使用控制事件、连接日志和实际端口证据。上述适配继续输出既有候选、角色、方向与映射状态字段。

流提取读取 PCAP、阶段时间、代理连接日志和 Tor 控制事件。已有 Darkflow 工具位于 `/mnt/data/zcx/Vast_World_Traffic_Dataset/Tools/darkflow/`，可用于基础连接和序列提取。跨视角归因继续使用任务证据。原始数据已包含后续生成流级输入所需的采集材料。

## 11. 质量、保留与辅助数据

正式受控记录的成功条件同时包含应用访问成功及四视角质量检查。检查内容包括 PCAP 完整解析、抓包流正常关闭、内核丢包为零、物理帧长、握手或 UDP 双向传输证据、跨视角包对应、代理日志和 ToP 引导状态。

`status=eligible_task`、`eligible=true`、`pcap_retained=true` 表示已通过验收并保留的访问。每条正式记录通过 `attempt_id` 关联原始 `result.json`、四观测点文件及连接证据。

### 11.1 抓包长度

W1、C1、C3、C4 按当前配置保存完整抓包。正式 W3/W5 的 `client_outer`、`vps_ingress`、`vps_egress` 采用 snaplen 256，`pre` 保存全长。逐次 `capture_snaplen` 是实际配置来源，早期验证文件中同时存在全长版本。

包长特征读取原始帧长、TCP payload 长度或原始 UDP 长度，捕获长度另行记录。可见 TLS/QUIC 证据结合该视角的截取情况解释。

### 11.2 技术和历史辅助目录

- `recapture-v2/pilot/` 与 `recapture-v2/d1-aligned/` 保留早期三视角方案、日志和 quarantine，视角名称含 `vps_capture`。
- `recapture-v2/capture-readiness*` 保留四视角采集就绪、物理网卡和传输校验记录。
- `recapture-v3/c1-intervention/pilot*` 保留 padding、空闲会话与修正方案验证。
- `recapture-v3/regions/<region>/connectivity/` 保留出口和承载联调结果，`workload-transport-validation`、`paced-streaming-validation`、`steady-pilot` 保存工作负载验证。
- `workload-pilot` 已标记为 `diagnostic_only`，来源和计数保留在清单中。
- `Tor_crawl/reports/capture-validator*` 中还存在由校验程序生成的合成测试 PCAP，相关材料用于测试工具行为。

当前正式选择入口采用第 1 节两个正式受控来源及 `paper3_capture_inventory.py` 的显式区域活动白名单，包含原八项活动、C5/C6、两项新增锚点和 A4 追加。W2 站点资格补足、pilot 和应用预检继续单列，不能因目录位于区域树下就进入正式评估。

历史 quarantine 文件的用途为隔离追溯。统计区同时展示其所在初始试采目录的原始文件数量，正式有效计数由上述白名单中的保留成功记录生成。

### 11.3 已知版本事项

| 事项 | 交接处理 |
|---|---|
| 芝加哥 C1 接续早期单地区成功记录 | `legacy_adoption.json` 登记 114 个接续任务，19 个完整六任务块，原始 PCAP 通过软链接引用。来源目录另有 14 个成功任务作为早期记录保留 |
| 早期单地区 C1 锚点 | `recapture-v3/anchors/c1-before/` 保存该阶段记录，时间漂移分析按实际时间关联 |
| 原 AnyTLS shift pilot 的方案修正 | 修正记录在 `reports/padding_shift_protocol_correction.json`，当前六臂定义取注册表及验收报告 |
| 新加坡早期前置锚点 | 在 `regions/singapore/anchor-before/` 保留 14 个 SS/Trojan 参考访问，按原采集时段使用 |
| 方向勘误 | 核心全量事件旧 up/down 与物理方向的转换见第 10 节 |
| 并发和回传实现变更 | 接续版本记录在 `runner_versions.jsonl` 和 `scheduler_handover.json`，每次结果记录采集器版本和回传方式 |
| `global_proxy_lane_count_at_capture` | 采集器通常按配置写入 3，早期接续记录有 1，实际并发重叠通过阶段时间与调度事件重建 |
| 早期 1,633 行 retained 快照 | 该时间点的历史快照留作追溯，最终核心统计读取重建后的 3,000 任务表与原始 attempts |

## 12. 实采统计刷新

Linux 上的清点工具按原始目录、已验收的 `attempts.jsonl` 和实际 PCAP 建立统计。Markdown 表只汇总实际存在的样本和来源；C2 W2 的复用访问、C6 的封存访问分别以其验收清单为准。

### 12.1 在 Linux 刷新数字

```bash
sudo python3 /mnt/data/zcx/Tor_crawl/code/paper3_capture_inventory.py \
  --output /mnt/data/zcx/Tor_crawl/reports/capture-data-inventory.json
```

该入口读取元数据和文件状态，写入指定统计快照。完整分类按源目录、原始字段和冻结注册表保留。

### 12.2 本地更新交接统计区

先将远程 JSON 取回本地，再运行本地脚本的快照渲染入口。此入口只处理小型 JSON 和 Markdown。

```bash
scp das@192.168.34.15:/mnt/data/zcx/Tor_crawl/reports/capture-data-inventory.json \
  '/Users/tovey/Desktop/Paper#3/code-results/results/diagnostics/2026-11-11-capture-data-inventory.json'

python3 '/Users/tovey/Desktop/Paper#3/code-results/code/data-processing/paper3_capture_inventory.py' \
  --from-snapshot '/Users/tovey/Desktop/Paper#3/code-results/results/diagnostics/2026-11-11-capture-data-inventory.json' \
  --output '/Users/tovey/Desktop/Paper#3/code-results/results/diagnostics/2026-11-11-capture-data-inventory.json' \
  --markdown '/Users/tovey/Desktop/Paper#3/docs/summaries/2026-11-11-paper3-capture-data-handoff.md'
```

更新后的本地正文同步到 `/mnt/data/zcx/Tor_crawl/reports/2026-11-11-paper3-capture-data-handoff.md`，保持同一份交接内容。刷新统计时复核实际保留文件、样本来源和配对键。

## 13. 权威来源索引

| 内容 | 来源 |
|---|---|
| 历史库文件及节点来源 | `dataset_2610/metadata/{MANIFEST.csv,capture_index.csv,NODE_MAP.csv,COUNTS.json,FINAL_REPORT.md}` |
| 核心保留访问与配对 | `d1-formal-20261104/metadata/attempts.jsonl`、同目录的配对表及每次 `raw/<attempt_id>/result.json` |
| 核心最终任务表 | `paper3/data/results/diagnostics/paper3-final-eligible-manifest-20261106/` |
| 补采站点、干预及固定目标 | `recapture-v3/registry/` 的站点表、`arm_registry_v3.json`、`target_manifest.json`、`storage_policy.json` |
| 新站点接纳池 | `recapture-v3/reports/site_prescreen_v3.json` |
| 干预验收和修正 | `recapture-v3/reports/{c1_intervention_acceptance.json,c1_pilot_validation.json,padding_shift_protocol_correction.json}` |
| 实采统计快照 | `/mnt/data/zcx/Tor_crawl/reports/capture-data-actuals-20261120T131257+0800.json` |
| 本地统计副本 | `code-results/results/diagnostics/2026-11-20-capture-data-actuals.json` |

本地参考文档包括历史重抓审计、最终核心重跑报告、方向勘误和补采执行记录。各报告中的统计按其生成时点解释。本文第 2 节及对应机器快照提供本次交接数量。

[历史重抓审计](/Users/tovey/Desktop/Paper#3/docs/summaries/2026-11-01-paper3-recapture-dataset-audit.md) · [最终核心数据报告](/Users/tovey/Desktop/Paper#3/docs/summaries/2026-11-06-paper3-final-data-rerun-report.md) · [方向勘误](/Users/tovey/Desktop/Paper#3/docs/summaries/2026-11-06-paper3-final-direction-erratum.md) · [四 VPS 执行记录](/Users/tovey/Desktop/Paper#3/docs/summaries/2026-11-06-paper3-four-vps-capture-execution.md)
