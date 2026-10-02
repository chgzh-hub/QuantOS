# M5-02 Paper Market Data Authority

M5-02 introduces `PaperMarketDataAuthority`, an immutable, versioned authority for
engineering-only paper market observations. It accepts only explicit synthetic
quote, bar, or reference-price contexts. It does not call a provider and does not
claim to represent a real venue.

`PaperMarketContextV2` records instrument, symbol, exchange, market timestamp,
received timestamp, explicit sequence, market state, Decimal market fields,
authority hash, freshness-policy hash, and context hash. Quote contexts require a
positive, non-crossed bid/ask pair. Bar contexts require complete valid OHLCV.
Received time is operational provenance and does not determine price.

The versioned freshness policy rejects stale contexts. A market timestamp later
than the scenario decision time is rejected as future data. Immutable context
sequences require contiguous sequence numbers and nondecreasing market timestamps.
An evaluation may consume only the selected context and earlier authorized facts;
later observations cannot determine a current fill.

Risk valuation marks and paper execution prices are separate authorities. A risk
mark is not silently reused as an execution price. Any mapping must remain
explicit and auditable.

The authority is `ENGINEERING_ONLY`. Provider calls, research-dataset access, and
2027 access remain zero. PAPER and LIVE remain disabled.
