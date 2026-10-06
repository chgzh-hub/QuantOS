# M6 Provider Instrument Mapping

Provider symbols are source identifiers, not QuantOS domain identities.
`ProviderInstrumentMapping` binds an exact provider/provider-symbol pair to an
immutable canonical `FeedInstrument` UUID, symbol, exchange, market, version,
effective window, status, and content hash.

CN instruments may bind only to `QMT_GATEWAY`; US instruments may bind only to
`ALPACA_MARKET_DATA`. Missing, inactive, conflicting, provider-mismatched, and
tampered mappings fail closed. Exchange suffix conversion is a provider parsing
helper only and never selects an Instrument.

Mappings are stored in `provider_instrument_mappings`. Column facts and the
sealed JSON payload are cross-checked on reload. Conflicts for an existing
mapping/version, provider-symbol/version, or instrument-provider/version are
governance-critical and blocked. No credential material is stored.

M6-03 uses only `TEST_ONLY_CANDIDATE_SCOPE` fixtures. Research instruments and
provider capabilities are never inherited into an activation allowlist. A formal
scope requires a separate explicit operator/governance configuration.
