# User-provided Vast collection semantics

Date recorded: 2026-10-26 Asia/Shanghai

The researcher confirms the following facts about the self-collected Vast ToP and part of the Pure Proxy PCAPs:

1. Each saved PCAP corresponds to one successful website access under one connection condition.
2. Failed website accesses were not saved as PCAP files.
3. Proxy processing was configured through Clash or V2Ray, using a node corresponding to the target proxy protocol.

These statements establish the saved-PCAP success condition and the intended wrapper-generation mechanism. They do not yet identify the target TCP tuple(s) inside a PCAP, distinguish auxiliary/direct flows, or prove that every TCP stream in a saved PCAP inherits the ToP/Pure label.

Pending clarifications:

- whether each PCAP contains all client traffic during the successful access or only proxy-bound traffic;
- whether every stream using the configured proxy endpoint is the intended target stream;
- whether a redacted config or per-capture endpoint/listen-port mapping exists.

## Follow-up confirmation

The researcher additionally confirms:

4. Each PCAP contains all client traffic during the successful access.
5. Every TCP stream connected to the configured proxy endpoint is a target-flow candidate.
6. No connection logs or per-capture config mapping are available beyond the PCAP and website/protocol directory semantics.

The resulting flow manifest is therefore explicitly conditional on this operational definition and the paired common endpoint selector.
