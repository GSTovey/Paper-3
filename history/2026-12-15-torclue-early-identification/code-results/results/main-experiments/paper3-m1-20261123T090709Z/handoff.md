# G1 M1 与 C1、M1-rel 实测交接

运行 `paper3-m1-20261123T090709Z`；两个阶段各处理 144 个上下文。

未选出候选的上下文保留在选择记录中；配对子集结果不能代表完整矩阵。

- M1: {'selected': 71, 'no_eligible_weight': 73}
- C1: {'selected': 136, 'no_eligible_weight': 8}
- M1-rel: {'no_eligible_weight': 114, 'selected': 30}
- 12 轮内原始 max-T 轨迹始终未下降：312 项，逐项见 summary.json。
- C1 A/down: success=False; macro FPR=1.9925%; recall=74.0959%; missing=0
- C1 A/up: success=False; macro FPR=2.7149%; recall=74.5058%; missing=0
- C1 B/down: success=False; macro FPR=26.6088%; recall=64.4544%; missing=2
- C1 B/up: success=False; macro FPR=40.1915%; recall=60.7657%; missing=3
- M1 A/down: success=False; macro FPR=2.2451%; recall=64.3661%; missing=50
- M1 A/up: success=False; macro FPR=2.8459%; recall=74.3118%; missing=4
- M1 B/down: success=False; macro FPR=58.4234%; recall=79.3188%; missing=12
- M1 B/up: success=False; macro FPR=59.0539%; recall=78.1229%; missing=5
- M1-rel A/up: success=False; macro FPR=2.4472%; recall=72.1784%; missing=34
- M1-rel B/down: success=False; macro FPR=0.0360%; recall=19.9599%; missing=13
- M1-rel B/up: success=False; macro FPR=7.4385%; recall=55.3174%; missing=10
