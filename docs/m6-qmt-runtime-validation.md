# M6-05 QMT Runtime Validation

## Current evidence

- Runtime configuration present: no
- Endpoint configured: no
- Endpoint reachable: not tested
- Gateway identity validated: no
- Provider family validated: no
- Heartbeat validated: no
- 510300 market data validated: no
- 159915 market data validated: no
- Real smoke: `NOT_RUN_CONFIGURATION_MISSING`
- Provider calls: 0
- Trading endpoint calls: 0
- Readiness: `CONFIGURATION_PENDING`

No XtData/QMT SDK was imported by the macOS core. No connection, subscription,
account query, order, cancellation, or portfolio action occurred.

A future read-only smoke requires a complete endpoint, transport and credential
reference, expected gateway identity and provider family. It must validate
heartbeat, sequence, freshness, exact provider mappings, subscribe/unsubscribe,
and sanitized evidence before readiness can advance.
