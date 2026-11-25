---
type: workload-capture-execution
created: "2026-11-12"
status: c2-c6-closed-c5-running
remote_root: "/mnt/data/zcx/Tor_crawl/data/recapture-v3"
---

# C5/C6 负载补采执行记录

本轮按 2026-11-12 负载补采规格执行。已完成执行代码、纽约目标资源检查、WebSocket 服务部署、共享目标限流和实际四观测点 WebSocket 联调。C3 含获准追加已达到 12,768 个成功任务。W4m、W2、W7 站点表均已齐，W7 已冻结 32 个合格站点。C5/C6 已通过含获准目标替换的 pilot 验收和 240 个有效前置锚点验收，4,880 个正式任务已于 2026-11-17 开始交错采集，三地区均已产生成功样本。

2026-11-20 12:56（北京时间），按用户决定，以通过质检的现有数据结项 C2 和 C6。两批已从正式队列移除，原计划、失败记录和未采槽位保留。12:58 复核后，两批新增尝试均为 0，主服务已恢复为 C5 队列。

| 批次 | 结项时合格任务 / 原计划 | 结项口径 |
|---|---:|---|
| C2 W2 定向补采 | 710 / 720 | 新采 614 个，复用 96 个旧访问；355 个完整 Pure/ToP 配对。免追补东京 10 个槽位。 |
| C6 留出负载 | 2,353 / 2,400 | 9,412 份 PCAP，W6 为 1,185 个，W7 为 1,168 个。1,168 个完整配对；单侧合格不计完整配对。47 个未采槽位保留。 |

C6 已生成 `c6-heldout-workload/registry/sealed_manifest.json`，逐任务含四视角校验值，继续按 `sealed_heldout_workload` 管理。C2 的 `c2-w2-site-coverage/metadata/accepted_w2_cohort.json` 固定实际站点和访问来源，不随 C5 后续换站变化。结项决策见 `registry/c2_c6_accepted_completion.json`。

