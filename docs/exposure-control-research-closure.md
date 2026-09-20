# Exposure Control Research Closure

## Hypothesis

Hypothesis 3 is `Exposure Control`, with authoritative Ledger hash
`1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085`.
The Development observation state is
`OBSERVED_FOR_EXPOSURE_CONTROL_DEVELOPMENT`, with one logical observation.

## Development Result

The frozen candidate set remains `{0, 0.25, 0.50}`. Candidate 0.25 obtained
multi-instrument tradeoff support on 0/3 instruments; Candidate 0.50 obtained
support on 1/3. Both are
`MULTI_INSTRUMENT_TRADEOFF_CRITERION_FAIL` because neither reached the
preregistered 2/3 threshold.

The formal closure state is
`DEVELOPMENT_TRADEOFF_NOT_SUPPORTED_NO_VALIDATION_CANDIDATE`. It is not
`MECHANISM_FAILED`: raw regime, ON/OFF bar, target-exposure, cash-fraction,
and deployment-order invariants were preserved. The implementation anomaly
state is `NO_IMPLEMENTATION_ANOMALY`.

## Opportunity-Cost Evidence

For Candidate 0.25 and Candidate 0.50, candidate return was greater than or
equal to the frozen baseline on 3/3 instruments. This directional evidence
shows that partial OFF-state exposure improved return relative to a completely
cash OFF state. It is descriptive mechanism evidence and does not replace the
preregistered selection criterion.

## Risk-Preservation Evidence

Candidate 0.25 failed risk preservation on SPY, QQQ, and IWM. Candidate 0.50
failed on SPY and QQQ and passed on IWM. The failures arise from the frozen
volatility plus maximum-drawdown boundary relative to the fully invested
Benchmark; that boundary is not relaxed after observing results.

## Selected Candidate NONE

The formal selected candidate is `NONE`. Return, Sharpe, CAGR, execution
cost, or Benchmark-return differences are not alternate selection rules.
Candidate 0.50 passing IWM or ranking above Candidate 0.25 does not authorize
Candidate 0.75, Candidate 1.00, or any other rescue candidate.

## Why Validation Is Not Authorized

Exposure Control Validation is
`NOT_AUTHORIZED_NO_DEVELOPMENT_CANDIDATE`, and Validation strategy runs
remain zero. Neither Candidate 0.25 nor Candidate 0.50 may be taken directly
to Validation.

## Candidate Freeze

Candidate 0.25 and Candidate 0.50 are both
`FROZEN_AFTER_DEVELOPMENT_NOT_SELECTED`. Prohibited future actions include
rerunning Development, tuning either candidate, expanding the candidate set,
relaxing the volatility or drawdown criterion, changing the 2/3 threshold, or
changing the fully invested Benchmark boundary.

The only allowed next research-governance action is
`ASSESS_HYPOTHESIS_4_LEDGER_SEMANTICS_WITHOUT_EXECUTION`.

## Accounting Provenance Amendment

The closure binds provenance amendment
`52db9c01a8a28decc4800cade3c42470fa5404fe07ebabac9cf3270fb4595632`
to the unchanged Development Evaluation
`89fb167ac7afe3ecde5fdf486c4265a1a4c048a72306d478b6cf57bfa505820d`.
The Decimal partial-sale cost-basis precision fix occurred before successful
formal Development execution. Corporate Action Accounting v1 semantics did
not change, the original Evaluation remains immutable, no formal run was
repeated for provenance, and the correction is append-only.

## Future 2027 Protection

Future 2027 remains `NOT_FETCHED / NOT_OBSERVED`, with zero local price
metadata. M1-33 did not request, read, snapshot, or evaluate 2027 data.

## Immutable Artifact

The immutable local governance Artifact is
`data/parquet/research/m1-33/exposure_control_closure.json`. Its deterministic
closure hash is
`2df91cd8a4708d52b0633a1e241f3c3b160b15cb76848827c1eedc694b4c9b97`.
The hash excludes timestamps, operators, local paths, random identifiers, and
database run IDs. Reload and tamper detection are enforced.

This closure does not authorize Strategy Approval, PAPER, LIVE, or any trading
activity.
