# Paper#3 项目目录规则

本文件是本项目的目录和文件流转规则。用户当前指令优先于本文件；任何删除操作必须得到用户单独授权。

## 论文命名

本项目的方法统一命名为 `TorClue`，论文英文题目为 **TorClue: When Can Proxy Traffic Reveal the Presence of Tor?**。正文、图表、代码、实验记录及归档统一使用这一名称。文件路径、程序标识符和命令行参数使用小写 `torclue`。

## 当前研究任务

当前处于 **Scientific Content Frozen**。实验、模型、数据划分和方法流程已冻结，以[定稿 PDF](./paper-writing/latex/paper3.pdf)、[论文重构蓝图](./docs/ideas/torclue-manuscript-reconstruction-blueprint.md)、[七章提纲](./docs/ideas/torclue-final-paper-outline.md)和[投稿前综合报告](./docs/summaries/2026-12-07-torclue-manuscript-refinement-report.md)为入口。方向段和单元只用观察范围内的可见事件确认。真实阶段、应用时钟、离线状态、绝对长度和规模等强标识仅用于证据核查，推理遵循既有受限输入规则。[方案归档](./docs/history/README.md#方案归档)

## 1. 根目录规则

根目录只保留：

- `AGENTS.md`：项目规则；
- `README.md`：项目入口和当前状态；
- 四个固定二级目录：`docs/`、`code-results/`、`paper-writing/`、`history/`；
- 尚未完成归档的既有文件。新文件不得直接散落在根目录。

已有文件不自动移动、改名或覆盖；已经获得明确授权的迁移按本文件的归属规则执行。

## 2. 固定目录骨架

```text
Paper#3/
├── docs/
│   ├── ideas/
│   │   └── history/
│   ├── summaries/
│   │   └── history/
│   └── history/
├── code-results/
│   ├── code/
│   │   ├── main-model/
│   │   ├── data-processing/
│   │   ├── ablation/
│   │   ├── evaluation/
│   │   └── history/
│   ├── results/
│   │   ├── main-experiments/
│   │   ├── ablation/
│   │   ├── diagnostics/
│   │   └── history/
│   └── history/
├── paper-writing/
│   ├── latex/
│   │   └── history/
│   ├── figures-drawing/
│   │   └── history/
│   ├── hand-drawn/
│   │   └── history/
│   └── history/
└── history/
```

目录可扩展，但不能通过 `current/`、`new/`、`old/`、`final/`、`v2/`、`misc/` 等临时或版本目录扩展。需要新类别时，先更新本文件，再创建目录。

## 3. `docs/`

- `ideas/`：前期构思、问题定义、机制假设、研究路线和讨论稿。
- `summaries/`：阶段性总结、收敛结论、决策记录和工作交接材料。
- `history/`：已经被替代或暂时无法归类的文档。
- 构思类文件按“时间戳或讨论批次 + 文档类型”组织，使文件顺序反映思维演化。具体文件命名格式暂不进一步固定。
- 一次新的实质性讨论建立新的批次文件；阶段总结可以在当前总结文件中更新，旧版本只在确有比较价值时放入对应 `history/`。

## 4. `code-results/`

本地代码用于审计、复核、绘图前处理和结果分析；正式实验默认在远程服务器运行。本地不存放原始数据全集、模型检查点、远程运行产生的完整日志或可由远程源重新取得的大型中间文件。

### `code/`

- `main-model/`：主模型及其必要的审计代码。
- `data-processing/`：数据清洗、转换、切分和特征处理。
- `ablation/`：消融实验及其专用代码。
- `evaluation/`：评估、统计、表格和结果复核代码。
- `history/`：停用或无法归类的代码。

本地默认不运行远程实验代码。需要本地运行时，必须是明确的审计、分析、绘图或小规模复核任务。

### `results/`

- `main-experiments/`：主实验结果。
- `ablation/`：消融结果。
- `diagnostics/`：失败分析、边界审计、数据质量检查和诊断结果。
- `history/`：已被替代或暂时无法归类的结果。

每份可复用结果都必须能追溯到远程运行来源，至少记录远程代码版本或运行标识、数据/划分、随机种子、关键配置、生成时间和结果状态。未完成、失败或仅供诊断的结果不得写成正式结论。

## 5. `paper-writing/`

### `latex/`

论文源文件、模板、参考文献、样式文件和需要交付的 PDF 统一放在这里。源文件层级保持扁平，不建立 `current/`、`new/`、`submission/` 等语义版本目录。`history/` 只存放退役模板或不再作为当前源的材料。

编译缓存、日志和临时文件不得散落到源文件层级；如工具需要持久化构建目录，只允许使用明确标记的技术构建目录，并且不得把它当作新的论文版本。

### `figures-drawing/`

存放本地 Python 绘图代码、绘图所需的小型派生数据、可复现的中间产物和当前图表输出。图中的数据和标签必须来自已确认的结果，不在这里创造实验数字。`history/` 存放退役图稿或不可归类材料。

### `hand-drawn/`

存放手绘主图、动机图和 pipeline 图的素材、可编辑源文件及导出版本。这里不放实验代码、实验结果或 LaTeX 主文档。`history/` 存放退役图稿。

## 6. `history/`

根目录 `history/` 是归档和隔离区，适用于已经废弃、暂时无法判断归属或不应进入当前工作流的文件。它不是活动工作区；放入其中的文件不得被当前结论默认引用。归档不等于删除，任何清理或删除仍需用户单独授权。

## 7. 通用流转规则

1. 新文件先确定唯一归属目录，再创建；不因讨论方便在多个目录复制同一份主文件。
2. 一个成果保留一个当前可编辑源；PDF、图片、表格等属于由源文件生成的派生物。
3. 远程实验的权威结果保留来源信息；本地整理后的副本不能替代远程原始证据。
4. 发现文件暂时无处可放时，先放根目录 `history/`，同时在后续整理时补充归属；不要新建 `temp/` 或 `misc/`。
5. 未经用户明确授权，不删除、清空、覆盖或批量迁移已有文件。
