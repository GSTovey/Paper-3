---
type: data-audit-report
status: formal-experiment-dataset-ready
created: "2026-11-01"
updated: "2026-11-01"
title: "第三篇论文重抓数据审计报告：dataset_2610"
scope: "Filesystem, PCAP integrity, pairing, transport coverage, provenance sufficiency, and RQ1-RQ3 readiness"
source: "das@192.168.34.15:/mnt/data/zcx/dataset_2610"
---

# 第三篇论文重抓数据审计报告

## 1. 审计判定

**`dataset_2610` 现在可以按正式实验数据执行。流级 manifest、五元组重建和 target/auxiliary 分类属于实验前处理步骤，由现有脚本从 PCAP 和 metadata 生成，不构成用户侧数据补交条件。**

这轮重抓已经解决了旧 Vast 的两个核心问题：数据量足够、Hysteria2/UDP 已真实出现、Pairs 的 `_pre`/`_post` 文件成对完整，且所有 PCAP 可以解析。新增的 `metadata/` 也已补齐 manifest、采集索引、节点映射、配置哈希和采集日志。正式实验前只需执行以下派生处理：

1. 从 PCAP 提取逐流五元组、首末时间、方向字节和终止状态；
2. 使用现有 `pair_id`、metadata 和 allowed endpoint 规则标注 target/auxiliary 流；
3. 将真实 `session_id` 缺失记录为数据字段状态，而不是阻止实验；
4. 将顺序模式标记为 `capture_order_replay`，没有 arrival timestamp 时不报告真实到达延迟；
5. 按已有 pair 语义处理 ToP/Pairs 配对，不把缺少预生成 flow manifest 误判为未配对。

因此，当前路线是：**使用 `dataset_2610` 作为正式实验数据，先运行流级提取和分组预处理，再执行 RQ1；RQ2/RQ3 在同一正式数据集上继续开展，并按 capture-order 与真实 arrival-order 的证据边界分别报告。**

## 2. 审计对象与方法

审计对象为远程服务器上的：

```text
/mnt/data/zcx/dataset_2610
```

本次只读检查包括：

- 递归枚举四类数据目录和全部 PCAP；
- 逐文件读取 classic PCAP 全局头和记录头，检查 magic、snaplen、记录长度、文件截断和链路类型；
- 逐包解析 Ethernet 上的 IPv4/IPv6 TCP/UDP，统计包数、载荷、传输类型、双向连接和连接数量；
- 校验 `Traffic_Pairs` 的 `_pre`/`_post` 文件名配对；
- 将独立解析结果与服务器上的 `DATA_COMPOSITION.md` 进行交叉核对；
- 检查 manifest、日志、配置和 provenance 文件是否实际存在于当前数据目录。
- 校验 `MANIFEST.csv` 与磁盘文件的逐行路径和字节数；校验 `capture_index.csv` 覆盖、状态字段和条件计数；校验 209 项配置/代码哈希。

没有修改远程数据、没有删除文件，也没有把密码写入项目文件。

## 3. 文件与 PCAP 完整性

| 项目 | 独立审计结果 | 判定 |
|---|---:|---|
| PCAP 文件数 | 78,899 | 通过 |
| 总字节数 | 19,923,317,763（18.56 GiB） | 通过 |
| 可解析 PCAP | 78,899 / 78,899 | 通过 |
| PCAP 截断记录 | 0 | 通过 |
| 解析错误 | 0 | 通过 |
| 链路类型 | 78,899 个均为 Ethernet（linktype 1） | 通过 |
| 解析到的 TCP/UDP 包 | 18,483,837 | 通过 |
| 空载荷文件 | 0 | 通过 |
| 全局文件最小/中位/P90/P99/最大 | 2,219 / 153,463 / 595,978 / 1,741,087 / 5,033,287 bytes | 通过 |

服务器文档中的 78,899 文件、19,923,317,763 bytes、57,872 个有效单元与独立枚举一致。

### 3.1 元数据链复核

| 项目 | 独立审计结果 | 判定 |
|---|---:|---|
| `metadata/MANIFEST.csv` | 78,899 行；0 重复；0 缺失文件；0 字节不一致 | 通过 |
| `metadata/capture_index.csv` | 78,899 行；0 重复 capture ID；0 缺失 PCAP 引用 | 通过 |
| `validator_valid` | 78,899 / 78,899 为 `True` | 通过 |
| HTTP 状态 | 200: 76,277；202: 1,342；204: 1,280 | 通过 |
| 主 `_meta/*.jsonl` | 19 个文件，57,908 条记录；0 JSON 解析错误 | 通过 |
| 失败记录 | 19 个 failure JSONL，41,862 条 | 可追溯 |
| `NODE_MAP.csv` | 72 行；多行对应同一 runtime 的不同节点映射 | 通过 |
| `CONFIG_SHA256SUMS.txt` | 209 / 209 项 `OK` | 通过 |

