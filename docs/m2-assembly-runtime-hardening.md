# M2-07 Assembly Runtime Hardening

## Status

The maximum M2-07 state is:

`ASSEMBLY_RUNTIME_ENGINEERING_HARDENED`

This is an engineering state, not `RESEARCH_SUPPORTED`. C4 remains
`ENGINEERING_REFERENCE_ONLY` until a future preregistered empirical research
cycle supports promotion.

## Failure diagnostics

Future engineering execution failures can capture a safe identity containing:

- exception class and sanitized message
- repository-relative source identity, line, and function
- last completed deterministic stage
- traceback fingerprint without absolute paths

Credential-like values, local absolute paths, full payloads, and private tokens
are excluded. Stages cover input preparation, state-path start/completion,
execution, result, metrics, diagnostics, evaluation, and persistence.

## Exposure ledger

`ExecutionExposureLedger` registers every planned run before execution and
allows only monotonic progression:

```text
NOT_STARTED -> INPUT_LOADED -> STATE_PATH_COMPUTED -> EXECUTION_COMPUTED
-> RESULT_COMPUTED -> METRICS_COMPUTED -> PERSISTED
```

It does not reconstruct or overwrite the uncertain historical M2-05 exposure.

## Synthetic validation

Synthetic-only checks cover:

- C0 raw-regime equivalence and C1 H4 equivalence
- C2 confirmation, reset, equality, and alternating requests
- C3 entry freedom, early-exit latch, eligible exit, and cancellation
- C4 H4 -> H1 -> H2 integration and deterministic replay
- immutable state ownership and final target synchronization
- warmup, first valid state, upper/lower equality, and repeated equality
- Decimal-only finance identities, timezone-aware UTC normalization, enum
  stability, tuple/list canonicalization, and absolute-path exclusion
- sanitized failure capture, traceback fingerprints, and stage markers
- per-run transaction/cleanup architecture and no false ledger completion
- deterministic Artifact generation, reload, conflict, and tamper rejection

## Frozen protections

- formal Strategy runs: 0
- Backtests, Metrics, and Replay: 0
- real historical data access: 0
- Validation performance access: 0
- Provider calls: 0
- Snapshot and market-data mutation: 0
- Strategy Approval and production side effects: 0
- 2027 access: 0; status remains `NOT_FETCHED / NOT_OBSERVED`

`StrategyAssemblyRuntimeHardeningEvaluation` is an ENGINEERING Evaluation. It
contains no candidate selection, performance ranking, economic superiority
claim, or research conclusion.
