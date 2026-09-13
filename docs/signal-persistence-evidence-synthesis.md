# Signal Persistence Evidence Synthesis

## Research History

M1-22 synthesizes only the immutable M1-19 Development evaluation and M1-21
Validation evaluation. It does not combine their Bars, run a strategy, calculate
new performance Metrics, or select a new parameter. The hypothesis hash is
`d8bdae09453636f7db2a84232dd44e3fb6406b29ed0983dc1562493e36814b90`.

## 2025 Motivation

The already-observed 2025 strict holdout exposed high turnover, high modeled
execution cost, whipsaw, and lower-exposure behavior in the original signal
regime. Those facts motivated Signal Persistence, but 2025 is historical
motivation only. It is not a new M1-22 validation set and cannot be reused as an
unseen holdout.

## Development Evidence

The frozen 2010-2017 Development evaluation selected Candidate 2
(`confirmation_bars=2`) under the preregistered smaller-change rule. Candidate 2
reduced regime transitions, short-cycle ratio, turnover, and execution cost
against same-instrument Candidate 1 on SPY, QQQ, and IWM: 3 of 3 supported.

## Validation Evidence

The separately sealed 2018-2021 Validation repeated all four non-increase
directions on SPY, QQQ, and IWM: 3 of 3 supported. Its formal decision remains
`MECHANISM_CONFIRMED`. Validation did not reopen candidate selection.

## Mechanism Replication

| Instrument | Development support | Validation support | Replicated |
|---|---|---|---|
| SPY | supported: Δ transitions -246, Δ short ratio -0.231277, Δ turnover -236.578104, Δ cost -2254.851786 | supported: -97, -0.198715, -95.124151, -1469.528887 | yes |
| QQQ | supported: Δ transitions -212, Δ short ratio -0.222312, Δ turnover -209.362484, Δ cost -2768.255147 | supported: -100, -0.231772, -100.299296, -1195.577737 | yes |
| IWM | supported: Δ transitions -234, Δ short ratio -0.224964, Δ turnover -230.874286, Δ cost -1958.015377 | supported: -100, -0.281165, -100.991855, -1403.092937 | yes |

The Artifact-derived state is `REPLICATED`. This is a mechanism judgment, not
an economic-success or trading-readiness judgment.

## Economic Evidence

Candidate 2 total return exceeded Comparator 1 in four of six period/instrument
comparisons: Development SPY and IWM, plus Validation QQQ and IWM. It was lower
for Development QQQ and Validation SPY. Drawdown, volatility, and Sharpe
directions also vary. The structured descriptive state is therefore
`ECONOMICALLY_MIXED`; no post-hoc annual-return, Sharpe, or drawdown threshold was
created.

| Period | Instrument | Candidate return | Comparator return | Benchmark return | Candidate DD | Comparator DD | Benchmark DD | Candidate vol | Comparator vol | Benchmark vol | Candidate Sharpe | Comparator Sharpe | Benchmark Sharpe | Candidate time invested |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Development | SPY | -15.9877% | -39.5663% | 158.1129% | -31.6979% | -44.2686% | -17.9835% | 9.9268% | 9.6724% | 13.8727% | -0.1700 | -0.6035 | 0.9258 | 60.8544% |
| Development | QQQ | -3.4478% | -2.8565% | 251.3810% | -26.6660% | -31.0281% | -15.9371% | 11.3853% | 11.2939% | 16.1668% | 0.0185 | 0.0245 | 1.0548 | 62.3448% |
| Development | IWM | -29.7791% | -43.8272% | 157.0148% | -43.8098% | -52.1486% | -28.3906% | 13.0864% | 13.3898% | 19.0497% | -0.2727 | -0.4723 | 0.7161 | 57.2777% |
| Validation | SPY | 0.1687% | 4.3004% | 81.4353% | -17.1941% | -13.5736% | -32.0216% | 11.2845% | 11.4414% | 19.6478% | 0.0604 | 0.1493 | 0.8578 | 63.4921% |
| Validation | QQQ | 45.7390% | 9.9631% | 151.2800% | -19.1634% | -23.4549% | -28.0845% | 14.5174% | 14.4185% | 24.0081% | 0.7222 | 0.2370 | 1.0815 | 63.7897% |
| Validation | IWM | 0.0329% | -4.3168% | 48.8041% | -26.3289% | -26.0798% | -39.8520% | 15.1685% | 15.5972% | 24.9402% | 0.0768 | 0.0074 | 0.5248 | 56.0516% |

## Benchmark Context