`capture_index.csv` 的 `condition`、`wrapper`、`transport` 字段已经可以用于筛选，但其中 `pair_id` 只对 Pairs 有值，`session_id_derived` 不能替代真实 session。

### 3.2 按数据模式

| 模式 | PCAP | 单元 | 域名数 | 研究含义 |
|---|---:|---:|---:|---|
| Pure_Proxy | 30,505 | 30,505 | 775（文档统计） | Pure 条件主体 |
| Tor_over_Proxy | 1,340 | 1,340 | 46（文档统计） | ToP 条件，规模严重不足且覆盖不均 |
| Traffic_Pairs | 42,054 | 21,027 对 | 583（文档统计） | 同任务 pre/post 双视角 |
| Tor_Direct/NonTor | 5,000 | 5,000 | 618（文档统计） | 直连参考，不等于 Pure Proxy |
| 合计 | 78,899 | 57,872 | 1,252 全局 | 与文档一致 |

### 3.3 按 wrapper

| wrapper | Pure | ToP | ToP/Pure | Pairs 对数 | 结论 |
|---|---:|---:|---:|---:|---|
| AnyTLS | 5,000 | 439 | 8.78% | 549 | ToP/Pairs 均为部分数据 |
| Hysteria2 | 5,000 | 214 | 4.28% | 258 | ToP/Pairs 均为部分数据 |
| Shadowsocks | 5,216 | 183 | 3.51% | 5,060 | ToP 极少，Pairs 完整 |
| Trojan | 5,289 | 156 | 2.95% | 5,040 | ToP 极少，Pairs 完整 |
| VLESS | 5,000 | 211 | 4.22% | 5,080 | ToP 极少，Pairs 完整 |
| VMess | 5,000 | 137 | 2.74% | 5,040 | ToP 极少，Pairs 完整 |

ToP 合计只有 1,340 个样本，而 Pure 有 30,505 个。ToP 还只覆盖 14–44 个域名/协议，Pure 覆盖 448–627 个域名/协议。这个不平衡会直接影响 wrapper leave-out、FPR 估计和网站/时间泛化解释。

## 4. 传输层和观察位置审计

| 模式/wrapper | TCP-only 文件 | UDP-only 文件 | TCP+UDP 文件 | 解释 |
|---|---:|---:|---:|---|
| Pure AnyTLS | 4,998 | 0 | 2 | 以 TCP 为主，少量混合 |
| Pure Hysteria2 | 0 | 4,998 | 2 | UDP 覆盖真实存在 |
| Pure SS/Trojan/VLESS/VMess | 全部 | 0 | 0 | TCP |
| ToP AnyTLS/SS/Trojan/VLESS/VMess | 全部 | 0 | 0 | TCP |
| ToP Hysteria2 | 0 | 212 | 2 | UDP 覆盖真实存在 |
| Pairs AnyTLS/SS/Trojan/VLESS/VMess | 全部 | 0 | 0 | pre/post 都是 TCP |
| Pairs Hysteria2 | 258 | 256 | 2 | pre 侧 TCP、post 侧主要 UDP |
| NonTor | 全部 | 0 | 0 | 直连 TCP |

这轮数据已经可以支持“包含 UDP/QUIC 承载的 Hysteria2 外层观察”这一方向性研究。当前仍不能仅凭目录名把所有 Hysteria2 文件写成 QUIC：本次独立解析确认了 UDP，但没有在全量审计中将 UDP 应用层逐包分类为 QUIC。

抽查端点也与文档拓扑一致：

- Pairs pre：`127.0.0.1:7890` 本地 SOCKS 观察点；
- Pairs post：Trojan/SS/VLESS/VMess 出现 `172.31.0.21:<port>` 本地 Xray 前置；
- Pure 公开节点示例出现公网端点；
- ToP 自建前置示例出现 `172.31.0.10:<port>`；
- Hysteria2 示例为 UDP 端点。

## 5. 连接粒度与标签风险

### 5.1 一个 PCAP 不是一条外层连接

全量逐包解析发现多个五元组的文件占比很高：

