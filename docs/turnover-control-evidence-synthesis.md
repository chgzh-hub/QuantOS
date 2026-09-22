# Turnover Control Evidence Synthesis

## Scope and authority

M1-39 synthesizes only the frozen M1-36 Development and M1-38
hypothesis-specific Validation Artifacts. It performs no Backtest, Replay,
Provider request, Snapshot creation, parameter adjustment, StrategyVersion
creation, approval, or PAPER/LIVE action.

The authority chain is:

- Research Ledger: `5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`
- H4 identity: `a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8`
- Semantic specification: `128c0e40988fcb88c0a7e25654ac29d2538d868aa01a9bbb3794aaed8aa49cc1`
- Development Protocol: `b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b`
- Development Evaluation: `bb268dd473fe35816dbe6dc50f65e18505ffc75053004f9bc07545b417844166`
- Validation Protocol: `0b96383df8ee4e613d059ef3daa7a6f1c6757d27b3b19c48cf923f14a58e01c4`
- Validation Seal: `6727545dcedc57e8a1f5962547e219f692707b4d194a3fdade800fecf3232bb8`
- Validation Evaluation: `db52fb23a54f3231bf900b55e86d489b9e5e87b04d0fdc5a11c4a07f5b9baeeb`

The frozen mechanism is `SYMMETRIC_SMA_HYSTERESIS_BAND`. Candidate 25 bps is
the Development-selected and Validation-confirmed candidate.

## Development mechanism evidence

Candidate 25 strictly reduced raw regime transitions, turnover, and modeled
execution cost against Candidate 0 for all three instruments. The M1-36 claim
was supported on SPY, QQQ, and IWM, with no implementation anomaly.

| Instrument | Raw transition delta | Turnover delta | Execution-cost delta | Claim |
|---|---:|---:|---:|---|
| SPY | -195 | -185.642095342710505813 | -1490.670326750087 | supported |
| QQQ | -148 | -146.388615404901682526 | -1395.230030744750 | supported |
| IWM | -136 | -130.310301166203973217 | -323.088382056100 | supported |

Development support is `3 / 3`; its mechanism state is `SUPPORTED`.

## Validation mechanism evidence

The separately frozen 2018–2021 Validation repeated the same strict turnover
and execution-cost reductions on all three instruments. This dataset is
`HYPOTHESIS_SPECIFIC_VALIDATION`, not a globally unseen or strict holdout.

| Instrument | Raw transition delta | Turnover delta | Execution-cost delta | Claim |
|---|---:|---:|---:|---|
| SPY | -78 | -76.044268713073144571 | -943.534081625000 | supported |
| QQQ | -64 | -63.997723296000756174 | -712.087592615000 | supported |
| IWM | -54 | -53.987121461548450060 | -489.708546690000 | supported |

Validation support is `3 / 3`; the frozen outcome remains
`MECHANISM_CONFIRMED`.

## Mechanism decision

The same preregistered prediction—strictly lower turnover and strictly lower
execution cost—was supported 3/3 in Development and 3/3 in Validation. The
formal mechanism state is therefore:

`MECHANISM_REPLICATED`

This is a mechanism judgment. It is not a claim of optimal economics, benchmark
superiority, production readiness, future profitability, a 15% target, or
Strategy Approval.

## Development economic evidence

All numbers below are existing M1-36 Candidate-25-minus-Candidate-0 facts. They
are `DESCRIPTIVE_ECONOMIC_EVIDENCE` and did not participate in candidate
selection or mechanism confirmation.

| Instrument | Return Δ | CAGR Δ | Max DD Δ | Volatility Δ | Sharpe Δ | Dividend Δ | Ending equity Δ |
|---|---:|---:|---:|---:|---:|---:|---:|
| SPY | 0.257373465013008700 | 0.042663012035854653 | 0.163699131982250401 | 0.001356114456659000 | 0.462659567790537300 | 283.904149380000 | 2573.734650130087 |
| QQQ | 0.198442365074475000 | 0.023470100009088557 | 0.041585494039318499 | -0.000487097435361250 | 0.206646808800545895 | 80.604120000000 | 1984.423650744750 |
| IWM | 0.245831730105610000 | 0.043275006547208392 | 0.144663618282558935 | 0.000616151357337540 | 0.340647248079215080 | 169.556719000000 | 2458.317301056100 |

