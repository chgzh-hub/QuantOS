# M5-05 Paper Runtime Orchestration

The Paper runtime is an engineering-only orchestration boundary. It decides when
to call existing Risk, Execution, Submission, Fill, Trade, Accounting, Venue,
Cancellation, Reconciliation, and Recovery services. It is not a new economic
authority and does not create Orders, Trades, fills, positions, or cash effects.

`PaperRuntimeSession`, `PaperVenueSession`, and `PaperMarketSession` are distinct
identities. A runtime session binds one durable venue session, one or more
single-instrument market sessions, the account/policy/model/market-authority
hashes, an explicit runtime clock, and a versioned runtime policy.

The environment is always `SIMULATION`. `PAPER_ENABLED = NO` and
`LIVE_ENABLED = NO`. Runtime readiness means only `READY_FOR_ENGINEERING_RUN`;
it does not grant PAPER or LIVE authority.

The production recovery source is PostgreSQL `paper_runtime_sessions` plus the
append-only `paper_runtime_events` ledger. An in-memory repository exists only
for deterministic tests and is never the durable authority.
