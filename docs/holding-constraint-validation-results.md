# Holding Constraint Validation Results

M1-27 is the single sealed, hypothesis-specific Validation observation for the
Holding Constraint mechanism. It is research evidence only and does not approve
a strategy or authorize PAPER, LIVE, or 2027 access.

## Protocol Identity

- Hypothesis: `a383114b7db79f2c4bcb95066665b9437087da8f11b23386bf4afedcc784c6a2`
- Readiness: `6edfe58c0f101ad25c9c3f6c414126c62a2191fe7d801ec67cd9119ed523f48f`
- Development protocol: `cbb8f1a69b15548154e1d8f73cf6300ca0a52eb252fe5ebfc4a7f6c7e0c29b3e`
- Development evaluation: `c5723fe9dd70671e4e2fd05978054c38ef36755cc811fe5ce096d17117593bd0`
- Validation protocol: `12476a1528d0f31822873c6bcbba7766d697f93064f348da47478c9c5a9efc7e`

## Seal

Seal hash `94d8969ec54791e86bee52d297cd9f3d1de0945fd691b38e7b6c0145a272118b`
was reloaded and verified while the protocol remained
`VALIDATION_PROTOCOL_SEALED_UNOPENED`.

## Authorization

The immutable authorization was persisted and reloaded before any Validation
strategy bar was consumed. Its deterministic hash is
`5bc0922b3cddc43e58292dacd6b4ee88e470a7552bd1bdc1b24ea4e93104feb3`.
It binds the exact protocol, seal, Snapshot, StrategyVersion, Candidate 2,
Comparator 0, Candidate 3 prohibition, universe, range, costs, execution, no
Provider, no Signal Persistence, and no 2027 access.

## Dataset Status

