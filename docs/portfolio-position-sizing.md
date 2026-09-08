# Portfolio Position Sizing

## Why M1-11

M1-10 deliberately used a fixed quantity of one share for both the benchmark
and research strategy. That run is valid evidence for signal, next-Bar
execution, cost, accounting, and reproducibility behavior, but only about
4%–5% of the USD 10,000 portfolio was normally deployed. It must not be
silently reinterpreted as fully invested portfolio performance.

M1-11 adds capital-allocation semantics. It is an engineering foundation, not
a new real-market performance experiment and not a position-size optimization.

## Quantity vs Target Percent

`QUANTITY` requests a fixed trade quantity. Its historical runtime and hashing
behavior remain unchanged.

`TARGET_PERCENT` requests a target portfolio allocation from zero through one.
The target is a position, not an instruction to buy the same percentage on
every callback. At execution, QuantOS computes target quantity, compares it to
current quantity, and trades only the delta. A zero delta produces no trade.

M1-11 explicitly configures `position_sizing_mode=target_percent` and
`position_sizing_version=1`. These values are part of new run input identity.
Legacy configurations omit these optional fields, preserving historical input
hashes and fixed-quantity semantics.

## Execution-Time Sizing

The sequence is:

```text
Bar T strategy callback
→ TARGET_PERCENT OrderIntent
→ pre-execution Risk eligibility
→ pending sizing request
→ first eligible Bar T+1
→ mark current position at T+1 reference close
→ apply adverse slippage to obtain simulated fill price
→ size target and trade delta
→ exact cash/position guard
→ Fill, Portfolio, Equity
```

The strategy sees Bar T and its current portfolio view only. It never receives
the T+1 fill price, cost model, mutable Portfolio, Position Sizer, or Execution
Simulator. Warmup Bars cannot emit an Intent and therefore cannot trigger
sizing.

## Pre-Trade Equity and Target Notional

Immediately before the trade, equity is `cash + marked market value`. For this
single-asset foundation, the eligible Bar close is the current mark and the
execution reference. The trade is not applied before calculating this value.

```text
target_notional = pre_trade_equity × target_percent
delta_quantity = sized_target_quantity - current_quantity
```

Each immutable `PositionSizingDecision` records the requested percentage,
pre-trade equity, target notional, reference and simulated prices, current,
unconstrained, sized and delta quantities, lot size, affordability adjustment,
status, reason, and execution timestamp.

## Costs and Affordability

The Position Sizer does not duplicate commission or slippage formulas. It asks
the configured `ExecutionCostModels` to simulate candidate quantities and uses
a deterministic Decimal-only binary search for the maximum affordable legal
BUY quantity. The Execution layer independently enforces the final cash and
position checks.

For proportional commission, a BUY consumes gross fill value plus commission.
For example, USD 1,000 at a USD 100 fill and 1% commission can afford nine
shares (USD 909), not ten (USD 1,010).

Slippage is applied before sizing. At 1% adverse BUY slippage, a USD 100
reference becomes a USD 101 simulated fill. With another 1% commission, nine
shares require USD 918.09.

## Lot Size and Rounding

New BUYs and ordinary reductions are rounded down to a multiple of the frozen
Instrument `lot_size`. The implementation does not assume the lot is one and
never uses binary floating point. BUY quantity is never rounded up.

Corporate Actions can create fractional residual holdings. A target of zero is
allowed to liquidate the complete current position, including such a residual,
so the simulator does not leave an unclosable fraction.

## Full Investment

`target_percent=1` means “allocate as much as legally affordable,” not “force
cash to exactly zero.” Lot size, adverse slippage, and commission normally
leave a small cash remainder. Leverage or negative cash is never used to close
that gap. If one lot is unaffordable, the decision is
`INSUFFICIENT_CAPITAL` and no trade occurs.

`fully_invested_buy_and_hold@1.0.0` is a new runtime identity. It requests a
100% allocation once and then holds. Historical
`buy_and_hold_benchmark@1.0.0` remains a fixed-quantity benchmark.

## Target-Percent Trend Runtime

`simple_trend_filter_target_percent@1.0.0` keeps the transparent SMA rule but
uses two unambiguous parameters: `sma_period` and `target_percent`. Entry emits
the configured target; exit emits target zero. It has no `quantity` parameter.
Historical `simple_trend_filter@1.0.0` is unchanged.

## Dividends

Dividend cash follows the M1-09 Corporate Action accounting path. It increases
cash and therefore can affect a later, separately emitted target Intent. It
does not itself trigger sizing, rebalance, or dividend reinvestment. Automatic
DRIP was not executed.

## Splits

Future sizing uses the split-transformed position quantity and the raw
post-split Bar price. A split with any pending executable state, including a
TARGET_PERCENT sizing request, continues to fail closed until explicit pending
order-adjustment semantics exist.

## Historical Compatibility

The old fixed-quantity OrderIntent, Risk, Order, Trade, result-hash, and
artifact behavior remains the default when no sizing mode is declared. Empty
sizing-decision collections are omitted from the result-hash payload and old
result artifacts remain schema version 3. New results containing sizing facts
use result-summary schema version 4.

M0 and M1-01 through M1-10 regressions remain the compatibility authority.
M1-10's persisted fixed-quantity runs and observation are not modified or
re-created.

## 2024 and 2025

The 2024 interval is `previously observed` historical evidence after M1-10. Any
future use can only be engineering regression or previously observed analysis,
never strict unseen OOS.

M1-11 did not fetch or inspect 2025 Bars or strategy performance. The 2025
period remains `not fetched / not observed` and may be preserved for a future
predeclared holdout.

## Limitations

- Single asset
- Long only
- Cash only
- No leverage, borrowing, margin, or shorting
- No foreign-exchange conversion
- No optimization or dynamic allocation
- No automatic dividend reinvestment
- No Broker, paper-trading, or live-trading connection
- `TARGET_POSITION` is not enabled by M1-11
