# Flow termination audit

本目录保存 candidate stream 的 FIN/RST/unknown 审计。它只确认传输层标记，不把 FIN/RST 自动解释为应用层正常结束，也不提供真实 arrival-order 证明。

详细结果见 [flow-termination-report-20261028.md](./flow-termination-report-20261028.md)。
