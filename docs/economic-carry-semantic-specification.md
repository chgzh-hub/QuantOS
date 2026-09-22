# Economic Carry Semantic Specification

M1-41 defines an architecture-approved meaning for Hypothesis 5 without
running market research. It does not rewrite the M1-16 Ledger or replace the
M1-40 `NOT_READY` Artifact.

## Ledger authority

The fifth Ledger hypothesis remains `Economic Carry`, status `PROPOSED`,
priority 5, hash
`5d0c3dfb7037f001ee7279428bb102716467b168f8cf087a4bfbc93d01791749`.
The M1-16 Ledger hash remains
`5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`.

Its original statement is preserved verbatim:

> Holding continuity may increase incidental dividend entitlement, but
> economic carry should remain an accounting outcome rather than a
> return-optimization target.

Its original falsifiable prediction is also preserved verbatim:

> On predeclared independent data, a continuity-only variant increases
> entitlement continuity without any post hoc ex-date targeting; no increase
> in continuity falsifies the mechanism claim.

Everything below is introduced by
`M1-41_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT`; it is not retroactively
attributed to the Ledger.

## Mechanism and changed dimension

Economic Carry v1 is `EXIT_ONLY_CONTINUITY_GRACE`. Its sole changed dimension
is `exit_continuity_grace_bars`, a non-negative integer. The semantic baseline
is 0. M1-41 selects no positive candidate value.

The controlled layer is `STATEFUL_EXIT_TRANSITION_LAYER`. It changes only when
an existing `ON` strategy state may transition to `OFF`. Entry threshold,
position size, execution price, dividend accounting, and cost assumptions are
unchanged.

## Raw regime and state machine

The point-in-time raw SMA5 rule remains:

```text
close > visible_SMA5  => RAW_ON
close <= visible_SMA5 => RAW_OFF
```

When strategy state is `OFF`, `RAW_ON` enters `ON` immediately and `RAW_OFF`
stays `OFF`. Entry has no grace, confirmation, or dividend-aware condition.

When strategy state is `ON`, the only added state is the non-negative integer
`consecutive_raw_off_count`, initially 0:

- `RAW_ON` resets the counter to 0 and remains `ON`.
- `RAW_OFF` increments the counter.
- The state exits to `OFF` only when the counter is strictly greater than
  `exit_continuity_grace_bars`; a completed exit resets the counter to 0.
- Otherwise the state remains `ON`.

Target mapping remains `ON -> 1` and `OFF -> 0`.

With grace 0, the first `RAW_OFF` produces count 1 and `1 > 0`, so the full
strategy-state sequence exactly reproduces
`simple_trend_filter_target_percent@1.0.0`. Synthetic tests verify this bar by
bar.

## Independence from H1 through H4

Economic Carry does not use Signal Persistence entry/transition confirmation,
Holding Constraint position age, Exposure Control partial exposure, or
Turnover Control hysteresis. It never calls an H1 runtime and does not use
`confirmation_bars`, `minimum_holding_bars`, an exposure floor, or a 25 bps
hysteresis band. Combination behavior is not authorized.

The only time/state dependency is
`EXIT_SIDE_CONSECUTIVE_RAW_OFF_COUNT_DEPENDENCE`. Position age, entry time,
bars since entry, cooldowns, and calendar schedules are prohibited inputs.

## Point-in-time and corporate-action isolation

Runtime may use only point-in-time price bars, visible SMA5, current `ON/OFF`
state, `consecutive_raw_off_count`, and the frozen grace parameter. Runtime is
blind to ex-date, record date, payment date, dividend amount, dividend yield,
future actions, known upcoming dividends, and previous dividend profitability.

It may not delay an exit before an ex-date, re-enter for entitlement, vary
grace using a dividend fact, or choose candidates using dividend-event
alignment. Formal decisions use only information visible at the current bar.

Corporate Action Accounting v1 is strictly post-strategy:

```text
market bars
-> strategy states and targets
-> execution and positions
-> frozen position history
-> corporate-action entitlement accounting
-> research metrics
```

Corporate-action facts may never flow in the reverse direction into strategy
state, Signal, target, or OrderIntent.

## Entitlement continuity

`dividend_entitlement_event_count` is the count of authoritative eligible
dividend corporate-action events for which actual frozen position history
satisfies Corporate Action Accounting v1 entitlement conditions.

The future primary criterion is strictly:

```text
candidate.dividend_entitlement_event_count
> baseline.dividend_entitlement_event_count
```

Equality means `NO_INCREASE_IN_ENTITLEMENT_CONTINUITY` and does not support the
mechanism claim.

Future research may also record entitled share quantity and dividend income,
plus exit-deferral, invested-time, holding-duration, transition, return, risk,
turnover, and execution-cost diagnostics. `dividend_income` and every economic
metric are descriptive only; none can replace the primary event-count
criterion.

## Frozen data identity and governance

The M1-17 frozen Corporate Action qualification hash is
`2cb5b9b61fe6e3bfc07b6bb352808389491ed746c93c569cc5872c6a6bbb6329`;
its foundation binding hash is
`1164e98a0f4caea70ad3994999a82e968bbe2edd909a05ba74daba5df7f892d3`.
It binds the existing Tiingo EOD v1 SPY/ARCX, QQQ/XNAS, and IWM/ARCX
authoritative corporate-action components and Accounting v1. M1-41 neither
requests a Provider nor adds or revises a corporate-action fact.

Development Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`
and Validation Snapshot
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
retain their multi-hypothesis-observed labels. H5 has not executed on either.

2025 is consumed, 2026 is contaminated/partially evaluated, and 2027 remains
`NOT_FETCHED / NOT_OBSERVED` with zero metadata and zero Provider calls.

Future candidates must include baseline 0 and use only a small, bounded,
interpretable set of non-negative integers frozen before Development
performance access. Broad grids, return optimization, dividend optimization,
and selection from dividend-event alignment are prohibited.

The immutable semantic specification hash is
`ad7618d5c806e42e92e9f6f160ee1c25d6766ef73d56c9d3dc743afab2e92882`.
