---
type: execution-guide
status: draft-for-user-review
created: "2026-11-12"
title: "Paper#3 负载补采规格（C5/C6）"
scope: "训练级多目标交互负载、新承载 W2 补齐、整类留出负载"
base_campaign: "recapture-v3"
depends_on:
  - "docs/summaries/2026-11-11-paper3-capture-data-handoff.md"
  - "docs/summaries/2026-11-12-paper3-workload-shortcut-handoff.md"
  - "docs/ideas/history/2026-11-12-paper3-workload-generalization-development-plan.md"
---

# Paper#3 负载补采规格（C5/C6）

## 0. 这次补采解决什么

这次补采规模较小，只补现有数据结构上缺失的三处：

| 现有数据的缺口 | 后果 | 对应活动 |
|---|---|---|
| W3–W5 都只打到纽约一台固定目标（`64.176.214.176`） | 用 W4 训练时，模型可能学到这台服务器的响应节奏。留一负载时，负载效应和目标效应分不开，也做不了按目标分折 | C5-A：W4 多目标版 |
| W2/W4 只有 6 个基础承载，C3 的 4 个新承载（`tuic`、`hysteria1`、`shadowtls3`、`vless-reality`）只有 W1 | M1 的环境轴 `carrier_id × workload_type` 有空格。留一承载时，新承载上没有多负载数据 | C5-A 覆盖 10 个承载；C5-B：新承载 W2 |
| W2、W4 进入训练后，剩下的留出负载只有 W3、W5、C4，而 W3/W5 的 FPR 本来就接近 0 | "未见交互式负载"的结论没有有难度的检验 | C6：两类新的交互式负载，整类封存留出 |

**设备约束**：这次补采不新增任何 VPS，只使用现有的芝加哥、东京、新加坡三台代理 VPS 和纽约目标机。

不做的事：不重采 W1，不扩站点，不加新承载，不加地区，不加设备。

## 1. 数据用途修订（先写，再跑任何 M0′）

在 `recapture-v3/registry/protocol_amendments.json` 里新增一条修订记录，写明日期和原因，然后冻结：

| 修订号 | 数据 | 原用途 | 新用途 | 原因 |
|---|---|---|---|---|
| A1 | 现有 `c2-workload-stress` 中的 W2、W4 任务，包括队列在修订之后完成的任务 | `evaluation_only` | `dev_train` | 拿来做多负载训练。WS6 和 W4 诊断已经看过这批数据，它不能再作为未见负载的证据 |
| A1 | 现有 W3、W5、C4 | `evaluation_only` | 不变 | 继续作为已检视的压力评估 |
| A2 | 本规格的 C5 | — | `dev_train` | 训练级多负载 |
| A3 | 本规格的 C6 | — | `sealed_heldout_workload` | 整类留出，按第 6 节规则封存 |

论文写法：WS6 中 W2/W4 的结果只作为发现问题的诊断证据报告，不再写成未见负载上的结果。

## 2. 全局不变量

沿用 v3 指南第 1 节的全部规则，下面只列这次需要特别注意的几条：

1. **基础设施不变**：Linux 采集端、芝加哥/东京/新加坡三台代理 VPS、四个观测点、现有 sing-box 与 Tor 版本、关闭网卡卸载、单通道单并发。
2. **10 个承载全覆盖**：`ss`、`trojan`、`vless`、`vmess`、`anytls`、`hysteria2`、`tuic`、`hysteria1`、`shadowtls3`、`vless-reality`。端口和配置沿用 `carrier_registry_v3.json`。AnyTLS 沿用"预热 → 关闭预热会话 → 目标会话"的流程。
3. **ToP/Pure 相邻配对**：每个 `(unit, carrier, round)` 相邻执行 ToP 与 Pure，先后顺序随机。
4. **负载交错调度**：同一地区的任务表里，C5-A、C5-B、C6 的任务按随机块交错，不按活动顺序整块执行。否则负载类型会和时间段绑在一起。
5. **三地区并行，地区平衡**：每个 `(workload, carrier)` 单元的任务在三地区之间轮转分配，三地数量差不超过 1。地区只作为元数据，不作为模型输入。
6. **模型输入隔离**：`workload_type`、`workload_variant`、`destination_id`、`server_stack` 这些新字段一律加入 `model_feature_exclusions`。
7. **新目录**：`recapture-v3/regions/<region>/c5-workload-train/` 和 `c6-heldout-workload/`，内部结构沿用现有活动（`configs/`、`metadata/`、`raw/<attempt_id>/`）。

