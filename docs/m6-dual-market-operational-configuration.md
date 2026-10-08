# M6-04 Dual-Market Operational Configuration

M6-04 defines an immutable, versioned, non-secret authority record for a formal
CN/US Paper activation candidate. It does not authorize or enable Paper or Live
trading.

## Current state

- State: `M6_DUAL_MARKET_OPERATIONAL_SCOPE_CONFIGURED_PROVIDER_VALIDATION_PENDING`
- Handoff: `AWAITING_QMT_AND_ALPACA_RUNTIME_CONFIGURATION`
- Configuration version: `M6-04-1`
- Formal scope configured: yes
- Governance approved: no
- Paper activation authorized: no
- Paper enabled: no
- Live enabled: no

The configuration binds one durable M6-02 allowlist, four immutable provider
mapping hashes, four candidate market-rule authority hashes, and per-provider
sanitized readiness states. It never contains credentials or a trading endpoint.

## Runtime configuration discovery

Discovery reads only the following process-environment categories and immediately
reduces each value to `PRESENT`, `ABSENT`, or `INVALID_FORMAT`:

- Alpaca market-data key, secret, and feed selection
- QMT gateway host, port, gateway identity, and transport-security mode

Raw values are neither returned nor persisted. Discovery performs zero network
calls. A complete category may permit a separately audited market-data-only
smoke; an incomplete category remains `CONFIGURATION_PENDING`.

## Fail-closed boundaries

- QMT and Alpaca are market-data providers only in this milestone.
- Alpaca Trading API invocation is structurally excluded.
- QMT gateway capability cannot be inferred from its contract.
- A provider mapping remains `VALIDATION_PENDING` until real provider evidence.
- Official rule values are not invented; absent sources remain
  `RULE_SOURCE_VALIDATION_PENDING`.
- Candidate scope is distinct from human governance and activation authority.
- `actual_activation_allowed` is always false in Preflight/Dry Run V5.

## Persistence

Migration `0022_dual_market_operational_config` adds:

- `dual_market_operational_configurations`
- `operational_provider_validation_audits`

Only non-secret, content-hashed authority and sanitized evidence are stored.
Configuration rows are immutable by content hash and version identity; provider
validation audits are append-only and tamper checked.
