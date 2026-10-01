# M4-05 Broker/Local Reconciliation

Reconciliation is fact comparison first. `BrokerOrderStatusReport` normalizes CANCELLED, FILLED, PARTIALLY_FILLED, OPEN, REJECTED, NOT_FOUND, and UNKNOWN without letting each caller invent mappings. Every comparison creates an immutable `BrokerOrderReconciliationRecord` with a machine-safe required action.

Broker CANCELLED against a local open Order may use `OrderLifecycleService` to apply cancellation. Broker FILLED or PARTIALLY_FILLED never causes a direct local status or quantity rewrite: absent broker fill identities require `FETCH_MISSING_FILLS`, and M4-04 must process those facts before economic state advances. NOT_FOUND and UNKNOWN block further order actions rather than guessing.

The cross-layer checker validates the submission, broker link, cancel history, fill-to-Trade links, cumulative local fill, and Order lifecycle status. Recovery reloads active/ambiguous operations, results, and append-only reconciliation history. Durable `SEND_STARTED` without a result is recovered as ambiguous, while a persisted accepted result can idempotently repair a missing lifecycle transition.

No real broker, Provider, production Trade, PAPER/LIVE action, or 2027 data is used by this foundation.
