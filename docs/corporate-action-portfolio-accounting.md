# Corporate-Action Portfolio Accounting

## Why M1-09 Exists

The frozen 2022–2024 SPY/ARCX research Snapshot contains 753 raw daily Bars and 12 cash-dividend facts. Price-only simulation would omit those cashflows and therefore would not be economically complete. M1-09 adds explicit, Snapshot-bound portfolio accounting; it does not add a strategy or evaluate performance.

## Authority and Offline Boundary

Corporate actions are read only from Corporate Action components locked into the selected immutable DatasetSnapshot. The runtime does not fall back to the current DataHub, call Tiingo or Alpha Vantage, infer actions from price gaps, or mutate the Snapshot. A missing component is not treated as an empty dataset: explicit accounting requires a present, validated component with provenance, while an authoritative zero-row component is accepted as explicitly empty.

Version 1 supports only `CASH_DIVIDEND`, `SPLIT`, and `REVERSE_SPLIT`. Any other action type fails before the first evaluation Bar. Component integrity, duplicate facts, Instrument identity, session binding, currency, and split factors are also validated before accounting begins.

## Dividend Accounting

For quantity `Q` held at the beginning of effective/ex-date `T` and gross cash amount `D` per share:

```text
dividend_income = Q × D
cash_after = cash_before + dividend_income
```

All values use `Decimal`. A cash dividend changes neither position quantity nor average cost. With no position, the action is processed once but cash and dividend income remain unchanged.

Dividend income is accumulated separately from trade realized PnL. Portfolio conservation is:

```text
ending_equity - initial_cash
= trading_realized_pnl + unrealized_pnl + dividend_income
```

Commission and slippage remain execution costs and are not charged again against dividend income.

## Ex-Date Timing and T→T+1 Execution

Each daily action is bound to its frozen TradingSession date and opening timestamp. When the BacktestClock reaches date `T`, the engine applies actions before any same-date pending fill, Bar valuation, or strategy callback. The callback therefore sees the newly accounted cash or transformed position, while date `T-1` cannot observe it.

An order intent created by the strategy on ex-date `T` remains subject to `NEXT_BAR_CLOSE`, so it cannot fill before `T+1` and receives no dividend for `T`. A position sold through a pending fill on `T` still receives the dividend because it was held at the start of the date. A position fully sold before `T` receives nothing.

Warmup actions have no portfolio side effects because every evaluation window starts with initial cash and zero positions. Warmup continues to provide raw Bar history only.

## Split Accounting

For a split or reverse-split factor `F = numerator / denominator`, where `F > 0`:

```text
quantity_after = quantity_before × F
average_cost_after = average_cost_before / F
```

Cash remains unchanged and total position cost basis is preserved:

```text
quantity_after × average_cost_after
= quantity_before × average_cost_before
```

A 2-for-1 split transforms 10 shares at 100 into 20 shares at 50. A 1-for-10 reverse split transforms 100 shares at 10 into 10 shares at 100. Decimal fractional quantities are retained synthetically—for example, 15 shares become 1.5 shares after a 1-for-10 reverse split. Version 1 does not invent cash-in-lieu facts.

No Bar is rewritten. The next raw market mark is used as stored. The accounting runtime may transform its last cached mark solely to preserve continuity between the action boundary and the next raw Bar; strategy history and indicators always retain the Snapshot's raw Bars.

## Pending Split Orders

If a split or reverse split reaches its effective date while the same Instrument has any pending executable order, the run fails closed before applying the action. Version 1 does not guess how a broker or exchange would adjust order quantity or limit price. Cash dividends do not alter pending orders; entitlement is determined only from the position held at the start of the date.

If multiple actions of different types exist for the same Instrument and date without authoritative sequence information, preflight fails closed. Multiple independent dividends on the same date are ordered deterministically by immutable action identity and applied exactly once.

## Events, Hashes, and Persistence

Every applied action produces an immutable `CorporateActionAppliedEvent` containing action identity and type, effective date/time, Instrument, before/after quantity, average cost and cash, amount or factor, dividend income, and the source-action hash. Events are deterministic, exactly once per run, and may be stored in the existing result artifact; no production trade, order, or position table is written.

The Backtest input identity includes accounting mode, action component provenance, and `CORPORATE_ACTION_ACCOUNTING_VERSION = 1`. Applied economic facts and resulting portfolio state affect the result hash. The result artifact records mode, version, component hash, counts, total dividend income, and action events. No database migration is required.

## Raw Bars and Adjustment.NONE Only

`EXPLICIT_RAW_ACTIONS` is permitted only with `Adjustment.NONE`. Adjusted datasets are rejected because applying the same dividend or split economics again could double count them. Raw price-only indicators may show real ex-dividend or split price changes; M1-09 does not silently replace them with adjusted history. Portfolio economic accounting and indicator input semantics remain separate research choices.

## Eligibility

A long-horizon Snapshot is eligible for economic backtest research only when coverage, Calendar and Snapshot integrity pass; adjustment is `NONE`; an authoritative action component and matching provenance exist; accounting version 1 is selected; and every in-scope action is supported. The offline SPY requalification checks only those data and accounting prerequisites. It does not run a strategy, compute performance, approve a strategy, or imply future returns.

## Limitations

Version 1 deliberately provides:

- gross dividends only; no withholding or income tax;
- no currency conversion or FX modeling;
- no dividend reinvestment (DRIP);
- no cash-in-lieu for fractional shares;
- no merger, spin-off, rights issue, stock dividend, symbol change, delisting settlement, or unknown action semantics;
- no pending-order adjustment across split boundaries;
- long-only, cash-only, single-base-currency accounting;
- no broker, paper-trading, or live-trading integration.
