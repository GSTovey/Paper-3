---
title: "Paper#3 研究对象与代表性承载机制重审"
date: 2026-12-01
status: frozen
---

# Paper#3 研究对象与代表性承载机制重审

**冻结六种核心配置、两种扩展配置、一种机制专项配置和一种历史储备配置。** 六个 C1 干预臂作为专项数据单独登记。核心覆盖 TCP 自身加密、TCP 标准 TLS、TCP 握手伪装和 UDP/QUIC。后续按具体问题选取所需机制子集，例如面向 TCP 外层的研究可将结论限定于 TCP 承载。

研究对象是 **Linux 客户端至 VPS 的实际代理协议栈**。同一承载下，Pure 由应用经代理直接访问目标，ToP 由 Linux 上的 Tor 经同一代理连接 Tor 入口。纳入依据为现实代表性、机制代表性、与这一存在性问题的相关性及机制非冗余性。模型表现、样本规模和留出难度独立于这些依据。

`research_scope` 记录科学上的研究角色，取 `core`、`extension`、`intervention` 或 `reserve`。`comparison_eligibility` 记录指定负载、观测条件和比较问题下的证据支持，可随数据和问题变化。相同承载可同时支持协议栈比较、只部分支持机制归因，并缺少另一种对照所需的数据。

## 1. 现实代表性与公开证据

| 标记 | 证据 | 可支持的判断 |
| --- | --- | --- |
| E1 | 实网测量或真实用户研究 | 指定时空、网络及测量口径中的使用或现象 |
| E2 | 可独立核验的实际部署 | 明确运营方、部署对象与运行证据的实际采用 |
| E3 | 成熟客户端及服务端生态支持 | 在公开维护的软件生态中可部署 |
| E4 | 官方规范与实现资料 | 协议能力、实现语义及版本默认值 |
| Unknown | 缺少充分证据 | 对应的采用范围或配置仍待证实 |

证据可以并列。项目自建三地部署用于核实采集协议栈，外部采用单独登记。GitHub 收藏、支持列表和公开节点数只作为检索线索。现有来源中，十种实采配置的当前用户规模均为 **Unknown**，逐项可独立核验的项目外同配置部署（E2）也缺少充分证据。

