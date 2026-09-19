# Holding Constraint Evidence Synthesis

## Research History

M1-24 froze the Holding Constraint Development protocol. M1-25 observed the
2010–2017 Development dataset and selected Candidate 2 strictly by the frozen
mechanism rule. M1-26 sealed the independent 2018–2021 Validation protocol, and
M1-27 consumed that hypothesis-specific Validation observation. M1-28 performs
no research run; it synthesizes only those immutable artifacts.

## Hypothesis

Hypothesis 2 asks whether delaying an exit until two formal post-entry evaluation
bars have elapsed reduces short holding cycles, turnover, and modeled execution
cost without changing the raw SMA5 regime. Candidate 2 is
`minimum_holding_bars=2`; Comparator 0 is `minimum_holding_bars=0`.

## Development Evidence

Candidate 2 was mechanism-supported for SPY, QQQ, and IWM: 3/3. Relative to
Comparator 0, short-cycle counts fell by 59, 40, and 61; turnover fell by
100.6870, 62.3702, and 99.1995; modeled cost fell by 349.5760, 719.9064, and
38.6092. These results are frozen and are not rerun by M1-28.

## Validation Evidence

Candidate 2 was independently mechanism-supported for SPY, QQQ, and IWM: 3/3.
Short-cycle counts fell by 19, 20, and 19; turnover fell by 31.7768, 34.5932,
and 30.9991; modeled cost fell by 490.9860, 111.2098, and 605.9733. M1-27's
formal decision remains `MECHANISM_CONFIRMED`.

## Mechanism Replication

| Instrument | Development | Validation | Replicated |
| --- | --- | --- | --- |
| SPY | supported | supported | yes |
| QQQ | supported | supported | yes |
| IWM | supported | supported | yes |

The computed state is `REPLICATED`. This is a mechanism judgment, not a claim of
profitability or economic superiority.

## Suppressed Exits

Candidate 2 suppressed 125/111/122 exits for SPY/QQQ/IWM in Development and
51/52/65 in Validation. This proves that the gate activated. A larger count is
not interpreted as better performance.

## Short-Cycle Evidence

Candidate 2 reduced both short-cycle count and short-cycle ratio for all three
instruments in both periods. The direction therefore repeated across period and
instrument. No new threshold was introduced after observation.

## Turnover

Turnover was lower than Comparator 0 in all six period-instrument comparisons.
Candidate 2 absolute turnover remained 439.1404/438.3342/436.0236 in Development
and 209.0866/210.5848/212.5457 in Validation for SPY/QQQ/IWM.

## Cost

Modeled cost was directionally lower in all six comparisons, but absolute cost
remains material. Relative to 10,000 USD initial capital, Candidate 2 cost was
57.51%/63.61%/55.09% in Development and 32.40%/37.60%/29.72% in Validation.
Cost direction and cost burden are separate judgments.

## Holding Duration

Average holding duration increased for every instrument in both periods. The
Development deltas were +1.5812/+1.2011/+1.5104 bars and Validation deltas were
+1.2433/+1.3437/+1.2376 bars for SPY/QQQ/IWM. No implementation anomaly was
observed.

## Exposure

Time invested and average capital deployed increased for all six comparisons.
This is descriptive mechanism context only. M1-28 does not infer that increased
exposure caused returns or that more exposure is intrinsically preferable.

## Economic Evidence

Economic evidence is assessed separately across return, CAGR, drawdown,
volatility, and Sharpe. Candidate 2 improved total return over Comparator 0 for
all three Development instruments and Validation QQQ, but was slightly lower for
Validation SPY and materially lower for Validation IWM. Other metric directions
also vary. The computed state is `ECONOMICALLY_MIXED`.

## Benchmark Context

The fully invested Benchmark had higher total return than Candidate 2 in all six
period-instrument comparisons. Benchmark evidence is not part of mechanism
replication, but its persistent return gap is relevant to whether a future clean
holdout is worth consuming.

## Cross-Hypothesis Contamination

2010–2017 and 2018–2021 have now been observed by both Signal Persistence and
Holding Constraint. They cannot be described as globally unseen. The two
hypotheses remain independent and must not be compared post hoc to choose a
winner or combined without a new preregistered combination hypothesis. 2025 is
`EVALUATED / STRICT_HOLDOUT_CONSUMED`; 2026 is
`CONTAMINATED / PARTIALLY_EVALUATED`.

## Future Holdout Meaning

At the current 2026 date, `2027 NOT_FETCHED / NOT_OBSERVED` protects a future
year whose complete market data does not yet exist. It is not an instruction to
fetch future data. M1-28 made no Provider request, price read, Snapshot, or 2027
observation.

## Readiness Matrix

| Dimension | State | Evidence |
| --- | --- | --- |
| Mechanism replication | SUPPORTIVE | 3/3 in both periods |
| Cross-instrument consistency | SUPPORTIVE | SPY, QQQ, IWM repeat directions |
| Development/Validation independence | SATISFIED | separate frozen artifacts |
| Candidate freeze integrity | SATISFIED | Candidate 2 and Comparator 0 exact |
| Economic consistency | CONCERN | mixed across metrics and instruments |
| Transaction-cost burden | CONCERN | material versus initial capital |
| Benchmark gap | CONCERN | Benchmark return higher in 6/6 |
| Model simplicity | SUPPORTIVE | one two-bar exit constraint |
| Implementation integrity | SATISFIED | raw invariance; no anomaly |
| Data/accounting integrity | SATISFIED | immutable artifacts only |
| Remaining degrees of freedom | PROTECTED | Candidate 2 frozen |
| Cross-hypothesis contamination | SATISFIED | observed periods labeled |
| Future holdout availability | PROTECTED | 2027 metadata absent |
| Governance readiness | SATISFIED | TESTING; no approval |

## Readiness Decision

The deterministic decision is
`DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION`. Mechanism evidence is strong and
replicated, but mixed economic evidence, the 6/6 Benchmark return gap, and
material transaction-cost burden do not yet justify reserving a future strict
holdout for Candidate 2. Candidate 2 is
`FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION`; the permitted next governance action
is to archive it and evaluate Hypothesis 3 readiness.

## What This Decision Does Not Mean

DEFER does not authorize Candidate 2 tuning, Candidate 3, a Holding
Constraint/Signal Persistence combination, 2027 access, Strategy approval,
PAPER, or LIVE. Any future modification requires a new or explicitly revised
hypothesis, a new StrategyVersion, contamination disclosure, and preregistration.
