# M5 Paper Incident Response

Operational incidents use INFO, WARNING, or CRITICAL severity and typed
categories for database, cache, adapter, Runtime, Venue, reconciliation,
recovery, integrity, governance, and market authority.

Database loss, authorization-ledger loss, missing fill facts, irreconcilable
local/Venue divergence, durable-integrity failure, or governance mismatch is
CRITICAL and blocks execution.

Emergency stop follows this order:

1. Stop new order intake.
2. Preserve durable facts.
3. Stop unsafe matching.
4. Reconcile external/Venue ambiguity.
5. Optionally request cancellation through the formal path.
6. Append operator audit.

Emergency handling never deletes Order, VenueFill, Trade, accounting, or
Runtime event history. `CANCEL_OPEN_ORDERS` calls the formal cancellation path.
No liquidation engine is introduced for `CLOSE_POSITIONS` in M5-06.
