# M5-04 Paper Market Session

`PaperMarketSession` is an explicit, durable trading-state authority beneath a durable `PaperVenueSession`. It has a deterministic identity, explicit UTC times, an immutable lifecycle-policy binding, and an append-only transition ledger.

The legal engineering transitions are `PRE_OPEN → OPEN/CLOSED`, `OPEN → HALTED/CLOSED`, and `HALTED → OPEN/CLOSED`. `CLOSED` is terminal; a new trading date requires a new market session.

Market context never overrides session state. Matching requires both an `OPEN` session and a compatible `OPEN` context. Any disagreement fails with `PAPER_MARKET_SESSION_CONTEXT_CONFLICT`.

No exchange calendar, holiday schedule, DST rule, or venue-specific auction is inferred. All times are explicit fixtures.
