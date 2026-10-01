# M4-05 Order Cancellation Foundation

M4-05 defines one deterministic active cancellation operation per Order. A CREATED Order without a submission is cancelled locally and never calls a broker. SUBMITTED, ACCEPTED, and PARTIALLY_FILLED Orders require the broker-neutral cancellation path. FILLED, CANCELLED, and REJECTED Orders cannot start a new cancellation; an exact retry returns the durable operation already recorded.

The database stores the immutable request and `PENDING` record before a broker call, then stores a `SEND_STARTED` event. Database commit and broker side effect are deliberately not described as one transaction. A proven failure before send becomes `FAILED_BEFORE_SEND` and may be retried safely. Any unknown result after send becomes `AMBIGUOUS`; no second direct cancellation is allowed before reconciliation.

A broker cancellation rejection changes only the cancellation operation to `REJECTED`. It does not change the trading Order to `REJECTED`. Explicit broker cancellation confirmation changes the Order through `OrderLifecycleService`, preserving cumulative filled quantity. All facts and audits are append-only and deterministic under restart.

This foundation is SIMULATION-only and uses the deterministic fake broker. It grants no PAPER or LIVE authority and contains no broker credentials.