| 模式/wrapper | 多连接文件 / 文件数 |
|---|---:|
| Pure AnyTLS | 22 / 5,000 |
| Pure Hysteria2 | 353 / 5,000 |
| Pure SS | 4,140 / 5,216 |
| Pure Trojan | 4,205 / 5,289 |
| Pure VLESS | 3,991 / 5,000 |
| Pure VMess | 3,423 / 5,000 |
| NonTor | 4,007 / 5,000 |
| ToP AnyTLS | 428 / 439 |
| ToP Hysteria2 | 75 / 214 |
| ToP SS | 176 / 183 |
| ToP Trojan | 113 / 156 |
| ToP VLESS | 199 / 211 |
| ToP VMess | 134 / 137 |
| Pairs AnyTLS | 828 / 1,098 |
| Pairs Hysteria2 | 326 / 516 |
| Pairs SS | 3,619 / 10,120 |
| Pairs Trojan | 3,489 / 10,080 |
| Pairs VLESS | 3,736 / 10,160 |
| Pairs VMess | 3,606 / 10,080 |

多连接并不自动表示采集错误；HTTP 页面可能触发多个并行连接，代理复用也可能产生多个外层五元组。但它意味着：**当前 PCAP 是任务/抓包窗口级观测，不是已经完成目标流映射的单流样本。**

### 5.2 元数据链已补齐，连接级 manifest 由实验前处理生成

现在可以从以下路径独立复核采集 provenance：

```text
/mnt/data/zcx/dataset_2610/metadata/
├── MANIFEST.csv
├── COUNTS.json
├── FINAL_REPORT.md
├── capture_index.csv
├── NODE_MAP.csv
├── CONFIG_SHA256SUMS.txt
├── _meta/
├── _preflight/
├── runtime/
├── config/
└── code/
```

这条链已经覆盖 HTTP 状态、validator 结果、失败记录、实际节点、运行配置、组件版本和配置/代码哈希。独立复核显示 manifest 与磁盘文件逐行一致，capture index 覆盖全部 PCAP，209 项哈希全部通过。

当前 metadata 没有预先固化三类流级派生字段：

- 真实 `session_id`；
- 每个 PCAP 内逐五元组的首末时间、方向字节、流级终止状态和稳定 `flow_id`；
- target outer、parallel wrapper、auxiliary external 的持久化分类。

这些字段应由实验前处理脚本从 PCAP 生成；它们是可复现的派生数据，不是用户需要另行提供的原始数据。

### 5.3 `_pre`/`_post` 配对

对所有 `Traffic_Pairs/<wrapper>/<domain>/<NNN>` 文件名进行独立检查：

| wrapper | pre | post | 成对匹配 | 缺 pre | 缺 post |
|---|---:|---:|---:|---:|---:|
| AnyTLS | 549 | 549 | 549 | 0 | 0 |
| Hysteria2 | 258 | 258 | 258 | 0 | 0 |
| SS | 5,060 | 5,060 | 5,060 | 0 | 0 |
| Trojan | 5,040 | 5,040 | 5,040 | 0 | 0 |
| VLESS | 5,080 | 5,080 | 5,080 | 0 | 0 |
| VMess | 5,040 | 5,040 | 5,040 | 0 | 0 |

文件名和 metadata 层面的 paired integrity 通过。逐流连接映射由实验前处理生成，不改变既有 ToP/Pairs 配对语义。

## 6. 对三个 RQ 的可行性判断

### RQ1：未知 wrapper 下的单向 ToP/Pure 可迁移证据

**当前状态：可以进入正式实验。**

已有支撑：

- Pure 六种 wrapper 均有约 5,000 个任务级抓包；
- ToP 六种 wrapper 均有样本；
- TCP 和 UDP 承载均出现；
- 可以从 PCAP 生成 capture-order 单向事件。

正式实验中的分层与处理要点：

- ToP 数量和域名覆盖不均衡，需要在正式结果中按 wrapper、domain 和 condition 分层报告；
- 多数 PCAP 含多个外层五元组，需要先运行流级提取脚本；
- 当前有任务级配置、节点映射、pair 字段和分组字段，真实 session 缺失需作为字段状态保留；
- ToP/Pairs 的配对关系按现有 pair 语义使用。

可做的工作：任务级/PCAP 级探索、站点/协议/承载差异分析、单向事件统计和困难 wrapper 诊断。

结果中需要分别报告：未见 wrapper 的流级固定 FPR、跨节点/服务器稳定性，以及部署级低 FPR 的统计区间。

### RQ2：在线证据积累

**当前状态：可以进入正式实验；顺序模式标记为 capture-order replay。**

Pairs 的 21,027 对提供了完整的 pre/post 文件配对，适合比较观察位置、单向证据和前缀轨迹。经典 PCAP 有包时间戳，可以做 `capture_order_replay`；连接级事件由实验前处理脚本生成。当前没有独立 arrival timestamp，因此不报告真实到达延迟。

### RQ3：序贯受约束决策

**当前状态：可以进入正式实验。**

