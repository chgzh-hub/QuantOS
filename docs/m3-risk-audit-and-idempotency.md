# M3 Risk Audit and Idempotency

M3-01 makes risk evaluation reproducible and auditable without treating EventBus as
persistent truth. The models and artifact store are append-only in intent; database
persistence is deferred because the existing traceability gaps require a focused
domain review before execution integration.

## Deterministic identity

The idempotency identity binds:

- `order_intent_id`
- policy UUID, version, and policy hash
- portfolio snapshot canonical hash
- approved market-context canonical hash

Canonical JSON and SHA-256 produce the key. A repeated call with the same context
returns the same in-memory evaluation object and does not re-run rule effects. A key
reused with a different context fails safe with `IDEMPOTENCY_CONFLICT`. Changing the
policy, portfolio snapshot, or approved market context changes the identity.

The approved market context is supplied to RiskEngine; RiskEngine performs no
provider or network call. All timestamps are timezone-aware UTC and all financial
values use `Decimal`.

## Audit record

`RiskAuditRecord` binds correlation ID, evaluation identity/hash, intent identity,
context hash, policy authority, ordered rule identities/outcomes, reason codes, final
decision identity/outcome, UTC timestamp, and its own deterministic hash. It does not
store exception messages, credentials, tokens, provider URLs, or arbitrary sensitive
payloads.

`RiskEvaluation` retains every ordered rule result and the final `RiskDecision`.
Machine risk output remains distinct from human approval and live authorization.
EventBus may notify in-process consumers, but domain/database persistence—not an
ephemeral event stream—is the eventual audit source of truth.

## Failure safety

- normalization ambiguity and zero-equity percentage normalization raise explicit
  errors rather than producing an executable result;
- unknown or mismatched policy authority rejects;
- missing registered rule rejects;
- rule exceptions become sanitized `RULE_EXCEPTION` rejections;
- modification conflicts reject;
- duplicate and stale intents reject under the current testing policy;
- audit/artifact identity mismatch, partial artifact sets, and tampering fail closed.

## Frozen audit artifact

- audit foundation hash: `9b7c6bd504ce302c54fa95da2f40c492a0d96238adf7278f1125eb2128921722`
- persistence truth: domain and future database, not EventBus
- sensitive payload logging: prohibited
- provider calls: `0`
- future 2027 access: `0`
