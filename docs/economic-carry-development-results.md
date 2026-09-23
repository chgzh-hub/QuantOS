# Economic Carry Development Results

M1-43 executed the immutable M1-42 Economic Carry Development Protocol once,
followed by one deterministic replay. The evidence is research-only. It is not
Strategy Approval and does not authorize PAPER or LIVE trading.

## Frozen authority

- Protocol hash: `3aea90eb7eb5f50f72be645ecf9947980a1e7f54fa6c560b89ceb628e9720b7d`
- Snapshot hash: `9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`
- Runtime: `simple_trend_filter_exit_continuity_grace_target_percent@1.0.0`
- StrategyVersion: `23cec8b4-b7d7-4967-bab1-6637eeb887e6` (`TESTING`)
- Candidate set: `{0,1,2}`
- Evaluation: `[2010-01-01, 2018-01-01)`
- Initial cash: `10000 USD` independently for every run
- Execution: `NEXT_BAR_CLOSE`, `TARGET_PERCENT v1`
- Commission: `0.001 proportional`
- Slippage: `5 bps adverse`
- Formal Benchmark runs: `0`

## Corporate Action boundary

The Strategy runtime remained blind to Corporate Action facts. Its parameter
surface contained only `sma_period` and `exit_continuity_grace_bars`, and the
formal audit recorded zero Strategy Corporate Action reads.

The Evaluation binds both authority layers without conflating them:

- M1-17 qualification and foundation-binding hashes identify the authoritative
  full qualified facts.
- The Development execution-ledger hashes identify the exact action components
  selected from the frozen Snapshot for each instrument.

Corporate Action Accounting v1 consumed the frozen position history after the
strategy/execution path. Entitlement facts were then derived from applied cash
dividend events with positive start-of-date position quantity.

## Grace-zero baseline identity

| Instrument | Evaluation bars | Equality bars | Baseline transitions | Candidate 0 transitions | Exact sequence |
|---|---:|---:|---:|---:|---|
| SPY | 2013 | 0 | 552 | 552 | PASS |
| QQQ | 2013 | 1 | 506 | 506 | PASS |
| IWM | 2013 | 2 | 542 | 542 | PASS |

The first evaluation state, equality semantics, complete transition sequence,
and final state all matched the original SMA5 baseline.

## Strategy results

| Instrument | Grace | State transitions | Exit deferrals | Deferred bars | Invested bars | Time invested | Avg holding bars | Turnover | Execution cost |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | 0 | 552 | 0 | 0 | 1210 | 0.601093 | 4.384058 | 539.827383 | 6100.273421 |
| SPY | 1 | 371 | 276 | 276 | 1486 | 0.738202 | 7.989247 | 365.967667 | 5047.704278 |
| SPY | 2 | 249 | 276 | 461 | 1671 | 0.830104 | 13.368000 | 243.811645 | 3418.748067 |
| QQQ | 0 | 506 | 0 | 0 | 1221 | 0.606557 | 4.826087 | 500.704437 | 7080.613324 |
| QQQ | 1 | 338 | 253 | 253 | 1474 | 0.732240 | 8.721893 | 333.953629 | 4923.518006 |
| QQQ | 2 | 258 | 253 | 422 | 1643 | 0.816195 | 12.736434 | 254.664398 | 3896.250051 |
| IWM | 0 | 542 | 0 | 0 | 1142 | 0.567312 | 4.214022 | 535.223098 | 5547.780134 |
| IWM | 1 | 375 | 271 | 271 | 1413 | 0.701937 | 7.515957 | 369.090412 | 4907.629227 |
| IWM | 2 | 275 | 271 | 458 | 1600 | 0.794834 | 11.594203 | 270.456355 | 3718.637091 |

## Entitlement results

| Instrument | Grace | Entitlement events | Entitled share quantity | Dividend income |
|---|---:|---:|---:|---:|
| SPY | 0 | 22 | 963 | 796.302503 |
| SPY | 1 | 28 | 1541 | 1283.128554 |
| SPY | 2 | 28 | 1565 | 1308.890026 |
| QQQ | 0 | 22 | 2531 | 524.497720 |
| QQQ | 1 | 27 | 3378 | 670.652720 |
| QQQ | 2 | 28 | 3635 | 723.521500 |
| IWM | 0 | 21 | 1477 | 531.847539 |
| IWM | 1 | 23 | 2046 | 747.896577 |
| IWM | 2 | 28 | 2599 | 941.721976 |

