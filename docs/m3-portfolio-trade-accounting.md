# M3-03 Portfolio Trade Accounting

## Boundary

The frozen flow is:

`immutable Trade -> PortfolioAccountingEngine -> immutable accounting state and
transition -> M3-02 valuation with approved marks`.

The engine does not create or modify a `Trade`, submit an order, call a Broker or
Provider, approve risk, publish a production event, or access persistence. The
accounting state is internal QuantOS truth and is not asserted to be future Broker
truth.

## Existing domain semantics

`Trade.quantity` is always a positive `Decimal`; `Side.BUY` produces a positive
signed position delta and `Side.SELL` a negative delta. `Position.quantity` is
signed: LONG is non-negative, SHORT non-positive, and NET may use either sign.
The core `Trade` contains symbol but not exchange, currency, or instrument ID, so
`TradeAccountingContext` supplies that identity without changing the core model.
This is an explicit application-layer traceability boundary.

## Cash and cost basis

The current TESTING policy is USD single-currency, cash-only, no-negative-cash,
exact-Decimal average-cost accounting:

- BUY cash delta: `-(quantity * price) - commission`.
- SELL cash delta: `+(quantity * price) - commission`.
- Same-direction increases use absolute-quantity weighted average cost.
- Partial reductions keep the remaining average cost unchanged.
- A zero balance removes the active position.
- A crossing trade first closes the existing side, realizes only that closed
  quantity, and then opens the residual opposite side.
- No implicit rounding or quantization is performed.

The commission authority follows the existing QuantOS backtest convention:
`COMMISSION_INCLUDED_IN_COST_BASIS_AND_REALIZED_PNL`. Opening commission adjusts
the cost basis; closing commission reduces realized PnL. Every commission is also
accumulated separately for audit. Because net PnL already includes commission, the
cumulative commission must not be subtracted a second time.

Tax lots, FIFO, LIFO, wash sales, margin, and FX conversion are out of scope.
Current cash-only behavior is a policy constraint, not a permanent limitation of
the generic accounting domain.

## Realized and unrealized PnL

Realized PnL uses only execution price and existing accounting cost basis. A LONG
close uses `closed_qty * (execution_price - average_cost)`; a SHORT cover uses
`closed_qty * (average_cost - execution_price)`, with closing commission then
deducted.

The position mark stored immediately after a transition is only a coherent source
snapshot at the execution price. Final unrealized PnL is owned by M3-02 valuation
using an approved `PortfolioMarketContext`; trade accounting never fetches or
chooses a market mark.

## Safety and idempotency

Applied trade identities bind `trade_id`, the complete Trade semantic hash, and
the accounting-context hash. An exact duplicate returns `ALREADY_APPLIED` with a
`NOOP_DUPLICATE` transition and no economic effect. The same ID with different
facts fails with `TRADE_IDENTITY_CONFLICT`. Trades older than the accounting
timestamp fail with `OUT_OF_ORDER_TRADE`; equal timestamps retain explicit input
sequence. Multi-currency input without an FX context fails closed.

State and transition hashes bind canonical economic facts and contain no path,
process ID, operator, wall-clock `now()`, or random runtime metadata.

## Persistence and EventBus

M3-03 adds no database migration and publishes no EventBus event. A future
persistence implementation must atomically persist the transition, resulting
state, and applied-trade identity, or define an explicit recovery protocol.
EventBus will remain transport rather than ledger truth.