## 3. C5-A：W4 多目标版（`workload_variant = multi_site`）

### 3.1 负载逻辑

客户端逻辑和现有 W4 完全相同，只改目标：

- 一次会话持续 60 秒，同一个 HTTPS keep-alive 连接上，每隔 2–5 秒（均匀随机）发一次小请求。
- 请求对象：预检阶段为每个站点选定的一个小型同源静态资源。优先 `/robots.txt`，其次 `/favicon.ico`，大小不超过 32 KiB。资源路径冻结在站点注册表里。
- 请求头和现有 W4 一致，另加 `Cache-Control: no-cache`，确保每次都有服务器响应。
- 服务器断开 keep-alive 时自动重连，并在 `result.json` 里记录 `reconnect_count`。
- 成功条件：至少 10 个 2xx 请求，且返回长度或哈希与预检记录一致（允许 robots.txt 有轻微变化，记录 `content_drift`）。

`workload_type` 仍记为 `W4`，另加字段 `workload_variant`：已有的纽约任务为 `ny_fixed`，本活动为 `multi_site`。

### 3.2 站点来源

- 只从已有的开发站点里取：124 个 train/cal 站点，以及 dev_v3 站点。**不使用 S0、S1。**
- 预检：用 `ss` 承载，每个候选站点做一次 Pure 和一次 ToP，会话缩短为 20 秒。三项都满足才算通过：
  1. Pure 和 ToP 都能完成至少 4 次成功请求；
  2. keep-alive 复用率不低于 50%；
  3. ToP 没有被 Tor 出口拦截（403、挑战页、超时都算失败）。
- 按 WS0 已冻结的 `site_fold`（registered_domain，seed 42，五折）分层抽样，每折 20 个，共 **100 个站点**。抽样 seed 固定为 42。站点注册表写入 `c5-workload-train/registry/w4m_sites.json`，带哈希，之后不得修改。
- 预检记录和通过率写入 `reports/w4m_prescreen.json`。预检流量不进入任何训练或评估集。

### 3.3 规模

10 承载 × 100 站点 × 1 轮 × ToP/Pure = **2,000 个任务**。

每个站点总共被访问 20 次会话，每次 15–25 个小请求，访问压力很小。

### 3.4 这批数据能回答的问题

- **W4 内部按站点分折**：训练和评估的站点不重叠，排除"记住目标"。
- **目标迁移检验**：只用 `multi_site` 训练，在 `ny_fixed` 上评估；再反过来。如果两个方向的工作点都稳定，说明 W4 的问题来自负载形态，而不是那台纽约服务器。

## 4. C5-B：新承载的 W2

- 站点：从现有 W2 中，至少一个承载 Pure 成功的站点里抽 60 个。主页面成功、资源列表非空，跳过 W2 预检。按 `site_fold` 分层，每折 12 个。
- 负载：与现有 W2 完全相同（HTML 加最多 10 个同源资源，最多 4 路并发）。
- 规模：4 个新承载 × 60 站点 × 1 轮 × ToP/Pure = **480 个任务**。
- 目的：补齐 `carrier_id × workload_type` 中新承载的 W2 格子。

## 5. C6：整类留出的新负载（不新增 VPS）

### 5.1 目标端安排

只用现有的 4 台 VPS，不新增设备：

| 负载 | 目标端 | 目标多样性 |
|---|---|---|
| W6 WebSocket 消息 | 纽约目标机 `64.176.214.176` 上新开的 WebSocket 服务 | 单一主机，作为已知局限报告 |
| W7 订阅源轮询 | 公共网站自己的 RSS/Atom 订阅源，优先使用封存的 S0/S1 站点 | 数十个独立目标，而且是从没进过训练的站点 |

