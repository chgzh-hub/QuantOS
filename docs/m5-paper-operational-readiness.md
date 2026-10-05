# M5 Paper Operational Readiness

M5-06 separates three facts that must never be conflated:

- **Health** says whether a process or dependency responds.
- **Readiness** aggregates existing Risk, Execution, Venue, Session, Runtime,
  Recovery, Reconciliation, authority, database, cache, and adapter facts.
- **Authorization** says whether explicit versioned human governance permits a
  transition to PAPER.

The readiness service does not reproduce component checks. It consumes their
typed outcomes and fails closed for durable-integrity, recovery,
reconciliation, authority, database, ledger, adapter, and kill-switch
blockers. Cache loss may be degraded only while PostgreSQL remains durable
truth.

Passing every engineering check does not authorize operation. M5-06 always
keeps `PAPER_ACTIVATION_AUTHORIZED`, `PAPER_ENABLED`, and `LIVE_ENABLED` false.

## Required matrix

The deterministic matrix covers database, migrations, Risk, authorization
ledger, Execution, Execution Recovery, Venue, Venue Recovery, Market Session,
Runtime, Runtime Recovery, market/model authority, reconciliation, kill
switch, adapter, account, cache, and governance.

`CLOSE_POSITIONS` automation remains explicitly unavailable:
`PAPER_CLOSE_POSITIONS_AUTOMATION_NOT_IMPLEMENTED`. The historical kill-switch
authorization-revocation policy gap remains retained rather than silently
changed in this milestone.
