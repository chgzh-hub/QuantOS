# M3-07 Recovery Readiness

Health and readiness are distinct. A process can remain healthy enough to report
status while Portfolio/Risk recovery is `NOT_READY`.

- `NORMAL`: PostgreSQL facts recovered, ledger valid, Redis available, and
  reconciliation consistent.
- `RISK_LEDGER_DEGRADED`: risk/cache dependency recovery is incomplete.
- `PORTFOLIO_RECOVERY_DEGRADED`: durable portfolio recovery is incomplete.
- `BLOCKED`: PostgreSQL authority is unavailable or reconciliation is stale.

PostgreSQL outage yields `AUTHORIZATION_LEDGER_UNAVAILABLE`; cached PASS never
becomes ELIGIBLE. Redis loss cannot erase PostgreSQL risk history and does not
grant new eligibility. When PostgreSQL is readable, audit query may remain
available even while execution readiness is false. Reconnect reloads existing
facts and exact retries do not duplicate them.

`execution_allowed` remains false throughout M3-07. READY means only that the
recovery foundation is suitable for the separately governed M3-08 handoff work;
it grants no human, PAPER, LIVE, Broker, or execution permission. The three known
traceability gaps remain: OrderIntent strategy_version, Order risk_decision_id,
and Trade upstream linkage. 2027 remains NOT_FETCHED / NOT_OBSERVED.
