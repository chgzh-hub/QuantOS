# Economic Carry Validation Protocol

M1-44 freezes the Hypothesis 5 Validation protocol without opening Validation
performance data. It does not authorize or execute Validation.

## Authority

- Hypothesis: Economic Carry
- Hypothesis hash: 5d0c3dfb7037f001ee7279428bb102716467b168f8cf087a4bfbc93d01791749
- Ledger hash: 5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb
- Semantic Specification:
  ad7618d5c806e42e92e9f6f160ee1c25d6766ef73d56c9d3dc743afab2e92882
- Readiness Amendment:
  75d1fbee8c666b56cf07cf0e1f339184648ed7efdb8d4bc9d66d6d69b688ae1a
- Development Protocol:
  3aea90eb7eb5f50f72be645ecf9947980a1e7f54fa6c560b89ceb628e9720b7d
- Development Evaluation:
  f18313504943694a7b71fd2ed4ee04f1748a66be02e6bf7c307a0cab40b65958

The original Ledger prediction remains unchanged: on predeclared independent
data, a continuity-only variant must increase entitlement continuity without
post hoc ex-date targeting. No increase falsifies the mechanism claim.

## Development Binding

M1-43 contains one logical Development observation. Grace 1 and grace 2 each
received support on SPY, QQQ, and IWM. The preregistered smaller-change rule
selected grace 1.

- Grace 1: DEVELOPMENT_SELECTED_FOR_VALIDATION
- Grace 2: DEVELOPMENT_SUPPORTED_NOT_SELECTED

Return, Sharpe, dividend income, and entitlement-increase magnitude did not
determine the selection.

## Candidate Governance

The exact Validation candidate set is {0,1}.

| Candidate | Role | Parameter hash |
|---:|---|---|
| 0 | FIXED_VALIDATION_COMPARATOR | dcba009116670f9827ef0a2e1d15d6bd4baafcc769cbbb9b5897040ff4cffbb6 |
| 1 | DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE | 1fb2a98c888a02f2f41309e74fef919636a34fc7de9ca63584e2d2a9009a984f |
| 2 | NOT_AUTHORIZED_FOR_VALIDATION | a695e12ffe6dae7fa696213be8230720279a2a5fdd4de73581227ef9996622fb |

Candidate 2 cannot be run, accounted, inspected, expanded, or used as rescue if
Candidate 1 fails.

## Runtime and StrategyVersion

- Runtime: simple_trend_filter_exit_continuity_grace_target_percent@1.0.0
- StrategyVersion: 23cec8b4-b7d7-4967-bab1-6637eeb887e6
- Status: TESTING
- SMA period: 5

No new StrategyVersion was created.

## Mechanism Semantics

The mechanism is EXIT_ONLY_CONTINUITY_GRACE.

- close > SMA5 produces RAW_ON.
- close <= SMA5 produces RAW_OFF.
- OFF plus RAW_ON enters ON immediately.
- ON plus RAW_ON resets the consecutive RAW_OFF count to zero.
- ON plus RAW_OFF increments the count and exits only when the count strictly
  exceeds the candidate grace.

Only ON/OFF state and consecutive_raw_off_count are allowed. Position age,
entry timestamp, PnL, equity, drawdown, and all H1-H4 mechanisms are forbidden.

## Baseline Guard

In future execution, grace 0 must reproduce
simple_trend_filter_target_percent@1.0.0 bar by bar, including the first
evaluation bar, equality cases, complete sequence, and final state. A mismatch
must block Validation as an implementation anomaly.

## Execution Identity

- Target: ON = 1, OFF = 0
- Execution: NEXT_BAR_CLOSE
- Sizing: TARGET_PERCENT v1
- Commission: 0.001 proportional
- Slippage: 5 bps adverse
- Cost hash:
  62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133
- Adjustment: NONE

## Corporate Action Boundary

The runtime is blind to dividend events, ex-date, record-date, payment-date,
amount, yield, future Corporate Action facts, and prior entitlement results.
The strategy and execution path must be frozen before accounting.

The exact order is market data, strategy path, execution, frozen position
history, Corporate Action Accounting v1, then entitlement metrics. Corporate
Action facts cannot influence strategy decisions.

## Corporate Action Authority

