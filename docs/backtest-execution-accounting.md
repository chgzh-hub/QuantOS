# Backtest Execution and Accounting

M0-18 adds a deliberately small, deterministic research simulation loop. It is
not a broker, paper-trading system, live-trading system, or production risk
engine.

## Pipeline

The only supported path is:

```text
SnapshotDataProvider
  → BacktestDataFeed
  → BacktestClock
  → Strategy
  → Signal (optional)
  → OrderIntent
  → BacktestRiskGate
  → RiskDecision
  → simulated Order
  → simulated Trade
  → PortfolioAccounting
  → frozen BacktestPortfolioSnapshot
```

Strategies may emit only `Signal` and `OrderIntent`. They cannot access the
risk gate, execution simulator, mutable portfolio, provider, database, Redis,
or broker, and they cannot create `Order` or `Trade` through the Context.

## No same-bar cheating

A strategy receives Bar T only after its OHLCV values are known. An intent
created in `on_bar(T)` therefore cannot fill on Bar T. In
`NEXT_BAR_CLOSE` mode its earliest fill is the first subsequently observed Bar
for the same `(symbol, exchange, timeframe)` whose timestamp is strictly later
than the intent timestamp.

For every Bar, the engine uses this fixed order:

1. announce the current Bar in the internal trace;
2. execute eligible orders created on earlier Bars;
3. apply resulting Trades to portfolio accounting;
4. mark the current symbol at the Bar close;
5. expose the frozen current portfolio to `on_bar`;
6. collect new intents, run risk, and enqueue PASS intents.

New orders created in step 6 cannot return to step 2 on the same Bar. A missing
next Bar is not fabricated; pending orders are cancelled at end of data.

## Risk boundary and future-price protection

`BacktestRiskGate` accepts no `DataProvider` and no future Bar. At intent time it
checks governed strategy identity, frozen Snapshot scope, intent and order
types, positive quantity, positive current cash for BUY, and current long
position for SELL. It supports PASS and REJECT; MODIFY is not implemented.

Only `QUANTITY` + `MARKET` is supported. `TARGET_POSITION`, `TARGET_PERCENT`,
and `LIMIT` are rejected, never converted or approximately matched.

The eventual fill price is unknown during risk evaluation. The exact cash or
position check therefore runs again when an eligible Bar becomes visible. A
PASS means an order may enter the simulator; it does not guarantee a fill. No
cash is reserved for pending orders, so orders on the same symbol are processed
by creation sequence and a later order may be rejected after an earlier order
uses the available cash or position.

## Simulated order and fill model

A PASS decision creates an in-memory simulated Order with domain status
`CREATED` (the M0-18 equivalent of NEW). At the next eligible Bar it becomes:

- `FILLED` when the execution-time cash or position check passes;
- `REJECTED` when exact known-price resources are insufficient; or
- `CANCELLED` when no eligible Bar remains at end of data.

The fill quantity is always the full order quantity and the fill price is
exactly the eligible Bar close. Commission is explicitly `Decimal("0")`.
There is no partial fill, volume constraint, spread, slippage, market impact,
fee, or limit-order matching. Every exposed record is labelled
`backtest_simulated`; it is not a Broker Order or Broker Trade.

## Decimal cash and portfolio accounting

M0-18 starts with configured cash and zero positions in one base currency.
Only long, cash-funded positions are allowed. The mutable accounting object is
private to the engine; strategies receive only frozen snapshots.

For a BUY of quantity `q` at price `p`:

```text
cost = q × p
cash = cash - cost
new_average = (old_quantity × old_average + q × p) / (old_quantity + q)
```

When the old quantity is zero, the new average is `p`.

For a SELL where `q <= position.quantity`:

```text
cash = cash + q × p
realized_pnl += (p - average_cost) × q
remaining_quantity = old_quantity - q
```

Average cost is unchanged on a partial sale. A fully closed position is omitted
from active snapshots; its realized PnL remains in the portfolio total.

For a current mark `m`:

```text
position_market_value = quantity × m
position_unrealized_pnl = (m - average_cost) × quantity
portfolio_equity = cash + sum(position_market_value)
```

If another held symbol has no Bar at the current timestamp, valuation keeps its
last observed mark. This is portfolio valuation state only: it does not create,
alter, or forward-fill DataHub Bars.

All financial calculations use `Decimal` without float conversion, tick-size
rounding, or hidden correction. Accounting validates:

- `cash >= 0`;
- every long position quantity is positive in an active snapshot;
- market value equals the sum of quantity times mark;
- equity equals cash plus market value; and
- in the zero-fee single-currency model, equity minus initial cash equals
  realized plus unrealized PnL.

Invariant failure aborts the run; values are never silently clipped to zero.

## Determinism and provenance

The feed remains ordered by `(timestamp, exchange, symbol)`. Pending orders use
a monotonically increasing runtime sequence rather than UUID sorting. The same
input, frozen Snapshot, configuration, and Strategy behavior produce the
same trace, behavioral orders/trades, ending portfolio, and result hash.

Domain Orders and Trades still receive UUIDs, but random `order_id`, `trade_id`,
`risk_decision_id`, wall-clock run timestamps, and `run_id` are excluded from
the result hash. Their deterministic facts—sequence, instrument, side,
quantity, price, market timestamp, status, and ending portfolio—are included.

Adjusted Backtest data is already transformed by `SnapshotDataProvider`.
Execution uses the supplied Bar close exactly once and never reads or reapplies
a Corporate Action factor.

## Persistence and integration boundaries

Risk decisions, simulated Orders, Trades, and Portfolio snapshots exist only in
the current process. M0-18 writes none of them to PostgreSQL business tables,
Redis, EventBus, or DataHub and adds no migration or HTTP endpoint.

## Limitations

This foundation is intentionally:

- long-only, cash-only, single-base-currency, and unlevered;
- without short selling, margin, borrow, interest, FX, futures, or options;
- without fees, commission models, spread, slippage, partial fills, or volume
  constraints;
- without limit/stop orders, intrabar/tick matching, VWAP, or TWAP;
- without dividends or automatic split/corporate-action transformation of held
  share quantities; and
- without performance analytics, optimization, or an equity-curve store.

Adjusted historical prices and unadjusted position quantities require a future,
explicit Corporate Action position-accounting design. M0-18 must not be
represented as realistic or production-ready execution, and its output is not
evidence or a promise of future investment performance.
