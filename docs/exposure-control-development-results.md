# Exposure Control Development Results

## Protocol Identity

M1-32 executed the frozen M1-31 protocol without changing its candidates or
selection rule. The authoritative hashes are:

- Hypothesis: `1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085`
- Ledger: `5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`
- Semantic specification: `8dd885e4b9042b10fe75a0ffc4d1e8ab0ba45f32b061414222a43f02f5ace62a`
- Readiness amendment: `6a765eaad5fb32105985d4e8eb9443f33e6b831ef37d9e2b39505ba455232a3e`
- Development protocol: `9de9e7a593abf671cdfeca68b2db35290273c16d194464a482e1aa05b11336df`
- Cost identity: `62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`

StrategyVersion `f3053374-82c5-40a9-9385-cd06b75f1530` remained `TESTING`,
using `simple_trend_filter_exposure_control_target_percent@1.0.0`.

## Dataset Status

The only Development Snapshot hash was
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`.
Evaluation was `[2010-01-01, 2018-01-01)` with 2009-12 used only for SMA
warmup. This is a `MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET`, not globally
unseen data.

## Run Matrix

The formal matrix was exactly SPY/QQQ/IWM × `{0, 0.25, 0.50}`, plus one
`fully_invested_buy_and_hold@1.0.0` Benchmark per instrument. Every run had
independent 10,000 USD capital. Fixed inputs were SMA5, ON target 1,
commission 0.001, adverse slippage 5 bps, TARGET_PERCENT v1, NEXT_BAR_CLOSE,
Adjustment.NONE, Corporate Action accounting v1, long-only, cash-only, no
leverage, and no short. Formal execution and replay each produced 9 Strategy
and 3 Benchmark runs; replay did not add a logical observation.

## Baseline

Candidate 0 maps ON to 1 and OFF to 0. It matched the frozen baseline identity
and served only as the preregistered comparator.

## Candidate 0.25

Candidate 0.25 maps ON to 1 and OFF to 0.25. Mapping passed on all instruments.
Return was no worse than baseline and volatility below Benchmark on all three,
but maximum drawdown was worse than Benchmark on all three. Support was 0/3.

## Candidate 0.50

Candidate 0.50 maps ON to 1 and OFF to 0.50. Mapping passed on all instruments.
Return was no worse than baseline and volatility below Benchmark on all three;
only IWM also preserved the Benchmark drawdown boundary. Support was 1/3.

## Raw Regime Invariance

| Instrument | Candidate 0 | Candidate 0.25 | Candidate 0.50 | Invariant |
|---|---:|---:|---:|---|
| SPY | 552 | 552 | 552 | PASS |
| QQQ | 506 | 506 | 506 | PASS |
| IWM | 542 | 542 | 542 | PASS |

ON/OFF counts were also invariant: SPY 1210/803, QQQ 1221/792, and IWM
1142/871.

## Exposure Mapping Integrity

For all instruments and both nonzero candidates, average target and realized
deployment exceeded baseline, average cash was below baseline, and average
target remained below one. Every registered mapping check passed.

## Exposure Ordering

On every instrument, target and deployed exposure strictly increased from 0 to
0.25 to 0.50, while cash strictly decreased. No implementation anomaly arose.

## Economic Metrics

| Instrument | Candidate | Avg target | Avg deployed | Avg cash | Nonzero | Changes | Turnover | Cost | Return | CAGR | Max DD | Vol | Sharpe | Dividend | Equity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | 0 | .601093 | .593647 | .406353 | .601093 | 552 | 539.827383 | 6100.273421 | -.395663 | -.061133 | -.442686 | .096724 | -.603534 | 796.302503 | 6043.371475 |
| SPY | .25 | .700820 | .697831 | .302169 | .999503 | 552 | 401.106413 | 5494.253196 | -.098742 | -.012937 | -.248497 | .100532 | -.079097 | 1113.052017 | 9012.581316 |
| SPY | .50 | .800546 | .798497 | .201503 | .999503 | 552 | 266.696213 | 4451.301478 | .322244 | .035607 | -.215503 | .111124 | .370560 | 1524.124321 | 13222.435116 |
| QQQ | 0 | .606557 | .603372 | .396628 | .606557 | 506 | 500.704437 | 7080.613324 | -.028565 | -.003623 | -.310281 | .112939 | .024480 | 524.497720 | 9714.354596 |
| QQQ | .25 | .704918 | .703793 | .296207 | .999503 | 506 | 372.784236 | 6272.817064 | .369605 | .040182 | -.193387 | .116933 | .395522 | 721.107520 | 13696.050056 |
| QQQ | .50 | .803279 | .801733 | .198267 | .999503 | 506 | 247.233130 | 4981.993112 | .909791 | .084413 | -.160813 | .127906 | .697733 | 971.217280 | 19097.907768 |
| IWM | 0 | .567312 | .562555 | .437445 | .567312 | 542 | 535.223098 | 5547.780134 | -.438272 | -.069692 | -.521486 | .133898 | -.472293 | 531.847539 | 5617.278205 |
| IWM | .25 | .675484 | .673871 | .326129 | .999503 | 542 | 398.248946 | 5129.884589 | -.149738 | -.020113 | -.341086 | .138698 | -.076968 | 754.937042 | 8502.620353 |
| IWM | .50 | .783656 | .781976 | .218024 | .999503 | 542 | 265.310018 | 4278.427708 | .260421 | .029414 | -.270431 | .151996 | .266867 | 1055.716810 | 12604.211402 |

Minimum deployment was 0 for every run; maximum deployment was below 1 for
every run. Raw transition and ON/OFF identities are recorded above.

## Opportunity Cost Evidence

Both candidates returned at least as much as baseline on all instruments, so
all six opportunity-cost direction checks passed. This was necessary but not
sufficient for selection.

## Risk Preservation Evidence

| Candidate | Instrument | Candidate vol | Benchmark vol | Vol pass | Candidate DD | Benchmark DD | DD pass | Risk preserved |
|---:|---|---:|---:|---|---:|---:|---|---|
| .25 | SPY | .100532 | .138727 | PASS | -.248497 | -.179835 | FAIL | FAIL |
| .25 | QQQ | .116933 | .161668 | PASS | -.193387 | -.159371 | FAIL | FAIL |
| .25 | IWM | .138698 | .190497 | PASS | -.341086 | -.283906 | FAIL | FAIL |
| .50 | SPY | .111124 | .138727 | PASS | -.215503 | -.179835 | FAIL | FAIL |
| .50 | QQQ | .127906 | .161668 | PASS | -.160813 | -.159371 | FAIL | FAIL |
| .50 | IWM | .151996 | .190497 | PASS | -.270431 | -.283906 | PASS | PASS |

## Tradeoff Support

| Candidate | Instrument | Mapping | Return | Vol | DD | Tradeoff |
|---:|---|---|---|---|---|---|
| .25 | SPY | PASS | PASS | PASS | FAIL | NO |
| .25 | QQQ | PASS | PASS | PASS | FAIL | NO |
| .25 | IWM | PASS | PASS | PASS | FAIL | NO |
| .50 | SPY | PASS | PASS | PASS | FAIL | NO |
| .50 | QQQ | PASS | PASS | PASS | FAIL | NO |
| .50 | IWM | PASS | PASS | PASS | PASS | YES |

| Candidate | SPY | QQQ | IWM | Count | Multi-instrument | Selected |
|---:|---|---|---|---:|---|---|
| .25 | NO | NO | NO | 0 | FAIL | NO |
| .50 | NO | NO | YES | 1 | FAIL | NO |

## Candidate 0.25 Delta Table

| Instrument | Δ target | Δ deploy | Δ cash | Δ nonzero | Δ turnover | Δ cost | Δ return | Δ CAGR | Δ DD | Δ vol | Δ Sharpe | Δ dividend | Δ equity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | .099727 | .104184 | -.104184 | .398410 | -138.720970 | -606.020226 | .296921 | .048195 | .194189 | .003808 | .524437 | 316.749514 | 2969.209841 |
| QQQ | .098361 | .100421 | -.100421 | .392946 | -127.920201 | -807.796259 | .398170 | .043805 | .116894 | .003995 | .371043 | 196.609800 | 3981.695459 |
| IWM | .108172 | .111315 | -.111315 | .432191 | -136.974152 | -417.895545 | .288534 | .049579 | .180400 | .004801 | .395326 | 223.089503 | 2885.342148 |

Target-change deltas were zero on every instrument.

## Candidate 0.50 Delta Table

| Instrument | Δ target | Δ deploy | Δ cash | Δ nonzero | Δ turnover | Δ cost | Δ return | Δ CAGR | Δ DD | Δ vol | Δ Sharpe | Δ dividend | Δ equity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | .199454 | .204850 | -.204850 | .398410 | -273.131170 | -1648.971943 | .717906 | .096739 | .227183 | .014400 | .974094 | 727.821818 | 7179.063641 |
| QQQ | .196721 | .198361 | -.198361 | .392946 | -253.471307 | -2098.620211 | .938355 | .088036 | .149468 | .014967 | .673254 | 446.719560 | 9383.553171 |
| IWM | .216344 | .219421 | -.219421 | .432191 | -269.913080 | -1269.352427 | .698693 | .099106 | .251055 | .018098 | .739160 | 523.869271 | 6986.933198 |

Target-change deltas were zero on every instrument.

## Turnover / Costs

Both candidates reduced turnover and execution cost relative to baseline on
every instrument. These observations were descriptive, not selection rules.

## Dividend Evidence

Dividend income rose with exposure on every instrument, but was not a PASS
condition.

## Benchmark Context

| Instrument | Return | CAGR | Max DD | Vol | Sharpe | Dividend | Equity |
|---|---:|---:|---:|---:|---:|---:|---:|
| SPY | 1.581129 | .126111 | -.179835 | .138727 | .925775 | 2495.115757 | 25811.292099 |
| QQQ | 2.513810 | .170473 | -.159371 | .161668 | 1.054832 | 1644.977900 | 35138.102460 |
| IWM | 1.570148 | .125509 | -.283906 | .190497 | .716150 | 1879.203144 | 25701.478331 |

The Benchmark supplied the risk boundary and context; it was not a candidate.

## Candidate Selection

Selected candidate: `NONE`. Candidate 0.25 supported 0/3 and Candidate 0.50
supported 1/3, below the frozen 2/3 threshold. Return, Sharpe, and CAGR could
not override that rule. The smaller-change tie-breaker did not activate.

## Development Evaluation Artifact

- Evaluation ID: `88e2dd1d-ec16-56fd-8682-bcc2c715166d`
- Evaluation hash: `89fb167ac7afe3ecde5fdf486c4265a1a4c048a72306d478b6cf57bfa505820d`
- State: `OBSERVED_FOR_EXPOSURE_CONTROL_DEVELOPMENT`
- Logical observations: 1
- Anomaly: `NO_IMPLEMENTATION_ANOMALY`

The immutable ignored payload resides below `data/parquet/research/m1-32/`.
Reload, tamper detection, and deterministic replay were verified.

## Additive Provenance Amendment

A Decimal cost-basis precision defect blocked strict PnL conservation before
the successful formal evaluation. With explicit authorization, the fix is
registered as a pre-execution defect correction that preserves Corporate
Action Accounting v1 semantics. It stores aggregate cost basis exactly,
allocates partial-sale basis at the persistence precision, preserves basis
through splits, and supplies the execution price as the initial mark.

The original Evaluation Artifact was not deleted, overwritten, or changed. Its
file SHA-256 remains
`33090f20b3bdc4fbc30e1acd8d14dfe6c6a72bbca82d82afcd0952dfb0d61c6e`.
The append-only amendment has ID
`3bd58e27-b5ea-553d-9624-c54e7cb52a49` and hash
`52db9c01a8a28decc4800cade3c42470fa5404fe07ebabac9cf3270fb4595632`.
It binds base `portfolio.py` SHA-256
`d8f3f0e38d0721abab4dba4eaf8d0f20f89547976138c61c6293b3c5ea98ead6`
to the actually executed SHA-256
`685ff7a721368bfd937e02bb0534866bd254a03c5f3abc76417884f48c9d24f8`.
The amendment repeated zero formal runs, rewrote zero persisted database rows,
changed zero formal results, and added zero logical observations.

## Cross-Hypothesis Contamination

This dataset was observed by other hypotheses. M1-32 does not relabel it as
globally unseen, strict holdout, or independently fresh market evidence.

## Validation Status

Validation remains `NOT_EXECUTED_FOR_EXPOSURE_CONTROL`, with zero Validation
Strategy runs. Selection `NONE` does not authorize Validation.

## Future 2027 Protection

2027 remains `NOT_FETCHED / NOT_OBSERVED`, with metadata 0 and Provider calls
0. No 2027 data was requested or read.

## Limitations

This is one Development interval and three US ETFs on multi-hypothesis observed
data. It does not establish generalization or authorize Strategy Approval,
PAPER, LIVE, or trading. Hypothesis 3 must now be sealed or independently
reassessed under prior governance; the observed candidate set must not be
expanded or tuned post hoc.
