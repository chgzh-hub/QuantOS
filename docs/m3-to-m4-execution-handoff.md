# M3 to M4 Execution Handoff

The only legal future ExecutionEngine input authority is a durable, audit-linked,
currently eligible `RiskAuthorizationRecord`, represented by a deterministic
`ExecutionAuthorizationEnvelope`. The envelope binds original and effective
intent hashes, the effective intent representation, modification provenance,
evaluation/audit identities, policy, accounting, valuation, market, operational,
and authorization-policy authority.

Envelope construction rechecks current authority, expiry, revocation, consumption,
durable-ledger availability, and Portfolio/Risk recovery readiness. REJECT,
invalid MODIFY, exceptions, stale authority, ledger outage, consumed/revoked/
expired authorization, and degraded recovery all fail closed. Cache-only PASS is
never accepted.

Authorization is single-use. M4 must atomically—or through an explicitly safe
recoverable equivalent—combine AVAILABLE-to-CONSUMED transition with creation of
the first execution-side fact. It must not consume and lose an execution attempt,
nor create an Order before successful consumption. The current environment is
`DISABLED`; human, PAPER, and LIVE authorization are all `NOT_GRANTED`.

M4-01 may engineer ExecutionEngine architecture, ExecutionRequest, envelope
validation, consumption foundation, OrderFactory boundary, idempotency, and
failure states. It must reuse core `Order` and `Trade`. Broker selection and real
Broker behavior remain outside this closure.
