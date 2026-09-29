# M3 Risk Policy Versioning

Risk policy authority is immutable after use. QuantOS never mutates an evaluated
policy in place. A limit change creates a new immutable `RiskLimit`, an ordered
`RiskLimitSet`, and either a new effective policy or an append-only
`RiskPolicyAmendment` that produces a new effective policy identity.

## Amendment and effective identity

An amendment binds the immutable M3-04 base policy hash and a deterministic diff
between two limit-set hashes. Multiple amendments must form a continuous ordered
chain. The final amendment must point to the exact limit set embedded in the
effective policy. A base-policy mismatch, broken chain, or final-set mismatch
fails closed.

The effective identity includes:

1. the full immutable M3-04 base policy,
2. the exact ordered limit set,
3. the ordered amendment tuple,
4. TESTING authority and creation identity.

Because these values participate in hashing, threshold, action, scope, unit,
semantic, enabled state, ordering, or base-policy changes cannot reuse stale
risk-evaluation cache entries.

## Deterministic policy diff

`RiskPolicyDiff` reports added and removed limit identities plus field-level
changes for stable limit names. This makes threshold, action, scope, unit,
semantic, enabled, and composition changes inspectable instead of reporting only
that a hash changed. The diff itself has deterministic UUID/hash identity.

## Activation boundary

M3-05 defines schema and TESTING evidence only. `DRAFT`, `ACTIVE`, and `RETIRED`
exist as lifecycle vocabulary, but M3-05 construction accepts TESTING policies
only. Future activation requires separate governance and cannot be inferred from
a passing synthetic test.

No production threshold has been selected. No environment limit is automatically
authoritative. No Broker, Provider, ExecutionEngine, PAPER, LIVE, research
performance, validation result, or 2027 data participates in policy versioning.
Durable authorization remains a later boundary; M3-05 grants no execution
eligibility.
