# M6-05 Market Rule Source Validation

Market-data providers are not automatically exchange-rule authorities. M6-05
therefore records rule models separately from source provenance.

## CN evidence requirements

For both 510300/SSE and 159915/SZSE, authoritative evidence is still required
for lot size, tick size, trading sessions, price-limit authority, suspension
semantics, LIMIT-only order boundary, and DAY time-in-force.

## US evidence requirements

For SPY/ARCX and QQQ/XNAS, authoritative evidence is still required for tick
size, regular session, MARKET/LIMIT scope, DAY time-in-force, extended-hours
exclusion, and fractional-share exclusion.

## Current state

- Source identity: `OFFICIAL_RULE_SOURCE_NOT_CONFIGURED`
- Validation state: `PENDING`
- Effective-date evidence: absent
- Source document hash: absent
- Unsourced numeric rule facts persisted: no
- Provider treated as rule authority: no

No third-party blog was fetched and no numeric lot, tick, session, or
price-limit fact was invented. All four instruments remain blocked from
activation review by `MARKET_RULE_SOURCE_VALIDATION_PENDING`.