- Qualification:
  2cb5b9b61fe6e3bfc07b6bb352808389491ed746c93c569cc5872c6a6bbb6329
- Foundation Binding:
  1164e98a0f4caea70ad3994999a82e968bbe2edd909a05ba74daba5df7f892d3
- Validation revision binding:
  f0bc3878e634e437be8368eaa4fef1c43b2a48369003f7f8863b3ae6c5d9a844
- Source: tiingo:eod:v1
- Accounting: Corporate Action Accounting v1

The Protocol also preserves the three full qualification component hashes and
the three M1-43 Development execution-component hashes. M1-44 verified only
Snapshot and Corporate Action manifest identity; it did not read price Parquet
or perform Validation accounting.

## Validation Dataset

- Snapshot ID: 09d04311-f0a6-46aa-8207-3af975cd3e1f
- Snapshot hash:
  1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6
- Technical context: [2017-12-01, 2018-01-01)
- Evaluation: [2018-01-01, 2022-01-01)

The dataset classification is HYPOTHESIS_SPECIFIC_VALIDATION; its state is
MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET. It is not globally unseen,
pristine, untouched, or a strict holdout. The period was already observed by
Hypotheses 1, 2, and 4, while H5 Validation remains unopened.

## Formal Matrix

| Instrument | Grace 0 | Grace 1 | Grace 2 | Benchmark |
|---|---:|---:|---:|---:|
| SPY | 1 | 1 | 0 | 0 |
| QQQ | 1 | 1 | 0 | 0 |
| IWM | 1 | 1 | 0 | 0 |

Future formal execution is exactly 6 Strategy runs and 0 Benchmark runs.

## Primary Criterion

The sole primary metric is dividend_entitlement_event_count. For each
Instrument, grace 1 must be strictly greater than grace 0. Equality is ordinary
Validation non-support. A count below grace 0 is anomaly territory because
grace 1 only delays exits.

## Sanity and Outcome Rules

Grace 1 must have:

- continuous invested bars greater than or equal to grace 0;
- executed state transitions less than or equal to grace 0;
- entitlement events greater than or equal to grace 0.

Per-Instrument support additionally requires no anomaly, CA-blind runtime,
identical accounting authority, and strict entitlement-count increase.

- At least 2/3 support: MECHANISM_CONFIRMED
- Fewer than 2/3 support: MECHANISM_NOT_CONFIRMED
- Any implementation/accounting anomaly:
  VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY

## Non-Override and No Rescue

Dividend income, return, CAGR, drawdown, volatility, Sharpe, ending equity,
turnover, and execution cost are descriptive only. They cannot override the
primary claim. Candidate 1 failure cannot trigger Candidate 2, a new grace,
dividend-alignment tuning, a changed metric, or Development rerun.

## Benchmark Policy

Validation Benchmark Runs = 0. Existing benchmark evidence may be referenced
only during a later evidence-synthesis stage.

## Authorization Contract

M1-44 issued no authorization. M1-45 must issue one immutable, single-use
authorization before the first Validation performance bar is read. It must
bind Protocol, Seal, Snapshot, candidates 0/1, forbidden Candidate 2,
StrategyVersion/runtime, CA authorities, accounting identity, execution cost,
the exact six-run matrix, code provenance, issued/used state, and its own hash.

Provider and 2027 access remain prohibited. Replay uses the original logical
authorization and creates no second observation.

## Protocol and Seal

- Protocol version: 1
- Protocol hash:
  359e8cff56269deb6027215c7bb4312c2c152cca77fd0665868fe1ae087a68c0
- Seal hash:
  07230c0a37a06b2d6dd6b44c6ae30dffdedc8b274484e59fb0e6d0527949dbea
- State: VALIDATION_PROTOCOL_SEALED_UNOPENED
- Authorization: NOT_ISSUED
- Validation observation count: 0

## Zero-Execution Audit

M1-44 produced zero Strategy runs, Benchmark runs, Backtests, Metrics, Replay
runs, Provider calls, Snapshot changes, StrategyVersion changes, Approvals,
production side effects, Validation accounting runs, entitlement metrics, and
Validation observations.

## 2027 Protection

2027 remains NOT_FETCHED / NOT_OBSERVED, with metadata count 0. M1-44 did not
request, read, snapshot, or evaluate 2027 data.
