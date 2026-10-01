# M4-06 End-to-End Failure Injection

The M4-06 injector is disabled by default and accepts only named, deterministic faults. Its 21 frozen boundaries cover authorization consumption, attempt/audit persistence, Order/link/lifecycle creation, pre-send submission, adapter acknowledgement loss, fill/Trade/link/lifecycle/accounting persistence, cancellation persistence, dependency outages, and restart.

The immutable evaluation registry contains 43 synthetic scenarios. It covers full and partial fills, partial-fill cancellation, all duplicate inputs, five acknowledgement-loss cases, restart after every major stage, database/Redis/adapter degradation, seven tamper classes, orphan prevention, concurrent recovery, trace queries, local replay, and readiness.

Retries are identified through durable business identities:

- execution start: request/attempt identity;
- Order creation: one execution-attempt link;
- submission: deterministic client order ID and durable pre-send record;
- fill: strong fill identity and one fill-to-Trade link;
- cancellation: one deterministic active cancellation;
- recovery: unique plan/issue/action audit identity.

Replay is local. It compares durable Order lifecycle, submission, fill/Trade, and accounting facts and never replays an external side effect. Any execution-chain, Order, submission, fill, or accounting divergence blocks readiness.
