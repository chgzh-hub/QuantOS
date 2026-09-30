# M4 Order Submission

Submission follows `persist PENDING intent and commit -> mark send started and commit -> call adapter -> persist typed result -> use OrderLifecycleService`. Database state and an external broker call are not one ACID transaction. Durable intent, a stable client order ID, a single direct-send allowance, idempotent records, and reconciliation close that boundary without claiming false atomicity.

The submission states are PENDING, SUBMITTED, REJECTED, AMBIGUOUS, and FAILED_BEFORE_SEND. A proven pre-send failure can be retried safely. Explicit acceptance moves the local Order from CREATED to SUBMITTED; explicit rejection moves it to REJECTED. Every local Order mutation goes through the M4-02 lifecycle service. An unknown post-send outcome leaves the core Order CREATED and blocks resubmission. No Trade or fill is created.

One Order has one canonical client ID, one active submission record, ordered append-only events, and at most one broker link. Recovery treats a durable `send_started` marker without a local result as ambiguous rather than resending.
