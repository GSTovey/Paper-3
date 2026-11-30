---
type: execution-guide
status: standalone-handoff-required-inputs
created: "2026-10-28"
updated: "2026-10-28"
title: "Paper#3 正式 ToP/Pure 流量采集执行指南"
scope: "Tor-Crawl-based controlled paired capture for RQ1/RQ2/RQ3"
standalone_execution: true
source_repository: "https://github.com/GSTovey/Tor-Crawl"
source_commit_audited: "98103148c811f948b4bf1a4a01a12586e4185927"
---

# Paper#3 正式 ToP/Pure 流量采集执行指南

## 0. 给采集 agent 的一句话任务

在固定的应用任务、代理 wrapper、配置、服务器、客户端和采集窗口下，随机交错采集 ToP 与 Pure Proxy 的配对外层流量；同时保存客户端代理入口、客户端物理出口和远端代理入口的可核验记录，并为每一次尝试、每一条连接和每一个事件生成可追溯 provenance。正式数据不是“尽可能多的 PCAP”，而是一个可以按任务、会话、wrapper、网站、服务器、客户端和时间冻结划分的数据集。

本指南是执行规格。采集 agent 不得根据中途模型结果改变标签定义、抽样规则、测试集组成或采集位置。

## 0.1 独立执行结论和边界

这份文档现在按“另一台完全没有 Paper#3 记忆，但已经有原始 Tor-Crawl 仓库和节点信息的主机”编写。执行者只需要拿到以下四项：

1. 本指南文件；
2. 主机上现有的 Tor-Crawl 仓库和节点配置；
3. 填好的第 0.2 节输入表和第 0.3 节运行目录；
4. 已授权的代理服务器/客户端/远端观察权限。

如果第 0.2 节任一必填项为空，执行者只能做代码和环境联调，必须停止在正式采集前。不能用公开节点、旧会话、默认配置或执行者自己的记忆补齐缺项。主机已有的节点信息可以填入输入表，但必须经过第 0.4 节的自动盘点和哈希记录。

“抓到目标流量”分为两个级别：

- **外层捕获成功**：客户端物理出口 PCAP 中出现与已登记代理 endpoint 相符的 TCP/UDP/QUIC 事件；
- **连接级目标流真值成功**：除上述条件外，还能用连接日志、tuple/stream 和任务映射唯一证明某条外层连接承载了本次 ToP/Pure 任务。

只有第二级才能进入 `valid_flow`。如果没有远端代理入口日志或等价的连接映射证据，指南仍能独立完成外层 PCAP 抓取，但只能输出 `task_only` 或 `ambiguous`，不能把每条流写成目标流真值。这是观测能力限制，不是可以靠模型或后处理补上的步骤。

## 0.2 执行者必须填写的输入表

以下内容必须随指南一起交给另一台主机。表中不得出现明文密码、私钥或订阅 token；凭据通过主机安全注入，manifest 只保存 `credential_id` 和哈希。

