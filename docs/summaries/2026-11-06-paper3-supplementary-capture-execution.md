---
type: capture-execution-record
created: "2026-11-06"
status: running-front-anchor
remote_root: /mnt/data/zcx/Tor_crawl/data/recapture-v3
---

# 补采执行记录

## 已启动

本轮依据 `docs/ideas/2026-11-06-paper3-supplementary-capture-guide.md` 执行，采集保持单并发。Linux 负责保存全部 PCAP，VPS 负责代理转发和通过 SSH 流式提供两处远程抓包。

截至 2026-11-06 16:17，北京时间，状态如下。

| 部分 | 已完成尝试 | 成功任务 | 保留有效 PCAP | 状态 |
|---|---:|---:|---:|---|
| 修正空闲会话计时后的六臂试采 | 30 | 30 | 120 | 初步验证通过 |
| C1 前置锚点 | 23 | 22 | 88 | 采集中，计划 80 次 |
| 长度迁移组的最终修正复测 | 0 | 0 | 0 | 前置锚点结束后执行五次 |
| C1 正式干预 | 0 | 0 | 0 | 等待最终干预验收 |

试采 PCAP、锚点 PCAP、正式干预 PCAP 分开统计。四处观测点对应一次成功任务的四份文件。正式干预的成功目标为 1,440 个预定任务槽，对应 5,760 份 PCAP。失败槽最多按原调度补试三轮，仍有缺口时记录 pending task IDs 并停止该阶段。阶段完成事件同时报告成功任务数、PCAP 文件数和尝试次数。

## 后台队列

Linux 服务 `paper3-v3-c1-anchor-before.service` 正在执行前置锚点。`paper3-v3-supplement-campaign.service` 验证前置锚点完成后按以下顺序执行。

1. `pilot-shift-controlled` 五次 Pure，用修正后的长度迁移方案做最终验收。
2. 根据原先其他五个臂的 25 次有效试采及此次五次复测，生成 `reports/c1_intervention_acceptance.json`。配置哈希和验收均通过后才能进入正式采集。
3. C1 正式干预，40 个 train 站点、六个干预臂、三轮、ToP/Pure 相邻且顺序随机。
4. 后置 SS/Trojan 锚点。
5. C2 新站点预检，以 SS 对每个候选站点执行 Pure 与 ToP，收集至少 500 个 Pure 成功站点并冻结通过清单。该阶段保存可达性元数据和日志。

当前已部署的后台队列止于 C2 预检。C2 W1 正式扩充、C3 新承载联调和 C4 常驻会话仍待后续执行。用户确认当前只有一台代理 VPS，先推进现有基础设施能完成的任务。W3–W5 依赖独立目标服务，暂缓。C2 W2 可使用新站点，后续在 W1 完成后实现。

## 干预实施

VPS 新增独立的 `paper3-sing-box-v3.service`，配置位于 `/etc/paper3/sing-box-v3.json`。现有六协议服务继续使用原配置。新监听端口如下。

| arm_id | VPS 端口 | 配置 |
|---|---:|---|
| anytls-pad-default | TCP 10110 | 内置默认 padding 数组 |
| anytls-pad-off | TCP 10111 | `stop=0` |
| anytls-pad-shift | TCP 10112 | 保留 `stop=8` 和 write 1 的 100–400，只迁移原 400–1000 范围 |
| hy2-base | UDP 10113 | 无混淆，未设置带宽，BBR |
| hy2-salamander | UDP 10114 | salamander，BBR |
| hy2-cc-alt | UDP 10115 | 无混淆，10 Mbps Brutal，启用 Brutal 调试记录 |

Hysteria2 原配置没有 `up_mbps`、`down_mbps`，其配置语义对应 BBR。Brutal 试采日志已经出现 `[brutal]` 信息。混淆臂的外层采用双向 UDP 负载、实际 HTTP 成功、跨点相同 UDP 载荷和服务端转发日志联合验证，其 `observable_family` 从 PCAP 记录为 UDP opaque。未混淆臂观察到 QUIC 长头。

AnyTLS 所用实现会把小于等于 5 秒的空闲清理间隔和超时重置为 30 秒。初轮试采因此发现预热连接未关闭。已将两项都设为 6 秒，等待 14 秒后检查 socket 状态，再建立目标连接。修正后 30 次试采全部通过。预热连接使用 `connection_role=warmup`，提取模型输入时排除。

