# M6-04 Formal Paper Instrument Scope

This document records a formal, non-`TEST_ONLY` activation candidate. It is not
governance approval and is not operational permission.

| Market | Canonical candidate | Exchange | Provider mapping candidate | Allowed order types | TIF |
| --- | --- | --- | --- | --- | --- |
| CN | 510300 | SSE (metadata validation pending) | QMT/XtData `510300.SH` | LIMIT | DAY |
| CN | 159915 | SZSE (metadata validation pending) | QMT/XtData `159915.SZ` | LIMIT | DAY |
| US | SPY | ARCX | Alpaca `SPY` | MARKET, LIMIT | DAY |
| US | QQQ | XNAS | Alpaca `QQQ` | MARKET, LIMIT | DAY |

For CN candidates, the symbol convention and exchange binding remain
`VALIDATION_PENDING`; the values above are candidate mappings, not a claim of
real QMT validation. No CN Instrument Master rows are fabricated.

SPY and QQQ reuse existing Instrument UUIDs only after checking their stored
symbol/exchange/currency/type/lot/tick facts. Their provenance and official
rule-source authority are still pending, so they are not operationally approved.

## Restrictions

- CN MARKET orders are not allowed.
- GTC is not allowed.
- US extended-hours operation is not allowed.
- US fractional shares are not allowed.
- Automated `CLOSE_POSITIONS` is not allowed.
- Provider symbols never replace QuantOS domain identity.
- Market sessions must come from explicit calendar authority, not wall-clock or
  symbol inference.

## Status

- `TEST_ONLY = NO`
- `FORMAL_SCOPE_CONFIGURED = YES`
- `PAPER_GOVERNANCE_APPROVED = NO`
- `PAPER_ACTIVATION_AUTHORIZED = NO`
- `OPERATIONALLY_APPROVED = NO`

The durable base allowlist is `READY_FOR_VALIDATION`. Mapping, canonical
metadata, official rules, provider evidence, governance, and activation gates
remain separately enforceable.
