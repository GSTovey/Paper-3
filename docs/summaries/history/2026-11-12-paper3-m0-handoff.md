---
type: paper3-workstream-handoff
workstream: M0
created: "2026-11-12"
status: completed
run_id: paper3-m0-20261112
remote_root: "/mnt/data/zcx/paper3"
---

# M0 全量开发数据基线重训交接

## 当前任务

已完成核心库、三地 C1、C2 dev_v3 和 C3 开发任务上的基线重训，以及 Pure 站点多样性曲线、WS5 严格留一族、WS6 现实性评分。M1 已完成代码准备和三项单元测试。完整结果交由用户判断后续研究分支。

本地完整结果入口为 [summary.json](../../../code-results/results/main-experiments/paper3-m0-20261112/summary.json)，包含逐承载整数计数、站点区间、三项决策统计和补充任务索引。复现实验配置见同目录的 protocol.json、supplement_protocol.json，完成数量见 completion_inventory.json。

## 远程入口

结果根目录为 `/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112/`。

- 数据准备入口为 `/mnt/data/zcx/paper3/code/evaluation/prepare_m0_development.py`。
- 训练入口为 `/mnt/data/zcx/paper3/code/evaluation/run_m0_baselines.py`。
- 汇总入口为 `/mnt/data/zcx/paper3/code/evaluation/summarize_m0_baselines.py`。
- 后台启动入口为 `/mnt/data/zcx/paper3/code/evaluation/launch_m0_baselines.sh`。
- Python 环境为 `/mnt/data/lzq/LuaN1aoAgent/venv/bin/python`，已有 PyTorch 2.9.1+cu128 与 CUDA 支持。
- 使用远程 GPU 0，型号为 RTX 4090。顺序队列完成 61 个上下文后，通过 `resume_m0_parallel.py` 以三个互斥进程接续，其余训练沿用既定数据、种子和参数。全部 100 个上下文已完成，训练退出码为 0。

## 数据与协议

本轮已冻结 27,625 个成功开发任务，其中 Pure 21,359 个、ToP 6,266 个。准备结果包含 472 个站点和 44,590 条有效外层连接。物理上行可评分序列为 23,344 条，下行为 25,229 条。完整清单保存在 `task_manifest.jsonl`、`flow_manifest.jsonl`，序列缓存为 `features.npy`、`lengths.npy`，准备汇总为 `prepared.json`。

10 个承载组为 AnyTLS、Hysteria1、Hysteria2、ShadowTLS3、Shadowsocks、Trojan、TUIC、VLESS、VLESS-Reality、VMess。三类神经基线的完整矩阵为 10 承载 × 5 折 × 2 方向 × 3 方法 × 3 容量 × 3 种子，共 2,700 个拟合配置，另有 100 个统计 LR 拟合。

站点按五折组织。评估折为 f，校准折为 (f+1) mod 5，其余三折训练。每个 held-out wrapper 的全部 C1 干预臂随基础承载一起留出。同 registered_domain 下的地区、承载、重复和连接共折。S0/S1 保持封存，W2–W5/C4 保持 evaluation_only。

输入沿用物理 up/down 独立构造、request_offset32、最多 256 事件、ever-alert。首个同向 IAT 为零。序列不足时保留完整评估分母和覆盖率。

基线为 BCE GRU、生成式 GRU、已有 TANDEM order-1 GRU 适配版本，以及因果统计 LR。神经基线采用 hidden 32/64/128 与 seeds 42/43/44，训练 12 轮，AdamW 学习率 0.001、weight decay 0.0001、梯度裁剪 5、批量 256。容量依据三种子的平均校准损失选择，轮次依据该配置的校准损失选择。统计 LR 的 C 固定为 1。

源阈值只使用非留出承载、校准折 Pure 序列的最高分，名义 FPR 为 1%。评估报告未见承载且未见站点、已见承载未见站点、未见承载已见站点三种 cohort。指标包括整数 FP/N、Recall、FPR、序列覆盖率、站点 bootstrap 和站点任一误报比例。

## 运行与恢复

`campaign.log` 保存原顺序队列输出，`continuation.log` 保存并行接续输出。`status.json` 标记总体进度，`context-runtime/` 保存独立进程状态和环境。`source/` 保存本次运行源代码快照。每个 `contexts/<direction>-<wrapper>-fold<n>/` 保存划分、训练标准化统计、容量网格检查点、校准损失、选择结果、逐流预测和指标，接续输出保存在各自的 `run.log`。该上下文完成后生成 `complete.json`。

