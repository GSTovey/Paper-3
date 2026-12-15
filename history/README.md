# Paper#3 研究归档

[当前研究方向](../docs/ideas/2026-12-15-torclue-cross-carrier-framework.md) · [当前登记](../docs/ideas/torclue-method-registry.json)

## 2026-12-15 早期识别阶段结项

**2026-12-15 清理已完成。** 归档后按[批准清单](2026-12-15-prune-scope.csv)移除 260 个普通文件与 7 个符号链接，合计 219,966,800 字节。清理前的清单用于追溯，保留范围以[操作记录](2026-12-15-operations.jsonl)中的完成项为准。[已清理文件的原提交链接](2026-12-15-references.md) · [操作和同步日志](../docs/summaries/2026-12-15-torclue-archive-and-direction.md)

本次把本地工作区原有的 README、docs、code-results 和 paper-writing 整体移至 [2026-12-15-torclue-early-identification](./2026-12-15-torclue-early-identification/)，包括当时未提交的工作和原先各层的历史材料。保留原内部相对路径、旧文件名与文件哈希。原 README 中的“当前”只代表归档时点。AGENTS.md 保持在根目录，另存原研究任务段。未改动远端原始记录、Git 历史及其他论文仓库。

| 要找的内容 | 入口 |
|---|---|
| 归档时工作区概况 | [旧项目入口](./2026-12-15-torclue-early-identification/README.md) · [原研究任务段](./2026-12-15-torclue-early-identification/research-instructions.md) · [历史研究和数据来源](./2026-12-15-torclue-early-identification/docs/history/README.md) |
| 冻结原稿 | [英文 PDF](./2026-12-15-torclue-early-identification/paper-writing/latex/paper3.pdf) · [英文 LaTeX](./2026-12-15-torclue-early-identification/paper-writing/latex/paper3.tex) · [中文 LaTeX](./2026-12-15-torclue-early-identification/paper-writing/latex/paper3-zh.tex) · [绘图](./2026-12-15-torclue-early-identification/paper-writing/figures-drawing/) · [手绘素材](./2026-12-15-torclue-early-identification/paper-writing/hand-drawn/) |
| 旧方法、代码与结果 | [原登记](./2026-12-15-torclue-early-identification/docs/ideas/torclue-method-registry.json) · [原代码](./2026-12-15-torclue-early-identification/code-results/code/) · [实验结果](./2026-12-15-torclue-early-identification/code-results/results/) |
| 旧实验归属 | [原稿审查](./2026-12-15-torclue-early-identification/docs/summaries/torclue-experiment-review.md) · [已知代理下的等待策略](./2026-12-15-torclue-early-identification/docs/summaries/2026-12-15-torclue-wait-tuning.md) · [未知代理四类开发数据](./2026-12-15-torclue-early-identification/docs/summaries/2026-12-15-torclue-unknown-proxy.md) |
| 方向变更依据 | [观察起点讨论](./2026-12-15-torclue-early-identification/docs/ideas/2026-12-15-torclue-observation-point-and-start.md) · [跨路径构思](./2026-12-15-torclue-early-identification/docs/ideas/2026-12-15-torclue-cross-path-evidence.md) |
| 归档核查 | [逐项清单](./2026-12-15-torclue-early-identification/inventory.csv) · [归档时间、基准提交与原工作区状态](./2026-12-15-torclue-early-identification/snapshot.json) · [跨项目引用索引](./2026-12-15-torclue-early-identification/external-links.md) |

原工作树包含 1,539 个普通文件、13 个符号链接和 250 个目录。清单对普通文件记录内容 SHA-256，对符号链接记录目标字符串 SHA-256。清单不含后来生成的归档索引和元数据。系统隐藏文件随目录留在本机。

原文中通往大论文、知识库、NestTor 和 TorVerse 的跨项目相对链接需要从上表的跨项目引用索引打开。旧文档中的根相对命令从本批归档目录执行。下列命令只读核对旧稿，使用项目根目录作为初始工作目录。

```sh
cd history/2026-12-15-torclue-early-identification
python3 -B code-results/code/evaluation/torclue_frozen_state_audit.py
python3 -B code-results/code/evaluation/torclue_comparison_review.py
```

需要独立查阅当时的目录结构时，直接以本批归档目录为根。若要重建旧工作区，可在空目录中按清单恢复留存文件，再从清理清单所列的原 Git 提交补齐需要的旧文件，结合原研究任务段与现行通用目录规则使用。不要覆盖当前工作区。
