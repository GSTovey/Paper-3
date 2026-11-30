---
type: data-construction-handoff
status: complete
snapshot_at: "2026-11-20T15:52:56+08:00"
remote_root: "/mnt/data/zcx"
---

# Paper#3 数据构造交接

采集已结项。以下数量以 **2026 年 11 月 20 日 15:52（北京时间）**的最终验收为准。原始 PCAP、标签与清单均以 Linux 的 `/mnt/data/zcx` 为准。受控正式库合计 **209,412 份物理 PCAP**，其中核心库 12,000 份、三地补采 197,412 份。原始数据、技术验证和模型派生产物分开使用。

## 1. 实际入库数据

| 历史库 | 物理 PCAP | 原始路径与标签 |
|---|---:|---|
| Vast 五类 ToP 库 | 9,022 | `Vast_World_Traffic_Dataset/Raw_Pcap/Tor-over-Proxy/`；`normal`、直接 `tor` 及 SS、Trojan、VMess 上的 Tor |
| Vast 代理族库 | 278,173 | `Vast_World_Traffic_Dataset/Raw_Pcap/Tor_proxy_family/`；`Pure_Proxy`、`Tor_over_Proxy` 和同次访问的 `Traffic_Pairs` |
| `dataset_2610` 重抓库 | 78,899 | `dataset_2610/pcap/`；30,505 个 Pure、1,340 个 ToP、21,027 对 pre/post、5,000 个普通直连单元。实际节点、拓扑、接口及条件见 `dataset_2610/metadata/capture_index.csv` |

Vast 代理族库的 `Traffic_Pairs` 有 68,978 个完整 pre/post 对，另存 14 份 pre 文件和 253 份 post 文件。历史节点与观测点按源清单解释。受控采集使用以下四视角口径：

| 受控活动 | 已验收采集单元 | 四视角 PCAP | 采集分类与来源 |
|---|---:|---:|---|
| 受控核心库 | 3,000 次访问 | 12,000 | 芝加哥，同承载 Pure/ToP；单 HTTPS 文档 W1 |
| C1 干预 | 4,317 次访问 | 17,268 | `c1-intervention`：开发站点 Pure/ToP，AnyTLS 与 Hysteria2 六种干预配置 |
| C2 W1 | 19,511 次访问 | 78,044 | `c2-pure-w1`：公共站点单文档访问，Pure 主体和 ToP 对照 |
| C2 W2–W5 | 4,750 次负载运行 | 19,000 | `c2-workload-stress`：基础六承载上的网页、下载、固定服务交互及 Range 负载 |
| C2 共享 W2 | 614 次新采访问 | 2,456 | 基础六承载，开发站点 HTML 与同源资源 |
| C3 新承载 | 12,768 次访问 | 51,072 | `c3-carrier-family` 与 `c3-success-fill`：开发、确认及 A4 开发样本各按实际来源标注 |
| C4 常驻会话 | 473 个会话 | 1,892 | `c4-steady-session`：同一代理／Tor 进程连续访问 12 站，按会话留存 |
| 跨地区参考 | 1,440 次访问 | 5,760 | `cross-region-reference`：三地共同站点上的六种基础承载 Pure/ToP |
| 早期前置锚点 | 174 次访问 | 696 | `anchor-before`：开发站点 SS/Trojan Pure/ToP 参考访问 |
| 早期后置锚点 | 240 次访问 | 960 | `anchor-after`：相同负载的后置参考访问 |
| 本轮前置锚点 | 240 次访问 | 960 | 芝加哥、东京、新加坡的 SS/Trojan 参考访问 |
| C5 开发负载 | 2,473 次负载运行 | 9,892 | 公共开发站点 W4m 交互负载及四种新增承载 W2 |
| C6 封存负载 | 2,353 次负载运行 | 9,412 | 纽约 `/ws` WebSocket 与 S0/S1 站点 RSS/Atom 订阅轮询 |

核心库保留 1,658 次 Pure、1,342 次 ToP，其中 1,287 个实际类别配对。C3 的 12,768 次访问含四种新承载原活动 11,978 次及 A4 开发池 790 次；A4 行按供体的实际站点、分区和类别标注。三地正式补采合计 49,353 个单元；另有技术验证及历史记录 2,680 份 PCAP，保留在对应源目录。

