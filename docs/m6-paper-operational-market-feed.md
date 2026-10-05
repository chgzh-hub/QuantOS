# M6-02 Operational Paper Market Feed

Operational feed integration is not PAPER activation. Provider configuration is
not trading authorization. No real operational provider has been selected or
validated. Historical Tiingo/Alpha Vantage adapters are research acquisition
adapters and are not repurposed as operational feeds.

## Boundary

`OperationalPaperMarketDataProvider` defines identity/capabilities, connect,
disconnect, health, subscribe/unsubscribe and latest quote/bar acquisition.
Adapters own authentication, acquisition and normalization only. The service has
no order submission, fill, cost, Trade, Portfolio or risk-mark mutation methods.
`FakeOperationalPaperMarketDataProvider` lives in test fixtures and accepts only
`TEST_ONLY` identities. It cannot resolve operational readiness blockers.

Identity binds provider/version, OPERATIONAL_PAPER_FEED source class,
TEST_ONLY/PAPER environment, exact instrument pairs, schemas, timeframes and
contiguous-per-instrument/schema sequence semantics. Other provider sequence
semantics require a separately reviewed contract extension, not silent sorting.

## Normalization and admission

Quotes and Bars are immutable, hash-checked Pydantic domain objects. Prices and
sizes reject binary floats, NaN and infinity. Prices are positive, sizes and
volume nonnegative; quotes cannot cross and OHLC must be internally consistent.
Aware timestamps normalize to UTC. Provider event time, local received time and
database created_at remain distinct; ingestion never replaces event time.

Each message must match provider, bound M6-01 authority, numerical freshness
policy, current durable allowlist, subscription, schema and timeframe. Future,
stale, out-of-order, sequence-gap or conflicting identity messages fail closed.
Message identity is provider/session scoped. Reception timestamp is transport
metadata excluded from payload dedup identity. Exact retries do not write another
audit or re-establish readiness after reconnect. Gap state survives restart and
requires explicit future reconciliation, not fabricated missing observations.

M6-01's descriptive freshness contract is extended by an explicit immutable
`PaperMarketFeedOutagePolicy` numerical binding. No production thresholds are
chosen; fixture thresholds are TEST_ONLY.

## Context and execution boundary

Validated facts become `OperationalPaperMarketContext`, with provider/authority,
scope, policy, session and revision provenance. Existing M5 PaperMarketContext
and V2 explicitly describe synthetic engineering sources and remain unchanged.
Operational facts are never coerced into those synthetic authorities. This
milestone establishes the operational context boundary but does not wire it into
the venue or grant trading authorization. Future matching consumers must reacquire
context through `context_for_matching` and retain the separate governed execution
gate; a previously returned context is not a perpetual permission to execute.
Risk mark authority remains a different domain.

Audit and semantic session update commit atomically before accepted context is
published. Audit failure latches readiness off. Raw third-party payloads and
exception reprs are not retained. Safe error codes are exposed instead.

## Current integration status

- CONTRACT_READY
- TEST_ADAPTER_READY
- REAL_PROVIDER_CONFIGURED: NO
- REAL_PROVIDER_VALIDATED: NO
- Real Provider calls: 0
- PAPER/LIVE/activation authorization: NO
