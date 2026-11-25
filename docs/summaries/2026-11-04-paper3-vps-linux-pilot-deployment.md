---
type: deployment-report
status: vps-wrapper-and-linux-pilot-complete
created: "2026-11-04"
updated: "2026-11-04"
title: "Paper#3 VPS wrapper、Linux 存储与多观测点 pilot 部署报告"
remote_linux: "das@192.168.34.15:/mnt/data/zcx/Tor_crawl"
remote_vps: "root@216.128.147.81"
---

# Paper#3 VPS wrapper、Linux 存储与多观测点 pilot 部署报告

## 已完成

- Linux 数据根目录：`/mnt/data/zcx/Tor_crawl`。
- Tor-Crawl 固定版本：`8908366cfc298763ed9ca388970da20d5864e00d`。
- VPS 已部署 sing-box 1.14.4，六个固定 wrapper 端口：
  - SS `10080`
  - Trojan `10081`
  - VLESS `10082`
  - VMess `10083`
  - AnyTLS `10084`
  - Hysteria2 `10085/UDP`
- Pure/ToP 使用同一 VPS endpoint；通过不同认证用户在任务侧区分条件。
- 正确 ToP 路径为：客户端 Tor OR 连接 → 本地 wrapper → VPS wrapper → Tor 入口中继 → Tor 网络。
- VPS 不运行第二个 Tor 客户端，避免 Tor-over-Tor；VPS 只做 wrapper 转发并抓取入口网卡流量。
- Linux 保存三类视角：客户端 outer、客户端 loopback pre、VPS ingress/outbound 混合验证流量。
- 所有正式 pilot pcap 都写入 Linux，VPS 没有保存任务 pcap。

## 协议联调

六个 wrapper 的 Pure 单站点联调全部成功。SS、Trojan、VLESS、VMess、AnyTLS 和 Hysteria2 的 ToP 单站点联调也成功，Tor bootstrap 通过，HTTP 任务成功。

## D1 小规模批次

已运行核心 SS/Trojan、50 个网站、ToP/Pure 交错批次：

| 项目 | 数量 |
|---|---:|
| 任务尝试 | 200 |
| 有效任务 | 138 |
| 无效任务 | 62 |
| 有效 client outer pcap | 138 |
| 有效 pre pcap | 138 |
| 有效 VPS 验证 pcap | 138 |

无效任务主要来自网站 HTTP 403/404/501、超时或 TLS 失败，未进入正式 pcap 目录，保留在 `quarantine/` 并记录失败原因。

有效任务按 wrapper/condition：

```text
SS     Pure 33 / ToP 35
Trojan Pure 37 / ToP 33
```

## 目录

```text
/mnt/data/zcx/Tor_crawl/
├── code/Tor-Crawl/                         # 固定仓库版本
│   └── docker/recapture/paper3_controlled_capture_pilot.py
├── code/controlled_capture_pilot.py        # 执行副本
├── configs/client/                         # 六种 wrapper 的 Pure/ToP 客户端配置
├── configs/tor/                            # 客户端 Tor 配置
├── data/recapture-v2/pilot/               # pilot 结果
└── data/recapture-v2/d1-aligned/          # SS/Trojan 50 网站批次
    ├── pcaps/client_outer/
    ├── pcaps/pre/
    ├── pcaps/vps_capture/
    ├── quarantine/
    └── metadata/capture_index.csv
```

## 当前限制

VPS 是 1 vCPU、约 1 GB 内存、25 GB SSD。本轮顺序 pilot 已完成，配置足够；正式扩大规模时保持低并发，并持续监控内存、CPU、磁盘和抓包丢失。VPS 只承担转发和短期连接处理，数据持续存放在 Linux。

当前已验证的是采集链路和数据保存方式，不应把 138 个 pilot 任务当作正式 RQ1 统计集。下一步应先检查 pilot 的端点、时间块、ToP/Pure 任务交错和连接生命周期，再按同一调度器扩展正式采集。