```yaml
project:
  dataset_id: "Paper3-Dataset-v1"
  manifest_version: "1.0.0"
  tor_crawl_commit: "98103148c811f948b4bf1a4a01a12586e4185927"
  operator_timezone: "Asia/Shanghai"
  capture_timezone: "UTC"

client:
  client_id: "REQUIRED"
  host_os: "REQUIRED"
  physical_egress_interface: "REQUIRED"
  local_proxy_entry_interface: "REQUIRED"
  docker_version: "REQUIRED"
  tor_version: "REQUIRED"
  xray_version: "REQUIRED"
  clash_or_mihomo_version: "REQUIRED_IF_USED"
  capture_image_sha256: "REQUIRED"
  time_sync_method: "REQUIRED"
  time_sync_status: "REQUIRED"

servers:
  - server_id: "REQUIRED-S1"
    network_environment: "REQUIRED"
    proxy_endpoint: "REQUIRED"
    proxy_endpoint_port: "REQUIRED"
    enabled_wrappers: ["REQUIRED"]
    remote_capture_available: true
    remote_log_path_or_api: "REQUIRED"
  - server_id: "REQUIRED-S2"
    network_environment: "REQUIRED"
    proxy_endpoint: "REQUIRED"
    proxy_endpoint_port: "REQUIRED"
    enabled_wrappers: ["REQUIRED"]
    remote_capture_available: true
    remote_log_path_or_api: "REQUIRED"

wrappers:
  - wrapper_id: "ss_base"
    wrapper: "Shadowsocks"
    transport: "tcp"
    config_file: "REQUIRED"
    config_sha256: "REQUIRED"
    server_ids: ["REQUIRED-S1", "REQUIRED-S2"]
    credential_id: "REQUIRED"
  - wrapper_id: "trojan_base"
    wrapper: "Trojan"
    transport: "tcp"
    config_file: "REQUIRED"
    config_sha256: "REQUIRED"
    server_ids: ["REQUIRED-S1", "REQUIRED-S2"]
    credential_id: "REQUIRED"
  - wrapper_id: "vmess_base"
    wrapper: "VMess"
    transport: "REQUIRED"
    config_file: "REQUIRED"
    config_sha256: "REQUIRED"
    server_ids: ["REQUIRED-S1", "REQUIRED-S2"]
    credential_id: "REQUIRED"
  - wrapper_id: "vless_base"
    wrapper: "VLESS"
    transport: "REQUIRED"
    config_file: "REQUIRED"
    config_sha256: "REQUIRED"
    server_ids: ["REQUIRED-S1", "REQUIRED-S2"]
    credential_id: "REQUIRED"
  - wrapper_id: "anytls_base"
    wrapper: "AnyTLS"
    transport: "REQUIRED"
    config_file: "REQUIRED"
    config_sha256: "REQUIRED"
    server_ids: ["REQUIRED-S1", "REQUIRED-S2"]
    credential_id: "REQUIRED"
  - wrapper_id: "hysteria2_base"
    wrapper: "Hysteria2"
    transport: "quic_udp"
    config_file: "REQUIRED"
    config_sha256: "REQUIRED"
    server_ids: ["REQUIRED-S1", "REQUIRED-S2"]
    credential_id: "REQUIRED"
  - wrapper_id: "mieru_base"
    wrapper: "Mieru"
    transport: "REQUIRED"
    config_file: "REQUIRED"
    config_sha256: "REQUIRED"
    server_ids: ["REQUIRED-S1", "REQUIRED-S2"]
    credential_id: "REQUIRED"

tasks:
  site_list_file: "REQUIRED"
  site_list_sha256: "REQUIRED"
  controlled_task_bundle: "REQUIRED"
  controlled_task_bundle_sha256: "REQUIRED"
  task_driver_command: "REQUIRED"
  allowed_status_codes: [200, 204, 206, 301, 302]
  request_timeout_seconds: 30
  tcpdump_tail_seconds: 2

capture:
  output_root: "REQUIRED"
  remote_archive_root: "REQUIRED"
  outer_bpf: "tcp or udp"
  full_snaplen: true
  retain_failed_and_tiny_pcaps: true
  pilot_task_count: 5
  production_windows: 4
  random_seed: "REQUIRED"

observation:
  client_outer_capture: true
  client_proxy_entry_capture: true
  remote_outer_capture: true
  remote_mapping_method: "REQUIRED"

upload:
  destination: "REQUIRED"
  transfer_method: "REQUIRED"
  checksum_algorithm: "sha256"
```

`REQUIRED` 不是示例值。正式执行前必须全部替换，并把最终输入表保存为 `collection_manifest.yaml`，再计算其哈希。主机已有的原始配置文件可直接作为 `config_file`，不需要复制到新目录，但必须记录实际路径、哈希和脱敏节点清单。没有至少一个可核验的外层 endpoint，不得宣称抓到了目标外层流；没有两个独立网络环境时，可以完成单服务器采集或联调，但必须在报告中明确这是受限版本，不能称为完整跨环境 D1。

## 0.3 独立执行目录和固定文件

另一台主机上先建立以下目录；目录名可改，但层级和文件职责不能省略：

```text
/opt/paper3-capture/
├── Tor-Crawl/                         # 固定 commit 的代码
├── inputs/
│   ├── collection_manifest.yaml        # 第 0.2 节填写后的输入
│   ├── collection_plan.csv             # 冻结后生成
│   ├── sites.csv                       # 固定网站/任务清单
│   ├── controlled_tasks/               # 受控任务脚本和资源
│   └── proxy-configs/                  # 不入 Git 的脱敏配置副本
├── run/
│   ├── logs/
│   ├── attempts/
│   ├── failed/
│   └── quarantine/
└── archive/
    ├── raw-pcap/
    └── manifests/
```

原始 PCAP 可以直接写入远程挂载盘，但必须保持 `capture_id` 路径稳定。不要把原始 PCAP 放进 Paper#3 本地工作区，也不要把凭据写进仓库、Docker 镜像或日志。

## 0.4 主机已有原始仓库和节点信息时的独立盘点

执行者不需要重新 clone、覆盖或迁移现有仓库。先在该主机上完成以下盘点，并把输出保存到 `run/logs/host_inventory.txt`；任何命令输出不得包含密码、UUID、私钥、订阅 URL 或完整节点 URI。

```bash
cd /path/to/existing/Tor-Crawl
git rev-parse HEAD
git status --short
find docker/configs -maxdepth 2 -type f -print | sort
sha256sum docker/configs/*.json docker/configs/*.yaml docker/configs/torrc* 2>/dev/null
rg -l 'YOUR_|PLACEHOLDER|REPLACE_ME' docker/configs || true
```

盘点规则：

