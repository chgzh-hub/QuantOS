# M6-04 QMT Operational Validation

QMT/MiniQMT/XtData remains behind the M6-03 gateway boundary. The macOS core
does not import a Windows-only SDK, and the gateway has no strategy, risk,
execution, order, trade, or accounting authority.

## Discovery result

The current task process has no complete QMT runtime configuration category.
Only presence/format states were inspected; no endpoint value, gateway identity,
transport secret, account identifier, or session credential was printed or
persisted.

- Endpoint configured: no
- Gateway reachable: not tested
- Heartbeat valid: not tested
- Provider connected: not tested
- 510300 mapping validated: no
- 159915 mapping validated: no
- Real market data validated: no
- Provider calls: 0
- Trading calls: 0
- Outcome: `NOT_RUN_CONFIGURATION_MISSING`
- Readiness: `QMT_CONFIGURATION_PENDING`

## Required future evidence

A future separately authorized validation must establish endpoint reachability,
heartbeat and gateway identity, provider family, exact QMT symbols, candidate
scope subscription, timestamp/sequence/freshness, authority binding, and a safe
reconnect. It must remain market-data-only and produce sanitized append-only
evidence. Contract or fake-provider tests cannot satisfy this gate.
