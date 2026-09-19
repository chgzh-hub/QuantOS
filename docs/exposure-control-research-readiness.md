# Exposure Control Research Readiness

## Ledger Identity

Hypothesis 3 was loaded as the third entry of the authoritative M1-16 Research
Hypothesis Ledger. Its exact name is `Exposure Control`, hypothesis hash is
`1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085`,
Ledger status is `PROPOSED`, and Ledger hash is
`5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`.

## Original Hypothesis Statement

> A predeclared exposure-control mechanism may preserve some risk reduction
> while making the opportunity cost of cash explicit.

This text is reproduced from the Ledger; M1-29 does not extend it.

## Original Mechanism Description

The Ledger mechanism field is exactly `Exposure Control`. Its falsifiable
prediction says an exposure-control-only variant must change time invested and
average capital deployed in its declared direction. The Ledger does not specify
what the exposure-control rule is.

## Independence

The Ledger experiment varies Exposure Control alone from the original baseline.
It does not inherit Signal Persistence confirmation bars or Holding Constraint
minimum holding bars. No post-hoc combination is authorized; any combination
would require a separate preregistered hypothesis.

## Baseline

The future baseline is the original unstacked
`simple_trend_filter_target_percent@1.0.0`, with `sma_period=5` and
`target_percent=1`. Signal Persistence and Holding Constraint are both absent.

## Allowed Changed Dimension

The formal result is `UNRESOLVED_EXPOSURE_CONTROL_DIMENSION`. The Ledger allows
“one predeclared exposure-control rule” but does not identify a unique behavior
variable. M1-29 does not invent one.

## Unresolved Semantics

The following definitions require explicit human/architecture decisions before
a Development protocol can be frozen:

- the exposure-control variable;
- fixed versus dynamic exposure;
- ON-state target behavior;
- OFF-state target behavior;
- whether volatility influences exposure;
- whether entry, exit, or signal semantics change.

## Candidate Design Constraints

No candidate value has been selected. Values such as 25%, 50%, 75%, volatility
thresholds, exposure caps, dynamic weights, or risk targets were not introduced.
A future protocol may freeze a small bounded candidate set only after the above
semantics are resolved and without using observed performance to choose values.

## Dataset Status

Development Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`
is `MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET`. Validation Snapshot
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
is `MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET`. Hypothesis 3 has not executed
on either dataset, but neither range is globally unseen.

## Cross-Hypothesis Contamination

- 2010–2017: observed by Hypotheses 1 and 2; Hypothesis 3 not executed.
- 2018–2021: observed by Hypotheses 1 and 2; Hypothesis 3 not executed.
- 2025: `EVALUATED / STRICT_HOLDOUT_CONSUMED`.
- 2026: `CONTAMINATED / PARTIALLY_EVALUATED`.
- 2027: `NOT_FETCHED / NOT_OBSERVED`.

## Future 2027 Meaning

At the current 2026 research boundary, 2027 complete market observations do not
yet exist. Protecting 2027 means making no request, observation, Snapshot, or
execution; it is not permission to attempt to retrieve future prices.

## Readiness Decision

The deterministic state is `NOT_READY`. Identity, status, baseline,
independence, contamination disclosure, no-execution, and 2027 protections pass.
The unique changed dimension and entry, exit, and exposure semantics do not.
Exposure Control Development Protocol Freeze must not begin until those meanings
are explicitly resolved. Readiness hash:
`c115da0d43eee6898c1570e29722af08342831b542d634de91e60942500521ba`.
