# M3-07 Failure Injection

The engineering-only `FailureInjector` uses 15 named enum faults. It has no random
timing and no production configuration path. Faults cover database lookup,
transaction and acknowledgement failure; Redis/cache loss; repository/service
restart; four stale-authority forms; missing ledger rows/events; duplicate
recovery; and tampered payloads.

The frozen evaluation registry contains 25 scenarios covering clean restart,
cache and dependency loss, reconnect, atomic rollback, acknowledgement retry,
accounting/valuation/policy/operational staleness, consumed/revoked/expired
authorization, orphan/tamper/event detection, accounting replay, valuation
rebuild, cache poisoning, duplicate/concurrent recovery, lifecycle startup,
degraded readiness, and read-only audit.

Tests use synthetic facts and a random temporary PostgreSQL database. Foreign
keys prevent orphan events. Transaction failure rolls back both the resulting
state and transition. Concurrent exact retries produce one semantic transition.
No long-lived development rows are corrupted.