13:01 的 C5 核验为 2,404 / 2,480（W4m 1,938 / 2,000，W2 466 / 480）。队列切换后，东京和新加坡共新增 3 个通过四视角验收的 C5 访问，C2 与 C6 均无新增尝试。240 个后置锚点随 C5 完成正式样本后采集，独立记账。70 项回归检查通过；12:58 的远程结项核验为 `/mnt/data/zcx/Tor_crawl/reports/scheduler-regression/c2-c6-closeout-20261120T045431930447Z/verification.json`，[本地核验快照](/Users/tovey/Desktop/Paper#3/code-results/results/diagnostics/2026-11-20-c2-c6-closeout.json)。

## 本轮采集范围

| 活动 | 条件与承载 | 全地区合计目标 |
|---|---|---:|
| C5-A W4 `multi_site` | 100 个开发站点，10 承载，Pure/ToP | 2,000 个任务 |
| C5-B 新承载 W2 | 60 个开发站点，4 新承载，Pure/ToP | 480 个任务 |
| C6 W6 WebSocket | 10 承载，每承载 60 个配对单元 | 1,200 个任务 |
| C6 W7 RSS/Atom | 10 承载，每承载 60 个站点与轮次单元 | 1,200 个任务 |
| C5/C6 前后锚点 | 每地区每次 80 个任务 | 480 个任务 |

主采集合计 4,880 个任务，另有 480 个锚点。三地区共同分配这些任务。Pure/ToP 在同一地区、同一配对块内相邻执行，工作负载块按 seed 42 随机交错。W4m 每承载的 100 对按 34/33/33 分配到三地，配对单元相差最多 1 对，两侧任务合计相差最多 2。W6、W7 及新增 W2 的每承载 60 对在三地均分。

W8 在规格中为可选活动，本轮先执行必选的 W6/W7。

## 已确认的前置数据调整

现有 W2 只有 16 个至少一次 Pure 成功且资源列表非空的站点。原 W2 冻结任务表即使全部成功，五折站点数为 13、14、17、10、6，无法满足每折 12 站。

用户已明确授权，在现有冻结开发站点池内，使用原 W2 工作负载补足合格站点至每折 12 个，然后采四个新承载。此过程登记为 `w2-development-fill`，其成功数据属于开发训练用途，保留原始访问证据。

## 用途修订与封存

`registry/protocol_amendments.json` 已登记 A1–A5。

- A1 将既有和后续 `c2-workload-stress` 的 W2、W4 有效用途改为 `dev_train`，原始逐次记录继续保留生成时字段。W4 固定纽约版本对应 `workload_variant=ny_fixed`。
- A2 将本轮 C5 设为 `dev_train`。
- A3 将本轮 C6 设为 `sealed_heldout_workload`。
- A4 按用户授权，从冻结开发池追加 C3 成功样本补足数量。新增样本为 `dev_train`，保留实际站点分区，原确认站点缺口继续保留。
- A5 登记 C2/C5 的共享 W2 站点方案，目标采用实际注册域与原开发五折，新增字段列入模型输入排除表。

W3、W5、C4 继续作为已检视压力评估。W2/W4 既有诊断的用途按修订后的范围解释。

C6 规则写入 `c6-heldout-workload/registry/heldout_seal.json`，包含脚本来源、随机参数、成功条件、pilot、预登记指标和开封条件。正式采集前的实现修正追加为 `implementation-<source-id>.json`，原封存记录保留。C6 的运行输出限于应用成功、四视角完整性及失败原因，完整模型特征、分布和分数留待统一开封。

## 纽约目标机资源与部署

纽约目标 `64.176.214.176` 保留现有 443 TLS 服务，新增 `/ws`。固定文件、`/ping`、Range 与 ShadowTLS/Reality 的握手用途使用同一服务。

首次 10 秒空载采样的 CPU 忙碌率约 0.8%，可用内存约 562 MiB。随后以两项并发 10 MiB 下载检查实际服务余量，两项均返回 200，长度和内容校验通过。该采样的 CPU 忙碌率约 0.6%，出口约 18.6 Mbps，可用内存约 563 MiB。

资源与部署证据保存在 `reports/c5c6_new_york_preflight.json`。WebSocket 本地应用检查通过了消息确认、主动推送哈希和应用层 ping/pong，记录位于 `reports/c5c6_websocket_application_check.json`。

跨进程纽约目标准入使用两个文件锁槽位，覆盖 W3、W4 固定纽约任务、W5、W6，以及 ShadowTLS/Reality 握手。锁在启动访问前取得，任务收尾后释放。来源记录在 `regions/metadata/ny_admission.jsonl`。运行日志已观察到的峰值为 2。

纽约目标或 W7 同一目标跨地区连续五次 ToP 失败时，对应目标进入暂停状态，原因保存在 `regions/metadata/destination_health.json`，等待按原目标排查。

## 验证和当前进展

当前源码的 87 项采集与新负载检查通过。覆盖多进程两任务上限、纽约握手识别、4,880 任务的完整配对和地区平衡、RSS/Atom 验证、连接复用证据、完整轮询会话、跨地区连续五次 ToP 失败后的目标暂停、未完成 C5/C6 时的全局完成判断、空闲准备通道随 C3 批次结束收尾，以及冷却重试仍受原九次总上限约束。2026-11-16 补充了存储观察模式、同站接口定向查找、重开失败候选、排除跨站接口、连接关闭后有界重试和联调目标替换的回归检查。11-17 增加锚点成对替换、前后目标一致、统计范围，以及旧批次固定后直接执行入口跳过该批次、同时保留科学补采需求的检查。替换验收要求新目标的 Pure/ToP 完整配对均成功。校验入口采用明确的源码搜索路径，修正了早期回归运行可能优先导入旧副本的问题。

实际 Linux→纽约 WebSocket 联调已覆盖 Shadowsocks 和 Hysteria2 各自的 Pure/ToP 四条路径，全部通过应用成功、内容确认、主动推送、ping/pong 和四观测点质量检查，保留 16 份有效 PCAP。记录位于 `regions/chicago/c6-websocket-qualification/` 与 `c6-websocket-path-qualification/`，用于传输联调。

W4m 应用层预检已开始。已完成首次 C3 覆盖的地区在空闲批次做预检，其余地区优先完成未采 C3 槽位。后续按冻结开发五折，每折抽 20 个通过 Pure/ToP 和 keep-alive 检查的站点。W7 从封存 S0/S1 候选预检订阅源，实际订阅源需属于对应注册域。

空闲通道持续轮转 W4m 预检、W7 预检和 W2 站点补足，并在该轮 C3 批次结束后完成当前准备任务。每地区始终只有一个访问任务，纽约目标继续共用两槽限流。

预检优先处理本地区候选，也可以领取其他忙碌地区尚未处理的既有候选。每个候选使用跨进程资格锁，避免重复处理。该调度只改变预检执行通道，正式配对与地区均衡按冻结任务表执行。

预检曾发现 `wyzecam.com → wyze.com`、`wp.com → wordpress.com` 和 `guardian.co.uk → theguardian.com` 的资源跨注册域跳转，其中 wordpress.com 属于 S0。当前同源资格以实际资源 URL 与源站的注册域一致为条件，早期预检记录保留，当前报告用 `current_protocol_passed` 标记其资格。W4m 站点表在该核验之后冻结。

robots.txt 的轻微内容变化按长度差不超过 `max(64 字节, 预检长度 × 10%)` 实现，满足时记录 `content_drift`。其他静态资源依据预检长度或内容校验值核对。W6 的客户端消息流与服务器推送使用从同一 attempt ID 派生的两个独立随机流。W7 的轮询间隔按请求开始时刻调度。

既有 WS0 读取入口已增加 C6 活动名和 `permitted_use=sealed_heldout_workload` 判断，并读取 A1 的有效用途。独立检查确认封存记录进入元数据分支时不会访问原始 PCAP，旧 W4 记录的有效用途为 `dev_train`、变体为 `ny_fixed`。检查未执行模型训练或评分，证据位于 `Tor_crawl/reports/c5c6_loader_guard_check.json`。

## C3 重试修复与获准的成功样本补足

2026-11-13 核验发现，旧冷却队列绕过了原定每槽九次总上限，个别固定站点已被尝试 30 次。此处已恢复九次总上限，新增回归测试通过，历史尝试和失败原因保留。核验记录为 `Tor_crawl/reports/c5c6_retry_limit_check.json`。

用户已明确授权从冻结开发池追加成功样本补足 C3 总数。部署时先等待当前访问完成，再冻结 A4 策略；原任务表、原成功数据和原失败记录保留。部署前又有三个原槽位成功，因此最终追加目标为 790 个，而不是早先估计的 793 个。

| 地区 | A4 冻结时原成功任务 | 追加成功目标 | 合计目标 |
|---|---:|---:|---:|
| 芝加哥 | 4,068 | 188 | 4,256 |
| 东京 | 3,952 | 304 | 4,256 |
| 新加坡 | 3,958 | 298 | 4,256 |
| 合计 | 11,978 | 790 | 12,768 |

追加活动为 `regions/<region>/c3-success-fill/`。供体仅来自同地区、同承载、同条件下已经成功的冻结开发站点，失败后轮换供体；保持原地区 × 承载 × Pure/ToP 数量。逐次记录保存 `fills_original_task_id`、`original_domain`、`original_site_partition`、`original_pair_id`、`donor_source_attempt_id` 和实际站点标签。单侧追加使用 `pairing_status=single_condition_count_fill`，不宣称重建原 Pure/ToP 配对。

原 S0/S1 缺口分别作为原站点覆盖缺口保留，不能把开发供体改标为确认集。A4 冻结时各地区原确认缺口为 24、59、53 个。固定原槽位不再继续重试，新增逻辑槽位最多九次尝试；失败 PCAP 丢弃，失败元数据保留。

策略位于 `registry/c3_success_fill_amendment.json`，合并计数位于 `regions/metadata/c3_count_fill_status.json`，数量与标签核验位于 `Tor_crawl/reports/c3_count_fill_validation.json`。地区达标时生成对应追加活动的 `metadata/eligible_manifest.jsonl`。

2026-11-13 11:54 实时核对：芝加哥新增成功 59、东京 56、新加坡 60，C3 合计 12,153/12,768 个成功任务、48,612 份有效 PCAP。全采集目录约占 52.5 GB。该数值为运行快照，后续以逐次记录重新统计。

W4m 已冻结 100 个站点、每折 20 个；新承载 W2 已冻结 60 个站点、每折 12 个。W7 第一版发现器检查全部 134 个既有 S0/S1 候选后有 14 个合格站点，第二版补查主页声明、页脚与博客入口后增至 20 个。

2026-11-16 已在原 134 个候选中为 13 个失败站点定位同注册域的接口，涵盖状态页、博客评论、新闻与论文更新。服务器用 SS 的 Pure/ToP 对同一完整订阅源分别验证，12 个站点新增合格，Weebly 仍未通过。最终冻结 32 个独立站点，其中 S0 为 11 个、S1 为 21 个。各站点响应均为可解析 RSS/Atom，完整响应不超过 128 KiB。接口线索位于 `c6-heldout-workload/registry/w7_feed_hints.json`，合格表为 `w7_sites.json`，应用核验明细为 `Tor_crawl/reports/w7-feed-recovery-result.json`。

发现器第三版通过已核对的接口定向检查原失败站点，既有成功站点继续保留原证据。完整 134 站候选表与最初冻结内容一致，C6 仍按原封存规则管理。任务表共有 2,440 个相邻 Pure/ToP 配对块，包含 W4 2,000、W2 480、W6 1,200、W7 1,200 个任务。保持原负载交错与地区均衡调度。

pilot 阶段还发现，服务器主动关闭 keep-alive 时，客户端会把连接异常直接结束为失败。现已按规格补上 GET 的一次连接重试，并记录 `connection_retry_count`，持续失败仍返回真实失败结果。修复在当前访问完成后部署，代码版本和两次部署记录可从 `regions/metadata/scheduler_handover.json` 及运行清单追溯。

## 联调目标替换

2026-11-16 14:03 核验时，原联调成功 65/68 个任务。C6 的 40 个任务已全部成功，剩余三项均为 C5 W2 ToP，分别为芝加哥 ShadowTLS 的 `f5.com`、东京 TUIC 的 `trendyol.com` 和新加坡 Hysteria1 的 `life360.com`。目标返回 HTTP 403，旧队列对这些联调访问应用了六小时冷却，阻塞后续阶段。

用户已明确要求失败时更换目标。替换选择使用冻结 W2 开发站点表中的 `ntp.org`。该站此前在三地区均有 Pure/ToP W2 成功记录，14:16 又完成三地区当前路径核验，每个条件均成功加载十个页面资源。

替换登记于 `c5-workload-train/registry/pilot_target_replacements.json`。各地区在对应原承载上重新采集完整 Pure/ToP 配对，活动目录为 `regions/<region>/c5-pilot-target-replacement/`，用途为 `pilot_only`。每条记录关联原失败任务、原站点和当前应用核验记录。替换配对两侧都通过四观测点质量检查后，原失败任务对应的联调条件才通过验收。

原始 403 记录和原联调清单继续提供失败来源，新增任务具有独立 task ID 和 pair ID。目标核验目录为 `regions/<region>/c5-pilot-target-qualification/`，检查记录为 `Tor_crawl/reports/c5-pilot-target-replacement-validation.json`。实际验收结果写入 `Tor_crawl/reports/c5-pilot-target-replacement-result.json`。

14:24 核验时，三地区在 ShadowTLS、TUIC、Hysteria1 上各自完成新目标的 Pure/ToP 配对，六次访问全部成功，每次均成功加载十个资源并通过四观测点质量检查，共新增 24 份有效 PCAP。原联调实际成功 65 个任务，加上新增六个替换访问，共有 71 个成功的技术联调访问。原定 68 个联调条件由原成功记录及完整替换配对共同满足，三项原 403 继续作为失败记录保存。调度已推进至 `formal_before_anchors`。

2026-11-18 的性能检查发现，原全局回传锁要求其他地区的应用访问和 Tor 引导结束后才回传 PCAP。此前 12 小时共有 977 次尝试，其中 949 次通过应用与采集质检。W2 应用访问平均 8.5 秒，回传排队平均 69.1 秒，整次采集平均 104.1 秒。三地批次末尾另有等待最慢地区的空闲时间。四台 VPS 的一秒 CPU 抽查为 0–3%，Linux 负载为 0.80，纽约准入等待较少。

已部署每个远端视角 128 KiB/s 的回传限速，两个视角合计上限为 256 KiB/s，任一时刻最多一组配对回传。其他地区可继续应用访问。正式批次中先完成的地区可继续执行一个完整 Pure/ToP 配对，随后回到阶段协调。每地区一个访问任务与纽约两个任务的准入规则由对应锁执行。代码和原版本来源记录在 `regions/metadata/scheduler_handover.json`，逐次结果包含实际回传策略。

2026-11-18 10:29 的首批验证覆盖 13 次成功访问、52 份有效 PCAP，含三地区及 W2/W4/W6/W7。其中 8 次 W2 的整次采集平均 20.4 秒，回传排队平均 1.3 秒。成功样本四视角缺失、内核丢包视角、SSH 混入视角和失败 PCAP 残留均为零，纽约并发峰值为 2，每地区访问峰值为 1。87 项回归检查通过，包含逐字节回传、限速、全局单组回传、跨地区应用并行和空闲地区配对续采。该性能复核读取采集阶段耗时及质检元数据。证据为 `Tor_crawl/reports/capture-throughput-diagnosis.json`、`capture-throughput-regression.json`，本地副本为 `code-results/results/diagnostics/2026-11-18-capture-throughput.json`。

## 远程产物与接续入口

2026-11-17 12:02 直连检查确认，Linux 的 HTTP 请求被导向 `192.168.2.135` 上网认证门户，外部 HTTPS 及三台代理 VPS 的 22、2222、443 端口连接超时。当时主服务保持 `active`，实际处于区域连接重试。15:22 已复核公网恢复，后续已生成真实成功的新增样本。此时服务存活状态与实际新增成功样本应分别核对。证据快照位于 `regions/metadata/network_auth_status.json`。

2026-11-17 用户接受 C1、C4 的现有有效数据并要求停止追补。C1 以 4,317 个任务结项，C4 以 473 个完整会话结项。C2 此前被整体结项，依据偏重累计数量，用户随后要求独立判断其研究充分性。重新核验后，C2 W1、W3、W4、W5 可结束，W2 仍需定向补基础承载的站点与类别覆盖。C2 原有批次固定为 W1 的 19,511 个任务和 W2–W5 的 4,750 个任务，原批次状态与 W2 待补的研究需求分别保存。

结项及修订策略位于 `registry/existing_capture_completion.json`。旧批次各地区活动保存 `metadata/collection_completion.json` 和 `collection_accepted_manifest.jsonl`，原始任务表、逐次记录和已有 PCAP 提供来源。队列正常入口和直接执行入口均已验证会跳过固定后的旧批次。C2 W2 定向补采的独立结项清单见本文开头。

C2 W1 中 Pure 为 17,989 个访问，原注册表标注为 500 个站点，ToP 为 1,522 个访问。建模时按实际目的注册域归并及冻结分区筛选，当前基础各承载有 282–283 个允许开发的实际注册域，五折各有 51–61 个 Pure 站点，W1 的覆盖判断保持可结束。W2、W3、W4、W5 分别有 1,031、1,060、1,596、1,063 个成功任务。多负载原缺口 650 个中，589 个来自 W2，其余为 W3 的 20 个、W4 的 24 个和 W5 的 17 个。C2 采用实际有效样本清单和实际分母。W1 沿用冻结站点分区，W2/W4 按 A1 用作开发数据并按站点、承载、负载和类别分层采样或加权，配对分析读取真实双侧成功的 pair ID，W3/W5 继续用于压力评估。覆盖明细位于 `Tor_crawl/reports/c2-existing-data-coverage.json`，结项核验位于 `existing-capture-closure-result.json`。

独立充分性评估发现，六个基础承载的 W2 各有 44 个 Pure 站点、16 个 ToP 站点。对齐 C5 的 60 站点表后，每承载只有 14 个双侧成功站点。按该冻结表的五折统计，SS、Trojan、VMess、AnyTLS、Hysteria2 的成对站点分布分别为 `[5,3,3,0,3]`、`[5,3,3,0,3]`、`[5,3,3,0,3]`、`[5,3,3,0,3]`、`[6,3,3,0,2]`，VLESS 为 `[4,3,3,1,3]`。分层加权无法补足这些空单元，现有 C5-B 只覆盖四个新增承载。

初步方案按原标注域名估算需新增 556 个访问。执行核验发现原候选复用记录存在实际注册域跳转，例如 `discord.gg` 访问到封存的 `discord.com`，`googlesyndication.com` 访问到 `google.com`。现已按实际注册域归并站点，封存或未登记的目的站点退出开发复用清单，允许开发域内的访问按其真实站点和冻结折归属。

共享站点预检已完成 60 站、每折 12 站，候选始终来自原 473 个开发站点。每站由一个地区执行完整 W2 Pure/ToP 成对预检，实际采集执行全部地区与承载的四观测点质量检查。基础六承载完整队列为 720 个访问。启动时可复用 118 个访问、59 对，新采目标为 602 个访问、301 对，三地初始新采目标分别为芝加哥 202、东京 204、新加坡 196。后续换站减少了复用，结项数字取独立清单。

定向任务通过 `c2-w2-site-coverage/registry/interleaved_schedules.json` 插入原 C5/C6 配对块之间，原配对块内部顺序保留。C5 的四个新增承载 W2 与基础六承载使用同一实际站点表，当前每个共享单元按 slot 与 generation 关联原任务模板。预检及采集中失败目标在原折内更换，重复应用拒绝或目标连接错误达到两次后触发替换。每次替换重新通过双侧预检，并完整采集新目标 Pure/ToP 配对。失败 PCAP 沿用丢弃规则，成功但已退役或未形成完整配对的记录保留追溯。

2026-11-20，W2 第 5 折的替换槽位误选纽约控制机的 IP 作为普通网页目标。自签名证书校验失败被当作临时网络错误反复重试，合格站点停在 59/60，正式队列未能继续。10:29 部署修复：W2 换站排除 IP 地址目标，明确的证书校验失败触发原冻结折内换站，双侧预检和证书校验照常执行。Linux 上 63 项相关回归检查通过，主服务未重启。10:32 核验替换站点 `playstation.com` 已在芝加哥通过 Pure/ToP 双侧复验，恢复 60 站、每折 12 站及正式交错采集阶段。部署回执与测试日志在 `Tor_crawl/reports/scheduler-regression/w2-https-recovery-20261120T022923708097Z/`。

2026-11-20 10:36 核验，恢复后已有 8 个新任务和 32 份 PCAP 验收通过。按当前有效配对与四视角复核，本轮新增完成 5,106/5,492 个任务：C2 W2 为 576/612，C5 为 2,256/2,480，C6 为 2,274/2,400。C2 另复用 108 个已有访问。后置锚点为 0/240，C6 的最终封存清单尚未生成。

采集状态分别记录实际新增访问与复用访问，复用记录通过原始 PCAP 路径引用。2026-11-17 17:33 核验的定向新增样本为 26 个访问、104 份有效 PCAP，三地区均有完整成功配对，失败 PCAP 残留为零。入口为 `regions/<region>/c2-w2-site-coverage/`，站点表为 `c2-w2-site-coverage/registry/shared_sites.json`，执行策略为同目录 `execution.json`。实际核验为 `Tor_crawl/reports/w2-shared-execution-result.json`。

2026-11-17 正式 W7 中，WordPress 的原订阅接口从资格核验时的 121,286 字节增长到超过 128 KiB，四次访问被正确拒绝并丢弃 PCAP。同一注册域的接口增加 `number=3` 后，在 SS 的 Pure/ToP 双侧均返回完整有效 RSS，核验响应均为 45,155 字节。已部署接口覆盖读取。实际规格为 90 秒轮询、6–10 秒间隔、至少八次成功响应和完整响应不超过 128 KiB。覆盖策略为 `c6-heldout-workload/registry/feed_endpoint_corrections.json`，原接口及资格来源写入实际访问元数据。东京 VLESS 的实际正式 Pure/ToP 配对复核均成功，八份 PCAP 已核对存在且非空，证据为 `Tor_crawl/reports/w7-feed-size-formal-verification.json`。新增三项接口来源、双侧资格和轮询参数保持的回归检查，合计 83 项通过。

输入入口 `ws0_physical_data.py` 已接入共享 W2 的当前成对合格清单，按实际目的注册域及冻结五折生成元数据。对跳转到封存或未登记目的域的开发别名使用 `source_audit_only`，原确认站点跳转到已有开发域的记录同样标记为仅供追溯。M0 预检跳过 `model_input_eligible=false` 的元数据。原始数据与历史结果保留来源，未提取新的模型事件或运行训练、评分。C6 的原始数据访问隔离检查通过。

2026-11-17 10:02 核验发现前置锚点为 234/240，剩余六项均为三地区 `squarespace.com` 在 SS、Trojan 上的 ToP HTTP 403。旧调度仍按六小时冷却处理锚点，导致队列停留在 `formal_before_anchors`。按用户已授权的失败换目标指令，锚点阶段现已接入目标替换与成对验收。

三地区已重新核验冻结开发池中的 `ntp.org`。每地区将 Squarespace 的 SS/Trojan、Pure/ToP 四个槽位整体替换，并在后置锚点采用相同站点、承载和条件。策略为 `c5-workload-train/registry/anchor_target_replacements.json`，替换访问分别保存在 `regions/<region>/c5c6-anchor-target-before/` 和 `c5c6-anchor-target-after/`。跨前后阶段的对应关系使用 `anchor_match_key`。

有效锚点按每地区 19 个既有目标加一个替换目标构成，共 80 个任务。替换前已成功的六个 Squarespace Pure 访问继续保存在原目录，统计脚本将其列入追溯资料；当前前后匹配锚点采用完整的新目标配对。此调整记录原始 80 槽位、退役四槽位和有效 76 槽位，再加四个替换任务，避免将旧站点 Pure 与新站点 ToP 组成配对。锚点核验记录为 `Tor_crawl/reports/c5c6-anchor-target-replacement-result.json`。

10:19 核验时，三地区的十二个新锚点访问全部成功，有效前置锚点为 240/240。来源清单为 `c5-workload-train/metadata/anchors-before-eligible.json`，每个任务重新核对了四份 PCAP。调度状态已转为 `formal_interleaved`，C5 及封存 C6 的正式成功样本均已生成。后置锚点沿用相同替换关系。

2026-11-16 06:50，旧容量服务在目录达到 90.001 GB 后停止采集。用户随后要求以完成采集为准。09:47 已部署仅记录用量的存储服务，策略中的 `soft_limit_bytes` 和 `maximum_budget_bytes` 均设为 `null`，启动检查写回 `blocked=false`。三地队列已恢复，09:50 核对目录达到 90.039 GB 时服务继续运行，芝加哥已新增两个成功任务。来源与检查保存于 `Tor_crawl/reports/storage-limit-removal-deployment.json`、`storage-limit-removal-validation.json` 和 `storage-limit-removal-resume.json`。

| 内容 | 路径，基于 `/mnt/data/zcx/Tor_crawl/data/recapture-v3/` |
|---|---|
| 用途修订 | `registry/protocol_amendments.json` 及 `.sha256` |
| 开发池和冻结五折 | `c5-workload-train/registry/development_sites.json` |
| W4m 预检 | `reports/w4m_prescreen.json`，逐地区 `interactive-prescreen-w4m/metadata/prescreen.jsonl` |
| W4m 站点表 | `c5-workload-train/registry/w4m_sites.json`，已冻结 100 站 |
| 新承载 W2 站点表 | `c5-workload-train/registry/w2_sites.json`，已冻结 60 站 |
| W7 候选与站点表 | `c6-heldout-workload/registry/w7_candidates.json` 和 `w7_sites.json`，已冻结 32 个合格站点 |
| 目标服务登记 | `c6-heldout-workload/registry/destination_registry.json` |
| C6 封存规则 | `c6-heldout-workload/registry/heldout_seal.json` |
| 正式交错任务表 | 注册表达标后生成 `c5-workload-train/registry/interleaved_schedules.json` |
| 地区正式原始数据 | `regions/<region>/c5-workload-train/` 与 `c6-heldout-workload/` |
| 进度 | `c5-workload-train/metadata/status.json` 及各地区活动 `metadata/status.json` |
| 结束时产物 | 各活动合格清单、`reports/c5c6_failure_structure.json` 和 `c6-heldout-workload/registry/sealed_manifest.json` |

每个正式地区目录均使用 `configs/`、`metadata/` 和 `raw/<attempt_id>/`。正式模型分析不读取 pilot、qualification 和预检作为评估样本。2026-11-16 用户要求以完成既定采集任务为准，已取消目录容量配额，存储服务持续记录实际用量。失败 PCAP 按既定规则丢弃，保留元数据。

主服务为 `paper3-v3-regional-collection.service`。代码入口包括 `paper3_interactive_campaign.py`、`paper3_interactive_worker.py`、`paper3_interactive_workloads.py`、`paper3_workload_round.py` 与 `paper3_destination_limit.py`，均在远程 `Tor_crawl/code/`，本地副本位于 `code-results/code/data-processing/`。

采后生成合格清单时，重新核对 `attempts.jsonl`、原始 `result.json` 和四份 PCAP。C6 完成后生成含全部正式 attempt ID 和 PCAP 校验值的封存清单。尚未完成的注册表、pilot 和正式任务以上述进度文件为准。
