# M3 Versioned Risk Limits

M3-05 adds an immutable, deterministic limit layer after M3-04 has built
`ProjectedPortfolioRiskFacts`. Limit rules do not recalculate portfolio equity,
weights, gross exposure, net exposure, or marks. This prevents a second portfolio
math implementation from diverging from the canonical risk context.

## Explicit schema and authority

Every `RiskLimit` binds an ID, semantic version, type, scope, optional scope
identity, Decimal threshold, unit, action, composition semantic, reason code,
creation time, and deterministic hash. `RiskLimitSet` preserves the exact tuple
order and identities of its members. The effective policy hash binds the M3-04
base policy, ordered limit set, and append-only amendments.

Supported types are limited to target percent, absolute position weight, gross
exposure ratio, net exposure ratio, order notional, and position notional. Net
exposure explicitly declares absolute-net or signed-upper-bound semantics.
Thresholds are never read secretly from environment variables.

All current limit sets are `TESTING` and marked `SYNTHETIC_TEST_ONLY`.
`PRODUCTION_RISK_LIMIT_VALUES_DEFINED = NO`. Numbers used by tests demonstrate
boundaries only; they are not recommendations or production defaults.

## Rule behavior

- Target-percent limits can `REJECT` or deterministically `MODIFY` to the exact
  configured cap.
- Position concentration uses absolute projected weight, preventing a negative
  short sign from bypassing a cap.
- Gross and ratio-based net exposure require positive projected equity.
- Order notional uses absolute quantity delta times the approved mark.
- Position notional uses absolute projected market value.
- Zero or negative equity rejects rather than manufacturing a ratio.
- Rule exceptions reject with a sanitized type and deterministic fingerprint;
  exception messages are not retained.

`MODIFY` is legal only when one unique field and value can be produced. Equal
same-field proposals merge. Different proposals reject unless every contributing
limit explicitly declares `COMPOSABLE_UPPER_BOUND` for the same target-percent
ratio field; only then does the most restrictive cap win.

## Revalidation and hard-rule priority

The engine evaluates M3-04 hard rules first. A cash, long-only, kill-switch, or
other hard rejection cannot be rescued by an exposure modification. For a valid
limit modification, the original `OrderIntent` remains immutable, the modified
target is explicit on `RiskDecision`, and canonical projected facts are rebuilt.
The engine permits exactly one modification application and one revalidation.
Revalidation reruns both M3-04 hard rules and the ordered limit set; any remaining
violation rejects. There is no recursive adjustment loop.

Cache identity includes the effective policy hash. An exact repeat returns the
same semantic evaluation, while a changed limit set produces a different policy
and evaluation identity. Per-rule audit facts preserve the exact limit ID,
version, hash, measurement, threshold, unit, scope, action, outcome, and proposal.

M3-05 stops at `RiskDecision`. It creates no production `OrderIntent`, order,
trade, approval, PAPER/LIVE action, Provider call, Broker call, or database
migration. Future 2027 remains `NOT_FETCHED / NOT_OBSERVED`.
