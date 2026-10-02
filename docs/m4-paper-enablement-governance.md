# M4 Paper Enablement Governance

`PAPER_ENABLED = NO`. Implementation alone cannot change this state.

PAPER activation requires all of the following: M4 completion, an implemented PaperBrokerAdapter, immutable versioned PaperExecutionPolicy, opaque paper account identity, explicit market-data authority, versioned fill model, defined cancellation semantics, passing recovery tests, a separate versioned governance activation, and independently disabled LIVE.

Environment variables cannot escalate `DISABLED → PAPER` or `PAPER → LIVE`. PAPER authority must be explicit and versioned. PAPER and LIVE authorization are separate decisions, and replacing a paper endpoint with a real endpoint is never a valid route to LIVE.

PaperExecutionPolicy must identify adapter, environment, fill, latency, commission and execution-assumption models, supported orders, cancellation semantics, randomness policy, and immutable hash. M4-07 invents no commission, spread, latency, fill probability, or participation-rate values. Any future randomness requires an explicit seed, model version, and scenario identity.