初版迁移组还迁移了 write 1 的 100–400 范围。该范围现已恢复，以符合指南只迁移 400–1000 的定义。前一版迁移组五次试采保留为诊断，最终正式验收需要另做五次修正后的试采。变更记录位于 `reports/padding_shift_protocol_correction.json`。

TLS 记录统计同时读取 `tls.record.content_type` 和 TLS 1.3 的 `tls.record.opaque_type`。配置中的长度指 TLS plaintext write，PCAP 中的 ciphertext record 需要计入加密开销。验收报告保存每个新目标连接前八个记录长度和客户端更新 padding 的日志证据。

## 数据与分区

```text
/mnt/data/zcx/Tor_crawl/data/recapture-v3/
├── registry/
│   ├── existing_site_partition.json
│   ├── site_partition_v3.json
│   ├── c1_sites.json
│   ├── arm_registry_v3.json
│   ├── server_registry_v3.json
│   ├── client_templates/
│   └── site_sources/
├── c1-intervention/
│   ├── pilot/                     # 初次计时参数试采与失败日志
│   ├── pilot-session-expiry/      # 30 次六臂试采
│   ├── pilot-shift-controlled/    # 排队中的五次修正复测
│   └── formal/                    # 最终验收后启动
├── anchors/
│   ├── c1-before/
│   └── c1-after/
├── c2-pure-expansion/prescreen/
├── c3-carrier-family/
├── c4-steady-session/
└── reports/
```

现存分区文件实际含 94 个 train、30 个 calibration、30 个 confirmation。C1 从 train 中选取 40 个在 AnyTLS/Hysteria2 两种标签均有历史成功记录的站点。该清单由 seed 42 冻结，锚点使用其中 20 站。

新候选来自 Tranco 2026-11-05 列表 `K9YYW`。按 Public Suffix List 处理可注册域名，排除原来前 200 个网站的可注册域名后取 2,000 个候选。预检前由 seed 42 冻结分区，开发站点 1,400 个，S1 站点 600 个。`site_partition_v3.json` SHA-256 为 `13604752785682f993a3a9cfd849a271dffce510adb55a348c0d3d5226097c86`。

确认集仅执行必要的可达性采集质检。模型评分与方法选择阶段继续封存 S0/S1。

失败任务仅保留元数据、结果和诊断日志，临时 PCAP 丢弃并记录事件。当前锚点失败任务的 PCAP 为零。物理网卡采集卸载关闭和恢复仍由各阶段记录。新方向检查以 Linux 客户端 `192.168.34.15` 为本地端点，逐连接检查首个主动 SYN 为 up，首个客户端 UDP 数据报为 up。

## 已验证与待验证

远程七项回归检查已通过，覆盖客户端主动 SYN 方向、反向发起拒绝、UDP 方向、未知端点拒绝、预热后必须出现新连接、TLS 1.3 opaque record 提取和可见 TLS 族判定。

首次六臂试采的实际包证据已通过。最后的长度迁移方案修正仍等待复测，正式 C1 暂未开始。队列将在复测失败、配置变化、连续三次采集/传输失败或剩余空间低于 50 GiB 时停止并记录原因。

后续科研判定仍需冻结检查点评分、前后锚点对比和活动漂移检验。当前报告描述采集执行情况。

## 实现来源

本地采集实现位于 `code-results/code/data-processing/`，远程执行副本位于 `/mnt/data/zcx/Tor_crawl/code/`。入口为 `paper3_supplement_campaign.py`。运行日志位于 `/mnt/data/zcx/Tor_crawl/logs/v3-supplement-campaign.log`，阶段事件位于 `recapture-v3/reports/campaign_events.jsonl`。

配置语义参考官方文档及实现。

- [AnyTLS padding 与会话协议](https://github.com/anytls/anytls-go/blob/main/docs/protocol.md)
- [AnyTLS 空闲会话计时实现](https://raw.githubusercontent.com/anytls/sing-anytls/main/session/client.go)
- [Hysteria2 拥塞控制与混淆配置](https://sing-box.sagernet.org/configuration/outbound/hysteria2/)
