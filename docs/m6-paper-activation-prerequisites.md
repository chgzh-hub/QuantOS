# M6 Paper Activation Prerequisites

M6-01 prepares activation prerequisites; it does not activate Paper trading.
The frozen minimum scope is the internal durable Paper venue, `MARKET` and
`LIMIT`, `DAY` only, an explicit instrument/exchange allowlist, an operational
non-synthetic Paper feed, exact authority bindings, and explicit human approval.
GTC and automated `CLOSE_POSITIONS` are outside this minimum scope.

`PaperActivationPreflightV2` reports structured results for M5 closure,
database, migrations, risk, revocation, recovery, venue, runtime,
reconciliation, account, policies, models, feed, scope, kill switch,
governance, activation authority, startup checks, and LIVE disablement. Health,
technical readiness, approval, and activation authority are separate facts.

The current unresolved activation prerequisites are:

- operational Paper market-data authority;
- explicit instrument allowlist;
- human governance approval;
- Paper activation authority;
- Paper environment enablement.

Accordingly, the state is
`M6_PAPER_ACTIVATION_PREREQUISITES_PARTIALLY_REMEDIATED` and the handoff is
`READY_FOR_NEXT_ACTIVATION_PREREQUISITE_MILESTONE`. `PAPER_ACTIVATION_AUTHORIZED`,
`PAPER_ENABLED`, and `LIVE_ENABLED` all remain `NO`.