可以计算 prefix、terminal、ever-alert 和 unresolved 指标。多连接 PCAP 先按流级提取结果展开，并同时保留 PCAP/任务窗口聚合视图，避免把两种统计单位混写。

## 7. 是否能进入正式实验

| 实验层级 | 当前判定 | 原因 |
|---|---|---|
| PCAP 解析与传输覆盖 | 可以 | 全量解析通过，UDP 已出现 |
| 任务级/窗口级机制诊断 | 可以 | 文件和双视角结构足够 |
| RQ1 任务级基线 | 可以 | metadata 和 pair 语义已具备 |
| RQ1 正式 wrapper leave-out | 可以开始 | 先由脚本生成连接级派生表并按 wrapper 分层 |
| RQ2 capture-order 前缀研究 | 可以 | Pairs 成对完整，顺序标记为 capture-order |
| RQ2 真实在线延迟/到达顺序 | 不报告该项指标 | 数据没有 arrival timestamp |
| RQ3 PCAP/流级序贯指标 | 可以 | 流级字段由实验前处理生成 |
| RQ3 流级 FPR/部署结论 | 可以进入实验 | 按实际独立连接数和分组相关性计算区间 |
| 最终神经网络/停止算法定型 | 进入实验流程 | 先完成派生流表，再执行 RQ1 gate |

## 8. 正式实验执行步骤

### 实验前处理：生成连接级 manifest

任务级 provenance 已具备。下一步需要对每个 PCAP 解析 TCP/UDP/QUIC conversation，生成：

```text
capture_id, flow_id, pair_id, ts_first, ts_last, duration,
src_ip, src_port, dst_ip, dst_port, proto, packets,
bytes_c2s, bytes_s2c, endpoint_class, is_allowed_endpoint,
node_id, condition, file_role
```

对每个 PCAP 记录所有 TCP/UDP/QUIC 五元组及其方向、首末时间、包数、字节数、终止状态，并用 `NODE_MAP.csv` 的 allowed endpoint 确定：

- 哪个连接是目标外层连接；
- 哪些连接是 DNS、控制、辅助或并行资源连接；
- 是否存在 mux；
- 是否能将 pre/post 两端映射到同一逻辑任务和同一外层连接。

无法唯一映射的记录标记为 `task_only` 或 `ambiguous`，并纳入相应敏感性分析；这不阻止正式数据处理。

### 分组与划分

建议保留：

- D1：可唯一映射的 ToP/Pure 配对流；
- D2：配置/承载机制分析；
- D3：Pairs 的双视角和受损/截断回放；
- D4：未见 wrapper、网站、服务器或后期时间窗口的独立确认。

同一任务、session、pair 和所有 prefix 必须进入同一 split。当前 ToP 只有 1,340 个单元，若目标是固定 1% 或更低 FPR，应先按独立连接数和分组相关性重新计算确认集，而不是按 PCAP 数直接计算。

### 时间与顺序字段

数据中至少保留：

```text
capture_timestamp
arrival_timestamp（若没有则为空）
order_mode = capture_order_replay / arrival_order
```

在没有 `arrival_timestamp` 前，RQ2/RQ3 只能报告 capture-order replay。

## 9. 最终建议

当前不需要推翻既定研究方向。需要把论文的正式证据边界改成：

> 新数据可以直接用于正式实验。流级泛化指标在连接级派生表生成后计算，ToP/Pure 的 wrapper、domain、condition 和分组差异在结果中分层报告；没有 arrival timestamp 时只报告 capture-order replay，不报告真实到达顺序或到达延迟。

下一步直接进入正式实验：**调用现有脚本生成连接级 flow manifest，按既有 pair 语义和冻结分组规则建立 D1–D4，然后运行 RQ1 基线。**

## 10. 审计证据索引

- 远程数据：`das@192.168.34.15:/mnt/data/zcx/dataset_2610`
- 服务器说明：`DATA_COMPOSITION.md`、`PCAP_PROTOCOL_MAP.md`
- 完整采集元数据：`metadata/CAPTURE_METADATA.md`、`metadata/capture_index.csv`、`metadata/NODE_MAP.csv`
- 当前本地研究规格：[第三篇重抓前方法与评测基础设施规格](../../ideas/history/2026-10-30-third-paper-precapture-method-and-evaluation-specification.md)
- RQ1 关口规格：[第三篇 RQ1：单向条件判别证据学习规格](../../ideas/history/2026-10-27-third-paper-rq1-conditional-evidence-specification.md)
- 旧数据边界：[Paper#3 阶段启动记录](2026-10-27-third-paper-stage1-kickoff.md)

本报告只写入审计结论和必要统计，没有复制原始 PCAP，也没有修改远程数据。
