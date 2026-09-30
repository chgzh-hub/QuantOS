# M4-02 Order Lifecycle

All status and fill changes pass through `OrderLifecycleService` and the
explicit immutable state machine. The API accepts cumulative filled quantity;
broker-specific delta/total conversion remains a later adapter concern.

Legal transitions are:

- CREATED → SUBMITTED, CANCELLED, REJECTED
- SUBMITTED → ACCEPTED, PARTIALLY_FILLED, FILLED, CANCELLED, REJECTED
- ACCEPTED → PARTIALLY_FILLED, FILLED, CANCELLED, REJECTED
- PARTIALLY_FILLED → PARTIALLY_FILLED, FILLED, CANCELLED

FILLED, CANCELLED, and REJECTED are terminal. Partial fill requires
`0 < filled_quantity < quantity`; FILLED requires equality. Cancellation after
a partial fill preserves the cumulative fill. Fill can never decrease or
exceed order quantity.

Every transition appends an immutable event with per-order sequence, identity,
before/after fill, status, timestamp, reason, traceability hashes, and event
hash. Equal timestamps are permitted and ordered by sequence; decreasing
timestamps fail closed. An exact duplicate identity is idempotent, while the
same identity with a different payload is rejected.

Restart recovery loads the initial Order, current snapshot, link, policy,
instruction, and complete event history. Replay must reproduce the current
Order exactly or recovery fails closed. Lifecycle fill states do not create
Trade or accounting effects in M4-02.
