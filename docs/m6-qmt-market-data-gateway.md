# M6 QMT Market Data Gateway

M6-03 defines an A-share operational market-data boundary; it does not deploy
or validate a real QMT environment. The frozen flow is:

```text
QMT / MiniQMT / XtData (Windows)
  -> Windows market-data-only gateway
  -> provider-neutral typed messages
  -> macOS QuantOS operational feed
```

The Windows process may connect, subscribe, normalize, hash, heartbeat,
reconnect, and deliver market facts. It must not run strategies, make risk or
execution decisions, submit orders, create Trades, mutate positions, or perform
portfolio accounting. The macOS core has no Windows-only SDK import.

Gateway identity includes a stable opaque gateway id and a per-process boot id.
Restart changes the boot authority: the old connection is invalid, subscriptions
must be re-established, and a fresh fact is required before readiness can
recover. Heartbeats distinguish process liveness from QMT connectivity,
subscription state, sequence, and market-fact freshness.

Source event time, gateway-received time, and QuantOS-received time are distinct.
Gateway wall time is operational audit evidence only and never replaces provider
event time. Messages retain an immutable content hash. Deployment is limited to
local or trusted LAN boundaries with no public unauthenticated endpoint. TLS or
shared-secret transport is a future contract option; secrets are never part of
domain messages or persisted artifacts.

The current transport status is `TRANSPORT_FOUNDATION_ONLY`. Real status is
`CONTRACT_READY_CONFIGURATION_PENDING` because no Windows QMT environment was
available to this task.
