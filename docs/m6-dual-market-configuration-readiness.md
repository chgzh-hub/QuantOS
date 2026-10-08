# M6-04 Dual-Market Configuration Readiness

M6-04 resolves the absence of a formal candidate scope, while deliberately
retaining every authority gate that lacks real evidence.

## Per-market readiness

| Gate | CN | US |
| --- | --- | --- |
| Formal candidate membership | Configured | Configured |
| Canonical metadata/provenance | Pending | Pending |
| Provider mapping | Validation pending | Validation pending |
| Official rule source | Validation pending | Validation pending |
| Calendar/session authority | Validation pending | Validation pending |
| Runtime configuration | Missing | Missing |
| Real provider smoke | Not run | Not run |
| Operational readiness | No | No |

A ready market never implies readiness of the other market. Global dual-market
readiness requires both sides to satisfy provider, mapping, rule, freshness,
calendar, and integrity gates with actual sanitized evidence.

## Preflight V5 blockers

The formal allowlist configuration blocker is resolved because a durable,
non-test candidate scope and its complete candidate bindings exist. This does
not make those bindings operational.

Remaining blockers include:

- `PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL`
- `QMT_CONFIGURATION_OR_VALIDATION_PENDING`
- `ALPACA_CONFIGURATION_OR_VALIDATION_PENDING`
- `MARKET_RULE_SOURCE_VALIDATION_PENDING`
- `CANONICAL_INSTRUMENT_VALIDATION_PENDING`
- `HUMAN_GOVERNANCE_APPROVAL_ABSENT`
- `PAPER_ACTIVATION_AUTHORITY_ABSENT`
- `PAPER_ENVIRONMENT_DISABLED`

Preflight V5 and Dry Run V5 both enforce
`actual_activation_allowed = false`.

## Operational conclusion

- `FORMAL_SCOPE_CONFIGURED = YES`
- `PAPER_GOVERNANCE_APPROVED = NO`
- `PAPER_ACTIVATION_AUTHORIZED = NO`
- `PAPER_ENABLED = NO`
- `LIVE_ENABLED = NO`

No research data, 2027 data, provider network, order endpoint, Paper runtime, or
Live runtime is accessed by M6-04.