1. `git rev-parse HEAD`、未提交文件列表、运行主机、Docker/Xray/Clash/Tor 版本写入 `environment_snapshot.json`；
2. 每个实际使用的配置文件写入 `config_file` 和 `config_sha256`；配置文件可以继续留在原仓库原路径；
3. 从节点配置生成 `node_inventory.json`，每行只保留 `node_id`、`wrapper`、`transport`、脱敏 `server_id`、端口、SNI/路径哈希和配置哈希；
4. 发现 `YOUR_*`、占位符、空 endpoint 或配置文件与服务名不一致时，停止该 wrapper，不得让脚本自动回退到另一个协议配置；
5. 正式采集固定 `FETCH_NODES=0`。不要调用 `fetch_nodes.py`，不要在采集中途更新订阅或自动换节点；
6. 如果一个配置包含多个节点，节点轮换必须由冻结计划显式指定，并把实际使用的 `node_id` 写入每次 attempt；
7. 如果配置只是 SOCKS 转发到 `host.docker.internal` 或 Clash，而没有可核验的实际 outbound，节点名称不能作为协议证据。必须用实际外层 endpoint、Clash/Xray 运行配置和 PCAP 的 TCP/UDP/QUIC 结果共同确认。
8. 检查 Dockerfile 是否仍使用 `XRAY_VERSION=latest` 或 Clash/Mihomo 的 latest 下载；正式构建前必须固定具体版本和镜像/二进制哈希，并把它们写入 `environment_snapshot.json`。浮动版本不能作为正式数据环境。

盘点结束后，执行者可以直接使用原仓库和现有节点配置继续第 11 节联调；不需要任何 Paper#3 历史文件或隐藏上下文。

## 0.5 不依赖历史记忆的核验顺序

执行者按下面顺序核验，不需要读取 Paper#3 其他文件：

```bash
# 1. 在 Tor-Crawl 仓库根目录检查 Compose 是否能展开
docker compose -f docker/docker-compose.yml config > /opt/paper3-capture/run/logs/compose.rendered.yml

# 2. 构建固定代码和镜像；不要自动拉取新节点
docker compose -f docker/docker-compose.yml build

# 3. 检查输入 manifest 和计划文件存在且哈希已记录
sha256sum /opt/paper3-capture/inputs/collection_manifest.yaml
sha256sum /opt/paper3-capture/inputs/collection_plan.csv

# 4. 联调后检查一个客户端物理出口 PCAP
tcpdump -nn -r /path/to/client_outer_egress.pcap 'tcp or udp' -c 20
tcpdump -nn -r /path/to/client_outer_egress.pcap 'host <registered-endpoint-ip>' -c 1

# 5. 对预期为 UDP/QUIC 的 wrapper 单独检查 UDP 事件
tcpdump -nn -r /path/to/client_outer_egress.pcap 'udp and host <registered-endpoint-ip>' -c 1

# 6. 校验已保存文件
sha256sum -c /path/to/pcap_hash_manifest.sha256
```

如果第 4 步没有任何外层事件，第 5 步对 UDP wrapper 没有 UDP 事件，或事件的 endpoint 不在 `node_inventory.json` 中，联调失败。HTTP 成功、容器日志显示“Tor ready”或目录里有 PCAP 文件都不能替代外层 endpoint 验证。

联调通过后再执行冻结计划。每个正式窗口都重复第 4–6 步的自动审计；不要等全部任务结束后才检查。

## 0.6 上传前后的独立校验

上传对象必须包含原始 PCAP、失败/隔离样本、manifest、计划、attempt/task/connection 索引、事件 schema、环境快照、窗口质量报告、shortcut audit 和哈希清单。不能只上传“成功 PCAP”。

上传前，在 `archive/manifests/` 生成完整哈希清单；上传时使用不会改写文件内容的校验传输，例如：

```bash
rsync -av --checksum --partial --append-verify \
  /opt/paper3-capture/archive/ \
  <user>@<server>:<remote_archive_root>/
```

上传完成后，在服务器端重新生成哈希并与本地清单逐项比对。服务器端路径、完成时间、远端哈希和传输日志写入 `upload_receipt.json`。本地和服务器端都不得删除原始或失败样本来节省空间；如需清理，另行取得用户授权。

## 1. 先固定研究对象和标签

### 1.1 主要任务

主要二分类任务为：

- `top`：应用任务经 Tor，再经外层代理 wrapper；
- `pure`：同一个应用任务经同一 wrapper，但不经过 Tor。

两类必须使用同一应用客户端、同一任务脚本、同一目标、同一代理配置档案、同一远端服务器和相同的采集条件。ToP 与 Pure 的差别只应是是否经过 Tor；不能用 Tor Browser 对普通浏览器，也不能用不同本地代理入口代替这一对照。

### 1.2 观察对象

Paper#3 的主输入是客户端物理出口至远端代理服务器之间的外层加密连接。模型推理默认只使用预先允许的单向外层事件，例如：

```text
(capture_timestamp, direction, wire_length, payload_length, transport_state)
```

客户端本地代理入口和远端代理入口用于核验、映射和信息充分参考，不得在主单向实验中泄漏给模型。不得把本地 mixed 端口之前的明文或内层应用流量称为外层观察。

### 1.3 标签分层

必须分开保存以下字段：

- `task_condition`：本次任务是 `top` 还是 `pure`；
- `wrapper`：Shadowsocks、Trojan、VMess、VLESS、AnyTLS、Hysteria2 或 Mieru；
- `transport`：TCP、UDP 或 QUIC；
- `config_profile`：具体传输、安全、padding、mux 和连接管理配置；
- `flow_role`：`target`、`auxiliary`、`control`、`unknown`；
- `flow_label_status`：`valid_flow`、`task_only`、`ambiguous` 或 `invalid`。

