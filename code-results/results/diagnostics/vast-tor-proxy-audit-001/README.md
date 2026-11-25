# Vast Tor/ToP 初步审计

## 数据规模

Vast 原始 PCAP 树共包含 874,590 个 PCAP/PCAPNG/CAP 文件，约 408.8 GB。与第三篇最相关的 `Tor_proxy_family` 有 278,173 个文件：

- `Tor_over_Proxy`：69,950 个；
- `Pure_Proxy`：70,000 个；
- `Traffic_Pairs`：138,223 个。

七个 wrapper 为 anytls、hysteria2、mieru、Shadowsocks、Trojan、VLESS 和 VMess，每个 wrapper 有约 1,000 个网站目录。

## 路径级配对结果

按 wrapper、网站目录和 PCAP 编号对 `Tor_over_Proxy` 与 `Pure_Proxy` 做路径匹配：

| wrapper | ToP | Pure Proxy | 交集 | Pure-only |
|---|---:|---:|---:|---:|
| anytls | 10,000 | 10,000 | 10,000 | 0 |
| hysteria2 | 9,991 | 10,000 | 9,991 | 9 |
| mieru | 10,000 | 10,000 | 10,000 | 0 |
| ss | 9,990 | 10,000 | 9,990 | 10 |
| trojan | 9,971 | 10,000 | 9,971 | 29 |
| vless | 10,000 | 10,000 | 10,000 | 0 |
| vmess | 9,998 | 10,000 | 9,998 | 2 |

ToP 没有出现 ToP-only 路径。按这个路径键，共有 69,950 个 ToP/Pure Proxy 配对候选，覆盖 7 个 wrapper 和 7,000 个 wrapper-site 组合。它们已经导出为 `path-candidates-001/path_candidates.csv`，状态固定为 `path_candidate`，还不是有效流级配对。

## Traffic_Pairs

`Traffic_Pairs` 使用同一 wrapper、网站目录和编号的 `_pre.pcap` / `_post.pcap` 命名：

- anytls：9,982 对完整 pair；
- hysteria2：10,000 对；
- mieru：10,000 对；
- ss：10,000 对；
- trojan：9,290 对，另有 4 个 pre-only、250 个 post-only；
- vless：10,000 对；
- vmess：9,706 对，另有 10 个 pre-only、3 个 post-only。

该结构适合做配对审计。已有项目记录确认 `pre` 是代理处理前的纯 Tor、`post` 是代理处理后的 Tor-over-Proxy；两者均属于 Tor 正类，不是 Pure Proxy 负类。不能把它们直接当作 ToP/Pure Proxy 配对标签。

## 已有流级特征资源

Vast 的 `Vast_World_Traffic_Feature_Set/Tor-over-Proxy/` 已有 per-PCAP CSV 和 `merged.csv`，包含 `source_pcap`、`flow_id`、方向/时间统计和流级特征。现有聚合 inventory 中的 ToP 流行数为：

- raw Tor-over-Proxy：21,378；
- Tor-over-Shadowsocks：5,975；
- Tor-over-Trojan：5,305；
- Tor-over-VMess：6,224。

同时有 normal 193,474 条流作为普通背景。该特征集的标签继承自数据集/PCAP 类别，仍需做每个 PCAP 的流级标签纯度审计，不能直接把源级标签当成每条流的真值。

## 初步判断

Vast 比当前 617-flow NestTor 确认集更适合构建第三篇的配对资源：

1. ToP 与 Pure Proxy 有明确的目录语义；
2. wrapper、网站和编号可以形成大规模路径级配对；
3. ToP 侧已有流级特征和 per-PCAP 输出；
4. 原始 PCAP 仍可读取，能够重新抽取包级事件。

当前最小缺口是 Pure Proxy 侧的同流程特征抽取，以及每个 PCAP 内的流级标签纯度确认。完成这两步后，才能把 Vast 配对候选转成第三篇的单流训练、校准和测试 manifest。

## 小样本标签纯度审计

