# Signal Persistence Development Results

## Protocol Identity

M1-19 executed the frozen M1-18 protocol
`9923c1b60d79ac9cbc5c0156e31d7e9b29719b856f8de003cc71e0bb09337ccf`
for hypothesis
`d8bdae09453636f7db2a84232dd44e3fb6406b29ed0983dc1562493e36814b90`.
It retained foundation binding
`1164e98a0f4caea70ad3994999a82e968bbe2edd909a05ba74daba5df7f892d3`
and StrategyVersion `104d10ad-7c67-412d-bec1-e5970ac33c5e` in `TESTING`.

## Development Dataset

All market facts came offline from immutable Development Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`.
The evaluation range was `[2010-01-01, 2018-01-01)`; 2009-12 was used only
to make SMA5 ready and contributed no evaluation callback, signal, trade, or metric.
Each instrument/candidate was an independent 10,000 USD experiment.

## Run Matrix

The formal matrix contained exactly 9 strategy runs: candidates 1, 2, and 3
for each of SPY/ARCX, QQQ/XNAS, and IWM/ARCX. One fully invested buy-and-hold
benchmark ran per instrument (3 total). The complete 9+3 matrix was then replayed.
No Provider was called.

## Mechanism Results

Values below are exact Development facts rounded for readability; the immutable
evaluation Artifact retains full Decimal precision.

| Instrument | Candidate | Transitions | Short cycles | Short ratio | Round trips | Avg hold (bars) | Turnover | Cost (USD) | Time invested | Avg deployment | Return | CAGR | Max DD | Vol | Sharpe | Dividend (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | 1 | 552 | 202 | 73.45% | 275 | 4.40 | 539.83 | 6,100.27 | 60.11% | 59.36% | -39.57% | -6.11% | -44.27% | 9.67% | -0.604 | 796.30 |
| SPY | 2 | 306 | 77 | 50.33% | 153 | 8.01 | 303.25 | 3,845.42 | 60.85% | 60.25% | -15.99% | -2.16% | -31.70% | 9.93% | -0.170 | 998.59 |
| SPY | 3 | 199 | 29 | 29.29% | 99 | 12.84 | 194.86 | 2,597.49 | 64.48% | 63.75% | -8.79% | -1.15% | -30.37% | 10.03% | -0.065 | 834.33 |
| QQQ | 1 | 506 | 175 | 69.17% | 253 | 4.83 | 500.70 | 7,080.61 | 60.66% | 60.34% | -2.86% | -0.36% | -31.03% | 11.29% | 0.024 | 524.50 |
| QQQ | 2 | 294 | 69 | 46.94% | 147 | 8.54 | 291.34 | 4,312.36 | 62.34% | 62.08% | -3.45% | -0.44% | -26.67% | 11.39% | 0.019 | 581.53 |
| QQQ | 3 | 204 | 25 | 24.51% | 102 | 12.59 | 201.87 | 3,028.91 | 63.79% | 63.50% | 6.90% | 0.84% | -27.20% | 11.31% | 0.131 | 470.61 |
| IWM | 1 | 542 | 201 | 74.44% | 270 | 4.23 | 535.22 | 5,547.78 | 56.73% | 56.26% | -43.83% | -6.97% | -52.15% | 13.39% | -0.472 | 531.85 |
| IWM | 2 | 308 | 80 | 51.95% | 154 | 7.49 | 304.35 | 3,589.76 | 57.28% | 56.88% | -29.78% | -4.33% | -43.81% | 13.09% | -0.273 | 498.01 |
| IWM | 3 | 208 | 39 | 37.50% | 104 | 11.27 | 205.85 | 2,685.75 | 58.22% | 57.89% | -16.18% | -2.19% | -34.23% | 13.52% | -0.096 | 717.88 |

## Economic Results

Ending equities for candidates 1/2/3 were respectively SPY 6,043.37 / 8,401.23 /
9,120.73 USD, QQQ 9,714.35 / 9,655.22 / 10,690.05 USD, and IWM 5,617.28 /
7,022.09 / 8,382.48 USD. These are descriptive Development observations only.

The one-per-instrument economic-context benchmarks ended at 25,811.29 USD (SPY),
35,138.10 USD (QQQ), and 25,701.48 USD (IWM), with respective total returns of
158.11%, 251.38%, and 157.01%. Benchmark performance was not a selection criterion.

## Per-Instrument Comparisons

Candidate 2 versus each same-instrument candidate-1 baseline:

| Instrument | Δ transitions | Δ short cycles | Δ short ratio | Δ turnover | Δ cost (USD) | Support |
|---|---:|---:|---:|---:|---:|---|
| SPY | -246 | -125 | -23.13 pp | -236.58 | -2,254.85 | SUPPORTED |
| QQQ | -212 | -106 | -22.23 pp | -209.36 | -2,768.26 | SUPPORTED |
| IWM | -234 | -121 | -22.50 pp | -230.87 | -1,958.02 | SUPPORTED |

Candidate 3 versus each same-instrument candidate-1 baseline:

| Instrument | Δ transitions | Δ short cycles | Δ short ratio | Δ turnover | Δ cost (USD) | Support |
|---|---:|---:|---:|---:|---:|---|
| SPY | -353 | -173 | -44.16 pp | -344.96 | -3,502.78 | SUPPORTED |
| QQQ | -302 | -150 | -44.66 pp | -298.84 | -4,051.71 | SUPPORTED |
| IWM | -334 | -162 | -36.94 pp | -329.37 | -2,862.03 | SUPPORTED |

Full-precision deltas for exposure, return, CAGR, drawdown, volatility, Sharpe,
and dividends are stored in the immutable evaluation Artifact.

## Multi-Instrument Decision

Both candidate 2 and candidate 3 met all four pre-registered non-increase checks
on all 3 of 3 instruments. Equality would have counted only as non-worsening; the
observed four selection metrics all decreased in this evaluation.

## Candidate Selection

`confirmation_bars=2` is `DEVELOPMENT_SELECTED_FOR_POSSIBLE_VALIDATION` because
both candidates qualified and the pre-registered smaller-behavior-change preference
requires choosing 2. Returns, CAGR, drawdown, volatility, Sharpe, and benchmark
comparisons did not override this decision.

## Validation Status

The Validation Snapshot identity was checked only as reservation metadata. No
2018-2021 Strategy evaluation Bars were loaded and Validation strategy runs remain
zero. Its state remains `VALIDATION_RESERVED_UNOPENED`. Candidate 2 is not approved
and M1-20 may only freeze a separate Validation protocol before any Validation run.

## Development Is Now Observed

The 2010-2017 interval is now
`OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT` and must never again be represented
as unseen for this hypothesis. Evaluation hash:
`49dfc6fdf3a7b08f9b17088e479beb7e0cc9518a43cc8258828567a8cdc433bf`.

## Limitations

This was a deterministic three-instrument mechanism study, not a randomized sample.
It provides no p-value, statistical-significance claim, investment advice, live
eligibility, or future-return estimate. High turnover and execution costs remain
economically material even after persistence reduced them. Tax, spread dynamics,
market impact, borrow, and portfolio allocation were outside the frozen protocol.

## No Return Optimization

No candidate, SMA period, cost assumption, target allocation, date range, universe,
or benchmark was changed after results were opened. No result was ranked to maximize
return or Sharpe. 2027 remains `NOT_FETCHED / NOT_OBSERVED` with zero local price
metadata.
