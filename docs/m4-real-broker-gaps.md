# M4 Real-Broker Gap Registry

Current state:

- `REAL_BROKER_INTEGRATION = NOT_STARTED`
- `REAL_BROKER_IDENTITY = UNVALIDATED`
- `REAL_BROKER_CREDENTIALS = ABSENT`
- `LIVE_READINESS = NOT_EVALUATED`

Fake-broker tests validate broker-neutral protocol behavior, idempotency, acknowledgement ambiguity, retry/recovery, and fill/cancel foundations. They do not validate a real broker API.

The retained gaps are broker selection, authentication, account identity, real client-order-ID constraints, real fill-ID semantics, rate limits, cancellation semantics, order-status mapping, reconnect/session behavior, maintenance/outage behavior, real market-hours behavior, and compliance/governance. These gaps do not block M5 paper engineering, but none is considered resolved.

Application-level links provide sufficient traceability for paper engineering while preserving core-model gaps: OrderIntent strategy-version provenance remains application-level; core Order lacks authorization fields; core Trade lacks upstream execution fields; and real broker identity remains unvalidated.
