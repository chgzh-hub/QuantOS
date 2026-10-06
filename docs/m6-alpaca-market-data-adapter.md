# M6 Alpaca Market Data Adapter

`AlpacaMarketDataAdapter` is a market-data-only implementation of the existing
provider-neutral operational feed contract. The transport is injected so tests
cannot accidentally use the public network. It supports typed quote and bar
normalization with Decimal values, immutable source identity, message sequence,
source timestamps, receive timestamps, and content hashes.

Feed identity is explicit: `TEST_ONLY`, `IEX_LIMITED`, `SIP_CONSOLIDATED`, or
`UNVERIFIED`, plus `STREAMING` or `LATEST_HTTP`. Streaming failure cannot silently
switch feed class or source mode. A capability mismatch fails closed.

Credentials are read only at runtime from `QUANTOS_ALPACA_API_KEY` and
`QUANTOS_ALPACA_API_SECRET` and are represented as secret values. They are never
logged, serialized into artifacts, stored in PostgreSQL, or committed. This
milestone found both variables missing, therefore no real request was made and
the smoke status is `NOT_RUN_CONFIGURATION_MISSING`.

`ALPACA_TRADING_API_ENABLED = NO`: the adapter exposes no order-submission,
paper-broker, or live-trading API. Current provider status is
`CONTRACT_READY_CONFIGURATION_PENDING`, not operational validation.