Return, CAGR, drawdown, Sharpe, dividend income, and ending equity improved
relative to Candidate 0 in all three Development rows. Volatility improved only
for QQQ and increased slightly for SPY and IWM, so no claim is made that every
economic field improved.

## Validation economic evidence

All numbers below are existing M1-38 Candidate-25-minus-Candidate-0 facts and
remain descriptive.

| Instrument | Return Δ | CAGR Δ | Max DD Δ | Volatility Δ | Sharpe Δ | Dividend Δ | Ending equity Δ |
|---|---:|---:|---:|---:|---:|---:|---:|
| SPY | 0.123657154862500000 | 0.028746513613609360 | 0.015468677885785843 | 0.004517223438536840 | 0.234541897976582520 | 94.907467000000 | 1236.571548625000 |
| QQQ | 0.140147018261500000 | 0.031218857812033150 | 0.014080423260242425 | 0.003991789828028640 | 0.200171789857834870 | 20.802590000000 | 1401.470182615000 |
| IWM | 0.239297660169000000 | 0.056839386473267143 | 0.087160968242096891 | -0.001353201093648970 | 0.359977119535337430 | 60.038055000000 | 2392.976601690000 |

The corresponding Candidate 25 and Candidate 0 total returns were:

| Instrument | Candidate 25 | Candidate 0 |
|---|---:|---:|
| SPY | 0.166661338978 | 0.0430041841155 |
| QQQ | 0.2397778404715 | 0.099630822210 |
| IWM | 0.196129606217 | -0.043168053952 |

## Benchmark context

The fully invested Benchmark had higher absolute total return than Candidate 25
in every Development and Validation comparison. Validation context is:

| Instrument | Candidate 25 return | Benchmark return | Candidate DD | Benchmark DD | Candidate volatility | Benchmark volatility | Candidate Sharpe | Benchmark Sharpe | Candidate ending equity | Benchmark ending equity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | 0.166661338978 | 0.814352935554 | -0.120267272859 | -0.320216420858 | 0.118930878194 | 0.196478478998 | 0.383859443907 | 0.857803254814 | 11666.61338978 | 18143.52935554 |
| QQQ | 0.239777840472 | 1.512800340907 | -0.220468840440 | -0.280844946095 | 0.148177270237 | 0.240080558760 | 0.437200854009 | 1.081463215423 | 12397.778404715 | 25128.00340907 |
| IWM | 0.196129606217 | 0.488041452608 | -0.173636691874 | -0.398520242257 | 0.154618570259 | 0.249401654098 | 0.367357119635 | 0.524827501413 | 11961.29606217 | 14880.41452608 |

The formal economic state is:

`ECONOMICALLY_POSITIVE_VS_BASELINE_BUT_BENCHMARK_LAGGING`

It records improved return versus the original zero-band SMA5 baseline in all
six Development/Validation comparisons while preserving the material Benchmark
gap. No new post-hoc economic PASS threshold was created.

## Candidate governance

- Candidate 25: `FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION`.
- Candidate 50: `DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED`.
- Candidate 50 Validation strategy runs, performance reads, and metrics remain 0.
- Candidate 50 cannot be used as a rescue candidate or tuned after observation.

## Contamination and future holdout

| Year | State | Role |
|---|---|---|
| 2025 | `EVALUATED / STRICT_HOLDOUT_CONSUMED` | historical evidence only |
| 2026 | `CONTAMINATED / PARTIALLY_EVALUATED` | not strict-holdout eligible |
| 2027 | `NOT_FETCHED / NOT_OBSERVED` | protected future strict-holdout candidate |

M1-39 makes no 2027 request and reads no 2027 prices. Local 2027 price metadata
remains zero. Because the H4 mechanism already replicated, the Research Ledger
contains later hypotheses, and a future strict holdout is scarce, the decision
is:

`DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION`

Deferral protects 2027; it is not permission for hidden optimization. It also
does not imply that the strategy is production-ready or has met an economic
return target.

## Overall H4 state

`MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED`

The immutable synthesis is deterministic: timestamp, operator, absolute path,
and random UUID are excluded from identity. Disk reload, identity-conflict, and
tamper checks fail closed. All historical authority Artifacts remain unchanged.
