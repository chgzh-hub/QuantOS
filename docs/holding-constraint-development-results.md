# Holding Constraint Development Results

## Protocol

M1-25 executed only immutable protocol
`cbb8f1a69b15548154e1d8f73cf6300ca0a52eb252fe5ebfc4a7f6c7e0c29b3e`.
The sole variable was `minimum_holding_bars ∈ {0,2,3}`. SMA5, 100% target,
10,000 USD independent capital, proportional commission 0.001, adverse 5 bps
slippage, NEXT_BAR_CLOSE, raw/NONE data, corporate-action accounting v1 and the
long-only cash-only boundary remained fixed.

## Dataset Status

The only price source was frozen Development Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`.
Each instrument loaded 22 December 2009 context Bars and 2,013 formal Bars in
`[2010-01-01, 2018-01-01)`. Context populated SMA history only. The interval is
now `OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT`.

## Run Matrix

The formal matrix contained 9 Strategy runs (SPY, QQQ and IWM × Candidates 0,
2 and 3) and one fully invested Benchmark per instrument. Every run had its own
10,000 USD portfolio. A separate deterministic replay repeated the same 12-run
matrix without creating a second logical observation.

## Candidate 0 Baseline

Candidate 0 matched the frozen `simple_trend_filter_target_percent@1.0.0`
baseline facts for all three instruments. It had zero suppressed exits.

## Candidate 2

Candidate 2 satisfied all five preregistered mechanism directions for SPY, QQQ
and IWM: short-cycle count and ratio, turnover and execution cost did not
increase, while average holding duration did not decrease.

## Candidate 3

Candidate 3 satisfied all five directions for SPY and QQQ. On IWM, turnover and
short-cycle measures improved and average duration increased, but modeled
execution cost increased by 121.8244910939 USD, so IWM was correctly marked
`MECHANISM_DIRECTION_NOT_SUPPORTED`.

## Suppressed Exit Evidence

| Instrument | Candidate 0 | Candidate 2 | Candidate 3 |
| --- | ---: | ---: | ---: |
| SPY | 0 | 125 | 190 |
| QQQ | 0 | 111 | 173 |
| IWM | 0 | 122 | 188 |

Suppression is evidence that the exit gate operated. It is not itself a success
criterion, and suppressed requests were discarded rather than queued.

## Raw vs Eligible Transitions

| Instrument | Raw C0/C2/C3 | Eligible C0 | Eligible C2 | Eligible C3 |
| --- | ---: | ---: | ---: | ---: |
| SPY | 552 / 552 / 552 | 551 | 447 | 407 |
| QQQ | 506 / 506 / 506 | 506 | 442 | 400 |
| IWM | 542 / 542 / 542 | 541 | 441 | 409 |

Raw SMA regime transitions were invariant across candidates. Only position exit
eligibility and the resulting executed position transitions changed. No
implementation anomaly was detected.

## Mechanism Results

| Instrument | Candidate | Short Count | Short Ratio | Trips | Avg Hold | Turnover | Cost | Raw Transitions | Eligible Transitions | Suppressed Exits | Time Invested | Avg Deployment |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| SPY | 0 | 202 | 0.734545 | 275 | 4.396364 | 539.827383 | 6100.273421 | 552 | 551 | 0 | 0.601093 | 0.593647 |
| SPY | 2 | 143 | 0.641256 | 223 | 5.977578 | 439.140363 | 5750.697465 | 552 | 447 | 125 | 0.662692 | 0.655858 |
| SPY | 3 | 114 | 0.561576 | 203 | 6.886700 | 401.188831 | 5028.197507 | 552 | 407 | 190 | 0.694983 | 0.687674 |
| QQQ | 0 | 175 | 0.691700 | 253 | 4.826087 | 500.704437 | 7080.613324 | 506 | 506 | 0 | 0.606557 | 0.603372 |
| QQQ | 2 | 135 | 0.610860 | 221 | 6.027149 | 438.334207 | 6360.706935 | 506 | 442 | 111 | 0.661699 | 0.658687 |
| QQQ | 3 | 105 | 0.525000 | 200 | 6.970000 | 396.967296 | 6119.552537 | 506 | 400 | 173 | 0.692499 | 0.689636 |
| IWM | 0 | 201 | 0.744444 | 270 | 4.225926 | 535.223098 | 5547.780134 | 542 | 541 | 0 | 0.567312 | 0.562555 |
| IWM | 2 | 140 | 0.636364 | 220 | 5.736364 | 436.023592 | 5509.170932 | 542 | 441 | 122 | 0.627422 | 0.623256 |
| IWM | 3 | 113 | 0.553922 | 204 | 6.509804 | 405.466268 | 5669.604625 | 542 | 409 | 188 | 0.660209 | 0.656589 |

## Economic Results

| Instrument | Candidate | Return | CAGR | Max DD | Volatility | Sharpe | Dividend | Ending Equity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| SPY | 0 | -0.395663 | -0.061133 | -0.442686 | 0.096724 | -0.603534 | 796.302503 | 6043.371475 |
| SPY | 2 | -0.201093 | -0.027729 | -0.355018 | 0.103378 | -0.220162 | 980.016683 | 7989.072436 |
| SPY | 3 | -0.142089 | -0.019013 | -0.298631 | 0.106637 | -0.126531 | 987.466916 | 8579.112392 |
| QQQ | 0 | -0.028565 | -0.003623 | -0.310281 | 0.112939 | 0.024480 | 524.497720 | 9714.354596 |
| QQQ | 2 | -0.028519 | -0.003617 | -0.311592 | 0.121134 | 0.030856 | 620.142320 | 9714.811085 |
| QQQ | 3 | 0.074373 | 0.009026 | -0.270417 | 0.126544 | 0.134499 | 689.456130 | 10743.734893 |
| IWM | 0 | -0.438272 | -0.069692 | -0.521486 | 0.133898 | -0.472293 | 531.847539 | 5617.278205 |
| IWM | 2 | -0.243812 | -0.034399 | -0.350008 | 0.142906 | -0.173324 | 702.458685 | 7561.884553 |
| IWM | 3 | -0.062265 | -0.008020 | -0.314221 | 0.148884 | 0.020444 | 788.229456 | 9377.347831 |

These economic facts did not override the mechanism rule. All three Strategies
underperformed their corresponding fully invested Benchmark in this interval.

## Selection

| Candidate | SPY | QQQ | IWM | Supported Count | Criterion | Selected |
| --- | --- | --- | --- | ---: | --- | --- |
| 2 | Supported | Supported | Supported | 3 | PASS | Yes |
| 3 | Supported | Supported | Not supported | 2 | PASS | No |

Both candidates passed the 2-of-3 rule. The preregistered smaller behavioral
change rule therefore selected `minimum_holding_bars=2`. Candidate 3's return
values could not override that rule.

## Cross-Hypothesis Contamination

The Development interval was already observed under Signal Persistence. Its
reuse was disclosed and frozen before M1-25, so it is suitable for this
preregistered Development comparison but is not globally unseen.

## Validation Status

Holding Constraint Validation remains
`NOT_EXECUTED_FOR_HOLDING_CONSTRAINT`. No 2018–2021 Holding Constraint Strategy
result was opened. A separate immutable Validation Protocol must be frozen
before any such execution.

## Future 2027 Protection

2027 remains `NOT_FETCHED / NOT_OBSERVED`; local 2027 price metadata count,
Provider calls, price reads and Snapshot creation were all zero.

## Artifact and Replay

The immutable evaluation ID is
`af38a77a-4afe-5e99-903a-126ce63942c2`; its deterministic hash is
`c5723fe9dd70671e4e2fd05978054c38ef36755cc811fe5ce096d17117593bd0`.
All formal and replay input, result, metrics, mechanism, economic, support,
selection and evaluation identities matched. There was one logical Development
observation.

## Limitations

This is a three-ETF, one-period Development experiment on previously observed
historical data. It assumes the frozen transaction-cost model and full target
allocation, and it does not establish Validation replication, strict-holdout
readiness, Strategy approval, PAPER/LIVE eligibility, or future profitability.
