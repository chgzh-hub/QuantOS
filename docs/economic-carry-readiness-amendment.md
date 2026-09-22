# Economic Carry Readiness Amendment

## Historical state remains immutable

M1-40 readiness hash
`9d48ed42ca63a29548503708b7283e94d1ce2a55fa23db9236c58ad977b96010`
remains `NOT_READY`. M1-41 adds an append-only readiness amendment; it does not
overwrite or reinterpret that historical result.

The authority chain also verifies H4 closure hash
`ca59c2fbbbe1d769b2814eef4f71cc3fc46add68fc30d0170715ae11cd7239c1`,
M1-39 synthesis hash
`85c5b4ef36c46483f99fed83b30a909dec51d586f5744300aa92c39bac9988ad`,
and the M1-16 Ledger hash.

## Resolved fields

The M1-41 architecture supplement resolves:

- `CHANGED_DIMENSION = exit_continuity_grace_bars`
- `CONTROLLED_LAYER = STATEFUL_EXIT_TRANSITION_LAYER`
- `ENTRY_SEMANTICS = UNCHANGED_BASELINE_IMMEDIATE_ENTRY`
- `EXIT_SEMANTICS = EXIT_AFTER_CONSECUTIVE_RAW_OFF_COUNT_EXCEEDS_GRACE`
- `TARGET_SEMANTICS = UNCHANGED_ON_1_OFF_0`
- `HOLDING_AGE_DEPENDENCY = NONE`
- `DIVIDEND_RUNTIME_DEPENDENCY = NONE`
- `CORPORATE_ACTION_ACCOUNTING_DEPENDENCY = POST_STRATEGY_ACCOUNTING_ONLY`
- `LOOKAHEAD_PROTECTION = RUNTIME_BLIND_TO_ALL_DIVIDEND_CORPORATE_ACTION_FACTS`
- `TIME_DEPENDENCE = EXIT_SIDE_CONSECUTIVE_RAW_OFF_COUNT_DEPENDENCE`

These fields come from the architecture-approved supplement, not from altered
Ledger history.

## Computed readiness

Readiness is computed from 21 independently represented conditions. They bind
exact authority and H5 identity, verbatim Ledger text, single-variable
exit-only semantics, baseline 0, unchanged entry and target mapping, explicit
exit/reset behavior, independence from H1 through H4, corporate-action runtime
isolation, post-strategy entitlement accounting, the primary strict event-count
criterion, point-in-time protection, no candidate selection, confirmed frozen
Corporate Action identity, zero real research, and untouched 2027.

Synthetic negative tests verify that an unsatisfied condition or missing
Corporate Action identity computes `NOT_READY`; the state is not hard-coded.
All conditions are satisfied, so the amendment computes:

`READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE`

## Authorization boundary

This state permits only the next protocol-design milestone:

`M1-42 Economic Carry Development Protocol Freeze`

It does not authorize candidate values, an H5 runtime, StrategyVersion,
Strategy/Benchmark execution, Backtest, Replay, Metrics, Provider access,
Snapshot creation, Validation, Approval, PAPER, LIVE, or 2027 access.

The immutable amendment hash is
`75d1fbee8c666b56cf07cf0e1f339184648ed7efdb8d4bc9d66d6d69b688ae1a`.
