# M3-06 Risk Audit Persistence

Risk calculation, explanation, and authorization are intentionally separate:

1. `VersionedRiskEvaluation` is the calculation result.
2. `VersionedRiskAuditRecord` is the immutable explanation of that result.
3. `RiskAuthorizationRecord` states whether the exact authority is eligible for a
   future execution handoff.

The repository persists all three in one transaction using the existing async
SQLAlchemy session convention. It does not introduce a second persistence stack.
Canonical JSONB preserves exact typed payloads while normalized identity, hash,
decision, intent, correlation, and status columns support reliable queries.

The audit record stores rule identity and order, outcomes, reason codes, limit
facts, measured values and thresholds contained by those facts, modification
proposals, and sanitized exception type/fingerprint. It never stores credentials,
API keys, environment dumps, or raw exception messages.

Read-only queries support authorization ID, evaluation ID, order-intent ID,
correlation ID, active eligibility, and decision/status. Therefore the service can
answer why an intent was authorized or rejected by reading durable history; it
must not rerun the old RiskEngine or infer missing facts.

Historical evaluation, audit, and authorization payloads are never updated in
place. Consumption and revocation are new typed events. Database-generated row
metadata is excluded from domain hashes and cannot define domain identity.

Migration `0008_risk_authorization_ledger` only creates the four ledger tables,
their constraints, indexes, and foreign keys. Its downgrade removes only those
new tables and does not alter pre-existing business data.