| 配置 | `deployment_evidence` | 结论及出处 |
| --- | --- | --- |
| Shadowsocks | E1、E3、E4 | IMC 2020 在中国网络研究了其历史使用和实网现象，USENIX Security 2023 报告其受到全加密流量检测影响。Outline 提供独立的产品化实现证据。 [IMC 2020](https://gfw.report/publications/imc20/en/) · [USENIX Security 2023](https://www.usenix.org/conference/usenixsecurity23/presentation/wu-mingshi) · [Outline Server](https://github.com/OutlineFoundation/outline-server) · [AEAD 规范](https://shadowsocks.org/doc/aead.html) |
| Trojan | E3、E4 | 官方协议与客户端生态支持 TLS 代理；实采对应标准 TCP/TLS。 [Trojan 协议](https://trojan-gfw.github.io/trojan/protocol) · [Mihomo 配置](https://wiki.metacubex.one/en/config/proxies/) |
| VMess + TLS | E1（VMess 协议级）、E3、E4 | USENIX Security 2023 支持 VMess 的实网研究相关性，具体 TLS 叠加配置的流行程度仍未知。 [USENIX Security 2023](https://www.usenix.org/conference/usenixsecurity23/presentation/wu-mingshi) · [V2Fly 协议](https://www.v2fly.org/en_US/developer/protocols/vmess.html) · [sing-box VMess](https://sing-box.sagernet.org/configuration/outbound/vmess/) |
| VLESS + TLS | E3、E4 | Xray 和 sing-box 均提供 VLESS 及其外层配置，实采采用 sing-box 的标准 TLS 模式。 [Project X VLESS](https://xtls.github.io/en/config/outbounds/vless.html) · [sing-box VLESS](https://sing-box.sagernet.org/configuration/outbound/vless/) |
| VLESS + REALITY | E3、E4 | 公开实现支持 REALITY 安全层及另行配置的 Vision 模式。外部资料用于确认能力，实采模式由双端配置决定。 [REALITY 实现](https://github.com/XTLS/REALITY) · [sing-box TLS](https://sing-box.sagernet.org/configuration/shared/tls/#reality) · [sing-box VLESS](https://sing-box.sagernet.org/configuration/outbound/vless/) |
| Hysteria 2 | E1（QUIC 实网及 Hysteria 使用线索）、E3、E4 | USENIX Security 2025 对 QUIC 进行实网测量，讨论 Hysteria 用户域名并记录实现集成。FOCI 2025 用 Hysteria 和 TCP-Brutal 研究拥塞响应，为配置干预提供外部行为证据。核心资格来自 UDP/QUIC 覆盖。 [USENIX Security 2025](https://www.usenix.org/system/files/usenixsecurity25-zohaib.pdf) · [FOCI 2025](https://www.petsymposium.org/foci/2025/foci-2025-0001.php) · [Hysteria 2 规范及生态](https://hysteria.network/docs/developers/Protocol/) · [第三方客户端](https://hysteria.network/docs/getting-started/3rd-party-apps/) |
| TUIC v5 | E3、E4 | v5 规范和客户端实现可核验，适合支持 QUIC 内的跨实现覆盖。 [TUIC v5 规范](https://github.com/tuic-protocol/tuic/blob/master/SPEC.md) · [Mihomo 配置](https://wiki.metacubex.one/en/config/proxies/) |
| ShadowTLS v3 + Shadowsocks | E3（组件级）、E4 | v3 握手机制及与转发协议的组合可核验，项目实采明确使用 SS 内层。 [ShadowTLS v3 规范](https://github.com/ihciah/shadow-tls/blob/master/docs/protocol-v3-en.md) · [sing-box ShadowTLS](https://sing-box.sagernet.org/configuration/outbound/shadowtls/) |
| AnyTLS | E3、E4 | 官方协议、sing-box 和 Mihomo 支持 TLS 上的逻辑流、会话复用和填充。采用规模未知，专项用途由可控配置支撑。 [AnyTLS 协议](https://github.com/anytls/anytls-go/blob/main/docs/protocol.md) · [sing-box AnyTLS](https://sing-box.sagernet.org/configuration/inbound/anytls/) · [Mihomo AnyTLS](https://wiki.metacubex.one/en/config/proxies/anytls/) |
| Hysteria v1 | E3（历史兼容）、E4 | v1 有独立官方规范和兼容实现，与 Hysteria 2 同属 QUIC 代理，保留不同代际实现证据。 [Hysteria v1 规范](https://v1.hysteria.network/docs/protocol/) · [v1/v2 对照](https://hysteria.network/docs/misc/2-vs-1/) · [Mihomo 配置](https://wiki.metacubex.one/en/config/proxies/) |

## 2. Linux 实采配置和版本核对

核对范围为 D1 核心批次和 V3 三地相关开发、参考与压力活动。**165 份客户端快照全部匹配批次 `client_config_sha256`**，含 D1 的 6 份及 V3 每地 53 份。另查阅 16 份生成模板及早期 C1 副本，采集结论以带摘要的批次快照为准。三地 VPS 的三组实装配置逐组与采集登记一致。V3 核对的 37,273 条活动记录中，记录的服务端摘要均与对应登记相符，其中基础承载 21,990 条、新承载 10,966 条、C1 4,317 条。

所有行的 `implementation_name` 为 **sing-box**，`implementation_version` 为 **1.14.4**。Linux 与三地 VPS 的版本、程序摘要和地区部署登记相符，构建修订为 `c005f35300ce76427dc285481ec5695f5b179cd2`。D1 的服务端配置摘要与采集清单一致，版本另有早期部署报告佐证。协议代际如 TUIC v5、Hysteria v1/v2、ShadowTLS v3 单列，按实际配置及固定版本追溯默认值。 [D1 部署记录](../../summaries/history/2026-11-04-paper3-vps-linux-pilot-deployment.md) · [sing-box v1.14.4](https://github.com/SagerNet/sing-box/releases/tag/v1.14.4) · [固定依赖](https://github.com/SagerNet/sing-box/blob/v1.14.4/go.mod)

| 证据 | Linux 或 VPS 读取入口 |
| --- | --- |
| D1 基础配置 | Linux `/mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104/` 下的 `configs/<carrier_id>.json`、`metadata/manifest.json` |
| V3 批次副本 | Linux `/mnt/data/zcx/Tor_crawl/data/recapture-v3/` 下的 `regions/<region>/<activity>/configs/<carrier_id>.json`、`metadata/manifest.json`。核对活动为 C1、C2 W1、C2 W2–W5、C2 共享 W2、C3、C3 补采、C4、C5 和跨地区参考 |
| 服务端配置 | 芝加哥、东京、新加坡的 `/etc/paper3/sing-box.json`、`sing-box-v3.json`、`sing-box-family.json`；分别对照 V3 `registry/regional_nodes.json`、`registry/server_registry_v3.json` 和 `reports/family_deployment.json` |
| C1 配置与实际验证 | V3 `registry/arm_registry_v3.json`、`reports/c1_intervention_acceptance.json`、`reports/padding_shift_protocol_correction.json`、`reports/anytls_idle_timer_adjustment.json`，以及各地区 C1 已验收任务关联的 `metadata/attempts.jsonl` |

`config_fingerprint` 记录原文件 SHA-256 的前 12 位，下表用 D1、芝加哥 C3 或指定批次提供可回查锚点。服务端配置全摘要依次为 `2b7cfc560a4295764be0ffb52329fce9e5eee5a8ddfb01e2aee95fe0811997b6`、`980f439e567937ce31f849d3e2466fd56138e088c93a114d54e1f6d2935e43e9`、`a35893f0152df10f9f4ac1ad2f83c168f9583d7b94666a0a9474f1ea70cdc2d6`。四处程序的 SHA-256 为 `1e73b556ea333f6c09056a9237a1d7a4fee1156f3b0040c16767ab49feb09d81`。

### 十种协议栈登记

`verification_status=verified` 表示实际双端配置及用于归组的关键字段已核实。逐连接协商的 TLS 密码套件、TCP 内核拥塞算法、TLS 恢复和 QUIC 并发流数等仍依各自证据记录。表中的 W2 数字是该配置的合格 Pure/ToP 对数，跨承载同站点支持见第 5 节。

| `carrier_id` | `proxy_protocol` | `config_fingerprint` 与来源 | `verification_status` | `research_scope` | `matched_pair_support`（W2） | `inclusion_rationale` |
| --- | --- | --- | --- | --- | ---: | --- |
| `ss` | Shadowsocks AEAD | `b60da356a89c` D1 | verified | core | 59 | TCP 自身加密的主代表，兼有历史实网研究证据 |
| `trojan` | Trojan | `3e8989a2b29c` D1 | verified | core | 59 | 标准 TCP/TLS 的主代表 |
| `vmess` | VMess AEAD + TLS | `46ea11a3bfa3` D1 | verified | core | 58 | 同用标准 TLS，保留协议内封装与数据加密的组内对照 |
| `vless` | VLESS + TLS | `a5810f3314bb` D1 | verified | core | 60 | 与 REALITY 栈共享 VLESS，提供标准 TLS 一侧的安全层对照 |
| `vless-reality` | VLESS + REALITY，Vision 关闭 | `6c78a78c255d` 芝加哥 C3 | verified | core | 60 | TCP 握手与安全层变化的主代表 |
| `hysteria2` | Hysteria 2 | `fd420d341d86` D1 | verified | core | 59 | 基础 UDP/QUIC 代理的主代表 |
| `tuic` | TUIC v5 | `dfc96885d233` 芝加哥 C3 | verified | extension | 60 | 在 QUIC 家族内对照不同封装、流管理及 CUBIC |
| `shadowtls3` | ShadowTLS v3 + Shadowsocks | `85062014c349` 芝加哥 C3 | verified | extension | 60 | 以 SS 内层和 ShadowTLS 外层覆盖组合封装 |
| `anytls` | AnyTLS | `c610d8f8ecd9` D1；`8e86e6f384f9` 芝加哥 C2 共享 W2 | verified | intervention | 60 | TLS 上的填充和会话复用可作为专项机制 |
| `hysteria1` | Hysteria v1 | `8ada1f06be1b` 芝加哥 C3 | verified | reserve | 60 | QUIC 代理历史代际与带宽控制参考 |

## 3. 实采机制属性矩阵

| 机制属性 | SS | Trojan | VMess + TLS | VLESS + TLS | VLESS + REALITY | Hy2 | TUIC v5 | ShadowTLS v3 + SS | AnyTLS | Hy1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `transport_protocol` | TCP | TCP | TCP | TCP | TCP | UDP/QUIC | UDP/QUIC | TCP | TCP | UDP/QUIC |
| `encryption_layer` | 自身 AEAD | TCP/TLS | TCP/TLS + VMess | TCP/TLS | REALITY 安全层 | QUIC 包保护 | QUIC 包保护 | ShadowTLS v3 + SS AEAD | TCP/TLS | QUIC 包保护 |
| `tls_or_reality` | 无外加 TLS | 标准 TLS | 标准 TLS | 标准 TLS | REALITY；客户端 uTLS Chrome | QUIC 内建 TLS | QUIC 内建 TLS | ShadowTLS 握手 | 标准 TLS | QUIC 内建 TLS |
| 代理自身数据加密 | ChaCha20-IETF-Poly1305 | 无 | `security=auto` | 无 | 无 | 无 | 无 | SS ChaCha20-IETF-Poly1305 | 无 | 无 |
| Vision 流模式 | 不适用 | 不适用 | 不适用 | 未配置 | 未配置 | 不适用 | 不适用 | 不适用 | 不适用 | 不适用 |
| `multiplexing`（原生逻辑流机制） | 单 TCP 转发 | 单 TCP 转发 | VMess 封装 | 单 TCP 转发 | 单 TCP 转发 | QUIC 流 | QUIC 流 | SS 转发 | AnyTLS 逻辑流与会话池 | QUIC 流 |
| `padding`（附加方案） | 无显式方案 | 无显式方案 | 无显式方案 | 无显式方案 | 无显式方案 | 无显式方案 | 无显式方案 | 无独立填充臂 | 默认 `stop=8` | 无显式方案 |
| `obfuscation` | 无插件 | 无附加混淆 | 无附加混淆 | 无附加混淆 | 握手伪装 | 无附加混淆 | 无附加混淆 | v3 握手伪装 | 填充另列 | 无附加混淆 |
| `congestion_control` | 内核 TCP | 内核 TCP | 内核 TCP | 内核 TCP | 内核 TCP | BBR，版本默认 | CUBIC，显式 | 内核 TCP | 内核 TCP | Brutal，双端配置 10 Mbps |
| `session_reuse` | C4 有常驻进程 | 同左 | 同左 | 同左 | 新启 | C4 有常驻进程 | 新启 | 新启 | 30 秒默认或显式 6 秒空闲策略；C1 有实际复用证据 | 新启 |
| `mechanism_family` | TCP 自身加密 | TCP 标准 TLS | TCP 标准 TLS + 内层封装 | TCP 标准 TLS | TCP 握手伪装 | UDP/QUIC | UDP/QUIC | TCP 组合封装、握手伪装 | TCP 标准 TLS、填充与复用 | UDP/QUIC |

用于解释矩阵的 `mechanism_evidence`：

- **TCP 代理。** SS 的双端算法均为 SIP004 AEAD，VMess 双端启用标准 TLS，客户端明确配置 `security=auto`，省略的 `alter_id` 按实现取 0。基础 VLESS 在核验的 19 份客户端快照及三地对应入站中使用标准 TLS；REALITY 在 9 份快照及三地对应入站中启用，双端均未配置 Vision。两种 VLESS 在本次所用 sing-box 中通过外层提供数据加密。Xray 文档中的 VLESS Encryption 属于另一实现的可选能力。ShadowTLS v3 出站由 SS 通过 ShadowTLS 转发，服务端 v3 入站把真实转发交给内层 SS。 [SS AEAD](https://shadowsocks.org/doc/aead.html) · [VMess 版本源码](https://github.com/SagerNet/sing-box/blob/v1.14.4/protocol/vmess/outbound.go) · [VLESS 版本配置](https://github.com/SagerNet/sing-box/blob/v1.14.4/option/vless.go) · [ShadowTLS v3 规范](https://github.com/ihciah/shadow-tls/blob/master/docs/protocol-v3-en.md)
- **UDP/QUIC。** QUIC 将 TLS 握手集成到传输层，并以 QUIC 包承载和保护数据。基础 Hy2 双端均省略带宽和混淆项，固定实现走 BBR 分支；`hy2-cc-alt` 双端设置上下行 10 Mbps，走 Brutal 分支。TUIC 双端设为 CUBIC，固定依赖的协议常量为 5。Hy1 双端列明上下行各 10 Mbps，版本代码按带宽协商使用 Brutal。带宽字段是配置值。 [RFC 9000](https://datatracker.ietf.org/doc/html/rfc9000) · [RFC 9001](https://datatracker.ietf.org/doc/html/rfc9001) · [Hy2 固定实现](https://github.com/sagernet/sing-quic/blob/7e0a5869a5f4/hysteria2/client.go) · [Hy1 固定实现](https://github.com/sagernet/sing-quic/blob/7e0a5869a5f4/hysteria/client.go) · [TUIC 固定实现](https://github.com/sagernet/sing-quic/blob/7e0a5869a5f4/tuic/protocol.go)
- **填充和复用。** 双端配置均未启用附加 sing-mux。QUIC 原生流与 AnyTLS 原生逻辑流单独登记，逐连接并发复用次数留作待核。基础 AnyTLS 服务端省略 `padding_scheme`，固定实现使用 `stop=8` 默认方案。其 10 份批次快照沿用客户端 30 秒空闲检查和超时默认值，C2 共享 W2 与 C5 的 6 份改为检查和超时均 6 秒、`min_idle_session=0`。C1 AnyTLS 也使用后者。空闲池配置和 C4 常驻进程说明运行条件，实际会话复用以连接或流记录为准。 [sing-box AnyTLS 固定实现](https://github.com/SagerNet/sing-box/blob/v1.14.4/protocol/anytls/inbound.go) · [默认填充](https://raw.githubusercontent.com/anytls/sing-anytls/v0.0.11/padding/padding.go) · [会话池固定实现](https://raw.githubusercontent.com/anytls/sing-anytls/v0.0.11/session/client.go)

## 4. C1 六个干预臂

六臂的 `research_scope` 均为 `intervention`，`verification_status` 均为 `verified`。沿用对应基础栈的实现和传输属性，干预字段以双端配置及先导验收为机制证据。客户端摘要锚点取芝加哥 C1；东京、新加坡逐次 `carrier_config_sha256` 指向登记模板，各地区的实际副本另由批次清单校验。三地服务端配置一致，六臂注册表摘要与干预验收报告一致。现有先导验证每臂均有 5 次合格验证。配对列按芝加哥／东京／新加坡排列。

| `carrier_id` | `config_fingerprint` | 实采机制与 `inclusion_rationale` | `matched_pair_support` |
| --- | --- | --- | --- |
| `anytls-pad-default` | `4769a7c96230` | TCP/TLS；默认写入填充 `stop=8`；填充对照基线 | 120／120／120 |
| `anytls-pad-off` | `1e1165e9816f` | TCP/TLS；`stop=0`，停用该方案的写入填充；检验有无填充 | 120／120／120 |
| `anytls-pad-shift` | `edd38ae19e64` | TCP/TLS；保留 `stop=8` 和第 1 次写入的 100–400，将原 400–1000 字节区间移至 1100–1400；检验长度区间 | 120／120／119 |
| `hy2-base` | `663b3018510d` | UDP/QUIC；无附加混淆、BBR；两项 Hy2 干预的共同基线 | 120／119／120 |
| `hy2-salamander` | `eef3835247ae` | UDP/QUIC；启用 Salamander、BBR；检验外层混淆 | 120／120／120 |
| `hy2-cc-alt` | `15b74369e461` | UDP/QUIC；无附加混淆、Brutal，上下行各 10 Mbps；检验拥塞控制与带宽联合配置 | 120／119／120 |

- AnyTLS 三臂共 2,159 次合格访问，同臂的填充方案摘要跨地区一致。记录中预热到目标的会话复用为 0 次，目标任务内的复用判定共 903 次（默认 299、关闭 303、平移 301）。该判定来自逻辑流数与新会话数的连接日志；填充尺寸属于 TLS 加密前的写入，目标段与预热段可按记录区分。
- Hy2 的两种无混淆臂各 719 次访问均标为 `udp_quic_visible`，Salamander 的 720 次均标为 `udp_opaque`。前者按现有解析规则可见 QUIC 长首部，后者仍是启用混淆的 QUIC 承载。Brutal 在先导日志中有运行证据，BBR 由双端配置及固定实现分支确认。
- 4,317 次合格访问组成 2,157 个同臂完整类别对及 3 个单侧样本。按地区、站点和重复号匹配，AnyTLS 两组对照分别有 360、359 个条件块，Hy2 两组各 359 个；每个子实验都有 359 个三臂完整条件块。默认／关闭、默认／平移与 Hy2 混淆对照为 `supported`。Hy2 拥塞控制和带宽的联合对照为 `supported`，单独归因于拥塞控制算法为 `limited`。 [C1 实采与核验记录](../../summaries/history/2026-11-06-paper3-supplementary-capture-execution.md)

## 5. 数据覆盖与配对可用性

`comparison_eligibility` 的判断单位是具体对照。`supported` 表示在声明的条件内有完整匹配样本可做配置级比较；`limited` 表示覆盖窄或仍有共同变化因素；`unsupported` 表示所需配置或匹配条件缺失；`pending` 表示当前材料无法判定。已有配对支持描述观测数据的覆盖，独立机制归因还取决于控制了哪些变量。

| 场景 | 现有覆盖与可用边界 |
| --- | --- |
| W1 新启 | D1 芝加哥基础六种有 3,000 次合格访问、1,287 个已登记类别对。V3 核对到 C2 开发站点 13,518 次，新增四种在 C3 开发来源有 8,898 次，另有 790 次 A4 开发补采。A4 按实际供体使用。`cross-region-reference` 有三地共 1,440 次基础承载参考访问。 |
| W2 新启 | 共享 C2/C5 开发清单有 **1,190 次访问、595 个完整类别对**，覆盖十种承载和三地。C2 基础六种 355 对，C5 新增四种 240 对。96 次复用访问按原采集身份计入该清单一次。旧 C2 压力库另登记 1,031 次 W2 访问，涉及复用时按源身份去重。 |
| W3、W5 新启 | 固定下载 1,060 次、Range 1,063 次，均为 Pure，仅支持负类压力与已有观察范围复核。外层及 VPS 两视角使用 256 字节截取，`pre` 全长。 |
| W4 新启 | 旧纽约 `ny_fixed` 1,596 次。C5 `multi_site`（W4m）另有 **1,993 次、994 个完整类别对**，覆盖十种和三地，同承载用途按实际站点、开发折和验收状态选择。两种 W4 独立标识。 |
| C4 常驻 | 三地 SS、Trojan、VLESS/TLS、VMess/TLS 和 Hy2 共 **473 个会话**，均有 12 次成功访问。按同承载、地区、`pair_id` 和相同调度站点顺序核到 **175 对**（61／60／54），每行以会话为单位。 |
| W6、W7 | 历史交接登记分别有 1,185、1,168 次，既有开封结果按历史证据使用。本次承载范围及配对账基于允许读取的开发、参考和压力材料。 |

W2 与 W4m 先按地区、`carrier_id`、`pair_id` 核对 Pure 和 ToP 双侧均验收，再取两种配置在同地区、实际注册域、开发折、负载变体和会话状态上的交集。表中数字是**两配置均有完整类别对的地区-站点条件数**，按芝加哥／东京／新加坡排列。匹配键允许采集时点和实际网页路径有差异，C2/C5 也存在批次差异。核对入口为 V3 `c2-w2-site-coverage/metadata/eligible_cohort.json`、同目录 `accepted_w2_cohort.json` 和 `c5-workload-train/metadata/accepted_capture_manifest.json`。 [数据构造交接](../../summaries/history/2026-11-11-paper3-capture-data-handoff.md) · [C5 采集交接](../../summaries/history/2026-11-12-paper3-c5c6-capture-execution.md) · [已开封历史证据](../../summaries/history/2026-11-25-paper3-g2-a4-execution-handoff.md)

| 对照对象 | 共享 W2 | C5 W4m | `comparison_eligibility` 及可回答问题 |
| --- | --- | --- | --- |
| SS ↔ Trojan | 17／15／17 | 0／0／0 | supported，W2 中比较 TCP 自身加密与标准 TLS 的两种实际代理栈 |
| Trojan ↔ VMess + TLS | 17／15／16 | 0／0／0 | supported，W2 同为标准 TLS 的代理封装对照 |
| Trojan ↔ VLESS + TLS | 6／5／6 | 0／0／0 | supported，W2 TLS 组内另一代理格式的对照 |
| VLESS + TLS ↔ VLESS + REALITY | **8／6／6** | **0／0／0** | supported，W2 同 VLESS 的协议栈对照；REALITY 独立效应 limited，uTLS 指纹、握手目标及采集批次同时变化 |
| Trojan ↔ 基础 Hy2 | 3／2／3 | 0／0／0 | limited，三地合计 8 个 W2 条件，仅支持窄覆盖的 TCP/TLS 与 UDP/QUIC 实际栈比较 |
| Hy2 ↔ TUIC v5 | 9／10／11 | 0／0／0 | supported，W2 中 QUIC 类跨实现对照 |
| SS ↔ ShadowTLS v3 + SS | 5／6／6 | 0／0／0 | supported，W2 中组合栈相对基础 SS 的比较 |
| Trojan ↔ AnyTLS | 18／17／18 | 33／34／33 | supported，两种负载下的 TLS 代理栈对照。填充的专项对照使用 C1 |
| Hy2 ↔ Hysteria v1 | 6／5／4 | 0／0／0 | supported，W2 历史代际对照，研究角色仍为储备 |
| REALITY 的 Vision 开关对照 | — | — | unsupported，实采 REALITY 的双端均未启用 Vision |
| 逐连接并发复用或 TLS 恢复 | — | — | pending，当前配置和验收字段不足以逐连接确认 |

共享 W2 的六种核心配置共同交集仅 **1／2／2**，十种配置全交集为 **0**；W4m 的六种和十种共同交集均为 **0**。因此，跨承载对照以科学问题所需的配置子集和其交集定义。两批次均有各自的类内样本支持。

## 6. 冻结后的使用口径

- **研究单位。** 优先使用受控 D1/V3 的批次配置及逻辑访问或会话。历史 Vast 与 `dataset_2610` 按自身的采集点、拓扑和标签使用，只有来源及机制可核实时才作为对照资料。正式库使用当前验收、实际分区和有效用途记录。
- **观测单位。** `client_outer` 为 Linux 物理网卡上的外层观测，`vps_ingress` 关联同一外层连接，`pre` 记录进入本地代理的流量，`vps_egress` 区分应用、Tor 入口和握手服务路径。方向和使用的视角随问题明确。常驻会话的多个访问属于同一会话，配对及分区时按会话关联。
- **适用结论。** 四类机制共用多属性描述，每个比较按相应地区、站点、负载、状态、版本和配对支持限定范围。REALITY 的结论覆盖本次实采的无 Vision 配置；Hy2 的核心结论覆盖基础 UDP/QUIC，干预和历史版本分别描述。任何单一机制的归因须有控制该机制的有效对照。
- **冻结对象。** 以上十种协议栈的角色及六臂专项用途构成 Paper#3 的研究对象定义。后续子集选择依据科学问题，证据或协议栈机制发生实质变化时，按新的批次记录变更依据。
