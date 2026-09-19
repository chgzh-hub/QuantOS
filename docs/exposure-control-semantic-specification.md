# Exposure Control Semantic Specification

M1-30 freezes the architecture-approved meaning of Hypothesis 3 without running
market research. It does not replace or rewrite the M1-16 Ledger or M1-29
readiness artifact.

## Ledger-Sourced Authority

The authoritative hypothesis remains `Exposure Control`, hash
`1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085`,
priority 3, status `PROPOSED`. Its original statement is preserved verbatim:

> A predeclared exposure-control mechanism may preserve some risk reduction
> while making the opportunity cost of cash explicit.

The original falsifiable direction also remains unchanged: an
exposure-control-only variant must move time invested and average capital
deployed in its declared direction.

## Architecture-Approved Semantic Supplement

The details below are introduced by M1-30 architecture approval. They were not
present in the M1-16 Ledger.

The only changed dimension is `off_state_target_percent`, a Decimal bounded by
`0 <= value < 1`. The baseline is 0 and exactly reproduces the original binary
mapping. Future nonbaseline values must satisfy `0 < value < 1`, but M1-30 does
not choose or freeze any nonzero candidate.

The control type is `FIXED_TWO_STATE_EXPOSURE_MAPPING`:

- raw SMA5 ON maps to `TARGET_PERCENT=1`;
- raw SMA5 OFF maps to `TARGET_PERCENT=off_state_target_percent`;
- an initial OFF state uses the same OFF mapping without requiring a prior ON;
- ON-to-OFF becomes a partial reduction when the frozen floor is nonzero;
- OFF-to-ON restores a target of 1.

The raw rule remains `close > visible SMA5` for ON and OFF otherwise. The
mechanism adds no entry or exit signal; it is a regime-to-target mapping. It is
not path-dependent and cannot depend on prior holdings, entry history, holding
age, confirmation state, realized PnL, drawdown, volatility, ATR, VIX, or trend
strength. The value is fixed for the entire run.

Signal Persistence and Holding Constraint are disabled. No combination is
authorized. Position sizing remains `TARGET_PERCENT v1`; execution remains
`NEXT_BAR_CLOSE`; commission remains 0.001 proportional and slippage remains
5 bps adverse under cost hash
`62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`.
Adjustment remains NONE, corporate-action accounting remains v1, and research
remains long-only, cash-only, unlevered, and without shorting.

## Mechanistic Interpretation

Future research may ask whether keeping a preregistered fixed partial exposure
during OFF regimes reduces the opportunity cost of full cash while retaining
some risk reduction relative to fully invested exposure. It must not presume a
return improvement.

Because a nonzero floor may keep a position continuously open, binary
`time_invested` is insufficient. A future protocol must primarily use
`average_capital_deployed` and/or `average_target_exposure`, alongside economic,
turnover, cost, and dividend observations.

## Candidate Boundary

A later Development Protocol Freeze must include baseline 0 and only a very
small, simple, bounded set of fixed nonzero candidates. It must choose those
values before Hypothesis 3 Development and without observed market performance.
A 0-to-1 grid, volatility targeting, drawdown targeting, momentum weighting,
adaptive allocation, leverage control, and optimizer behavior are prohibited.

## Dataset and Future-Data Status

Development Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`
and Validation Snapshot
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
are multi-hypothesis observed datasets. Hypothesis 3 has not executed on either.
2025 is consumed, 2026 is contaminated/partially evaluated, and 2027 remains
`NOT_FETCHED / NOT_OBSERVED` with no metadata or Provider access.

M1-30 performs no Strategy, Benchmark, Replay, Backtest, Metrics, Snapshot,
StrategyVersion, Approval, or production operation.

The immutable specification hash is
`8dd885e4b9042b10fe75a0ffc4d1e8ab0ba45f32b061414222a43f02f5ace62a`.