两类负载各补一边：W6 的负载形态最接近即时通讯，但只有一个目标；W7 目标多、站点未见，但形态比 W6 简单。只有在两类留出负载上结论都成立，才写成"未见负载"。

**不用三台代理 VPS 当目标机**，原因有两点：

- 三个地区并行采集时，每台代理 VPS 都在抓 `vps_ingress`/`vps_egress`，目标服务的流量会混进别的通道的抓包；
- 1 vCPU / 1 GB 的机器上多跑一个服务，会扰动代理本身的时序。

**纽约目标机的部署规则**：

- WebSocket 服务监听 443 端口，路径为 `/ws`，与现有的固定文件、Range 服务和 ShadowTLS/Reality 握手用途共存，端口和路径都不冲突。
- 先确认纽约机的 CPU 和带宽余量。W3/W5 剩余槽位和 W6 尽量不要在三个通道上同时打到纽约（在调度中用一个"纽约并发 ≤ 2"的约束即可）。
- 服务代码哈希、监听配置写入 `c6-heldout-workload/registry/destination_registry.json` 并冻结。

### 5.2 W6：WebSocket 消息会话

模拟即时通讯这类双向异步交互。它和 W4 的关键区别是有服务器主动推送，不是"一问一答"。

- 一次会话 90 秒，单个 `wss` 连接，连到纽约目标机。
- 客户端发送：间隔服从指数分布，均值 4 秒，截断到 0.5–15 秒；消息长度服从对数正态，截断到 20–300 字节。
- 服务器对每条客户端消息回一个小确认（不超过 64 字节）。
- 服务器主动推送：独立的泊松过程，均值 6 秒；长度服从对数正态，截断到 50–4,000 字节，模拟其他参与者的消息。
- 应用层 ping/pong 每 20 秒一次。
- 每条消息带序号和哈希，用于内容核验。
- 成功条件：会话持续至少 85 秒；至少 10 条客户端消息被确认；至少 5 条推送收齐且序号连续。
- 所有随机参数的 seed 由 `attempt_id` 派生，并写入 `result.json`。

**已知局限**：纽约目标机在 W3–W5 中出现过，现有 W4 `ny_fixed` 又进入了训练（修订 A1），所以 W6 的"目标"对模型并不完全陌生。论文里如实写明这一点。W6 检验的是"负载形态未见"，目标未见由 W7 检验。

### 5.3 W7：订阅源轮询

模拟新闻客户端、阅读器这类后台定时拉取。它和 W4 的关键区别是节奏近似固定周期，并且大量使用条件请求。

**站点来源**：

- 优先从封存的 S0（30 个）和 S1（104 个）站点里选。这些站点本来就封存，W7 也封存，二者一起开封，不会破坏现有的封存。
- 预检只在应用层做：从主页的 `<link rel="alternate">` 找 RSS/Atom 地址，找不到就试 `/feed`、`/rss.xml`、`/atom.xml`。要求订阅源不超过 128 KiB，并且用 `ss` 的 Pure 和 ToP 各成功取到一次。预检不提取任何流量特征。
- 通过预检的站点按 seed 42 抽样，最多 60 个，写入 `c6-heldout-workload/registry/w7_sites.json` 并冻结。
- 如果通过的站点少于 60 个，就保留全部通过的站点（至少 30 个），用增加轮数的方式补足每个承载 60 个 Pure 任务；不要用训练站点凑数。

**会话逻辑**：

- 一次会话 90 秒，同一个 HTTPS keep-alive 连接。
- 第一次请求不带条件头，记录 `ETag`/`Last-Modified`。
- 之后每隔 8 ± 2 秒（均匀抖动）带 `If-None-Match`/`If-Modified-Since` 再请求一次，约 11 次。
- 站点支持条件请求时大多返回 304；不支持时返回完整订阅源。逐次记录状态码和长度，站点的 `conditional_support` 写入注册表。
- 成功条件：至少 8 次请求成功（200 或 304），并且 200 响应能解析为合法的 RSS/Atom。

