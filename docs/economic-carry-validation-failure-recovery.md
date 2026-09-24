# Economic Carry Validation Failure Recovery

M1-45R permanently records the first M1-45 failed formal Validation attempt. It
does not retry Validation, inspect result values, create a replacement
authorization, or form an Economic Carry research conclusion.

## Immutable authority and failure identity

The failed attempt remains bound to:

- Protocol `359e8cff56269deb6027215c7bb4312c2c152cca77fd0665868fe1ae087a68c0`
- Seal `07230c0a37a06b2d6dd6b44c6ae30dffdedc8b274484e59fb0e6d0527949dbea`
- code provenance `225f3951c0f072bc5120bc70ae6e46c8b3343770c18f33db8a4f33753123ad4b`
- Authorization `0c579833cd583957a682c8cee07e41052fc6eced712898618f780bda40701dac`
- Consumption `d236fc5ea471ff36ace4c75236c4637c3434b6edc8c87ba899b3d372648a9567`

The original Authorization is permanently `CONSUMED_FAILED_ATTEMPT`. The
Authorization, Consumption, M1-44 Protocol and M1-44 Seal remain immutable.

## What failed

The M1-45 execution audit imported the Development accounting sequence, which
contains `target_and_execution`. The frozen Validation Protocol requires
`execution`. The mismatch was checked by the CA-blind audit after the ordered
formal matrix had produced its in-memory run facts, but before Evaluation,
database persistence, Observation, or Replay.

The synthetic M1-45 tests did not detect this because they constructed a
pre-validated `CorporateActionBlindAudit` instead of exercising the execution
script's `_blind_audit` against the frozen Validation sequence. M1-44 could not
detect the bug because it froze and tested the Protocol before the M1-45
execution script existed. A future engineering fix would bind the audit to the
frozen Validation accounting sequence, but M1-45R does not make that change.

## Exposure audit

Static code order, Authorization timestamps, filesystem evidence, database
timestamps, captured stdout/stderr, and the absence of result artifacts establish
the following facts. No real Validation rerun was used for this audit.

| # | Audit question | Finding |
|---:|---|---|
| 1 | Validation Parquet bars opened | YES |
| 2 | Validation bars loaded into runtime | YES |
| 3 | SMA computed on Validation data | YES |
| 4 | Grace 0 strategy path generated | YES |
| 5 | Grace 1 strategy path generated | YES |
| 6 | Execution and position history generated | YES |
| 7 | Corporate Action accounting executed | YES |
| 8 | Entitlement event count computed | YES |
| 9 | Entitled quantity computed | YES |
| 10 | Dividend income computed | YES |
| 11 | Return, CAGR, Sharpe and other metrics computed | YES |
| 12 | SPY result computed | YES |
| 13 | QQQ result computed | YES |
| 14 | IWM result computed | YES |
| 15 | Result objects existed in memory | YES |
| 16 | Metrics objects existed in memory | YES |
| 17 | stdout printed result values | NO |
| 18 | stderr or traceback contained result values | NO |
| 19 | Logs contained result values | NO |
| 20 | Temporary files contained result values | NO |
| 21 | Database write followed by rollback | NO |
| 22 | Agent inspected actual result values | NO |
| 23 | Failure occurred before first performance bar | NO |
| 24 | Failure occurred before formal matrix execution | NO |
| 25 | Failure occurred before CA accounting | NO |

The exposure classification is therefore:

`RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED`

Result-bearing transient computation counts as exposure even when no value was
printed, persisted, or inspected by the agent.

## Persistence and observation

M1-45 produced no Evaluation, Observation Artifact, Replay, Backtest database
row, Metrics database row, or Backtest Artifact row. These facts do not establish
absence of observation:

```text
No immutable Evaluation != No data observation
DB delta = 0 != No result-bearing computation
```

The logical classification is:

`FORMAL_VALIDATION_DATA_EXPOSED_WITHOUT_VALID_CONCLUSION`

Neither `MECHANISM_CONFIRMED` nor `MECHANISM_NOT_CONFIRMED` may be claimed.

## Scientific Protocol integrity

The candidate set, dataset, strict entitlement criterion, accounting semantics,
six-run matrix, 2-of-3 rule, and Grace 2 no-rescue rule are unchanged. The
scientific decision is `SCIENTIFIC_PROTOCOL_UNCHANGED`. The failure is an
engineering audit-path bug, not a reason to alter the research Protocol.

## Recovery decision

The existing Validation classification remains
`MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET` and gains the append-only state
`H5_FAILED_ATTEMPT_EXPOSED`. For H5 it is governed as
`OBSERVED_OR_POTENTIALLY_OBSERVED_BY_H5_FAILED_ATTEMPT`.

Recovery eligibility is:

`NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_VALIDATION_DATASET`

No `EconomicCarryValidationRecoveryAmendment` and no replacement Authorization
exist. Grace 2 remains entirely unobserved for Validation and cannot be used as
rescue.

## Side-effect and future-data protection

M1-45R executed zero Strategy runs, accounting runs, Backtests, Metrics, Replay,
Provider calls, Snapshot mutations, Corporate Action mutations, StrategyVersion
changes, Approval changes, or production writes. Future 2027 remains
`NOT_FETCHED / NOT_OBSERVED` and cannot rescue this failure.

The next permissible stage is failed-Validation evidence synthesis and closure,
not a clean rerun on the same Validation dataset.