任务标签不能自动升级为每一条外层流的真值。一条连接只有在连接 tuple、进程/容器映射、代理 endpoint 和任务日志能够唯一对应时，才能标记为 `valid_flow`。不能用“最长流”“最大流量”或模型分数挑出目标流。

## 2. 对 Tor-Crawl 当前版本的结论

审计仓库 `GSTovey/Tor-Crawl` 的提交 `98103148c811f948b4bf1a4a01a12586e4185927` 后，得到以下结论。

### 2.1 可以复用的部分

- Docker 镜像已经包含 Tor、Xray、tcpdump 和 Python 爬虫；
- `crawl_pcap.py`、`crawl_pcap_pure.py` 和 `crawl_pcap_pairs.py` 已有 ToP、Pure 和双观察点抓包的基本骨架；
- `top1000.txt` 可作为真实网站候选池；
- `entrypoint.sh` 能检查 Xray/Tor 启动并记录基础容器日志；
- `output/<protocol>/<domain>/<NNN>.pcap` 的目录结构可作为临时调试输出。

### 2.2 不能直接用于正式采集的部分

1. `crawl_pcap.py`、`crawl_pcap_pure.py` 和 `crawl_pcap_nontor.py` 的 tcpdump 过滤器是 `tcp`，不能覆盖 Hysteria2 或 Mieru 的 UDP/QUIC 外层事件。
2. 当前脚本只按站点顺序循环，并在一个容器内连续采同一类标签；它没有 ToP/Pure 随机交错、AB/BA 顺序平衡、跨窗口调度或固定 pair 记录。
3. 当前输出只有按协议、域名和序号命名的 PCAP，没有 `campaign`、`window`、`pair_id`、`task_id`、`session_id`、`capture_point`、配置哈希、失败原因和连接映射索引。
4. 当前脚本把已有文件数量当成 resume 依据，并会删除旧目标文件和小于 60 字节的 PCAP。正式采集不能静默删除失败、截断或异常样本；这些样本必须保留并标记为失败或隔离样本。
5. `TARGET_TOTAL` 按“已成功保存的 PCAP 数”停止，可能造成任务、标签、网站和窗口不平衡。正式采集应按冻结的计划表完成，不按全局 PCAP 数提前停止。
6. `crawl_pcap_pairs.py` 的 `_pre.pcap` 与 `_post.pcap` 是同一 ToP 任务在两个观察点的视图，不能把其中一个当作负样本。历史数据中的 `_pre`/`_post` 标签错误必须在新数据中彻底避免。
7. `docker-compose.yml` 中 `torcrawl-anytls` 当前挂载的是 `xray-hysteria2.json`；`pairs-mieru` 当前也挂载 Hysteria2 配置。`docker-compose.pure.yml` 中 `pure-mieru` 和 `pure-anytls` 也存在配置映射需要核验的问题。任何“协议名称”都不能代替实际外层 endpoint、传输和服务端配置的证据。
8. `xray-anytls.json`、`xray-hysteria2.json` 和 `xray-vless.json` 的示例配置是 SOCKS 入站转发到 `host.docker.internal` 的模板，不足以证明 PCAP 上真实使用了 AnyTLS、Hysteria2 或 VLESS。必须从固定的 Clash/Xray/服务端配置和抓包中的 endpoint 共同核验。
9. 当前 pairs 入口脚本只启动一个 Xray 配置，不具备正式数据所需的完整节点/服务器交叉和记录能力。不要把自动 failover 后实际使用的节点当作未记录的隐变量。

### 2.3 采集 agent 在启动正式任务前必须完成的代码工作

- 将抓包过滤从只含 TCP 改为至少覆盖 `tcp or udp`，并为 TCP、UDP/QUIC 分别记录连接生命周期；
- 将 Dockerfile 中的 Xray、Clash/Mihomo 和基础镜像版本固定，禁止正式采集使用 `latest`；
- 增加一个由冻结 `collection_plan.csv` 驱动的调度器，按计划逐行执行任务，而不是按站点目录计数；
- 每次尝试先写入 `attempt_started`，结束后写入 `success`、失败原因、HTTP 状态、字节数、持续时间、PCAP 哈希和进程退出状态；
- 保留失败、小文件、空文件和无法映射的 PCAP，移入有明确命名的 `failed/` 或 `quarantine/` 目录并记录原因，不静默删除；
- 为每次任务创建 `task_id`、`pair_id`、`session_id` 和 `capture_id`，并生成机器可读的 JSONL/CSV 索引；
- 记录实际使用的 wrapper、版本、节点/服务器 ID、远端 endpoint、配置文件哈希、Tor 版本、Xray/Clash 版本、客户端镜像哈希、抓包接口、snaplen、时间源和容器 ID；
- 对 Hysteria2/UDP 和其他 UDP-capable 配置做独立联调，确认客户端物理出口确实出现 UDP/QUIC 外层事件；
- 把计划表中的 `task_id`、`pair_id` 和 split group 传入所有观察点，确保两种标签、多个观察点、不同方向和所有前缀继承同一个分组；
- 在调度器层面禁用公开节点随机获取和未记录的 failover；正式数据只使用固定、审核过并赋予稳定 ID 的服务器和配置档案。

