# Turnover Control Validation Results

## Hypothesis

M1-38 evaluates whether the fixed 25 bps symmetric SMA5 hysteresis mechanism
strictly lowers both turnover and execution cost relative to Candidate 0 on at
least two of SPY, QQQ, and IWM. Economic performance is descriptive only.

## Development Selection

The Development-selected Validation candidate is 25 bps. Candidate 50 was
supported in Development but is `NOT_AUTHORIZED_FOR_VALIDATION`; M1-38 did not
read, run, measure, or use it as rescue evidence.

## Validation Protocol

- Protocol hash: `0b96383df8ee4e613d059ef3daa7a6f1c6757d27b3b19c48cf923f14a58e01c4`
- Candidate set: `{0,25}`
- Strategy runs: 6
- Benchmark runs: 3
- Execution: `NEXT_BAR_CLOSE`
- Position sizing: `TARGET_PERCENT v1`
- Initial cash: `10000 USD` independently per run
- Costs: `0.001` proportional commission plus 5 bps adverse slippage

## Seal

- Seal hash: `6727545dcedc57e8a1f5962547e219f692707b4d194a3fdade800fecf3232bb8`
- Initial state: `VALIDATION_PROTOCOL_SEALED_UNOPENED`

## Authorization

- Authorization hash: `e7a7286107008f3db0017228c81dccdd75e87807d587a47c42ce3c1b8dacb75a`
- Consumption hash: `568b87652eb29c23f0b80753b78902e940ce8c23e011847d1b9dd21968ec7e6d`
- Initial state: `ISSUED_UNUSED`
- Final logical state: `CONSUMED_FOR_FORMAL_VALIDATION`
- Formal uses: 1
- Replay uses: 0

The immutable Authorization was written before the first Validation performance
bar was read. The append-only consumption record does not modify the original
Authorization.

## Code Provenance

Validation code provenance hash:
`cfb03eab87273f5458d1cddbc09a0ef3032e9d8a933872865a8b7bdbcc1988a6`.
It binds the runtime, backtest execution/data/accounting/cost paths, Validation
models/store/script, and Protocol/Seal/cost identities. No result-affecting code
changed after Authorization.

## Validation Dataset

