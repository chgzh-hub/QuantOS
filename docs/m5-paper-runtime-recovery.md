# M5-05 Paper Runtime Recovery

Restart preserves the same runtime, venue, market-session, event-sequence, and
model-authority identities. `PENDING` events may continue normally. A crashed
`PROCESSING` event is never retried blindly: the dispatcher must inspect durable
M4/M5 downstream facts and classify it as completed, safe to retry, or requiring
reconciliation.

Submission ambiguity, missing local fills, cancellation ambiguity, and
venue/local mismatches route to existing `ExecutionRecoveryCoordinator`,
`PaperVenueRecoveryService`, and reconciliation services. Runtime recovery only
combines their results; it does not introduce a third recovery semantics.

Pause blocks ordinary submission/matching and permits safety inspection. Resume
requires readiness. Graceful stop rejects new ordinary intake, classifies current
work, and persists a checkpoint. Pause or stop never means cancel-all, and runtime
stop never means market-session close.

Replay validates event/result hashes and final orchestration state. Divergence
fails closed as `PAPER_RUNTIME_REPLAY_DIVERGENCE`; replay never duplicates a fill,
Trade, accounting transition, submission, or cancellation.
