# M4-06 Execution Recovery

M4-06 treats the complete execution chain as one recovery domain:

`RiskAuthorization → ExecutionRequest → ExecutionAttempt → Order → Submission → BrokerOrderLink → Fill → Trade → PortfolioAccounting → Cancellation → Reconciliation`.

## Authority and inspection

Recovery authority is ordered as PostgreSQL durable facts, broker-neutral reconciliation facts, reconstructed runtime state, then Redis/process cache. Cache is never execution truth. `ExecutionRecoveryCoordinator` first inspects an immutable `ExecutionRecoverySnapshot`, classifies it, and creates an immutable `ExecutionRecoveryPlan`. It does not call an adapter or perform broker side effects.

Supported chain lookups are `authorization_id`, `execution_request_id`, `execution_attempt_id`, `order_id`, and `client_order_id`. One lookup identity is required. The snapshot binds durable identities and hashes for authorization, request, attempt, Order, submission, broker link, fills, Trades, accounting transitions, cancellation, reconciliation, and lifecycle events.

## Recovery boundary

Safe automatic work is limited to provably local reconstruction, such as rebuilding a derived snapshot or replay-validating accounting. Ambiguous submission or cancellation always requires broker-neutral reconciliation. Recovery never blindly resubmits, blindly recancels, fabricates a fill, overwrites history, or creates a second economic effect.

The only new durable structure is the append-only `execution_recovery_audit_records` table from migration `0015_execution_recovery`. A plan/issue/action tuple is unique and concurrency-serialized, so two recovery workers produce one semantic audit result.

PAPER and LIVE remain disabled.
