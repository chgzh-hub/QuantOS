# 2025 Strict Holdout Dataset

## Purpose

M1-13 is a dataset-acquisition milestone only. It acquires, validates, persists,
qualifies, and freezes the pre-registered 2025 SPY/ARCX strict-holdout dataset.
It does not evaluate a Strategy or Benchmark and does not calculate performance.

## Frozen Protocol

The authoritative M1-12 protocol remains unchanged. Its protocol hash is:

`cdbd159e17191172f9926b83a373a466c7322757a85c0134bbdba71f1c631fa8`

The dataset binding is a separate immutable artifact and does not mutate or
replace the frozen protocol.

## Acquisition

The only Provider is Tiingo. The acquisition is fixed to SPY / ARCX, raw OHLCV,
`Adjustment.NONE`, and the exact half-open interval
`[2025-01-01T00:00:00Z, 2026-01-01T00:00:00Z)`. Provider-adjusted price fields
are not used as raw market Bars. Credentials exist only in the acquisition
process environment and are never persisted.

## Calendar

ARCX session identity and close timestamps come from a reviewed NYSE 2025
calendar authority, including the January 9 national day of mourning closure,
published holidays, daylight-saving transitions, and the applicable early
closes. Provider rows are mapped to those authoritative UTC session-close
timestamps; Provider row counts never define the expected calendar.

## Corporate Actions

Tiingo corporate-action fields are normalized separately from raw Bars.
Qualification accepts only the currently supported cash-dividend, split, and
reverse-split action types. A missing component or unsupported type blocks
economic research. An authoritative empty component is valid when there are no
actions.

## Snapshot

The qualified dataset is bound to a new immutable DatasetSnapshot containing
SPY Bars, ARCX Calendar, Instrument Master, and Corporate Actions. Its scope also
contains the already-frozen December 2024 context required to resolve five
pre-evaluation warmup Bars. Snapshot content hashes, component hashes, disk
reload, tamper detection, deterministic reconstruction, and offline reads are
validated.

## State Transition

Successful acquisition and qualification performs exactly this transition:

`NOT_FETCHED -> FETCHED_NOT_EVALUATED`

It does not create a Strategy observation and does not transition to
`EVALUATED`. The reservation remains unobserved.

## No Strategy Evaluation

M1-13 does not invoke Strategy, Benchmark, Backtest, comparison, or metrics
services. Ordinary research guards continue to reject the reserved 2025 range.

## No Performance Inspection

Prices are parsed only for schema, Decimal, OHLC, coverage, and integrity checks.
No returns, volatility, drawdown, Sharpe ratio, trend summary, or other economic
performance statistic is calculated or reported.

## Next Stage

Only M1-14 may perform the separately authorized bound holdout execution, using
both the frozen Protocol Hash and the Bound Dataset Hash. Dataset eligibility by
itself is not permission to evaluate the holdout.
