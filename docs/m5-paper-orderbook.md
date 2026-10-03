# M5-04 Paper Orderbook

The Paper orderbook is a deterministic projection of durable venue orders plus append-only market-session order bindings. It is not a second economic truth and has no mutable orderbook table.

Priority is explicitly versioned as `PRICE_TIME_ENGINEERING_ONLY`: MARKET candidates precede LIMIT candidates; BUY limits use higher-price priority, SELL limits use lower-price priority, and ties use explicit `accepted_at`, event-derived priority sequence, then venue order identity.

The projection uses remaining venue quantity, excludes filled/cancelled/rejected/expired orders, and can be reconstructed after restart. HALTED sessions retain the projection but cannot produce a new matching evaluation. CLOSED sessions expose no active candidates.

This priority does not represent real exchange queue position, hidden liquidity, market impact, routing, auctions, or venue microstructure. Internal QuantOS Paper orders never self-match.