如果这些改动没有完成，只能做联调，不能称为正式数据采集。

## 3. 数据集结构：D1–D4

四个子集共用同一采集程序、日志格式和标签规则，但职责分开，不能混成一个无角色的大目录。

| 子集 | 采集内容 | 用途 | 是否可用于调参 |
|---|---|---|---|
| D1 基础配对 | 各 wrapper 的 ToP/Pure 同任务配对 | RQ1 单向证据学习 | 训练、验证和校准按冻结角色使用 |
| D2 机制配置 | padding、mux、传输模式、连接状态等单因素变化 | RQ1 机制分析、RQ2 条件分析 | 只能在指定机制实验内使用 |
| D3 动态/受损观测 | 网络变化、真实丢包/乱序、传感器漏采、截断和逐事件记录 | RQ2、RQ3 | 不得反向改变 D1/D4 规则 |
| D4 独立确认 | 未见 wrapper、网站、服务器或后期时间窗口的冻结数据 | 三个 RQ 的正式确认 | 模型、阈值和特征冻结后只评价 |

D1、D2、D3 即使来自同一服务器，也不因此成为独立样本。D4 在第一次模型训练前就要冻结索引，不能根据模型最难的站点或 wrapper 追加测试样本。

## 4. 协议和配置矩阵

### 4.1 基础 wrapper

首版计划覆盖七类 wrapper：

| wrapper | 基础传输 | 首版要求 |
|---|---|---|
| Shadowsocks | TCP；若服务端确实支持再单列 UDP | 固定加密方法、服务端和端口 |
| Trojan | TCP/TLS | 固定 SNI、证书校验策略和服务端 |
| VMess | TCP 或 WebSocket/TLS | 传输配置必须作为独立 profile |
| VLESS | RAW/TCP/TLS、REALITY 或其他已验证组合 | 不把 VLESS 名称当作传输标签 |
| AnyTLS | TLS/TCP 及已验证 padding profile | 必须核验真实外层 endpoint |
| Hysteria2 | QUIC/UDP | 必须在物理出口抓到 UDP/QUIC |
| Mieru | TCP 或 UDP | TCP、UDP 分开记录；不得用 Hysteria2 模板冒充 |

基础配置只选一个可稳定运行的 profile。wrapper、传输方式、安全层和具体参数分开命名，例如 `vless_raw_tls`、`vless_reality`、`vmess_ws_tls`，不能把它们合并成一个 `vless` 类别。

### 4.2 D2 机制变化

每次只改变一个主要因素，先采基础 profile，再采一个替代 profile：

- padding：默认与替代 padding；
- multiplexing：独立连接与实际可用的复用配置；
- transport：协议支持的 TCP、UDP、RAW、WebSocket 等；
- connection state：冷启动、已有会话、会话复用；
- congestion control：仅对实际支持的协议采集；
- Tor circuit state：冷电路与已有电路。

只有单因素结果显示明显交互时，才增加 padding × mux 等交叉配置。复用同一外层连接同时承载 ToP 和非 Tor 业务时，标记为 `mixed_session`，不要放入严格二分类的 D1。

## 5. 业务任务池

正式任务池建议为 200 个可重复执行的任务，建议组成如下：

| 类型 | 数量建议 | 要求 |
|---|---:|---|
| 真实公开网站 | 140 | 从固定版本的站点清单生成；保存清单哈希和抓取日期 |
| 自建受控 Web 业务 | 40 | 固定响应大小、请求数、持续时间和交互脚本 |
| 其他 TCP/长连接任务 | 20 | 文件传输、WebSocket、周期性交互等；逐项记录脚本版本 |

200 是设计建议，不是既有事实。真实网站和自建业务不能相互替代：前者提供外部有效性，后者控制应用行为。当前 Tor-Crawl 只对域名首页发起 HTTPS 请求，不能直接声称完成了 40 个受控 Web 任务和 20 个其他 TCP 应用任务；这些任务必须先实现对应 driver。

每个任务必须有固定的：

- `task_catalog_id`、目标 URL/endpoint、脚本版本；
- 预期请求数量、允许状态码、最大等待时间和完成条件；
- 是否允许重定向、动态资源和长连接；
- 成功、部分成功、失败和不可判定的判定规则。

失败任务不能删除。至少保留 `attempted`、`failed_control` 和 `valid_paired_task` 三种状态，以免成功率本身成为类别捷径。

## 6. 采集计划和随机化

### 6.1 基础规模

若 D1 使用 7 个 wrapper、200 个任务、ToP/Pure 两个条件、2 个远端服务器和 4 个采集窗口，计划执行量为：

```text
7 wrappers × 200 tasks × 2 conditions × 2 servers × 4 windows
= 22,400 task executions
```

这是任务执行次数，不是有效外层连接数，也不是 22,400 条 PCAP 的保证。D2、D3 和 D4 另列计划，不得因为 `TARGET_TOTAL` 达到而提前结束。

### 6.2 随机化规则

采集计划必须在任何生产任务开始前生成并冻结为 `collection_plan.csv`。每个随机化 block 至少包含：