### W2、W4m 与封存负载的地区构成

| 数据 | 芝加哥 | 东京 | 新加坡 | 合格访问 | 完整 Pure/ToP 对 |
|---|---:|---:|---:|---:|---:|
| C2 共享 W2 | 240 | 230 | 240 | 710 | 355 |
| C5 W2 | 160 | 160 | 160 | 480 | 240 |
| C5 W4m | 668 | 664 | 661 | 1,993 | 994 |
| C6 W6 WebSocket | 400 | 385 | 400 | 1,185 | 591 |
| C6 W7 RSS/Atom | 400 | 375 | 393 | 1,168 | 577 |

C2 共享 W2 的 710 次访问中，614 次为新采，96 次引用既有 PCAP，物理文件只计一次。C5 W4m 以 `multi_site` 标注，单个会话向同一登记站点发小请求，整个批次覆盖多个开发站点；早期纽约服务上的 W4 用 `ny_fixed` 区分。

## 2. 采集路径、标签与配对

Linux 发起访问并保存 PCAP。代理环境是芝加哥 `216.128.147.81`、东京 `167.179.76.55`、新加坡 `139.180.222.118`。纽约 `64.176.214.176` 是文件、交互、Range 和 WebSocket 的服务端，也为 ShadowTLS/Reality 提供握手用途；这两种角色按负载及连接日志区分。

- **Pure（0）**：应用 → Linux 代理客户端 → VPS 代理 → 应用服务器。
- **ToP（1）**：应用 → Linux Tor → Linux 代理客户端 → VPS 代理 → Tor 入口 → Tor 网络 → 应用服务器。

| 文件 | 观测位置 | 含义 |
|---|---|---|
| `pre.pcap` | Linux loopback 的本地代理入口 | Pure 的应用连接，或 ToP 的 Tor 到本地代理连接 |
| `client_outer.pcap` | Linux 物理网卡 | Linux ↔ VPS 的代理外层；单向外层流以此为主 |
| `vps_ingress.pcap` | VPS 物理网卡的入口侧 | 同一外层连接在 VPS 的观测，端点按 NAT 后地址核对 |
| `vps_egress.pcap` | VPS 物理网卡的出口侧 | VPS 转向网站、Tor 入口或握手服务的实际连接，按连接证据区分 |

基础承载为 SS、Trojan、VLESS、VMess、AnyTLS、Hysteria2；新增承载为 TUIC v5、Hysteria v1、ShadowTLS v3（内层 SS）、VLESS + Reality。受控 Hysteria2、Hysteria v1、TUIC 外层为 UDP/QUIC，其余上述承载使用 TCP。C1 以 `arm_id` 和 `carrier_id` 区分干预，配置取 `Tor_crawl/data/recapture-v3/registry/arm_registry_v3.json`。

- **同次访问的四视角**：使用来源目录与 `attempt_id`；`result.json`、PCAP、代理日志及 Tor 控制事件同属该访问。
- **两次访问的类别配对**：使用 `pair_id`，同时核对地区、承载、实际站点、负载和条件。W2 读取 `shared_w2_pair_run` 或验收清单。A4 按实际开发供体标注，`original_pair_id` 是来源关联字段。
- **历史 pre/post 配对**：使用 `capture_index.csv` 的 `pair_id` 或协议、域名、序号组成的原始文件键。C4 按会话读 `visit_sites` 与 `http.visits`，跨地区对照保留各自的 `region` 和访问时间。

## 3. 权威读取入口与用途

下列相对路径以 Linux `/mnt/data/zcx/` 为基准。核心原始数据在 `Tor_crawl/data/recapture-v2/d1-formal-20261104/`，V3 原始活动在 `Tor_crawl/data/recapture-v3/regions/<region>/<activity>/`。原始视角和逐次结果均位于活动的 `raw/<attempt_id>/`。

