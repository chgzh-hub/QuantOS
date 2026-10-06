# M6 CN and US Market Rules

Market-rule validation is an execution-eligibility layer after financial Risk
authorization and before venue submission. It does not alter Risk semantics.
Authorities are immutable, versioned, bound to exact Instrument UUIDs, and
selected without symbol-string inference.

CN rules are per instrument/category and include exchange, instrument type,
board, buy/sell lot size, tick size, price-limit authority, session segments,
calendar provider, suspension handling, order types, and TIF. M6-03 authorizes
only `LIMIT` and `DAY`; CN `MARKET` mapping is not authorized. Quantities and
prices must be exact multiples—there is no silent rounding. Lunch break, closed
sessions, halts, missing price-limit authority, and missing rule authority block.
No universal A-share lot, tick, or 10% limit is assumed.

US rules include asset class, market scope, tick size, session/calendar policy,
order type, and TIF. The minimum scope is `MARKET`/`LIMIT` with `DAY`. GTC,
extended hours, and fractional shares remain unauthorized.

The current rule objects are test authorities only. Formal market-rule sources
and exact production instrument scope remain external configuration inputs.
