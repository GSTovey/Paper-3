---
type: workload-capture-record
created: "2026-11-12"
inventory_at: "2026-11-20T15:52:56+08:00"
remote_root: "/mnt/data/zcx/Tor_crawl/data/recapture-v3"
---

# C2 W2、C5 与 C6 实采记录

最终验收为 2026 年 11 月 20 日 15:52（北京时间）。表中是通过应用质检并保留四个观测视角的样本。地区指代理 VPS 所在地，发起访问和保存 PCAP 的机器均为 Linux 采集服务器。

| 活动与负载 | 芝加哥 | 东京 | 新加坡 | 合格访问 | 新采 PCAP |
|---|---:|---:|---:|---:|---:|
| C2 W2 基础承载 | 240 | 230 | 240 | 710 | 2,456 |
| C5 W4m 多站点交互 | 668 | 664 | 661 | 1,993 | 7,972 |
| C5 W2 新承载 | 160 | 160 | 160 | 480 | 1,920 |
| C6 W6 WebSocket | 400 | 385 | 400 | 1,185 | 4,740 |
| C6 W7 RSS/Atom | 400 | 375 | 393 | 1,168 | 4,672 |

C2 W2 清单包含 614 个新采访问与 96 个既有访问引用，形成 355 个实际 Pure/ToP 配对。复用 PCAP 留在旧批次原路径。C5 两类负载合计 **2,473 个访问、9,892 份 PCAP**。C6 封存 **2,353 个访问、9,412 份 PCAP**，其中 WebSocket 有 591 个完整 Pure/ToP 配对，RSS/Atom 有 577 个。

C5/C6 前置锚点另存 240 个合格访问、960 份 PCAP，三地各 80 个访问。锚点为开发站点的 SS/Trojan Pure/ToP 参考访问，保存在 `regions/<region>/c5c6-anchor-before/` 与 `c5c6-anchor-target-before/`。

## 数据分类与目的地

| 活动 | 应用负载与实际目的地 | 承载与用途 |
|---|---|---|
| C2 W2 | 冻结开发折中的公共站点，访问 HTML 主页面与同源资源 | SS、Trojan、VLESS、VMess、AnyTLS、Hysteria2；`dev_train` |
| C5 W4m | 在多个公共开发站点上采集 HTTPS 小请求交互会话；每个会话访问其登记站点的同注册域资源 | 基础六承载及四个新增承载；`workload_variant=multi_site`，`dev_train` |
| C5 W2 | 开发站点上的主页面与资源访问；逐次结果保存实际站点、折和目标代次 | TUIC v5、Hysteria v1、ShadowTLS v3、VLESS + Reality；`dev_train` |
| C6 W6 | 自建纽约服务器的 `/ws` WebSocket 服务，记录长连接上的客户端消息、服务端确认及推送 | 基础六承载及四个新增承载；`sealed_heldout_workload` |
| C6 W7 | 封存 S0/S1 站点的 RSS/Atom 订阅接口，按实际接口 URL 轮询 | 基础六承载及四个新增承载；`sealed_heldout_workload` |

C5 W4m 的多站点数据与早期 C2 W4 的纽约固定服务版本分别标注为 `multi_site` 和 `ny_fixed`。W2 复用按实际目的 URL、地区、承载和双侧相邻访问关联。C2 的已验收 W2 清单保存访问时的实际站点和冻结折。

## 采集路径、配对与读取入口

Linux 客户端经芝加哥（`216.128.147.81`）、东京（`167.179.76.55`）或新加坡（`139.180.222.118`）代理转发。Pure 通过代理访问应用目的地；ToP 通过同承载代理连接 Tor，再经 Tor 网络访问应用目的地。纽约（`64.176.214.176`）同时提供自建应用服务和 ShadowTLS/Reality 握手用途，按负载、目的地与连接日志区分。

`pre`、`client_outer`、`vps_ingress`、`vps_egress` 是一次访问的四个观测视角，以 `attempt_id` 关联。Pure/ToP 类别配对通过 `pair_id` 及实际地区、站点和承载核对；W2 的同次运行可读取 `shared_w2_pair_run`，封存 C6 可读取 `pair_complete`。

| 数据入口 | 远程相对路径，基于 `/mnt/data/zcx/Tor_crawl/data/recapture-v3/` |
|---|---|
| C2 W2 验收清单 | `c2-w2-site-coverage/metadata/accepted_w2_cohort.json`；新采源在 `regions/<region>/c2-w2-site-coverage/`，复用行以 `raw_directory` 引用旧文件 |
| C5 已验收访问 | `c5-workload-train/metadata/accepted_capture_manifest.json`；逐次来源在 `regions/<region>/c5-workload-train/` |
| C6 封存清单 | `c6-heldout-workload/registry/sealed_manifest.json`；保存应用负载、承载、地区、配对和四视角文件校验值 |
| C6 原始 PCAP | `regions/<region>/c6-heldout-workload/raw/<attempt_id>/` |
| 站点、端点和用途 | `c5-workload-train/registry/w4m_sites.json`、`c2-w2-site-coverage/registry/shared_sites.json`、`c6-heldout-workload/registry/{w7_sites,destination_registry,heldout_seal}.json`、`registry/protocol_amendments.json` |

C6 的 WebSocket 和 RSS/Atom 均为整类留出，沿用 S0/S1 的封存规则，在主干、对照与阈值规则冻结后统一开封。Pilot 和站点验证作为技术来源单列。

统计来源：`/mnt/data/zcx/Tor_crawl/reports/capture-finalization-20261120T074724672495Z/as_captured.json`。早期归档、核心受控库和其他补充批次见[数据构造交接](/Users/tovey/Desktop/Paper#3/docs/summaries/2026-11-11-paper3-capture-data-handoff.md)。
