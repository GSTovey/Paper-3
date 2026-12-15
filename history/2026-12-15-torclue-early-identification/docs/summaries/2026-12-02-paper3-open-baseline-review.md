# Paper#3 对比方法的开源核验与 2026 年采用情况

2026-12-02

## 四项待补方法

先查 `Traffic_Papers` 的 `08-comparisons/open-source-registry.md` 和论文卡。DecETT 与 Tracegram 已有仓库入口。再核对作者的代码发布、论文及可访问的官方补充材料。准入要求是代码有明确许可，提供处理自有数据的预处理、训练和评分实现，并具备所需权重或可重新生成权重的训练链。

| 方法 | 核验结果 | 本轮决定与来源 |
| --- | --- | --- |
| SETTDM | 可获取期刊原文。按名称、DOI、作者和中文标题查阅后，未确认官方源代码或训练包。 | 暂缓。[四川大学学报原文](https://science.scu.edu.cn/zh/article/doi/10.19907/j.0490-6756.2024.032001/) |
| DecETT | 公开仓库提供已训模型、部分 V2Ray 数据和评估入口。`main.py` 加载模型并测试，仓库无完整训练入口或许可证。 | 暂缓。[仓库说明](https://github.com/DecETT/DecETT) · [评估入口](https://github.com/DecETT/DecETT/blob/592330d552c2e558764191a7c2b291b765c579d9/main.py#L45-L97) |
| FG-SAT | TIFS 正文和 arXiv 预印本可查。未确认作者发布的 Flow Graph 构图、JSD 筛选与 GraphSAT 训练实现。 | 暂缓。[作者存档的 TIFS 原文](https://weihang-wang.github.io/papers/FG-SAT.pdf) · [arXiv 版本](https://arxiv.org/abs/2408.14122) |
| Tracegram | 有 MIT 许可及预训练、分类组件。核对 GitHub `v1.0` 和对应的 Zenodo 压缩包目录，两处均缺 README 中的 `train_pretrain.py` 和 `train_trace_cls.py`。实际预训练脚本依赖未随包发布的初始检查点，特征提取配置引用的 encoder 权重也缺失。 | 暂缓。[GitHub v1.0](https://github.com/YuchenZhang-Academic/Tracegram/releases/tag/v1.0) · [Zenodo 工件](https://zenodo.org/records/17978903) · [实际预训练依赖](https://github.com/YuchenZhang-Academic/Tracegram/blob/bbe3edf9628bae702bc7ef522647bd923caf9c36/net3_flow_linear_cls_att/main2_pre.py#L7-L41) · [encoder 配置](https://github.com/YuchenZhang-Academic/Tracegram/blob/bbe3edf9628bae702bc7ef522647bd923caf9c36/dataset_pre_phase1/config.py#L12-L13) |

Mamba 系列沿用已迁入的 **NetMamba（ICNP 2024）**，对应上一轮的预训练权重校验与 CUDA 合成输入验证。[迁移记录](2026-12-01-paper3-baseline-reuse-audit.md)

## 2026 年论文中的基线采用情况

按任务相关性抽查 13 篇正式出版的加密流量分类、检测与跨条件评价论文。每篇每方法计一次，只取结果表或正文明确报告的对照。作者注明的任务适配计一次，版本分开计。频次的分母为这 13 篇定向样本。BPF-DAG 按 TIFS 2026 年第 21 卷计入。知识库标为 2026 的 *Less is More* 实为 WWW 2025 Companion，已排除。[作者项目页](https://cgi.cse.unsw.edu.au/~ntciq/research/lim/)

| 方法 | 采用篇数 | 报告实验的论文 |
| --- | --- | --- |
| ET-BERT | 10/13 | Tracegram、HF-Transformer、UTFormer、BPF-DAG、MambaTIG、TACO、GenETC、TraCare、HyTMTC、CTT |
| YaTC | 7/13 | HF-Transformer、BPF-DAG、TACO、GenETC、TraCare、HyTMTC、CTT |
| TrafficFormer | 5/13 | Tracegram、HF-Transformer、UTFormer、GenETC、HyTMTC |
| FS-Net | 5/13 | Synecdoche、MT-DEGCL、TACO、TraCare、CTT |
| TFE-GNN | 4/13 | MT-DEGCL、BPF-DAG、MambaTIG、GenETC |
| GraphDApp | 4/13 | HF-Transformer、MT-DEGCL、MambaTIG、BPF-GNN |
| TSCRNN | 4/13 | MT-DEGCL、BPF-DAG、GenETC、CTT |
| AppScanner | 4/13 | BPF-DAG、GenETC、TraCare、CTT |
| Deep Packet | 3/13 | MambaTIG、GenETC、CTT |
| FlowPrint | 3/13 | TraCare、HyTMTC、CTT |
| NetMamba | 2/13 | MambaTIG、HyTMTC |
| PERT | 2/13 | HF-Transformer、TACO |

论文和原文位置如下，方法名称采用实际实验表中的含义。UTFormer 表 VI 使用的是 NetMamba+，表中的 NetMamba 两次采用来自 MambaTIG 和 HyTMTC。

| 论文 | 发表场所 | 实验位置 | 来源 |
| --- | --- | --- | --- |
| Tracegram | USENIX Security | §5.2，表 2，按流编码后做均值池化 | [原文](https://www.usenix.org/system/files/usenixsecurity26-qu.pdf) |
| HF-Transformer | INFOCOM | §IV，表 III–IV | [原文](https://doi.org/10.1109/INFOCOM59046.2026.11571583) |
| Synecdoche | INFOCOM | 表 II，离线参照 | [原文](https://doi.org/10.1109/INFOCOM59046.2026.11571501) |
| UTFormer | TIFS | 表 VI | [原文](https://doi.org/10.1109/TIFS.2026.3711855) |
| MT-DEGCL | TIFS | 表 III–VI | [原文](https://doi.org/10.1109/TIFS.2026.3664007) |
| BPF-DAG | TIFS | 表 V–VII，正式卷为 2026 | [原文](https://doi.org/10.1109/TIFS.2025.3643127) |
| MambaTIG | TDSC | 表 III | [原文](https://doi.org/10.1109/TDSC.2026.3712032) |
| TACO | TDSC | §6.2，表 2 及正文报告的表 VII 对照 | [原文](https://doi.org/10.1109/TDSC.2026.3677663) |
| GenETC | TDSC | 表 IV–V | [原文](https://doi.org/10.1109/TDSC.2026.3741875) |
| TraCare | TDSC | 表 VII | [原文](https://doi.org/10.1109/TDSC.2026.3725472) |
| BPF-GNN | TNSM | 表 II–III，GraphDApp 使用论文标出的适配版 | [原文](https://doi.org/10.1109/TNSM.2026.3671203) |
| HyTMTC | TNSM | 表 V | [原文](https://doi.org/10.1109/TNSM.2026.3725912) |
| CTT | TSC | 表 III–V | [原文](https://doi.org/10.1109/TSC.2026.3664705) |

## 适合补入的对比

1. **TrafficFormer（5/13）优先。** 作者的 MIT 仓库有流量预处理、预训练和微调入口，官方预训练权重链接可访问。NestTor 的 `extended_baselines_617/trafficformer` 已保存种子 0、1、2 的训练记录及官方权重 SHA-256。它是这批补充方法里最容易复用的强基线。[官方代码](https://github.com/IDP-code/TrafficFormer) · [公开权重](https://drive.google.com/file/d/1pR6ZaWE7MWFDQWiF4LDzSyjSq0Gj3kV7/view)
2. **TFE-GNN（4/13）作为图模型对照。** 官方 Apache-2.0 仓库包含 PCAP 预处理、构图、训练和测试。TorVerse 服务器检出与公开提交 `e62cb9f1e8b5` 一致，`torverse-complete-rerun-001/identity_clean_001/tfegnn13.log` 记录种子 13 完成并保存模型。原实现限定 TCP PCAP，适合 Paper#3 的 TCP 共同队列。[官方代码与输入说明](https://github.com/ViktorAxelsen/TFE-GNN)
3. **FS-Net（5/13）保留为备选。** NestTor 已有包含重建损失的自有复现，源码已随 NestTor 迁入 Paper#3。公开的 WSPTTH 版本未标许可证，另一份 LGPL 实现省略了原方法的重建损失。按本轮完整开源口径暂不新增。[WSPTTH 版本](https://github.com/WSPTTH/FS-Net) · [LGPL 版本的模型说明](https://github.com/RadionBik/ML-based-network-traffic-classifier/tree/50b94a4a14109709a9913440055df87a738a6c06/fs_net)

访问或窗口层面的低成本参照可沿用 Tracegram §5.2 的做法。用迁入的 ET-BERT 独立编码窗口内的流，对同一窗口的嵌入做均值池化，再用源侧窗口标签训练二分类头。这个对照可直接检验简单跨流汇总的竞争力。[USENIX Security 2026 原文](https://www.usenix.org/system/files/usenixsecurity26-qu.pdf)
