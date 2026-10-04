# M5-05 Deterministic Paper Event Loop

Every runtime event has a stable identity, semantic timestamp, explicit priority,
sequence, correlation identity, payload hash, and event hash. Ordering is:

1. semantic timestamp;
2. safety priority;
3. explicit sequence;
4. deterministic event ID.

At the same semantic time, recovery/reconciliation and market-session safety
precede cancellation, durable fill ingestion, market context, matching, and
ordinary orchestration. Known recovery or reconciliation blockers prevent new
ordinary matching.

Economic time comes from `DeterministicRuntimeClock`; database `created_at` is
operational audit metadata only. Exact duplicate correlations are idempotent.
The same semantic identity with a different payload fails as
`PAPER_RUNTIME_EVENT_IDENTITY_CONFLICT`.

Queue projections may be in memory, but durable event and processing records are
the restart authority. The loop makes no real-time fairness or scheduling claim.