- Snapshot ID: `09d04311-f0a6-46aa-8207-3af975cd3e1f`
- Snapshot hash: `1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
- Evaluation: `[2018-01-01, 2022-01-01)`
- Technical context: `[2017-12-01, 2018-01-01)`
- Evaluation bars per instrument: 1008
- Warmup bars per instrument: 20

## Hypothesis-Specific Classification

The dataset is `MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET`; this execution is
`HYPOTHESIS_SPECIFIC_VALIDATION`. It is not globally unseen, pristine, or a
strict holdout.

## Formal Matrix

The formal matrix was exactly Candidate 0 and Candidate 25 for SPY, QQQ, and
IWM, plus the fully invested benchmark for each instrument. Every run used
independent capital. Formal count was 6 Strategy + 3 Benchmark.

## Candidate 0

Candidate 0 is the fixed Validation comparator and exactly reproduced the
complete raw `close > SMA5` regime sequence for every instrument.

## Candidate 25

Candidate 25 is the fixed Development-selected Validation candidate. Its upper
and lower thresholds were `SMA5 * 1.0025` and `SMA5 * 0.9975`, calculated with
`Decimal`.

## Candidate 50 Access Audit

- Strategy runs: 0
- Performance reads: 0
- Metrics: 0
- Rescue uses: 0
- Benchmark relevance: 0

## Strategy Result Table

| Instrument | Candidate | Transitions | OFF→ON | ON→OFF | Round trips | Avg hold | Time invested | Avg capital | Turnover | Execution cost | Total return | CAGR | Max DD | Volatility | Sharpe | Dividend | Ending equity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | 0 | 246 | 123 | 123 | 122 | 5.049180 | 0.618056 | 0.608183 | 240.863424 | 3731.326745 | 0.043004 | 0.010596 | -0.135736 | 0.114414 | 0.149318 | 466.898586 | 10430.041841 |
| SPY | 25 | 168 | 84 | 84 | 83 | 7.963855 | 0.661706 | 0.652320 | 164.819156 | 2787.792663 | 0.166661 | 0.039343 | -0.120267 | 0.118931 | 0.383859 | 561.806053 | 11666.613390 |
| QQQ | 0 | 248 | 124 | 124 | 124 | 5.024194 | 0.618056 | 0.610642 | 245.177990 | 3871.200778 | 0.099631 | 0.024061 | -0.234549 | 0.144185 | 0.237029 | 183.309000 | 10996.308222 |
| QQQ | 25 | 184 | 92 | 92 | 91 | 6.989011 | 0.637897 | 0.631121 | 181.180267 | 3159.113185 | 0.239778 | 0.055279 | -0.220469 | 0.148177 | 0.437201 | 204.111590 | 12397.778405 |
| IWM | 0 | 246 | 123 | 123 | 123 | 4.577236 | 0.558532 | 0.553343 | 243.544759 | 3578.029512 | -0.043168 | -0.010986 | -0.260798 | 0.155972 | 0.007380 | 169.388972 | 9568.319460 |
| IWM | 25 | 192 | 96 | 96 | 95 | 5.915789 | 0.564484 | 0.559880 | 189.557637 | 3088.320965 | 0.196130 | 0.045853 | -0.173637 | 0.154619 | 0.367357 | 229.427027 | 11961.296062 |

## Benchmark Table

| Instrument | Total return | CAGR | Max DD | Volatility | Sharpe | Dividend | Ending equity |
|---|---:|---:|---:|---:|---:|---:|---:|
| SPY | 0.814353 | 0.160828 | -0.320216 | 0.196478 | 0.857803 | 796.499604 | 18143.529356 |
| QQQ | 1.512800 | 0.259432 | -0.280845 | 0.240081 | 1.081463 | 398.051160 | 25128.003409 |
| IWM | 0.488041 | 0.104618 | -0.398520 | 0.249402 | 0.524828 | 518.249216 | 14880.414526 |

## Candidate 25 Delta Table

All deltas are Candidate 25 minus Candidate 0.

| Instrument | Δ transitions | Δ round trips | Δ avg hold | Δ invested | Δ avg capital | Δ turnover | Δ cost | Δ return | Δ CAGR | Δ DD | Δ vol | Δ Sharpe | Δ dividend | Δ ending equity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | -78 | -39 | 2.914675 | 0.043651 | 0.044137 | -76.044269 | -943.534082 | 0.123657 | 0.028747 | 0.015469 | 0.004517 | 0.234542 | 94.907467 | 1236.571549 |
| QQQ | -64 | -33 | 1.964817 | 0.019841 | 0.020479 | -63.997723 | -712.087593 | 0.140147 | 0.031219 | 0.014080 | 0.003992 | 0.200172 | 20.802590 | 1401.470183 |
| IWM | -54 | -28 | 1.338554 | 0.005952 | 0.006537 | -53.987121 | -489.708547 | 0.239298 | 0.056839 | 0.087161 | -0.001353 | 0.359977 | 60.038055 | 2392.976602 |

## Transition Evidence

Candidate 0 raw sequences exactly matched the baseline for all 1008 bars per
instrument. Candidate 25 transitions did not exceed Candidate 0. Directional
integrity and transition decomposition passed for every run. No mechanism
implementation anomaly was observed.

## Turnover Evidence

Candidate 25 turnover was strictly lower than Candidate 0 for SPY, QQQ, and
IWM. Equality was not accepted.

## Execution Cost Evidence

Candidate 25 execution cost was strictly lower than Candidate 0 for SPY, QQQ,
and IWM. Equality was not accepted.

## Formal Claim Decisions

| Instrument | Turnover pass | Cost pass | Anomaly | Validation claim |
|---|---|---|---|---|
| SPY | PASS | PASS | NONE | `TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED` |
| QQQ | PASS | PASS | NONE | `TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED` |
| IWM | PASS | PASS | NONE | `TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED` |

## Across-Instrument Criterion

Support count: 3/3. The frozen 2-of-3 criterion passed.

## Validation Outcome

`MECHANISM_CONFIRMED`

This is a mechanism-level research conclusion under the frozen simulation and
dataset. It is not Strategy approval and is not a promise of future returns.

## Economic Evidence

Return, CAGR, drawdown, volatility, Sharpe, dividends, and ending equity are
`DESCRIPTIVE_ONLY`. They did not affect any instrument claim or the final
Validation outcome.

## Benchmark Context

The fully invested benchmark is `ECONOMIC_CONTEXT_ONLY`. Its results did not
participate in the H4 pass/fail rule.

## Replay

- Formal Evaluation hash: `db52fb23a54f3231bf900b55e86d489b9e5e87b04d0fdc5a11c4a07f5b9baeeb`
- Replayed Evaluation hash: `db52fb23a54f3231bf900b55e86d489b9e5e87b04d0fdc5a11c4a07f5b9baeeb`
- Replay hash: `31e6d7002e7b6604b39ff6fbd554d004455bd9fe72a2a4cc1f0c6c81d37c3035`
- Strategy runs: 6
- Benchmark runs: 3
- Result, metrics, decisions, outcome, and Evaluation hashes: exact match
- Authorization replay uses: 0
- Logical observation delta: 0

## Observation Count

State: `OBSERVED_FOR_TURNOVER_CONTROL_VALIDATION`. Logical observations: 1.

## No Rescue

No Candidate 50 run, expanded candidate, alternate threshold, parameter tuning,
Development rerun, debug rerun, report rerun, or hash-fix rerun occurred.

## Cross-Hypothesis Contamination

The 2018–2021 interval was already observed by earlier hypotheses. M1-38 adds
one H4-specific Validation observation and does not relabel the period as a
global holdout.

## Future 2027

Start and end state: `NOT_FETCHED / NOT_OBSERVED`. Metadata count and Provider
calls remained 0.

## Limitations

The result is limited to the frozen three-instrument universe, one historical
interval, raw/NONE data with explicit corporate-action accounting, fixed costs,
and the exact 25 bps mechanism. It does not establish live suitability,
generalize to other instruments or periods, or authorize PAPER/LIVE operation.
