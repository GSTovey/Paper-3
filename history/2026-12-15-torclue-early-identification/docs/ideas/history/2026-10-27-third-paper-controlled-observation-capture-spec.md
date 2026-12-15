---
type: research-design
status: controlled-capture-specification
created: "2026-10-27"
updated: "2026-10-27"
title: "第三篇受控观测与目标流 provenance 规格"
scope: "ToP/Pure paired capture with client-side and outer-tunnel observation"
---

# 第三篇受控观测与目标流 provenance 规格

## 1. 目的

当前 Vast 可以支持条件性机制诊断，但不能独立确认目标流语义，也不能观察远端 Hysteria2 QUIC/UDP。若后续主张需要真实外层承载或独立 flow 真值，使用本规格进行受控补充采集。

该采集只新增验证数据，不覆盖或替代现有 Vast 结果。

## 2. 每次采集必须保存的对象

### 任务层

- `pair_id`：同一网站、脚本、客户端和采集条件下的 ToP/Pure 配对；
- `wrapper`、版本和配置哈希；
- 网站、请求脚本、客户端版本、采集批次和 session ID；
- ToP/Pure 标签来源和访问成功记录；
- PCAP 哈希、采集起止时间和主机信息。

### 连接层

- 客户端本地代理入口的 TCP/UDP tuple；
- 代理服务器或隧道出口的外层 TCP/UDP tuple；
- 每条 tuple 对应的 `tcp.stream` 或 UDP stream；
- 连接日志、进程/容器映射和目标代理 endpoint；
- 辅助流、DNS、直连、失败握手和控制流的分类原因；
- 目标流置信状态。

### 事件层

- frame index、capture timestamp、arrival timestamp（若可得）；
- 方向、帧长度、payload 长度、TCP/UDP stream；
- 重传、重复、乱序、丢包和流终止状态；
- 采集位置标记：`client_proxy_entry`、`proxy_outer` 或 `tunnel_exit`。

## 3. 目标流验收条件

一条流只有同时满足以下条件，才能标记为 `valid_flow`：

1. tuple/stream 可由连接日志或配置映射唯一确定；
2. ToP/Pure 标签不依赖最长流、最大流量或模型分数；
3. 辅助流有排除或保留理由；
4. ToP/Pure pair 及其事件继承同一 split group；
5. session、capture 和 campaign 不跨训练、校准和测试；
6. 客户端入口和外层隧道的观察位置分别记录；
7. 没有 arrival timestamp 时，明确标记为 capture-order replay。

## 4. 最小规模和实验用途

第一轮只需要覆盖：

- Trojan、Hysteria2 和一个表现稳定的 wrapper；
- ToP/Pure 各自同一网站和同一脚本条件；
- 每个 wrapper 至少两个独立采集批次；
- 每个 pair 保存客户端入口和外层隧道两种观察位置。

该数据只用于验证三件事：

1. 当前客户端入口流是否能代表目标外层承载；
2. Trojan 候选流不平衡是否来自辅助流混入；
3. 观察位置改变后，单向证据、阈值迁移和时间轨迹是否保持同一机制。

## 5. 当前状态

现有远程数据中没有发现连接日志、逐采集 config 映射或真实 arrival-order 记录。远程主机存在 Docker 和若干代理/Tor 容器，但没有发现可直接复用的 Trojan/Hysteria2 双侧采集脚本、成对任务驱动器或 per-capture provenance 输出。因此本文件是受控补充采集规格，不代表补充采集已经执行；下一步需要先确认代理配置、客户端任务驱动器和服务器侧观测权限。
