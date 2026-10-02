# M5-02 Paper Latency, Slippage, and Commission

All economics are explicit engineering fixtures with immutable versions and
configuration hashes:

- `NO_SLIPPAGE_SYNTHETIC_TEST_ONLY` returns the raw authorized price.
- Fixed adverse synthetic slippage raises BUY prices and lowers SELL prices using
  exact Decimal basis points.
- Fixed synthetic latency separately records submission, fill, and cancellation
  delays and preserves request ≤ acceptance ≤ fill ordering.
- Commission supports an explicit absolute base-currency amount per fill or an
  explicit proportional notional rate, without hidden rounding.

Slippage after eligibility must still protect a LIMIT price. Nonpositive execution
prices, negative commission, incompatible model identities, or invalid time order
fail closed. No bps, latency, commission, tick rounding, minimum commission, or
liquidity rule is hidden inside the adapter.

These values are deterministic system-test assumptions. They are not calibrated
production values and are not evidence of market realism.