| 读取目的 | 路径 |
|---|---|
| 核心合格任务及原始身份 | `paper3/data/results/diagnostics/paper3-final-eligible-manifest-20261106/final_eligible_manifest.jsonl` |
| V3 活动逐次来源 | 各活动 `metadata/attempts.jsonl` 及 `raw/<attempt_id>/result.json` |
| C2 W2 已验收访问及复用源 | `Tor_crawl/data/recapture-v3/c2-w2-site-coverage/metadata/accepted_w2_cohort.json` |
| C2/C5 共享 W2 入口 | 同上级目录下 `eligible_cohort.json`；按实际站点、开发折、承载和来源读取 |
| C5 合格访问与对应四视角 | `Tor_crawl/data/recapture-v3/c5-workload-train/metadata/accepted_capture_manifest.json` |
| 本轮锚点 | 同一 C5 元数据目录的 `accepted_anchor_manifest.json` |
| C6 封存、配对及文件校验 | `Tor_crawl/data/recapture-v3/c6-heldout-workload/registry/sealed_manifest.json` |
| 站点与用途注册表 | `Tor_crawl/data/recapture-v3/registry/` 下的站点分区、地区、干预及 `protocol_amendments.json` |

W2/W4 和 C5 为开发训练用途，W3 固定下载、W5 Range 流及 C4 常驻会话为压力评估。W1 与 C3 读取各行的实际 `site_partition`。C6 的 W6/W7 为整类封存留出，和 S0/S1 按既定规则统一开封。站点身份使用重定向后的实际注册域，训练、校准和确认以已登记分区为准。站点、地区、地址、端口、承载及活动字段用于分组和追溯。

## 4. 从 PCAP 构造流级数据

1. **生成任务表。** 从对应验收清单起步，关联 `eligible=true`、`pcap_retained=true`、`result.json` 和四份可读 PCAP。保留 `source_dataset/campaign_id/region/attempt_id/pair_id`。复用引用按物理文件和原始 `attempt_id` 去重；历史库使用自己的标签索引。
2. **提取外层候选。** 历史库的五元组和序列可通过 `Vast_World_Traffic_Dataset/Tools/darkflow/` 提取。受控库可从 `paper3/code/evaluation/parallel_formal_flow_extractor.py` 和 `ws0_physical_data.py` 接续，按地区端点、实际监听配置和 `capture_snaplen` 读取 `client_outer`。正式 W3/W5 的外层及 VPS 视角为 256 字节截取；帧长与捕获长度分别处理。
3. **核验连接归因。** 用 TCP 序列号或 UDP 包签名对齐入口视角，结合阶段时间、代理日志和 Tor 控制事件核对出口角色。核心的现有映射入口为 `paper3/code/evaluation/parallel_final_outer_mapping.py`。保存候选及 `resolved/ambiguous/unresolved`；任务标签用于已归因的目标连接。
4. **写出方向和事件。** 物理上行是 Linux → VPS，物理下行相反；首个客户端 SYN 或数据报可用于校验。2026-11-06 核心旧事件曾以 VPS 为本地端，复用旧表时用[方向勘误](/Users/tovey/Desktop/Paper#3/docs/summaries/2026-11-06-paper3-final-direction-erratum.md)转换并保留来源。事件保留 PCAP 顺序及时间来源，候选、流和事件由 `candidate_id` 和 `attempt_id` 关联。
5. **构造实验输入。** 在新的派生输出目录写出任务表、候选及归因表、事件序列和站点划分。按实际注册域分组，同一配对或 C4 会话留在同一划分。模型特征来自允许的方向序列，封存数据从输入入口隔离。

既有历史 Darkflow 与流／事件产物位于 `paper3/data/darkflow/`、`paper3/data/flow-manifest/`、`paper3/data/events/`；核心已生成的外层归因位于 `paper3/data/results/diagnostics/paper3-final-mapping-parallel-2-20261106/`。本次结项的权威数据单位为 **PCAP、已验收访问或会话及其清单**。

结项登记：`/mnt/data/zcx/Tor_crawl/data/recapture-v3/registry/collection_finalization.json`。实采统计：`/mnt/data/zcx/Tor_crawl/reports/capture-finalization-20261120T074724672495Z/as_captured.json`。
