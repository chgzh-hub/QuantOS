# M3-03 Portfolio State Transition

## State contract

`PortfolioAccountingState` is immutable and contains portfolio identity, base
currency, cash, canonical instrument-qualified positions, portfolio realized PnL,
cumulative commissions, the ordered applied-trade ledger, accounting timestamp,
sequence, policy identity, and deterministic state hash.

Active zero-quantity positions are not retained. Positions are canonicalized by
symbol, exchange, and instrument ID. Duplicate instrument identities or duplicate
symbol/exchange identities are invalid rather than silently merged.

## Transition categories

| Transition | Meaning |
| --- | --- |
| `OPEN` | Establish a previously absent signed position. |
| `INCREASE` | Add quantity in the existing direction. |
| `REDUCE` | Close part of a position without crossing zero. |
| `CLOSE` | Close the complete position and remove it. |
| `CROSS_ZERO` | Close the old side, then open the residual opposite side. |
| `NOOP_DUPLICATE` | Confirm an exact previously applied Trade without effects. |

Each `PortfolioTradeTransition` binds the prior state, Trade and context hashes,
signed quantity delta, cash delta, realized-PnL delta, commission delta,
before/after position facts, resulting state hash, sequence, and its own hash.

## Replay

`apply_trades` processes the caller-provided tuple in order. It never sorts input
by timestamp. A monotonic sequence therefore reproduces the same intermediate
states, transition hashes, final state hash, cash, quantities, average costs,
realized PnL, and commissions. Older timestamps fail safe; equal timestamps use
input order and sequence identity.

## Valuation bridge and invariants

`PortfolioAccountingState.to_portfolio_snapshot()` and `cash_balance()` are the
explicit bridge to M3-02. Accounting owns cash, signed quantity, cost basis, and
realized PnL. Valuation owns approved marks, market value, final unrealized PnL,
equity, NAV, exposure, and weights.

With zero commission and an approved mark equal to execution price, equity is
conserved at the trade instant. With commission, equity declines by that exact
commission. When a position is reduced at an unchanged mark with no commission,
price effect transfers from unrealized to realized PnL without an equity jump.

The fixed 22-fixture registry covers LONG, SHORT, NET, profit/loss reductions,
full closes, both crossing directions, duplicates, ordering, cash constraints,
commission effects, valuation integration, and deterministic replay.
