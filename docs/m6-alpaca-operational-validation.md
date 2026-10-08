# M6-04 Alpaca Operational Validation

The Alpaca adapter is market-data-only. Trading endpoints are excluded and the
current milestone cannot submit, cancel, or query orders/accounts through
Alpaca.

## Discovery result

The current task process does not contain a complete Alpaca market-data
configuration. Only credential presence states were observed; no key, secret,
length, prefix, suffix, URL, header, or response payload was printed or stored.

- API key present: no
- API secret present: no
- Feed selection present: no
- Authentication validated: no
- Actual feed capability: `UNVERIFIED`
- SPY validated: no
- QQQ validated: no
- Provider calls: 0
- Trading endpoint calls: 0
- Outcome: `NOT_RUN_CONFIGURATION_MISSING`
- Readiness: `ALPACA_CONFIGURATION_PENDING`

## Required future evidence

A future separately authorized smoke may run only when the current process has a
complete local configuration. It must validate market-data authentication,
declared feed identity/capability, SPY and QQQ identity, quote/bar schema,
timestamp/freshness, bid/ask semantics, and repeat-request identity. The Trading
API invocation count must remain exactly zero. Missing configuration is not a
failed smoke and is never counted as a passing smoke.