全部上下文已完成并生成 `metrics.csv` 和 `summary.json`。`summary-core.json` 保留基础汇总，最终 `summary.json` 增补逐承载统计、分支建议和补充产物索引。`training_exit_code.txt` 记录退出码 0，`supplement_finalized.json` 标记补充产物完成，生成时间为 2026-11-12 16:15 北京时间。

远程查看状态可以使用下列命令。

```bash
cat /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112/status.json
tail -n 20 /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-20261112/campaign.log
```

## 检查与运行完成情况

三类神经基线已通过 CUDA 梯度更新与逐事件回放检查。BCE 的流式误差为 0，生成式 GRU 最大误差约 1.91e-6，TANDEM 适配版本约 5.22e-8。

已核对完成 2,700 个 M0 神经配置、100 个统计 LR，以及每个上下文的容量选择、三个 cohort 的评估和 complete.json。

## 联合偏移结果

以下先在承载内汇总五个站点折并平均种子，再对 10 个承载做宏平均。最差承载均为 AnyTLS。百分数对应未见承载且未见站点 cohort。

| 方法 | 方向 | Recall | 宏平均 FPR | 最差承载 FPR | FPR > 5% 承载数 |
|---|---|---:|---:|---:|---:|
| BCE GRU | up | 67.59% | 3.85% | 30.15% | 1/10 |
| BCE GRU | down | 67.11% | 2.72% | 21.49% | 1/10 |
| Generative GRU | up | 54.28% | 2.71% | 24.25% | 1/10 |
| Generative GRU | down | 31.85% | 1.18% | 4.97% | 0/10 |
| TANDEM order-1 GRU 适配 | up | 55.17% | 1.00% | 4.37% | 0/10 |
| TANDEM order-1 GRU 适配 | down | 48.34% | 1.25% | 4.10% | 0/10 |
| 统计 LR | up | 11.37% | 4.10% | 32.26% | 1/10 |
| 统计 LR | down | 50.67% | 2.83% | 26.96% | 1/10 |

按登记规则，BCE、统计 LR 的双方向与生成式上行属于最差承载超过 5% 的分支。生成式下行和 TANDEM 双方向属于最差承载 2%–5% 的分支。具体进入 M1 的决定由用户结合召回、区间和现实性评估作出。

summary.json 的 decision_reports 是上述决策统计，aggregates 保留等权上下文汇总。两种汇总方式的说明位于 aggregation_notes。

## 下一接手动作

补充规则已在远程 `supplement_protocol.json` 登记，登记时 M0 完成了 47/100 个上下文。每个方法、方向同时查看宏平均 FPR、最差承载 FPR 和 FPR 超过 5% 的承载个数。宏平均或最差承载处于 (2%,5%] 时进入 M1，成功标准为同主干 BCE 的 FPR 降低且召回不降。任一承载超过 5% 时进入高风险分支。宏平均和最差承载均不超过 2% 时结合召回进入部署评估。

Pure 站点多样性曲线已完成 100 个上下文、900 个新增 BCE 拟合，全部站点规模复用 M0。ToP 池固定。站点从 50 增加至全部时，联合偏移上行 Recall 从 54.31% 升至 67.42%，FPR 从 2.35% 升至 3.84%。下行 Recall 从 48.58% 升至 66.95%，FPR 从 0.98% 升至 2.71%。曲线表明增加 Pure 多样性提高了召回，联合偏移工作点仍有剩余问题。

M1 的环境尾部惩罚已通过三项单元测试，训练及评估运行数为 0。WS5 严格留一族已完成 30 个上下文、810 个神经配置与 30 个统计 LR。WS6 已完成 100 个 M0 上下文在固定 evaluation-only 快照上的评分和聚类指标。各项独立 handoff 见 [Pure 站点曲线](2026-11-12-paper3-m0-pure-site-curve-handoff.md)、[M1 准备](2026-11-12-paper3-m1-preparation-handoff.md)、[WS5](2026-11-12-paper3-ws5-handoff.md) 和 [WS6](2026-11-12-paper3-ws6-handoff.md)。

完整协议见 [M0 研究与实验计划](../../ideas/history/2026-11-12-paper3-m0-baseline-development-plan.md)。