Snapshot `1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
provided 20 warmup bars and 1,008 evaluation bars per instrument. Evaluation
was `[2018-01-01, 2022-01-01)`; December 2017 was technical context only.

## Cross-Hypothesis Disclosure

The 2018–2021 history was already observed under Hypothesis 1. This is therefore
Holding Constraint hypothesis-specific Validation, not a globally unseen or
strict untouched final holdout.

## Run Matrix

Formal execution contained exactly 3 Candidate 2 runs, 3 Comparator 0 runs,
and 3 Benchmark runs. A complete identical 3+3+3 replay followed. Each
instrument-role pair used independent USD 10,000 capital. Candidate 3 ran zero
times.

## Comparator

The fixed comparator was `minimum_holding_bars=0`, hash
`9d5d3c99e4e96e0220383c7fb59360ad7eeac2916c8e69b3a7a0ad2a280039a0`.
It was mechanism evidence only and did not reopen candidate selection.

## Selected Candidate

The selected candidate was `minimum_holding_bars=2`, hash
`bdda49a2cfbd8f9c0ffb7f7f7879d1e7429f6cb1ad2c8e5bcd57fcf4c9bbf88a`.

## Counter Semantics

E0 entry fill did not count; E1 counted 1; E2 counted 2 and made a current raw
OFF exit eligible. Suppressed exits were discarded rather than queued, OFF→ON
left no deferred exit, and an actual exit reset the counter.

## Mechanism Results

| Instrument | Role | Min Hold | Short Count | Short Ratio | Trips | Avg Hold | Turnover | Cost | Raw | Eligible | Suppressed | Time Invested | Avg Deployment |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | Comparator | 0 | 77 | 0.631148 | 122 | 5.049180 | 240.863424 | 3731.326745 | 246 | 245 | 0 | 0.618056 | 0.608183 |
| SPY | Selected | 2 | 58 | 0.547170 | 106 | 6.292453 | 209.086593 | 3240.340775 | 246 | 213 | 51 | 0.668651 | 0.657143 |
| QQQ | Comparator | 0 | 78 | 0.629032 | 124 | 5.024194 | 245.177990 | 3871.200778 | 248 | 248 | 0 | 0.618056 | 0.610642 |
| QQQ | Selected | 2 | 58 | 0.547170 | 106 | 6.367925 | 210.584840 | 3759.990994 | 248 | 212 | 52 | 0.669643 | 0.662716 |
| IWM | Comparator | 0 | 79 | 0.642276 | 123 | 4.577236 | 243.544759 | 3578.029512 | 246 | 246 | 0 | 0.558532 | 0.553343 |
| IWM | Selected | 2 | 60 | 0.555556 | 108 | 5.814815 | 212.545663 | 2972.056211 | 246 | 216 | 65 | 0.623016 | 0.616810 |

## Raw Transition Invariance

Raw transition counts were equal for Comparator and Selected on every
instrument: SPY 246, QQQ 248, and IWM 246. No implementation anomaly occurred.

## Suppressed Exits

Comparator suppressed exits were exactly zero. Candidate 2 activated the
holding gate: SPY 51, QQQ 52, and IWM 65 suppressed exits.

## Economic Results

| Instrument | Role | Return | CAGR | Max DD | Volatility | Sharpe | Dividend | Ending Equity |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| SPY | Comparator | 0.043004 | 0.010596 | -0.135736 | 0.114414 | 0.149318 | 466.898586 | 10430.041841 |
| SPY | Selected | 0.037869 | 0.009348 | -0.134210 | 0.124770 | 0.137029 | 465.277820 | 10378.687045 |
| QQQ | Comparator | 0.099631 | 0.024061 | -0.234549 | 0.144185 | 0.237029 | 183.309000 | 10996.308222 |
| QQQ | Selected | 0.404322 | 0.088721 | -0.206236 | 0.155381 | 0.624760 | 221.140420 | 14043.219426 |
| IWM | Comparator | -0.043168 | -0.010986 | -0.260798 | 0.155972 | 0.007380 | 169.388972 | 9568.319460 |
| IWM | Selected | -0.208298 | -0.056795 | -0.381391 | 0.173531 | -0.249348 | 222.069769 | 7917.023558 |

These economic metrics are `DESCRIPTIVE_ONLY` and did not alter the mechanism
decision.

## Benchmark Context

| Instrument | Return | CAGR | Max DD | Volatility | Sharpe | Dividend | Ending Equity |
|---|---:|---:|---:|---:|---:|---:|---:|
| SPY | 0.814353 | 0.160828 | -0.320216 | 0.196478 | 0.857803 | 796.499604 | 18143.529356 |
| QQQ | 1.512800 | 0.259432 | -0.280845 | 0.240081 | 1.081463 | 398.051160 | 25128.003409 |
| IWM | 0.488041 | 0.104618 | -0.398520 | 0.249402 | 0.524828 | 518.249216 | 14880.414526 |

Benchmark comparison is context, not a mechanism override or trading approval.

## Per-Instrument Validation Decisions

| Instrument | Raw Equal | Short Count ≤ | Short Ratio ≤ | Turnover ≤ | Cost ≤ | Avg Hold ≥ | Anomaly | Supported |
|---|---|---|---|---|---|---|---|---|
| SPY | yes | yes | yes | yes | yes | yes | NONE | yes |
| QQQ | yes | yes | yes | yes | yes | yes | NONE | yes |
| IWM | yes | yes | yes | yes | yes | yes | NONE | yes |

## Final Validation Decision

Supported count was 3/3. The preregistered decision is
`MECHANISM_CONFIRMED`. Evaluation hash:
`0677b74a5599d7b6644c9907eea7f9687cb177a58b6b0a471733ff64510ebe48`.
The deterministic replay hash is
`f814b6e1a682b83e099c6cf9c536a0fadcccb0bbeb13f3dfa5e4c67889709f50`.

## Candidate 3 Not Executed

Candidate 3 remained `NOT_AUTHORIZED_FOR_VALIDATION`; formal and replay runs
were both zero. It was not used as a rescue candidate.

## Signal Persistence Not Used

No confirmation bars, pending regime state, Signal Persistence runtime, or
combined hypothesis was used. Signal Persistence runs were zero.

## Validation Is Now Observed

The interval is permanently `OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION`.
Formal execution represents one logical observation; replay added zero logical
observations. It must never again be described as unexecuted or unseen for
Holding Constraint.

## Future 2027 Protection

2027 remained `NOT_FETCHED / NOT_OBSERVED`, with local price metadata count 0
before and after. Provider calls were zero.

## Limitations

Mechanism confirmation does not establish economic superiority: SPY Selected
was slightly below Comparator, QQQ was above it, and IWM was materially below
it; all three trailed their fully invested Benchmarks on total return. This
Validation is cross-hypothesis observed, uses three ETFs and one historical
interval, and does not authorize strategy approval, production trading, PAPER,
LIVE, parameter changes, combined hypotheses, or consumption of 2027.