每个站点最多被访问 10 承载 × 2 条件 × 轮数次，每次约 11 个请求，访问压力很小。

### 5.4 可选：W8 SSH 类交互

只有在 W6/W7 联调顺利、时间仍有余量时才做；不做也不影响主线。

- 通过承载的 SOCKS 入口连到纽约目标机的 sshd，使用专门的低权限账户；ToP 走 Tor 的 SOCKS。
- 会话 90 秒，用 `pexpect` 模拟键入：字符间隔 80–250 毫秒，命令之间停顿 2–8 秒，执行固定的命令脚本（如 `ls`、`cat` 小文件、`top -n 1`）。
- 规模：10 承载 × 30 轮 × ToP/Pure = 600 个任务。

### 5.5 规模

| 负载 | 计算 | 任务数 |
|---|---|---:|
| W6 | 10 承载 × 60 轮 × ToP/Pure | 1,200 |
| W7 | 10 承载 × 60 个（站点 × 轮次）× ToP/Pure | 1,200 |
| 合计 | | **2,400** |

每个承载、每类负载有 60 个 Pure 任务。0 次误报时，任务级 FPR 的 95% 上界约为 \(3/60 = 5\%\)，刚好能判断单个承载是否越过 m1_high_risk 的 5% 线。少于这个量，单个承载的结论就判断不了。

## 6. C6 封存规则

C6 和 S0/S1 同级封存。规则在采集前写入 `c6-heldout-workload/registry/heldout_seal.json`，并记录哈希：

1. **采集前冻结**：负载脚本、参数、目标机注册表、成功条件、评估指标都先冻结。
2. **Pilot**：每类负载只用 `ss` 和 `hysteria2` 两个承载，各做 Pure/ToP 5 次。只检查应用层成功率和四观测点质检，**不提取模型特征、不画分布、不打分**。Pilot 数据不进入评估。
3. **采集期间**：质检脚本只输出成功、失败、PCAP 完整性和失败原因计数，不输出包长、时长、事件数分布。
4. **封存清单**：采集完成后生成 `sealed_manifest.json`（所有 `attempt_id` 和 PCAP 哈希），`permitted_use = sealed_heldout_workload`。
5. **开封条件**：M1 和所有对照方法（同主干 BCE、环境重加权、BCE + 事后混合校准、TANDEM、统计 LR）的主干、容量、阈值规则全部冻结后，和 S0/S1 同时一次性开封评估。
6. **禁止**：用 C6 选阈值、选超参数、选检查点、做早停，或开封后回头改方法再评。
7. **预登记指标**：
   - 每类负载在源阈值下的流级 FPR 和 Recall；
   - 10 个承载的宏平均和最差承载；
   - 流级 AUROC；
   - 区间按会话聚类做 bootstrap（seed 42）；
   - W7 按站点分层报告，作为附表；W6 单独注明只有一个目标。

## 7. 执行顺序与时间

先检查采集服务当前状态，再按下面的顺序插入任务表：

1. **C3 剩余槽位优先完成**：留一承载需要它。
2. **P0 准备**：
   - 写入修订 A1–A3；
   - 在纽约目标机上部署 W6 服务（W8 如果做，再加 sshd 低权限账户）；
   - 完成 W7 订阅源预检，冻结 `w7_sites.json`；
   - 完成 W4m 站点预检，冻结站点注册表；
   - 冻结 C6 封存文件；
   - 完成全部 pilot。
3. **P1 正式采集**：C5-A、C5-B、C6 交错调度（见 2.4），三地区并行。
4. **P2**：现有 C2 W3/W5 和 C4 的剩余槽位。

每个地区在 P1 开始和结束时各跑一组锚点：沿用 v3 指南 1.4，即 SS/Trojan、20 个 train 站点、Pure/ToP，每组 80 个任务。

