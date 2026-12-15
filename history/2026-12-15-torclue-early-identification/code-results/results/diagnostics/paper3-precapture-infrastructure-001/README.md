# Paper#3 重抓前基础设施验证

状态：`development_infrastructure_validated`

本目录只记录不依赖正式新流量的工程验证。当前 Vast 不作为正式训练、验证、测试或论文结果来源。

## 已验证

- 数据契约：事件、元数据、标签三类逻辑字段分离；
- 单向 prefix：预算只按选定方向计数；另一方向 FIN/RST 不会更新当前方向终止状态；
- 顺序模式：`capture_order_replay` 与 `arrival_order` 接口分开；
- RQ3 指标：Prefix FPR、Terminal FPR、Ever-alert FPR、Unresolved Rate、Decision Cost；
- 基线 smoke run：绝对统计、因果前缀、配对目标、质量分离四个方法接口均可运行；
- manifest、pair split 和事件关联的 QA 检查。

## 正式数据规则

重抓后的数据集是唯一正式目标流量。当前旧流量只用于开发诊断和代码回归检查。
