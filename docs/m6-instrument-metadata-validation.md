# M6-05 Instrument Metadata Validation

Provider mapping, Instrument Master identity, and trading authorization are
separate authorities.

| Instrument | Instrument Master | Provider evidence | Metadata state | Mutation |
| --- | --- | --- | --- | --- |
| 510300 / SSE | missing | unavailable; QMT not configured | PENDING | none |
| 159915 / SZSE | missing | unavailable; QMT not configured | PENDING | none |
| SPY / ARCX | existing facts checked | Alpaca provenance unavailable | PENDING | none |
| QQQ / XNAS | existing facts checked | Alpaca provenance unavailable | PENDING | none |

SPY and QQQ retain their existing canonical QuantOS UUIDs. Existing
symbol/exchange/ETF/USD/positive lot/tick facts do not substitute for provider
provenance. The CN candidate UUIDs remain scope identities only; no Instrument
Master row was fabricated from a symbol string.

The four mappings remain `VALIDATION_PENDING`. They may advance only from
provider catalog or metadata evidence, never because the strings look plausible.
A provider tradable/active flag is informational and can never become QuantOS
governance approval.
