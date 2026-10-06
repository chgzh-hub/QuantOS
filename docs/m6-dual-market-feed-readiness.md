# M6 Dual-Market Feed Readiness

`PaperDualMarketFeedCoordinator` routes an exact Instrument through its explicit
mapping and market binding. It preserves provider authority and rejects CN/US
cross-provider substitution.

Readiness is evaluated separately for CN and US across configured, connected,
subscribed, fresh, sequence-valid, authority-valid, scope-valid,
rule-authority-valid, and real-provider-validated dimensions. Aggregate readiness
is true only for every market required by the explicit scope. One ready market
never makes a dual-market scope ready.

The current scope is test-only and no real provider is configured:

- QMT: `CONTRACT_READY_CONFIGURATION_PENDING`
- Alpaca: `CONTRACT_READY_CONFIGURATION_PENDING`
- formal instrument allowlist: not configured
- real provider validation: not run because configuration is missing

Preflight V4 retains all activation blockers, including operational feed,
instrument allowlist, human governance approval, activation authority, and the
disabled Paper environment. Dry Run V4 always has
`actual_activation_allowed = false` and no economic side effects.

Engineering completion does not authorize operation:
`PAPER_ACTIVATION_AUTHORIZED = NO`, `PAPER_ENABLED = NO`, and
`LIVE_ENABLED = NO`.
