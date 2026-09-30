# M4 Authorization Consumption

## Atomic start

M4-01 uses one existing SQLAlchemy `AsyncSession` and one PostgreSQL transaction
for all three durable facts:

```text
RiskAuthorizationEvent(CONSUMED)
+ ExecutionAttempt
+ ExecutionAuditRecord
```

The authorization row is selected `FOR UPDATE`. The transaction then recovers
its linked evaluation/audit/event history, derives current state, reruns M3
execution eligibility, reconstructs the authoritative M3-08 envelope, and
compares all request bindings. Only then does it append the consumption event.

If failure occurs before consumption, after consumption but before attempt, or
after attempt but before audit, the session rolls back everything. This forbids
both consumed-without-fact and fact-without-consumption normal outcomes.

## Durable idempotency

The durable identity binds:

- authorization ID;
- execution request ID and hash;
- effective intent hash;
- explicit environment;
- envelope and execution-policy hashes.

There is one attempt per authorization and one per semantic request. After a
successful commit, an exact retry—including simulated lost acknowledgement—loads
the existing attempt and audit and returns `ALREADY_STARTED`. It does not append
a second consumption event or attempt.

Concurrent workers serialize on the authorization row lock. One creates the
facts; the other observes the committed facts and returns the same attempt. A
same-authorization request with different semantics is
`EXECUTION_IDENTITY_CONFLICT`.

## Recovery anomalies

If a consumed authorization has no attempt, the repository reports
`CONSUMED_WITHOUT_EXECUTION_FACT` and requires recovery. If an attempt exists but
the authorization is not consumed, it reports
`EXECUTION_FACT_WITH_UNCONSUMED_AUTHORIZATION`. Neither anomaly is repaired by
inventing a new attempt or by rewriting history.

Restart recovery reads attempts by attempt ID, execution request ID,
authorization ID, or correlation ID and validates immutable payload hashes.
The database, not cache state, remains authoritative.

## Eligibility and modified intent

The recheck binds policy, accounting, valuation, market, operational state,
intent, expiry, revocation, consumption, recovery readiness, and durable ledger
availability. Any uncertainty blocks. A MODIFY authorization carries its exact
historical effective intent through the envelope and request; ExecutionEngine
never regenerates the original unsafe intent from Strategy.

M4-01's 25 synthetic scenarios cover disabled/simulation environments, retry,
concurrency, rejection/revocation/expiry, authority mismatches, recovery and
ledger outage, transaction failure, acknowledgement loss, tampering, modified
intent, restart, audit retrieval, and deterministic replay.
