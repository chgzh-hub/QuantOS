# M3 Risk Policy Foundation

M3-01 defines a deterministic, versioned policy mechanism without inventing
production risk thresholds. The frozen policy is `TESTING`; it cannot authorize
production, paper, or live activity.

## Policy lifecycle

The explicit lifecycle vocabulary is `DRAFT`, `TESTING`, `ACTIVE`, and `RETIRED`.
M3-01 creates only a `TESTING` policy through the controlled factory, and the current
`RiskEngine` accepts only `TESTING`. The presence of the `ACTIVE` enum value is a
future lifecycle definition, not an activation.

Every policy contains a UUID, semantic version, name, lifecycle status, ordered rule
identities, explicit constraints, UTC creation time, and a canonical SHA-256 hash.
The UUID is derived from the semantic content. Policy objects are immutable.

## Current testing policy

The frozen rule order is:

1. intent structural validity
2. current-policy long-only
3. current-policy no-leverage/cash-only
4. kill switch
5. duplicate intent
6. stale intent

The current switches are long-only, cash-only, no-leverage, and no-short. These are
policy constraints, not domain restrictions. No arbitrary position percentage,
drawdown, concentration, or volatility threshold is introduced.

## Rule contract and aggregation

Each rule declares `rule_id`, `rule_version`, name, category, and
`evaluate(context)`. It returns a typed outcome, reason code, safe reason, optional
modification, and optional audit facts. Rules must be deterministic and have no
network, provider, database, execution, or broker side effects.

Rule order is policy data. Aggregation precedence is:

```text
REJECT > MODIFY > PASS
```

The first ordered rejection supplies the final rejection reason. Compatible
modifications merge deterministically; two proposals assigning different values to
the same field cause `MODIFICATION_CONFLICT` and a fail-safe `REJECT`. There is no
silent last-writer-wins behavior.

Missing or mismatched policy authority, unavailable rules, invalid inputs, duplicate
identity, stale intent, and rule exceptions are non-executable. Rule exception text
is not exposed; only a sanitized exception type is retained.

## Kill-switch semantics

The policy vocabulary represents `STOP_NEW_ORDERS`, `CANCEL_OPEN_ORDERS`, and
`CLOSE_POSITIONS`. In M3-01 only `STOP_NEW_ORDERS` has evaluation behavior: it prevents
a new intent from receiving an executable `PASS`. The other values are represented
for later explicit orchestration and do not call a broker or cancel/close anything.

## Frozen policy artifact

- policy foundation hash: `270de844b0ba021b100c298e2a62334a1649f93e45b418b8a9bd10fd50c15c96`
- testing policy hash: `6f2da6858a6d93b4da1d8b398608c2b439f893db98df74d0d3c4e9ec76aba513`
- arbitrary production thresholds: none
- hidden environment thresholds: prohibited
- broker actions: none
