# M6-05 Alpaca Runtime Validation

## Current evidence

- API key present: no
- API secret present: no
- Feed selection present: no
- Market-data endpoint present: no
- Authentication validated: no
- Feed capability: `US_FEED_CAPABILITY_UNVERIFIED`
- SPY validated: no
- QQQ validated: no
- Real smoke: `NOT_RUN_CONFIGURATION_MISSING`
- Market-data calls: 0
- Trading API calls: 0
- Readiness: `CONFIGURATION_PENDING`

The runtime contract exposes only market-data behavior. It cannot submit,
cancel, or inspect trading orders. Missing configuration is not counted as a
passing smoke.

A future smoke may run only with a complete secure local configuration. It must
establish auth, actual feed identity, SPY/QQQ quote and bar schema, timestamps,
freshness, mapping identity, and safe second-request semantics while the Trading
API call count remains zero.