从每个 wrapper 的前 5 个网站、每个网站前 2 个 PCAP 抽取 ToP/Pure Proxy 样本，共 140 个 PCAP。结果是：

- 14 个 wrapper/类别组合全部为多 tuple PCAP，单 tuple 数量为 0/140；
- ToP 的 tuple 中位数为 4–98，Pure Proxy 的 tuple 中位数为 2–4；
- 每个样本仍有 payload event，但 PCAP 目录标签不能直接复制给其中每一条流。

这说明 Vast 的路径级配对非常完整，但“PCAP 类别标签 → 单条目标流标签”仍是必须解决的映射问题。现有 Feature Set 的 `merged.csv` 提供了 `source_pcap`、`flow_id` 和流级特征，然而其 `label` 继承自数据集/PCAP 类别，暂时不能当作每条流的独立真值。

Feature Set 目录下已经有 `manifest.tsv`、`_per_pcap/*.csv` 和 `merged.csv` 的完整链路，覆盖 `tor`、`tor_shadowsocks`、`tor_trojan`、`tor_vmess` 和 `normal`。当前没有发现对应的 `Pure_Proxy` Feature Set 输出，因此 Pure Proxy 需要使用同一套 Darkflow/特征提取链路重新生成。Vast 聚合 inventory 的说明也明确把部分正负标签定义在 bag 层，不能直接替代目标流标签。

路径候选 manifest：`path-candidates-001/path_candidates.csv`。该文件只记录同 wrapper、site 和 basename 的路径匹配，所有行都标记为 `path_candidate`，不包含未经验证的流级标签。

## 端点与事件顺序抽样复核

为检查“一个 PCAP 中的多条 TCP 流是否都属于同一代理观测”，在七个 wrapper 上分别选取第一个、中间和最后一个网站目录，并在每个目录取前三个 PCAP；对 `Tor_over_Proxy` 和 `Pure_Proxy` 各执行一次，共 126 个 PCAP。复核使用 `capinfos` 和 TShark 的 TCP conversation 表，结果保存在 `purity-sample-001/endpoint_sample_rows.csv`、`endpoint_sample_summary.json` 和原始抽样输出 `vast_proxy_endpoint_sample.json`。

- 126/126 个抽样 PCAP 的时间戳顺序为严格递增，且均包含 TCP conversation；这支持构造离线事件回放输入，但尚不等于真实网络到达顺序。
- 118/126 个 PCAP 的所有 TCP conversation 只指向一个非客户端远端 endpoint；其余 8 个只出现在 ToP/SS 抽样中，远端是同一端口的两个服务 IP（`209.248.42.194/195:10710`），不能静默合并为一个 endpoint。
- TCP conversation 数量并不固定。Pure Proxy 抽样从 1 到 5 不等，ToP 抽样在 Trojan 中可达到 87，说明“一个路径候选 = 一条目标流”不成立；更可行的候选规则是逐条抽取 conversation，再由端点/采集依据决定是否保留。

这组结果只证明一个可检验的候选映射方向：在同一 PCAP 内，若所有 conversation 都共享受控的代理远端，逐 conversation 建立事件序列可能比把整份 PCAP 当成单流更合理。它还没有证明目录标签可以传递到每条 conversation，也没有提供源生成日志或代理配置作为独立标签依据。因此这些行仍标记为 `candidate_observable_endpoint_only`，不能计入有效流级配对。

## 当前验收状态

Vast 已经通过“资源规模和路径配对候选”检查，并在抽样中通过“PCAP 可读、时间顺序可重放”的检查；尚未通过“目标 conversation 选择规则有独立来源依据”和“每条目标流标签纯度已验证”两道验收。当前不能把 69,950 个路径候选、21,378 等既有特征流数或任意 PCAP 内 TCP 流数写成可信的 ToP/Pure 单流样本数。

下一步只做一件事：寻找或恢复采集端的代理 endpoint/config、连接日志或流 manifest，并用它验证上述逐 conversation 候选规则。若不存在这类记录，则需要把“同一受控代理 endpoint 下的所有 conversation”明确写成可审计但仍带假设的标签规则，再用独立 PCAP 抽样评估其错误和 unknown 比例；在此之前不生成训练、校准或测试 manifest。