| 阶段 | 内容 | 任务数 | 单通道耗时（估计） |
|---|---|---:|---:|
| P0 | 纽约服务部署、W4m 预检（约 250 个候选 × 2）、W7 预检（134 个候选 × 2）、pilot | 约 770 + 约 100 | 0.5–1 天 |
| P1 | C5-A W4m | 2,000 | 约 47 小时（约 85 秒/任务） |
| P1 | C5-B W2 | 480 | 约 6 小时 |
| P1 | C6 W6 + W7 | 2,400 | 约 70 小时（约 105 秒/任务） |
| P1 | 前后锚点 | 480 | 约 5 小时 |
| P1 合计 | | 约 5,360 | 约 128 小时，三通道并行约 43 小时 |

三地区通道空闲时，P0 + P1 大约 2.5–3 天，实际以 pilot 测得的速度为准。W8 如果做，再加约 1 天。

## 8. 新增元数据字段

```text
workload_type            # W1–W8
workload_variant         # W4: ny_fixed / multi_site；其余为 default
workload_params_sha256
workload_seed            # 由 attempt_id 派生
destination_id           # W4m、W7 为 registered_domain；W6、W8 为 ny_fixed
destination_class        # public_site / ny_fixed
conditional_support      # 仅 W7：站点是否支持 ETag/Last-Modified
request_count
reconnect_count
content_drift            # 仅 W4m
permitted_use            # dev_train / evaluation_only / sealed_heldout_workload
amendment_id             # A1 / A2 / A3
```

## 9. 质量关口

### 9.1 每次尝试

- 沿用现有六项合格检查；
- 满足各负载自己的成功条件（3.1、5.2、5.3）；
- W4m 和 W7 检查 keep-alive 复用：`reconnect_count` 超过 3 的任务保留，但标记出来，单独统计。

### 9.2 每个活动结束后

- 锚点对比：前后锚点与 `d1-formal-20261104` 同配置数据的分布差异，沿用现有检查。
- 失败结构：按负载、承载、地区、目标机、条件分别统计失败率。重点看 ToP 失败是否集中在某些站点或目标机，判断 Tor 出口拦截有没有带来选择偏差。
- C6 只做 9.1 和失败结构，不做任何基于特征的漂移检查（见第 6 节）。

### 9.3 停止条件

- 沿用现有规则；
- 纽约目标机或某个 W7 站点连续 5 次 ToP 失败时，暂停对应任务并排查，不要静默替换目标；
- 某个承载在某类负载上 pilot 未通过时，停止该格子，在报告里列为缺口。

## 10. 拿到数据前就可以跑的 M0′

不必等补采完成，先在已有数据上跑探索版 M0′：

- **前提**：修订 A1 已写入。
- **训练池**：W1 + 现有 W2 + 现有 W4（`ny_fixed`）。
- **主干与规则**：沿用 M0 的主干、容量选择规则和源阈值规则。
- **评估**：
  - 留一负载：{W1, W2, W4} 各留出一次；
  - 留一承载：沿用 M0 的设置；
  - W3、W5、C4 作为已检视的压力评估。
- **结论范围**：结果标注为 `exploratory`，因为 W4 仍是单一目标。

C5 到手后跑正式 M0′：

- 训练池加入 W4m 和 C5-B；
- 增加 3.4 的目标迁移检验；
- 之后再按 M1 计划评估。

C6 只在第 6 节的开封条件满足后使用。

## 11. 交回时需要的产物

1. 修订记录 `protocol_amendments.json` 及其哈希；
2. `w4m_sites.json`、`w4m_prescreen.json`、`w7_sites.json`、`destination_registry.json`、`heldout_seal.json` 及各自哈希；
3. 每个活动的 `manifest.json`、`schedule.json`、`attempts.jsonl`；
4. Pilot 记录：只含应用层成功和四观测点质检；
5. 合格任务清单（从 `attempts.jsonl` 和 `result.json` 重建）；
6. 失败结构表；
7. C6 的 `sealed_manifest.json`。
