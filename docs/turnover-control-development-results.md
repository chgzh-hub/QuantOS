# Turnover Control Development Results

## Hypothesis

Hypothesis 4, `Turnover Control`, tests the frozen prediction that a
turnover-control-only variant lowers both turnover and execution cost under
identical commission and slippage assumptions. The hypothesis hash is
`a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8` and
the authoritative Ledger hash is
`5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`.

## Frozen Protocol

M1-36 executed protocol
`b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b`
without changing candidates, thresholds, costs, metrics, PASS criteria, the
2/3 rule, or the smaller-change preference. It binds semantic specification
`128c0e40988fcb88c0a7e25654ac29d2538d868aa01a9bbb3794aaed8aa49cc1`
and readiness amendment
`219221d4ebb8c8bcecbd4f447d3a6995b48da8aac00e93fcbfaab49311518d95`.
StrategyVersion `b4b43e24-dd93-4d8b-aca9-f8839b1dd23d` remained `TESTING`
and used `simple_trend_filter_turnover_hysteresis_target_percent@1.0.0`.

## Development Dataset

The only Development Snapshot hash was
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`.
Evaluation was `[2010-01-01, 2018-01-01)` with 22 warmup bars per instrument;
each instrument had 2,013 evaluation bars. The dataset remains
`MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET`, not globally unseen data.

## Formal Matrix

The formal matrix was exactly SPY/QQQ/IWM × `{0, 25, 50}` bps plus one
`fully_invested_buy_and_hold@1.0.0` Benchmark per instrument: 9 Strategy and
3 Benchmark runs. Every run had independent 10,000 USD capital. Fixed inputs
were SMA5, ON/OFF targets 1/0, commission 0.001 proportional, adverse
slippage 5 bps, TARGET_PERCENT v1, NEXT_BAR_CLOSE, Adjustment.NONE,
Corporate Action Accounting v1, long-only, cash-only, no leverage, and no
short. The cost hash was
`62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`.

| Instrument | Candidate | Transitions | OFF→ON | ON→OFF | Round trips | Avg hold | Time invested | Avg capital | Turnover | Cost | Return | CAGR | Max DD | Vol | Sharpe | Dividend | Equity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | 0 | 552 | 276 | 276 | 275 | 4.396364 | .601093 | .593647 | 539.827383 | 6100.273421 | -.395663 | -.061133 | -.442686 | .096724 | -.603534 | 796.302503 | 6043.371475 |
| SPY | 25 | 357 | 179 | 178 | 178 | 6.960674 | .622454 | .615285 | 354.185287 | 4609.603094 | -.138289 | -.018470 | -.278987 | .098080 | -.140874 | 1080.206652 | 8617.106125 |
| SPY | 50 | 251 | 126 | 125 | 125 | 10.192000 | .645802 | .640824 | 246.828981 | 3435.831594 | .073484 | .008921 | -.280754 | .099998 | .138925 | 1163.954000 | 10734.843815 |
| QQQ | 0 | 506 | 253 | 253 | 253 | 4.826087 | .606557 | .603372 | 500.704437 | 7080.613324 | -.028565 | -.003623 | -.310281 | .112939 | .024480 | 524.497720 | 9714.354596 |
| QQQ | 25 | 358 | 179 | 179 | 179 | 7.022346 | .624441 | .621952 | 354.315822 | 5685.383293 | .169878 | .019847 | -.268695 | .112452 | .231126 | 605.101840 | 11698.778247 |
| QQQ | 50 | 286 | 143 | 143 | 143 | 8.972028 | .637357 | .634221 | 282.899426 | 4169.644574 | -.008335 | -.001048 | -.317970 | .113499 | .047702 | 579.316860 | 9916.647786 |
| IWM | 0 | 542 | 271 | 271 | 270 | 4.225926 | .567312 | .562555 | 535.223098 | 5547.780134 | -.438272 | -.069692 | -.521486 | .133898 | -.472293 | 531.847539 | 5617.278205 |
| IWM | 25 | 406 | 203 | 203 | 202 | 5.688119 | .575261 | .571394 | 404.912797 | 5224.691752 | -.192440 | -.026417 | -.376823 | .134514 | -.131646 | 701.404258 | 8075.595506 |
| IWM | 50 | 323 | 162 | 161 | 161 | 7.310559 | .589170 | .586154 | 320.555521 | 4748.967591 | -.003344 | -.000419 | -.275272 | .135886 | .064941 | 804.912842 | 9966.558351 |

## Candidate 0

Candidate 0 was the sole formal comparator. Its full real-data raw regime
sequence matched the independent baseline sequence on all three instruments,
including the first evaluation bar, equality semantics, every transition, and
the final state. Equality-bar counts were SPY 0, QQQ 1, and IWM 2.

## Candidate 25

Candidate 25 reduced transitions, turnover, and execution cost relative to
Candidate 0 on SPY, QQQ, and IWM. Directional transition differences were at
most one and transition decomposition was exact. It therefore supported the
frozen claim on 3/3 instruments.

## Candidate 50

Candidate 50 also reduced transitions, turnover, and execution cost relative
to Candidate 0 on all three instruments, with valid directional integrity and
exact decomposition. It supported the frozen claim on 3/3 instruments.

## Benchmark Context

| Instrument | Return | CAGR | Max DD | Vol | Sharpe | Dividend | Equity |
|---|---:|---:|---:|---:|---:|---:|---:|
| SPY | 1.581129 | .126111 | -.179835 | .138727 | .925775 | 2495.115757 | 25811.292099 |
| QQQ | 2.513810 | .170473 | -.159371 | .161668 | 1.054832 | 1644.977900 | 35138.102460 |
| IWM | 1.570148 | .125509 | -.283906 | .190497 | .716150 | 1879.203144 | 25701.478331 |

Benchmark results are descriptive economic context only. They did not enter
the Turnover Control claim or candidate selection.

## Transition Evidence

| Candidate | Instrument | Δ transitions | Δ round trips | Δ avg hold | Δ time invested | Δ avg capital |
|---:|---|---:|---:|---:|---:|---:|
| 25 | SPY | -195 | -97 | 2.564311 | .021361 | .021638 |
| 25 | QQQ | -148 | -74 | 2.196259 | .017884 | .018580 |
| 25 | IWM | -136 | -68 | 1.462193 | .007948 | .008839 |
| 50 | SPY | -301 | -150 | 5.795636 | .044709 | .047177 |
| 50 | QQQ | -220 | -110 | 4.145941 | .030800 | .030849 |
| 50 | IWM | -219 | -109 | 3.084633 | .021858 | .023599 |

All positive-band transition counts were at or below their same-instrument
baseline. For every run, raw transitions equalled OFF→ON plus ON→OFF and the
directional difference was at most one. No implementation anomaly occurred.

## Turnover Evidence

| Candidate | SPY Δ turnover | QQQ Δ turnover | IWM Δ turnover |
|---:|---:|---:|---:|
| 25 | -185.642095 | -146.388615 | -130.310301 |
| 50 | -292.998402 | -217.805011 | -214.667577 |

Every delta was strictly negative. Equality would have failed the frozen
criterion; no equality or post-hoc percentage threshold was used.

## Execution Cost Evidence

| Candidate | SPY Δ cost | QQQ Δ cost | IWM Δ cost |
|---:|---:|---:|---:|
| 25 | -1490.670327 | -1395.230031 | -323.088382 |
| 50 | -2664.441827 | -2910.968749 | -798.812543 |

Every delta was strictly negative under the identical frozen cost model.
Equality would have failed; no post-hoc magnitude threshold was introduced.

## Economic Evidence

| Candidate | Instrument | Δ return | Δ CAGR | Δ DD | Δ vol | Δ Sharpe | Δ dividend | Δ equity |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 25 | SPY | .257373 | .042663 | .163699 | .001356 | .462660 | 283.904149 | 2573.734650 |
| 25 | QQQ | .198442 | .023470 | .041585 | -.000487 | .206647 | 80.604120 | 1984.423651 |
| 25 | IWM | .245832 | .043275 | .144664 | .000616 | .340647 | 169.556719 | 2458.317301 |
| 50 | SPY | .469147 | .070054 | .161932 | .003273 | .742459 | 367.651497 | 4691.472340 |
| 50 | QQQ | .020229 | .002576 | -.007689 | .000561 | .023223 | 54.819140 | 202.293189 |
| 50 | IWM | .434928 | .069272 | .246214 | .001989 | .537235 | 273.065303 | 4349.280146 |

These metrics are `DESCRIPTIVE_ONLY`. Return, CAGR, drawdown, volatility,
Sharpe, dividend, and ending equity did not alter claim or selection.

## Formal Claim Decisions

| Candidate | Instrument | Turnover pass | Cost pass | Anomaly | Claim supported |
|---:|---|---|---|---|---|
| 25 | SPY | PASS | PASS | NO | YES |
| 25 | QQQ | PASS | PASS | NO | YES |
| 25 | IWM | PASS | PASS | NO | YES |
| 50 | SPY | PASS | PASS | NO | YES |
| 50 | QQQ | PASS | PASS | NO | YES |
| 50 | IWM | PASS | PASS | NO | YES |

## Across-Instrument Decisions

| Candidate | SPY | QQQ | IWM | Support count | Criterion | Selected |
|---:|---|---|---|---:|---|---|
| 25 | YES | YES | YES | 3 | PASS | YES |
| 50 | YES | YES | YES | 3 | PASS | NO |

Both candidates exceeded the frozen 2/3 support requirement.

## Candidate Selection

Selected candidate: `25` bps. Both candidates passed, so the preregistered
smaller-change rule selected 25. Candidate 50's larger turnover/cost reduction
and any economic ranking were prohibited from overriding that rule.

## Replay

After the formal Evaluation was frozen, the exact 9 Strategy and 3 Benchmark
runs were replayed. Result hashes, metrics hashes, primary/economic metrics,
decisions, selected candidate, and Evaluation hash all matched exactly.
Replay hash:
`0982ad3c44715f174c573fa293ca7b06f3f26705c111ccb11db14884a47b5752`.
Replay added zero logical observations.

## Validation Status

Validation remains `NOT_EXECUTED_FOR_TURNOVER_CONTROL`; Validation Strategy
runs are zero. Selecting 25 in Development does not authorize Validation.

## Cross-Hypothesis Contamination

The 2010–2017 Development interval was previously observed by Hypotheses 1,
2, and 3. M1-36 records this fact and does not relabel the dataset as globally
unseen, strict holdout, or independently fresh market evidence.

## Future 2027

2027 remains `NOT_FETCHED / NOT_OBSERVED`, with metadata 0 and Provider calls
0. No 2027 data was requested, read, snapshotted, or evaluated.

## Limitations

This is one Development interval, three US ETFs, and a previously observed
research dataset. It tests the preregistered mechanism claim only; it does not
establish generalization, investment profitability, or Strategy Approval, and
does not authorize PAPER, LIVE, or trading. The immutable Evaluation has ID
`1e37e077-642c-5006-8739-c77ec6d10745` and hash
`bb268dd473fe35816dbe6dc50f65e18505ffc75053004f9bc07545b417844166`.
Only a separately frozen M1-37 Validation protocol may authorize a later
Validation execution.
