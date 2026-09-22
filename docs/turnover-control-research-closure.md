# Turnover Control Research Closure

## Authority

Hypothesis 4 is `Turnover Control`, hash
`a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8`.
The closure binds the M1-16 Ledger, M1-35 Development Protocol, M1-36
Development Evaluation, M1-37 Validation Protocol and Seal, M1-38 Validation
Evaluation, and M1-39 Synthesis without reopening any result.

The immediate Synthesis authority is
`85c5b4ef36c46483f99fed83b30a909dec51d586f5744300aa92c39bac9988ad`.

## Final evidence

- Development: 3/3 instruments supported the frozen turnover and execution-cost
  prediction.
- Validation: 3/3 instruments supported the same prediction.
- Validation classification: `HYPOTHESIS_SPECIFIC_VALIDATION`.
- Mechanism state: `MECHANISM_REPLICATED`.
- Economic state:
  `ECONOMICALLY_POSITIVE_VS_BASELINE_BUT_BENCHMARK_LAGGING`.
- Future holdout decision: `DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION`.

The fully invested Benchmark return remained higher in all six Development and
Validation comparisons. Mechanism replication therefore does not mean Strategy
Approval, Benchmark superiority, strict-holdout confirmation, production
readiness, or expected future profitability.

## Candidate final states

Candidate 25 bps is
`FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION`.

Candidate 50 bps is
`DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED`.

Hypothesis 4 may not rescue Candidate 50, add 75 or 100 bps, modify Candidate
25, change the selection criteria, or rerun Development or Validation. A future
different mechanism would require a new independent preregistered hypothesis.

## Closure state

The formal closure is:

`MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED`

2027 remains `NOT_FETCHED / NOT_OBSERVED`, with zero local price metadata and no
Provider or price access. H4 is closed without consuming that future resource.

## Immutable Artifact

The local immutable Artifact is
`data/parquet/research/m1-40/turnover_control_closure.json`. Its deterministic
closure hash is
`ca59c2fbbbe1d769b2814eef4f71cc3fc46add68fc30d0170715ae11cd7239c1`.
Its identity excludes
timestamps, operators, absolute paths, and random UUIDs. Reload, identity
conflict, and tamper detection fail closed.
