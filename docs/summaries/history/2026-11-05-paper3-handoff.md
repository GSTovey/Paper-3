# Paper#3 当前工作交接文档

更新时间：2026-11-05（北京时间）

## 1. 交接对象与当前智能体

当前智能体是 Codex，基于 GPT-6，当前会话中的主智能体路径为 /root。

本交接文档面向后续智能体。后续工作必须以远程目录为唯一代码工作区：

/mnt/data/zcx/paper3

本地 /Users/tovey/Desktop/Paper#3 曾经产生过早期试验文件。它们不是当前远程实现的权威来源，也不应覆盖远程代码。

## 2. 用户已冻结的工作约束

- 代码工作全部在远程 /mnt/data/zcx/paper3。
- 冻结任务清单使用

  /mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104/metadata/pcap_retained_20261105T025122Z.jsonl

- 流级提取必须使用 attempt_id、condition、wrapper、阶段时间、VPS 连接日志和 Tor 控制事件。
- eligible_task 是任务级标签，不能直接作为网站请求流标签。
- 不能把 VPS egress 中最大的连接直接当成网站请求流。
- 所有候选连接都应保留，重定向、并行连接和 bootstrap 连接要分开记录。
- 不生成、不读取、不校验哈希。新增代码不使用哈希字段和哈希分流。
- 不删除已有文件。

执行位置约定：代码运行、数据处理和模型实验在远程 `/mnt/data/zcx/paper3`；研究记录、交接文档和其他文档材料归档在本地 `/Users/tovey/Desktop/Paper#3`。本地只做文档维护和静态阅读，不运行模型训练。

远程原始采集目录：

/mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104

## 3. 当前研究模型

当前正在开发的机制是条件事件证据学习。

远程实现：

/mnt/data/zcx/paper3/code/models/conditional_event_evidence.py

模型结构是每个类别一个条件事件模型。它使用前一事件预测当前事件，并计算逐事件证据：

log p(event | history, ToP) - log p(event | history, Pure)

累计证据只依赖已观察前缀。当前远程实现使用 NumPy 和对角高斯条件事件模型，作为机制原型。它不是最终论文神经网络。

原型接口包含：

- 单向事件记录到五维因果特征的转换。
- ToP/Pure 条件事件模型。
- 逐事件对数似然比。
- 累计前缀证据。
- 忽略历史的边际事件模型作为消融。

合成机制结果：

- 条件事件模型 AUC：1.0
- 边际事件模型 AUC：0.38421875
- 破坏时序依赖后的 AUC：0.52046875
- 追加未来事件造成的前缀证据差异：0.0

结果文件：

/mnt/data/zcx/paper3/data/results/diagnostics/conditional_event_evidence_001/synthetic_results.json

测试文件：

/mnt/data/zcx/paper3/code/evaluation/test_conditional_event_evidence.py

远程测试结果为 4 项全部通过。运行环境使用 /home/das/.local/bin/uv run --with numpy。系统 Python 没有 NumPy 和 PyTorch，当前尚未运行 PyTorch GRU 训练。

旧的尾部稳定目标没有进入当前主机制。此前开发结果显示固定 worst-case/mean-tail 目标没有在核心 wrapper 上稳定控制高分 Pure 尾部，不能继续把它当作已通过的主方法。

## 4. 正式采集数据状态

冻结清单共有 1,633 行。

按 wrapper 和 condition 的任务数：

- trojan top 123
- trojan pure 155
- ss top 116
- ss pure 155
- hysteria2 top 117
- hysteria2 pure 154
- vmess top 112
- vmess pure 153
- vless top 122
- vless pure 154
- anytls top 118
- anytls pure 154

清单中的 1,633 行全部具有 status=eligible_task。

已有的全量任务级审计结果：

/mnt/data/zcx/paper3/data/results/diagnostics/paper3-formal-task-audit-001/summary.json

审计结果：

- 1,633 个任务通过目标传输检查。
- 1,589 个任务 HTTP 应用访问成功。
- 44 个任务 HTTP 应用失败。
- 44 个应用失败任务仍保留 PCAP、阶段日志、VPS 连接日志和对应结果文件。
- 应用失败单独记录，不改变任务级传输目标检查结果。

任务级审计代码：

/mnt/data/zcx/paper3/code/evaluation/formal_task_audit.py

该审计使用 result.json 中的四个视图、阶段时间、wrapper 端口和请求窗口。它将 transport_target_ok 与 http_ok 分开记录。

## 5. 流级提取实现

流级提取代码：

/mnt/data/zcx/paper3/code/evaluation/formal_flow_extractor.py

实现内容：

1. 使用 tshark 从四个 PCAP 视图聚合 TCP/UDP 流。
2. 保留 transport、端点、包数、字节数、payload 字节数、首末时间、双向负载和握手状态。
3. 读取 result.json 的阶段时间。
4. 读取 vps-connections.log，保留匹配的连接日志行。
5. 读取 tor-control.jsonl。
6. 从 Tor CIRC、STREAM 和 ns/id 响应中恢复 USER stream、circuit 首跳 relay 指纹和 relay IP。
7. 对 Pure 任务保留请求时间窗口内所有远端端口为 80/443 的 egress 候选。
8. 对 ToP 任务保留与目标域名或重定向目标对应的 Tor USER stream，并将其关联到首跳 relay 的 9001/9006 egress 流。
9. 将 bootstrap、relay transport、website candidate、other egress 分开记录。
10. 保留所有候选，不按连接大小选取唯一网站流。
11. task_status 继承任务清单的 status 字段，但不将它写成 flow-level website label。

