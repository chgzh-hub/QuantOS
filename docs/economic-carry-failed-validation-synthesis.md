# Economic Carry Failed-Validation Evidence Synthesis

M1-46 synthesizes the valid H5 Development evidence with the invalidated M1-45
Validation attempt. It performs no Backtest, Replay, Provider access, Snapshot
creation, hidden-result recovery, or Strategy approval.

## Authority chain

The synthesis binds the authoritative H5 hypothesis, Ledger, semantic
specification, readiness amendment, Development Protocol and Evaluation,
Validation Protocol and Seal, consumed Authorization, failed-attempt record,
exposure audit, and recovery decision.

The original falsifiable claim remains unchanged: a continuity-only variant must
increase entitlement continuity on preregistered independent data without ex-date
targeting; absence of an increase falsifies the mechanism claim.

## Development evidence

M1-43 evaluated grace 0, 1 and 2 on Development data. Grace 1 and Grace 2 each
received support on all three instruments. The preregistered smaller-change rule
selected Grace 1.

| Instrument | Grace 0 events | Grace 1 events | Increase | Development claim |
|---|---:|---:|---:|---|
| SPY | 22 | 28 | 6 | Supported |
| QQQ | 22 | 27 | 5 | Supported |
| IWM | 21 | 23 | 2 | Supported |

The Development state is `SUPPORTED_ON_DEVELOPMENT_DATA`. The CA-blind runtime,
accounting identity and mechanism/accounting sanity passed on Development. This
evidence does not establish replication or valid Validation support.

## Development economic evidence

All economic values below are descriptive only. They cannot replace the missing
valid Validation conclusion.

### SPY

| Metric | Grace 0 | Grace 1 | Grace 1 delta |
|---|---:|---:|---:|
| Total return | -0.395663 | -0.086399 | 0.309264 |
| CAGR | -0.061133 | -0.011254 | 0.049878 |
| Max drawdown | -0.442686 | -0.260267 | 0.182419 |
| Annualized volatility | 0.096724 | 0.111612 | 0.014888 |
| Sharpe | -0.603534 | -0.045456 | 0.558078 |
| Turnover | 539.827383 | 365.967667 | -173.859716 |
| Execution cost | 6100.273421 | 5047.704278 | -1052.569143 |
| Ending equity | 6043.371475 | 9136.014956 | 3092.643481 |

### QQQ

| Metric | Grace 0 | Grace 1 | Grace 1 delta |
|---|---:|---:|---:|
| Total return | -0.028565 | 0.023821 | 0.052385 |
| CAGR | -0.003623 | 0.002953 | 0.006576 |
| Max drawdown | -0.310281 | -0.262720 | 0.047561 |
| Annualized volatility | 0.112939 | 0.127902 | 0.014963 |
| Sharpe | 0.024480 | 0.087191 | 0.062712 |
| Turnover | 500.704437 | 333.953629 | -166.750808 |
| Execution cost | 7080.613324 | 4923.518006 | -2157.095318 |
| Ending equity | 9714.354596 | 10238.208514 | 523.853918 |

### IWM

| Metric | Grace 0 | Grace 1 | Grace 1 delta |
|---|---:|---:|---:|
| Total return | -0.438272 | -0.177595 | 0.260677 |
| CAGR | -0.069692 | -0.024193 | 0.045499 |
| Max drawdown | -0.521486 | -0.343393 | 0.178094 |
| Annualized volatility | 0.133898 | 0.152862 | 0.018964 |
| Sharpe | -0.472293 | -0.083682 | 0.388612 |
| Turnover | 535.223098 | 369.090412 | -166.132686 |
| Execution cost | 5547.780134 | 4907.629227 | -640.150907 |
| Ending equity | 5617.278205 | 8224.046150 | 2606.767945 |

## Failed Validation evidence

The M1-45 Protocol was sealed and its Authorization was issued and consumed. The
attempt failed closed before Evaluation because the execution audit used the
Development accounting-sequence identity instead of the frozen Validation
identity. No Evaluation, Observation Artifact, Replay, or database persistence
exists.

Static program-flow audit nevertheless proves that real Validation data entered
the runtime, strategy path, execution, position history, Corporate Action
accounting, entitlement calculation and economic metric calculation. The
classification is
`VALIDATION_ATTEMPT_INVALIDATED_BY_ENGINEERING_FAILURE_AFTER_RESULT_BEARING_EXPOSURE`.

Validation research conclusion is `NONE`. Zero database persistence and missing
Evaluation do not restore dataset innocence.

## Governance outcome

- Evidence state: `DEVELOPMENT_SUPPORTED_VALIDATION_INVALIDATED`
- Clean retry: `NO_CLEAN_RETRY_ON_2018_2021_VALIDATION_DATASET`
- Grace 2: `DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED`
- Hidden Validation values: `UNUSED_AND_NOT_RECOVERED`
- 2027: `NOT_FETCHED / NOT_OBSERVED`
- Future holdout rule: `DO_NOT_USE_FUTURE_2027_TO_RESCUE_H5`

The same 2018–2021 dataset cannot support a clean H5 retry. Future Economic Carry
research requires a new hypothesis, preregistration and data-governance plan.