```text
window_id × server_id × wrapper × config_profile × task_catalog_id × replicate
```

在 block 内随机选择执行顺序，并尽量平衡：

- `top → pure` 与 `pure → top`；
- wrapper 执行顺序；
- 网站/任务顺序；
- 客户端环境；
- 服务器；
- 冷电路/已有电路；
- 正常网络与受损网络条件。

每个窗口都必须包含两种条件和全部基础 wrapper。禁止先采完所有 ToP 再采 Pure，禁止让某个 wrapper 只出现在某一天或某台服务器。

建议使用两个独立客户端运行环境，并让每个客户端在 wrapper、标签、服务器和窗口上交叉出现。服务器也必须交叉部署所有主要 wrapper；否则协议差异和服务器环境无法分离。

### 6.3 D4 冻结规则

采集前在 manifest 中写死：

- 哪些 wrapper 是训练可见、哪些 wrapper 是 wrapper holdout；
- 哪些任务/网站进入训练、验证、校准和确认；
- 哪个后期窗口是 temporal holdout；
- 哪些服务器和客户端环境属于独立确认；
- 哪些机制 profile 完整留出。

一条 pair 的两个条件、一个 session 的所有观察点、同一连接的所有方向和前缀必须继承同一个 `split_group`。不能把同一会话的不同方向或不同前缀拆到不同 split。

### 6.4 D4 的数量级

如果只报告流级约 1% 的误报控制，基础方案可以先以约 3 万次任务执行为资源预算；这不是有效独立流数量的保证。若目标是为某个确认 wrapper 的 0.1% FPR 提供零误报的理想单侧 95% 上界，理想独立负样本下约需 3,000 个负连接；约 300 个只对应约 1% 的数量级。真实任务按网站、会话、服务器和日期聚集，因此重复访问不能直接当成 3,000 个独立证据。

低 FPR 扩充应单独写入 D4 计划，至少扩大独立网站/任务、会话、服务器和时间覆盖，并同时安排对应 ToP 正例。不能在看到模型结果后只补采最难网站或只补负样本；这会改变确认集的含义。若采用扩充版，约 7 万次任务执行只是资源量级估计，不是正式结论或充分性保证。

## 7. 每次任务的执行顺序

采集 agent 对 `collection_plan.csv` 的每一行执行以下流程：

1. 创建 `capture_id`、`task_id`、`pair_id`、`session_id`，写入 `attempt_started`。
2. 校验当前容器/主机、wrapper profile、服务器 ID、客户端 ID、Tor/Xray/Clash 版本和配置哈希与 manifest 一致。
3. 记录时钟、接口、路由、代理 endpoint、Tor circuit 状态和网络条件；敏感凭据只保存脱敏 ID 或哈希。
4. 同时启动需要的抓包点：客户端本地代理入口、客户端物理出口，必要时启动远端代理入口抓包或接收事件日志。
5. 执行固定应用任务；记录目标、请求序列、响应状态、响应字节数、完成状态和错误类型。
6. 任务结束后等待固定尾部窗口，再停止抓包；TCP、UDP/QUIC 按各自的终止/超时规则处理。
7. 对每个 PCAP 计算哈希，写入文件大小、包数、起止时间、接口、snaplen、是否截断和抓包进程状态。
8. 从连接日志和 endpoint 映射生成 `connection_index`；无法唯一映射的流标为 `ambiguous`，不能靠长度或排序补标签。
9. 写入 `attempt_finished`，包括成功、失败、部分成功、异常退出和需人工复核状态。
10. 只有完成当前计划行的完整记录后，调度器才进入下一行；不要用目录中已有文件数量推断完成。

正式采集不要启用未记录的公共节点自动获取。若确实需要 failover，必须将实际节点、尝试顺序、失败原因和最终节点 ID写入该次 attempt，并把不同节点视为配置/服务器变量。

## 8. 三个观察层和事件保存

### 8.1 观察层

| `capture_point` | 内容 | 用途 |
|---|---|---|
| `client_proxy_entry` | 客户端到本地代理/Tor 的入口事件 | 映射任务与本地连接，诊断内层/外层关系 |
| `client_outer_egress` | 客户端物理出口至远端代理服务器的完整外层 TCP/UDP/QUIC | Paper#3 主输入 |
| `proxy_outer_ingress` | 远端代理服务器收到的外层事件和连接日志 | 验证传输、丢包、到达和连接映射 |

两台设备没有可靠时钟同步时，只能分别使用各自的 capture order；不能把未经校正的两个时间戳相减称为单向传播时延。必须保存 `timestamp_quality` 和同步方式。

### 8.2 最小事件字段

```text
capture_id
task_id
pair_id
session_id
outer_conn_id
event_index
capture_point
capture_timestamp
direction
transport
wire_length
payload_length
tcp_flags_or_udp_quic_state
endpoint_local
endpoint_remote
capture_quality
```

TCP 记录 SYN、FIN、RST、重传和乱序状态；UDP/QUIC 记录 datagram、QUIC connection/packet number（可见时）、方向、超时和重排信息。不要给 UDP 套用 FIN/RST 规则。

### 8.3 原始数据和模型输入

