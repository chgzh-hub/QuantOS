# Signal Persistence Research Closure

M1-23 closes Hypothesis 1 from the already-frozen M1-22 evidence synthesis. It
does not run a Strategy, Benchmark, Backtest, Metrics calculation, Provider
request, or price-data query.

## Authority and conclusion

- Hypothesis hash:
  `d8bdae09453636f7db2a84232dd44e3fb6406b29ed0983dc1562493e36814b90`
- M1-22 synthesis hash:
  `7835b9c13f707e327cc133ba3c7ad1b74532452b291fd448b2a03cfbf3549590`
- Mechanism replication: `REPLICATED`
- Economic evidence: `ECONOMICALLY_MIXED`
- Strict-holdout decision: `DEFER_STRICT_HOLDOUT_PREREGISTRATION`
- Closure state: `MECHANISM_REPLICATED_STRICT_HOLDOUT_DEFERRED`
- Closure hash:
  `afcd33caa749a12ae711af83b68294f02efd78ed039d885608ece580c35c1717`

The persistence mechanism repeated across Development and Validation, but the
economic evidence is mixed. The gap to the fully invested Benchmark remains
large and modeled transaction costs remain material. The evidence therefore
does not justify consuming the future strict holdout.

## Candidate and governance freeze

Candidate 2 remains exactly `confirmation_bars=2`, parameter hash
`1670aeeb9e883eec41cc3e3068bfee4f21619f32c5f726d4aff7e30da0a92379`
and state `FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION`. It must not be tuned
again under this hypothesis. Candidate 3 is `NOT_AUTHORIZED`; it cannot be
used as a rescue. The StrategyVersion remains `TESTING`, and approval count
remains zero.

Any future Signal Persistence behavior change is a new hypothesis, a new
StrategyVersion, and a new protocol. It must disclose contamination from the
already-observed Development and Validation evidence; it cannot retain the
original Candidate 2 identity.

## Protected boundary

2027 remains `NOT_FETCHED / NOT_OBSERVED` with local metadata count zero. No
M1-23 operation fetched, read, snapshotted, or evaluated 2027.

This research closure is not a strategy failure, approval, investment
recommendation, PAPER authorization, or LIVE authorization.
