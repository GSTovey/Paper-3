# Paper#3 补充基线接入记录

2026-12-02

TrafficFormer、TFE-GNN 和 ET-BERT 窗口均值池化已接入远程 `/mnt/data/zcx/paper3/code/evaluation/comparative-baselines/`。本轮验证使用合成输入。正式访问与窗口对比沿用原方案的共同观测边界、站点划分和源侧工作点。[开源核验及入选依据](2026-12-02-paper3-open-baseline-review.md)

## TrafficFormer

- `trafficformer/upstream/` 为官方提交 `6d0ba64d82e74fb130c6c7301ef20885dbfbdf29`。`trafficformer/nesttor/` 存放原训练和评分入口及 NestTor 的历史运行元数据，历史训练入口校验原队列规模。[官方源码](https://github.com/IDP-code/TrafficFormer/tree/6d0ba64d82e74fb130c6c7301ef20885dbfbdf29)
- `trafficformer/assets/pre-trained_model.bin` 为官方非 MoE 预训练权重，SHA-256 `be9dcc1e0c6b68db005e506adf13a2d937a2f3982539a2c8a58f78c55af0d5ce`，与 NestTor 归档一致。服务器直连下载超时后，从本机流式传入官方 ZIP，解包及权重校验在服务器执行。[官方权重](https://drive.google.com/file/d/1pR6ZaWE7MWFDQWiF4LDzSyjSq0Gj3kV7/view)
- `zcx-etbert` 环境中载入全部 197 个骨干张量，完成一次 CUDA 参数更新和两条合成流的评分。验证使用 NestTor 的原生模型加载与评分函数，序列长度 320，种子 13。

## TFE-GNN

- `tfegnn/upstream/` 复用 TorVerse 中的官方提交 `e62cb9f1e8b573ae962b0e605f50a1f0daeef1e2`，包含 PCAP 预处理、双图构建、训练和测试。原生 PCAP 接口使用 TCP。[官方源码](https://github.com/ViktorAxelsen/TFE-GNN/tree/e62cb9f1e8b573ae962b0e605f50a1f0daeef1e2)
- `tfegnn_py310` 环境中用模拟的报头及载荷数组构图，执行上游训练入口的一轮 CPU 训练，再重载检查点并评分。训练包含四条合成流，评分使用另外两条，每流 50 个包位，种子 32。首轮验证在保存 DGL 图时传入了 `Path`，按上游接口改传字符串后通过。

## ET-BERT 窗口均值池化

`paper3_etbert_window_pool.py` 复用 TorVerse 的 ET-BERT 字节分词和官方预训练权重。它提取每条外层流的 768 维 `[CLS]` 表示，在窗口内等权平均，在源窗口上拟合逻辑回归。验证覆盖跨批次合并、站点重叠拒绝、评估窗口输入，以及无可编码流时保留该窗口并输出空分数。[本地执行入口](../../code-results/code/evaluation/paper3_etbert_window_pool.py)

| 输入或输出 | 文件字段 |
| --- | --- |
| 源窗口 CSV | `sample_id,site,label`，其中 ToP 为 1、Pure Proxy 为 0 |
| 评估窗口 CSV | `sample_id,site` |
| 源与评估的流 TSV | `sample_id,flow_id,text_a`，`text_a` 为对应窗口内流的 ET-BERT 字节 bigram |
| `scores.csv` | `sample_id,encoded_flows,score`，每个评估窗口一行 |

## 运行溯源

验证均由远程 `tmux` 启动，使用明确的 Conda 环境前缀。脚本、日志、退出状态和合成输入位于 `/mnt/data/zcx/paper3/data/results/diagnostics/`。

| 验证项 | 运行目录 |
| --- | --- |
| TrafficFormer | `paper3-baseline-trafficformer-smoke-20261201T174552Z` |
| TFE-GNN | `paper3-baseline-tfegnn-smoke-20261201T174343Z` |
| ET-BERT 窗口池化 | `paper3-baseline-addons-smoke-20261201T174208Z` 的 `etbert.log` 和 `etbert-window-mean/` |

`trafficformer/sources.sha256` 和 `tfegnn/sources.sha256` 已核对全部迁入的源码与小型元数据。窗口池化脚本的远程副本也与本地源文件逐字节一致。
