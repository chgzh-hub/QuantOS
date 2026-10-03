# M5-04 Paper Time-in-Force

Time in force is explicit venue/application authority and does not modify the core `OrderStatus` enum.

- `DAY`: an active remainder becomes venue-side `EXPIRED` at deterministic market-session close. The allowed future local mapping is existing core `CANCELLED` with reason `SESSION_EXPIRED`; this stage does not directly mutate core Order state.
- `GTC`: the order remains a durable venue fact, but cannot match in the closed market session. M5-04 records `GTC_CARRY_FORWARD_FOUNDATION_ONLY`; binding it to a later market session is intentionally deferred.

Close processing is idempotent and restart-safe. Repeating close does not duplicate expiry or carry-forward events. A partially filled DAY order preserves its historical fills and expires only its remaining quantity.

These are deterministic engineering semantics, not claims about any real broker's TIF behavior.