All six fully invested Benchmark returns exceed Candidate 2 returns. The
Benchmark also has materially greater market exposure and, in several rows,
greater drawdown or volatility. That prevents a simplistic exposure-insensitive
comparison, but it does not justify ignoring the large long-run return gaps.
Benchmark facts remain `DESCRIPTIVE_ONLY` and cannot override mechanism evidence.

## Cost Burden

Modeled cost divided by each independent 10,000 USD initial capital:

| Period | Instrument | Turnover | Cost | Cost / initial capital |
|---|---|---:|---:|---:|
| Development | SPY | 303.249278 | 3845.421635 | 38.4542% |
| Development | QQQ | 291.341953 | 4312.358176 | 43.1236% |
| Development | IWM | 304.348812 | 3589.764757 | 35.8976% |
| Validation | SPY | 145.739274 | 2261.797858 | 22.6180% |
| Validation | QQQ | 144.878694 | 2675.623041 | 26.7562% |
| Validation | IWM | 142.552904 | 2174.936575 | 21.7494% |

These are existing modeled facts, not a zero-cost counterfactual. Cost burden is
a readiness concern even though persistence reduced it relative to Comparator 1.

## Exposure

Candidate 2 time invested and average capital deployed are slightly higher than
Comparator 1 in all six comparisons. It achieves the intended mechanism through
fewer switches, longer holdings, and slightly different exposure. This does not
establish exposure as the cause of return differences.

## Holding Duration

Average holding duration increases for every instrument in both periods. The
Candidate-minus-Comparator increases range from 3.1867 to 3.7113 evaluation Bars,
which supports that the confirmation mechanism changed behavior as intended.

## Dividend Evidence

Candidate-minus-Comparator dividend income is positive in five comparisons and
negative for Development IWM. Dividend capture is descriptive secondary evidence,
not a strict-holdout readiness criterion.

## Contamination Map

| Interval | State | Role |
|---|---|---|
| 2010-2017 | `OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT` | Development |
| 2018-2021 | `OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION` | Validation |
| 2025 | `EVALUATED / STRICT_HOLDOUT_CONSUMED` | historical motivation only |
| 2026 | `CONTAMINATED / PARTIALLY_EVALUATED` | not strict-holdout eligible |
| 2027 | `NOT_FETCHED / NOT_OBSERVED` | future strict-holdout candidate |

## 2027 Status

2027 local price metadata is zero before and after synthesis. No Provider, price,
Snapshot, Strategy, Benchmark, Backtest, or Metrics access occurred. M1-22 does
not start a 2027 protocol.

## Strict Holdout Readiness

| Dimension | State | Evidence |
|---|---|---|
| Mechanism replication | SUPPORTIVE | Development and Validation each support 3/3 |
| Cross-instrument consistency | SUPPORTIVE | all three instruments repeat four non-increase directions |
| Development/Validation independence | SATISFIED | only separate frozen Artifacts were synthesized |
| Parameter freeze integrity | SATISFIED | Candidate 2 and protocol identities are unchanged |
| Economic consistency | CONCERN | Candidate/Comparator economic directions are mixed |
| Transaction-cost burden | CONCERN | modeled costs remain material relative to capital |
| Benchmark gap | CONCERN | six of six Benchmark returns are higher |
| Model simplicity | SUPPORTIVE | one confirmation mechanism on the fixed SMA5 regime |
| Data/accounting integrity | SATISFIED | frozen Snapshot and action identities remain intact |
| Remaining degrees of freedom | PROTECTED | observed Candidate 2 cannot be tuned under this hypothesis |
| 2027 contamination | PROTECTED | no local metadata and no access |
| Governance readiness | SATISFIED | Strategy remains TESTING without approval |

## Decision

`DEFER_STRICT_HOLDOUT_PREREGISTRATION`

The mechanism replicated, but mixed economic evidence, six persistent Benchmark
return gaps, and substantial modeled cost burden do not justify consuming the
one-time 2027 strict holdout for Candidate 2 now. Deferral preserves 2027 and
does not authorize further Candidate 2 tuning. The appropriate next review is
whether to end Hypothesis 1 and move to separately preregistered Hypothesis 2.

## What This Decision Does Not Mean

DEFER is not Strategy Approval, a claim that the mechanism failed, permission to
optimize Candidate 2, PAPER/LIVE authorization, investment advice, or permission
to fetch or inspect 2027. Candidate 3 remains unauthorized. Any Candidate 2
modification informed by observed Development/Validation would be a new hypothesis
and new governed strategy identity, not a continuation of this experiment.
