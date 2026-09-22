# Economic Carry Development Protocol

M1-42 freezes the first Development protocol for Hypothesis 5 without opening
Development or Validation market performance. It creates one governed
`TESTING` StrategyVersion and reserves future execution; it does not approve a
strategy or authorize PAPER/LIVE use.

## Authority

The protocol binds:

- Hypothesis: `Economic Carry`
- Hypothesis hash:
  `5d0c3dfb7037f001ee7279428bb102716467b168f8cf087a4bfbc93d01791749`
- M1-16 Ledger hash:
  `5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`
- M1-41 semantic specification:
  `ad7618d5c806e42e92e9f6f160ee1c25d6766ef73d56c9d3dc743afab2e92882`
- M1-41 readiness amendment:
  `75d1fbee8c666b56cf07cf0e1f339184648ed7efdb8d4bc9d66d6d69b688ae1a`

The original falsifiable prediction remains entitlement continuity under no
post-hoc ex-date targeting. It is not rewritten as an income, return, Sharpe,
or benchmark claim.

## Runtime and candidate set

The independent governed runtime is
`simple_trend_filter_exit_continuity_grace_target_percent@1.0.0`. It has only
two parameters: frozen `sma_period=5` and `exit_continuity_grace_bars`.

The formal candidate set is exactly:

| Grace | Role | Parameter hash |
|---:|---|---|
| 0 | `FIXED_BASELINE` | `dcba009116670f9827ef0a2e1d15d6bd4baafcc769cbbb9b5897040ff4cffbb6` |
| 1 | `MINIMAL_EXIT_CONTINUITY_GRACE` | `1fb2a98c888a02f2f41309e74fef919636a34fc7de9ca63584e2d2a9009a984f` |
| 2 | `MODEST_EXIT_CONTINUITY_GRACE` | `a695e12ffe6dae7fa696213be8230720279a2a5fdd4de73581227ef9996622fb` |

Grace 1 and 2 are small, bounded, integer, interpretable minimal structural
changes. They were not selected from dividend dates, ex-dates, entitlement
history, dividend income, return, Sharpe, turnover, or prior performance.
Grace 3 and larger are excluded from the first round because progressively
longer exit deferral changes the underlying trend strategy holding lifecycle
and weakens identification of whether a minimal continuity intervention is
sufficient. This is a design boundary, not a result judgment.

Candidate expansion, broad grids, and ranking 1 versus 2 by the magnitude of
entitlement increase are prohibited.

## Runtime semantics

The raw rule remains:

```text
close > visible_SMA5  => RAW_ON
close <= visible_SMA5 => RAW_OFF
```

From `OFF`, `RAW_ON` enters immediately and `RAW_OFF` remains `OFF`. Entry has
no grace or confirmation. From `ON`, `RAW_ON` resets
`consecutive_raw_off_count` to zero. `RAW_OFF` increments it, and exit occurs
only when the count is strictly greater than the frozen grace.

Target mapping remains `ON -> 1`, `OFF -> 0`. The only strategy state is the
per-instrument ON/OFF state plus its consecutive RAW_OFF count. Position age,
entry timestamp, bars since entry, PnL, drawdown, equity, costs, and Corporate
Action facts are unavailable.

Grace 0 must match the full baseline regime sequence bar by bar, including the
first formal bar, equality cases, every transition, and final state. A mismatch
is `MECHANISM_IMPLEMENTATION_ANOMALY`.

Signal Persistence, Holding Constraint, Exposure Control, and Turnover Control
are disabled. In particular, no 25 bps hysteresis is present.

## Corporate Action and accounting boundary

Runtime cannot accept ex-date, record date, payment date, dividend amount,
dividend yield, event identity, future action, or previous dividend
profitability. Strategy construction and execution are strictly independent of
Corporate Action alignment.

The frozen order is:

```text
market data
-> strategy path
-> target and execution
-> frozen position history
-> Corporate Action Accounting v1
-> entitlement metrics
```

All candidates use the same frozen Tiingo EOD v1 Corporate Action facts,
Accounting v1 rules, entitlement eligibility, and Decimal policy. The only
allowed difference is position history caused by grace.

The qualification hash is
`2cb5b9b61fe6e3bfc07b6bb352808389491ed746c93c569cc5872c6a6bbb6329`;
the foundation binding hash is
`1164e98a0f4caea70ad3994999a82e968bbe2edd909a05ba74daba5df7f892d3`.
No Provider request or Corporate Action revision occurred.

## Claim and selection rules

The primary metric is `dividend_entitlement_event_count`. For each instrument,
a positive candidate supports the claim only when there is no implementation
anomaly, runtime remains Corporate-Action-blind, accounting identity is
unchanged, and:

```text
candidate.dividend_entitlement_event_count
> grace_zero_baseline.dividend_entitlement_event_count
```

Equality and a lower count both fail. Dividend income, return, CAGR, Sharpe,
drawdown, turnover, and execution cost cannot override this decision.

A candidate passes across instruments only with support on at least 2 of SPY,
QQQ, and IWM. Selection is frozen:

- only grace 1 passes: select 1;
- only grace 2 passes: select 2;
- both pass: select 1;
- neither passes: select `NONE`;
- any implementation or accounting leakage anomaly blocks normal selection.

The smaller-change rule selects 1 when both pass even if grace 2 has more
entitlement events, higher income/return, or lower turnover.

## Data matrix and fixed assumptions

Development uses Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`,
evaluation `[2010-01-01, 2018-01-01)`, and December 2009 technical context. It
is a `MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET`.

The future matrix is SPY, QQQ, and IWM crossed with grace 0, 1, and 2: nine
independent Strategy runs with `10000 USD` each. No formal Benchmark run is
required because the H5 claim compares each positive grace with grace 0.

Execution is `NEXT_BAR_CLOSE`, sizing is `TARGET_PERCENT v1`, commission is
0.001 proportional, adverse slippage is 5 bps, cost hash is
`62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`,
adjustment is `NONE`, and accounting is Corporate Action Accounting v1. Runs
remain long-only, cash-only, unlevered, and without shorts.

Validation Snapshot
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
is identity-bound only. H5 Validation remains
`NOT_EXECUTED_FOR_ECONOMIC_CARRY`, with performance access blocked.

## Reservation and protection

The immutable protocol state is `ECONOMIC_CARRY_DEVELOPMENT_RESERVED`.
StrategyVersion `23cec8b4-b7d7-4967-bab1-6637eeb887e6` is `TESTING` and has
no approval. Formal Development, Benchmark, Backtest, Metrics, Provider,
Snapshot, Validation, production, and 2027 deltas are all zero.

2027 remains `NOT_FETCHED / NOT_OBSERVED` with zero metadata.

The immutable Protocol hash is
`3aea90eb7eb5f50f72be645ecf9947980a1e7f54fa6c560b89ceb628e9720b7d`.