原始 PCAP、配置快照、日志和连接映射必须保留在远程数据存储中。模型特征从原始数据统一生成；不能只保存提取后的 CSV。主模型默认不读取 payload 明文、应用响应内容、目标标签字段、配置文件路径或连接日志字段。

## 9. 连接映射和有效性验收

每条候选外层连接至少需要：

- 本地和远端 5-tuple；
- TCP stream 或 UDP/QUIC stream 标识；
- 观察点和接口；
- 对应的 proxy endpoint、wrapper、server ID 和 config profile；
- 与任务/容器/进程的映射依据；
- `flow_role` 和 `flow_label_status`；
- 辅助流、DNS、控制流、失败握手和直连流的排除理由。

只有同时满足以下条件才能标记 `valid_flow`：

1. tuple/stream 可由连接日志或配置映射唯一确定；
2. 标签来自采集条件和映射证据，不来自流量大小或模型输出；
3. ToP/Pure pair、观察点、方向和所有前缀继承同一 split group；
4. 抓包质量、时间戳和载荷覆盖状态明确；
5. 没有将另一方向、未来事件或完整流终点泄漏进单向前缀。

如果只能证明“这个任务使用了 ToP/Pure”，但不能证明某条流承载了目标连接，保留 `task_only`，不要写成独立 flow truth。

## 10. D3 的真实受损观测设计

主数据保留完整、未经裁剪的采集。D3 分开采以下两类现象：

1. **网络传输受损**：在真实链路上施加受控延迟、丢包、乱序或抖动，并保留受损条件的配置和端点日志；
2. **传感器漏采/离线部分观测**：网络实际传输不变，离线对完整 PCAP 做明确参数化的漏采或截断。

这两类不能都用随机删包代替。D3 记录原始条件、受损条件和离线派生视图之间的父子关系，后续 RQ2/RQ3 才能区分网络变化与观测缺失。

## 11. 联调阶段：正式批量采集前的硬门槛

先做一轮小型联调，不并入 D4。建议覆盖 5 个网站/任务、7 个基础 wrapper、ToP/Pure 两类、至少 2 个服务器和两个执行顺序。联调需验证：

| 检查项 | 通过条件 |
|---|---|
| 外层协议 | 每个 wrapper 的实际物理出口事件与声明的 TCP/UDP/QUIC 一致 |
| 观测位置 | `client_outer_egress` 不是本地 mixed 端口或明文入口 |
| ToP/Pure 配对 | 同一任务、同一配置和相近时段，仅 Tor 路径不同 |
| 连接标签 | PCAP、tuple、日志和 task/pair ID 可以互相核验 |
| 随机顺序 | AB/BA 和 wrapper 顺序按计划执行 |
| 失败保留 | 失败、空包、小包和无法映射样本均保留并有原因 |
| UDP/QUIC | Hysteria2/Mieru UDP 运行时确实抓到 UDP/QUIC 外层事件 |
| 事件序列 | 可恢复单向事件、连接生命周期和捕获顺序 |
| split 可执行 | 能按任务、session、网站、wrapper、服务器、客户端、窗口隔离 |
| shortcut 初检 | 日期、服务器、顺序、客户端和成功状态不能单独解释标签 |

联调失败时，修复程序并重新联调；不要把不同脚本/配置版本混入正式总体。联调完成后保存 `pilot_manifest.json`、日志、配置哈希、质量报告和问题清单。

## 12. 批量采集操作顺序

### 阶段 A：代码和环境冻结

1. 固定 Tor-Crawl commit、Docker 基础镜像、Xray/Clash/Tor 版本和 Python 依赖。
2. 固定并审核 7 类 wrapper 的配置档案；配置文件中不提交真实凭据。
3. 固定任务清单、服务器 ID、客户端 ID、窗口定义、随机种子和 split 规则。
4. 生成 `collection_manifest.json` 和 `collection_plan.csv`，对二者计算哈希。
5. 运行单元测试、YAML/JSON 配置检查、Docker Compose 配置渲染检查和抓包脚本语法检查。

### 阶段 B：联调

按第 11 节完成小规模联调，并通过所有硬门槛。

### 阶段 C：D1 基础配对

按冻结计划逐行执行 22,400 次建议任务。每个窗口都覆盖全 wrapper、全条件、全服务器和规定任务池。运行期间只修复采集程序级错误；如果修复会改变观察位置、标签、任务脚本或随机化规则，停止该批次、记录版本边界并重新生成计划。

### 阶段 D：D2/D3

先完成 D1 的完整性检查，再执行单因素机制配置和受损观测。D2/D3 不得修改 D1/D4 的标签和 split。

### 阶段 E：D4 独立确认

在模型训练前冻结 D4 索引；使用未见 wrapper、网站、服务器或较晚窗口的组合。模型、特征、阈值和校准规则冻结后才读取 D4。

## 13. 质量审计和停止条件

每个采集窗口结束后自动生成窗口报告，至少包含：