流级字段包括：

- attempt_id
- task_id
- condition
- wrapper
- domain
- task_status
- view
- transport
- endpoint_a
- endpoint_b
- local_endpoint
- remote_endpoint
- first_epoch
- last_epoch
- packet_count
- bytes
- payload_bytes
- handshake
- bidirectional
- phase
- role
- role_evidence
- tor_stream_ids
- connection_log_lines

## 6. 流级抽样结果

当前已对六种 wrapper 的 Pure/ToP 各抽取一个任务，共 12 个任务。

输出目录：

/mnt/data/zcx/paper3/data/results/diagnostics/paper3-formal-flow-extraction-001

输出文件：

- attempt_summaries.jsonl
- flow_candidates.jsonl
- tor_user_streams.jsonl
- selection.json
- sample_summary.json
- README.md

抽样结果：

- 总流记录 151 条。
- client_outer 25 条。
- pre 51 条。
- vps_ingress 25 条。
- vps_egress 50 条。
- Pure 网站候选 13 条。
- ToP 网站候选 10 条。
- website candidate 状态为 resolved 的任务 3 个。
- website candidate 状态为 ambiguous 的任务 9 个。
- unresolved 任务 0 个。

按条件统计：

Pure

- 6 个任务。
- 13 条网站候选。
- 1 个任务唯一解析。
- 5 个任务存在多个候选。

ToP

- 6 个任务。
- 10 条网站候选。
- 2 个任务唯一解析。
- 4 个任务存在多个候选。

候选数量大于一的原因包括重定向、同一请求的多个连接和并行 Tor relay 连接。后续模型开发必须保留这些候选关系，不能静默压成单一最大流。

## 7. 已执行命令入口

进入远程工作区：

    cd /mnt/data/zcx/paper3

运行全量任务审计：

    python3 code/evaluation/formal_task_audit.py \
      --dataset-root /mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104 \
      --manifest /mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104/metadata/pcap_retained_20261105T025122Z.jsonl \
      --output data/results/diagnostics/paper3-formal-task-audit-001

运行六 wrapper × 两 condition 的流级抽样：

    python3 code/evaluation/formal_flow_extractor.py \
      --dataset-root /mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104 \
      --manifest /mnt/data/zcx/Tor_crawl/data/recapture-v2/d1-formal-20261104/metadata/pcap_retained_20261105T025122Z.jsonl \
      --output data/results/diagnostics/paper3-formal-flow-extraction-001 \
      --max-per-combination 1

运行条件事件原型测试：

    /home/das/.local/bin/uv run --with numpy python \
      -m unittest discover -s code/evaluation \
      -p 'test_conditional_event_evidence.py' -v

运行合成机制实验：

    /home/das/.local/bin/uv run --with numpy python \
      code/evaluation/run_conditional_event_synthetic.py \
      --output data/results/diagnostics/conditional_event_evidence_001/synthetic_results.json

远程环境：

- tshark 可用。
- tcpdump 和 capinfos 可用。
- 系统 Python 为 3.13 系列。
- 系统 Python 没有 NumPy 和 PyTorch。
- /home/das/.local/bin/uv 可用。
- 远程环境没有 rg，检索时使用 find、grep 或 Python。
- 冻结清单目录由 root 拥有，读取时可能需要 sudo。远程账户密码不写入此文档。

## 8. 当前未完成事项

1. 尚未对全部 1,633 个任务执行原始 PCAP 的流级提取。当前只完成 12 任务流级抽样，全量任务审计已经完成。
2. 尚未把 client_outer 观察流、pre 流、vps_ingress 流和网站候选流建立逐连接映射。
3. Pure 候选当前通过请求窗口、80/443 端口和连接日志证据保留。尚未完成基于 DNS、重定向链和连接日志的精确网站端点归因。
4. ToP USER stream 已关联首跳 relay egress。尚未对全部任务做完整 stream-to-relay 映射统计。
5. 尚未从正式 d1 数据训练条件事件模型。
6. 尚未执行正式数据上的跨 wrapper 机制比较、固定 FPR 评估或在线停止规则评估。
7. 尚未把当前条件事件原型接入 PyTorch GRU。远程环境尚未安装 PyTorch。

## 9. 推荐的下一步顺序

第一步，修正并固定四视图之间的逐连接配对规则。候选键应组合 attempt_id、wrapper 端口、时间窗口、端点和方向字节关系。候选匹配要保留一对多和无法唯一匹配的状态。

第二步，对 12 个抽样任务先输出逐包事件表，确认 Pure 和 ToP 的 outer 观察流、重定向连接和 Tor USER stream 的时间关系。抽样规则通过后，再分批扩展到全部 1,633 个任务。

第三步，定义 website candidate、bootstrap candidate、relay transport candidate 和 unresolved candidate 的最终标签字段。所有标签都必须可追溯到 phase、vps-connections.log、tor-control.jsonl 和 PCAP 流记录。

第四步，将 client_outer 单向事件序列接入条件事件证据模型。模型输入使用观察流事件，网站候选标签作为关联证据保存，不把任务级 eligible_task 直接当作逐流网站真值。

第五步，在正式数据上先做机制诊断，比较普通因果时序基线与条件事件证据模型。暂不把任何一轮开发结果写成最终论文结论。

## 10. 文件完整性与保留规则

本轮没有删除文件。

本轮新增代码、审计和结果没有生成、读取或校验哈希。远程目录中既有的 data/checksums、result.json 中的历史字段和采集元数据字段属于已有输入，当前实现没有使用它们作为运行条件或标签依据。