## Entitlement deltas versus grace zero

| Candidate | SPY | QQQ | IWM |
|---:|---:|---:|---:|
| 1 | +6 | +5 | +2 |
| 2 | +6 | +6 | +7 |

Both candidates produced a strict entitlement-event increase on all three
instruments. The magnitude was not used to rank Candidate 1 against Candidate
2.

## Formal claim and selection

| Candidate | SPY | QQQ | IWM | Support count | PASS | Selected |
|---:|---|---|---|---:|---|---|
| 1 | SUPPORTED | SUPPORTED | SUPPORTED | 3 | YES | YES |
| 2 | SUPPORTED | SUPPORTED | SUPPORTED | 3 | YES | NO |

No implementation or accounting anomaly was found. Because both positive-grace
candidates passed, the preregistered smaller-change rule selected Candidate 1.
Dividend income, return, Sharpe, drawdown, turnover, execution cost, and the
larger entitlement increase of Candidate 2 did not affect this choice.

## Descriptive economic evidence

| Instrument | Grace | Total return | CAGR | Max drawdown | Volatility | Sharpe | Ending equity |
|---|---:|---:|---:|---:|---:|---:|---:|
| SPY | 0 | -0.395663 | -0.061133 | -0.442686 | 0.096724 | -0.603534 | 6043.371475 |
| SPY | 1 | -0.086399 | -0.011254 | -0.260267 | 0.111612 | -0.045456 | 9136.014956 |
| SPY | 2 | 0.011633 | 0.001450 | -0.257782 | 0.119825 | 0.072138 | 10116.333898 |
| QQQ | 0 | -0.028565 | -0.003623 | -0.310281 | 0.112939 | 0.024480 | 9714.354596 |
| QQQ | 1 | 0.023821 | 0.002953 | -0.262720 | 0.127902 | 0.087191 | 10238.208514 |
| QQQ | 2 | 0.078547 | 0.009516 | -0.311245 | 0.137007 | 0.137828 | 10785.472549 |
| IWM | 0 | -0.438272 | -0.069692 | -0.521486 | 0.133898 | -0.472293 | 5617.278205 |
| IWM | 1 | -0.177595 | -0.024193 | -0.343393 | 0.152862 | -0.083682 | 8224.046150 |
| IWM | 2 | -0.065388 | -0.008434 | -0.354575 | 0.165356 | 0.031522 | 9346.115185 |

These values are descriptive research evidence only. They did not determine the
formal H5 claim or candidate selection and are not expected-return claims.

## Immutable evidence and replay

- Evaluation ID: `2c19cbfe-f461-5b2a-8d8f-924719a8fbfd`
- Evaluation hash: `f18313504943694a7b71fd2ed4ee04f1748a66be02e6bf7c307a0cab40b65958`
- Replay hash: `a71651f9f833f318e062401e5aab817718da47bc73f45ebcdb5a0912ccc54b37`
- Formal Strategy runs: 9
- Replay Strategy runs: 9
- Formal and replay Benchmark runs: 0
- Backtest delta: 18
- Metrics delta: 18
- Artifact metadata delta: 36
- Logical Development observations: 1

Replay reproduced all input, result, metrics, diagnostics, entitlement,
economic, claim, selection, and Evaluation hashes exactly.

## Protection audit

- Provider calls: 0
- Bar mutations: 0
- Corporate Action mutations: 0
- Snapshot delta: 0
- StrategyVersion delta: 0
- Approval delta: 0
- Production Signal/OrderIntent/RiskDecision/Order/Trade/Position/Portfolio delta: 0
- Validation bars, Strategy runs, accounting, and entitlement metrics: 0
- Validation state: `NOT_EXECUTED_FOR_ECONOMIC_CARRY`
- 2027: `NOT_FETCHED / NOT_OBSERVED`, metadata 0

## Limitations

The Development interval is multi-hypothesis observed research data and is not a
strict unseen holdout. The selected candidate remains `TESTING`. Mechanism
support does not establish benchmark superiority, future profitability, or
trading suitability. Validation requires a separate immutable protocol before
any H5 Validation access.
