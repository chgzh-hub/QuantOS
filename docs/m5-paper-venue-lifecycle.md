# M5-04 Paper Venue Lifecycle

Explicit market-context events trigger deterministic `PaperMatchingEvaluation` facts. Each evaluation binds the market session, context identity and hash, orderbook snapshot, ordered candidates, model-set authority, sequence, and explicit evaluation time.

The orderbook selects candidates and their evaluation order only. M5-02 remains the sole authority for fill eligibility, price, quantity, latency, slippage, commission, and no-lookahead enforcement. Repeated context delivery returns the same durable evaluation; a conflicting payload fails closed.

`PRE_OPEN` may accept explicit LIMIT orders but generates no fills. `OPEN` permits evaluation. `HALTED` preserves orders, blocks new evaluations, and allows cancellation under the frozen policy. `CLOSED` blocks submission and evaluation while retaining historical queryability.

PAPER and LIVE governance remain disabled. There are no real-broker, Provider, research, credential, or 2027 side effects.
