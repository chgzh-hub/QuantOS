# M5-02 Paper Fill Models

The V2 fill framework is defined by explicit typed protocols and an immutable
`PaperExecutionModelSet`. Its frozen order is:

`MarketContext → FillEligibility → FillQuantity → ExecutionPrice/Slippage → Latency → Commission → BrokerFillEvent`.

The deterministic engineering model uses ask for MARKET BUY and bid for MARKET
SELL when its policy requires quotes. A separately versioned policy may permit an
explicit reference-price fallback; missing quotes never cause an implicit
fallback. Quote-based BUY LIMIT fills require an executable price at or below the
limit; SELL LIMIT fills require one at or above the limit.

The conservative bar variant records a touched limit as
`POTENTIALLY_EXECUTABLE_NO_FILL`. OHLC touch does not prove queue priority,
liquidity, or a fill. Volume is provenance only. Partial and multi-context fill
fractions come from the immutable scenario, remain within order quantity, and
produce stable strong fill identities.

The price models cannot change side, order quantity intent, order type, or limit
price. They may only decide eligibility, quantity, execution price, time, and
commission within those constraints. Existing M4 `BrokerFillEvent`, Trade,
order-lifecycle, and portfolio-accounting authorities remain in force.