## V5 现有 manifest 的补充证据

远程 V5 `candidate_pcap_manifest.parquet` 已经覆盖 `Tor_proxy_family` 的 278,173 个 PCAP，并将 69,950 个 ToP 和 70,000 个 Pure Proxy 记录为 `campaign_anchored`。它还保证 69,950 个共同路径键的 ToP/Pure 配对具有相同 `split_group` 与 `split`，因此可以作为后续划分审计的基础。

但 V5 的 `protocol.py` 明确将这类记录的 `label_scope` 保持在 campaign/PCAP 层，`content_evidence_verified` 默认未验证；它没有把 PCAP 类别标签提升为独立 TCP flow 真值。该证据支持“已有划分协议可复用”，同时确认“逐流标签纯度”仍是当前阻塞项。详细记录见 `v5-pcap-manifest-audit-001/`。

V5 预注册协议还明确写出：目录和 capture 标签是 presence metadata，不是 flow labels；`campaign_anchored` 只表示受控 capture 在 bag 层建立了 Tor presence，辅助流不能强制继承 Tor 标签。这个定义与本审计的多 conversation 观察一致，因此不能把 V5 的 campaign 标签升级成第三篇的逐 TCP flow 真值。

## 逐 TCP conversation 候选清单

对上述 126 个抽样 PCAP 又逐条抽取了 TCP conversation，共 492 条候选流：ToP 402 条、Pure Proxy 90 条。每条记录都保留 TCP stream、五元组、包数、payload 包数、首末抓包时间、远端 endpoint、抓包顺序标记和来源 PCAP；所有 `flow_label` 均保持 `unknown`，`source_mapping_evidence` 仅为目录语义。130/492 条没有 payload packet，只能保留为审计候选，不能直接进入早期行为证据集。

该清单证明逐 flow 事件可以机械重建，但不证明逐 flow 标签。结果与脚本保存在 `flow-candidate-sample-003/` 和 `code/data-processing/build_vast_flow_candidate_manifest.py`。

## 全量 TCP endpoint 复核

随后对全部 139,950 个 ToP/Pure Proxy PCAP 运行了 TShark endpoint 审计。139,949 个 PCAP 成功解析，1 个 Pure Proxy PCAP 损坏；共发现 715,246 条 TCP stream。45 个 PCAP 没有可识别的非客户端 endpoint，4,760 个 PCAP 含多个非客户端 endpoint，11,121 个 PCAP 含至少一条无 payload stream，共 131,037 条无 payload stream。

这一步把抽样观察扩展到了全量 PCAP，并确认“所有 TCP stream 都可以直接继承目录标签”不成立。全量运行的异常表与 provenance 保存在 `full-endpoint-audit-002/`；异常行包括损坏 PCAP、无远端 endpoint、多远端 endpoint 和无 payload stream。

对 4,760 个多远端 PCAP 的端口级复核进一步显示：部分 SS 样本只是同端口的多个代理后端，但 ToP/Trojan 和 ToP/VMess 样本同时包含代理 endpoint 与 HTTPS、Tor-relay-like 或其他公网 endpoint。它们不能用“共享一个代理 endpoint”这一通用规则直接归为同一目标流。

在 49,855 个唯一共同 IP:port 的 pair 上，已经生成 637,930 条逐 TCP stream 候选。它们仍全部标记为 `unknown`，因此是候选层，不是验收后的单流数据集。

在研究者确认“成功访问 PCAP 包含全部客户端流量，连接到配置代理 endpoint 的每条 TCP stream 都是目标流候选”之后，已另行生成 `flow-manifest-user-confirmed-scope-001/`。该 manifest 将候选流标为 ToP/Pure Proxy，但状态明确是条件性 operational-scope label，不是独立连接日志真值；同时配套了 27,768,595 条 capture-order packet events。