- 计划行数、尝试数、成功数、失败数和未完成数；
- ToP/Pure、wrapper、server、client、window、task type 和 AB/BA 顺序的交叉表；
- HTTP/业务成功率和失败类型；
- PCAP 文件数、大小分布、包数、TCP/UDP/QUIC 占比、空包/小包/截断比例；
- `valid_flow`、`task_only`、`ambiguous` 和 `invalid` 数量；
- 连接 endpoint、配置哈希、版本和实际节点使用情况；
- 时钟、抓包接口、snaplen、丢包、重传和时间戳质量；
- 日期、服务器、客户端、顺序、任务成功状态等元数据的 shortcut probe；
- 失败是否偏向某个条件、wrapper、网站、窗口或服务器。

出现以下任一情况时，暂停当前批次并审计，不得静默继续：

- 预期为 UDP/QUIC 的 wrapper 没有外层 UDP/QUIC；
- ToP/Pure 观察位置、配置或服务器不一致；
- 配对任务缺失一侧或 pair ID 不能对应；
- 实际使用了未在 manifest 中的节点、配置或客户端版本；
- 失败/成功状态与标签显著绑定；
- PCAP 被覆盖、被静默删除、哈希不一致或抓包进程异常退出；
- 任务、连接和流的 split 继承关系无法恢复。

没有“先收完再补 provenance”的阶段。任何缺失 provenance 的文件都只能作为诊断材料，不能进入正式结论。

## 14. 交付文件

采集 agent 完成后必须交付以下文件；原始 PCAP 和完整日志留在远程数据存储，不复制进 Paper#3 本地目录：

```text
collection_manifest.json       # 版本、范围、环境、协议和冻结规则
collection_plan.csv            # 每个计划任务和 split 角色
attempt_index.jsonl             # 每次尝试，包括失败和异常
task_index.csv                 # 任务、pair、条件和业务状态
connection_index.csv           # tuple/stream、观察点和映射依据
event_schema.json               # 逐事件字段定义和版本
pcap_hash_manifest.csv          # 文件路径、大小、包数、哈希、质量状态
environment_snapshot.json      # OS、容器、版本、配置哈希、时间源
window_quality_report.md       # 每个采集窗口的质量报告
shortcut_audit.md              # 元数据探针和混杂审计
failure_inventory.csv          # 全部失败、隔离和无法映射记录
split_manifest.csv             # train/validation/calibration/confirmation/holdout
```

本地只保存可追溯的 manifest、审计摘要和结果索引；不在 Paper#3 中保存原始数据全集、模型检查点或远程完整日志。

## 15. 完成判定

这次采集只有在下列条件都满足时才算完成：

1. D1–D4 的计划角色、任务清单和 split 在采集前已冻结；
2. 每条计划行都有成功、失败或明确的人工复核状态，没有静默丢失；
3. ToP/Pure 配对、wrapper、服务器、客户端和窗口交叉覆盖与计划一致；
4. TCP 与 UDP/QUIC 的抓包和连接生命周期分别通过联调；
5. 每个可复用 PCAP 都有哈希、配置、版本、观察点和连接映射；
6. `valid_flow` 与 `task_only` 没有混用；
7. 失败、截断、小包、未映射和混合会话均被保留并单列；
8. shortcut、时间戳、抓包质量和 split 审计没有未解释的关键错误；
9. D4 从未被用于模型选择或阈值调节；
10. manifest、索引、质量报告和远程原始数据可以通过哈希互相核验。

## 16. 采集 agent 的最短执行清单

```text
[ ] 读取本指南并确认不直接按 Tor-Crawl 当前脚本启动正式采集
[ ] 修正/扩展 tcpdump，使 TCP、UDP、QUIC 均可记录
[ ] 实现 collection_plan 驱动的随机交错调度
[ ] 实现 task/pair/session/capture/connection/event provenance
[ ] 固定并核验 7 类 wrapper 的真实外层配置
[ ] 固定任务池、服务器、客户端、窗口、随机种子和 split
[ ] 禁用未记录的公共节点获取和隐式 failover
[ ] 完成 5 任务 × 7 wrapper × 2 条件的联调
[ ] 通过协议、配对、连接标签、质量和 shortcut 硬门槛
[ ] 批量采 D1，并按窗口生成质量报告
[ ] 再采 D2 和 D3，保持父子 provenance
[ ] 在训练前冻结 D4 并单独保存
[ ] 生成全部交付文件和哈希清单
```

## 依据和范围边界

- 方案输入：用户提供的《Paper3 全新数据采集方案：一次性建立可支撑三个 RQ 的正式实验数据集》；
- 代码审计：`GSTovey/Tor-Crawl` commit `98103148c811f948b4bf1a4a01a12586e4185927`；
- Paper#3 既有约束：[受控观测与目标流 provenance 规格](../../ideas/history/2026-10-27-third-paper-controlled-observation-capture-spec.md)；
- Paper#3 既有 RQ1 边界：[RQ1 单向条件判别证据学习规格](../../ideas/history/2026-10-27-third-paper-rq1-conditional-evidence-specification.md)。

本指南规定采集和验收，不预先规定 RQ1/RQ2/RQ3 的最终网络结构、损失函数或序贯决策算法。任何未被本指南记录的额外机制、额外网站或额外数据扩充，都必须先形成新的计划版本并保留旧版本及其 provenance。
