# M3 Portfolio State and Valuation

M3-02 establishes a deterministic internal QuantOS portfolio state at an explicit
valuation timestamp. It does not query a Broker and must not be interpreted as
external broker truth. Reconciliation with future broker state is a separate scope.

## Existing domain authority

The engine reuses the existing immutable `Position` and `PortfolioSnapshot` models.
`Position` has signed-quantity semantics: LONG cannot be negative, SHORT cannot be
positive, and NET may be positive or negative. It already carries average price,
source market price, realized PnL, and unrealized PnL. No parallel core model or
database table was introduced.

Core Position does not carry exchange, currency, or instrument UUID. The supplied
`PortfolioMarketContext` therefore supplies that complete identity for valuation. If
a symbol maps to more than one venue, valuation fails with
`AMBIGUOUS_INSTRUMENT_IDENTITY`; it never guesses a venue.

## Internal state and cash

`PortfolioValuation` is the M3-02 immutable Portfolio State. It binds the source
snapshot hash, explicit `CashBalance`, canonical position valuations, approved market
context, TESTING valuation policy, UTC valuation timestamp, aggregate facts,
snapshot hash, valuation UUID, and valuation hash.

The current engineering path is single-currency USD. USD is selected by the testing
policy and synthetic fixtures, not hard-coded into the generic model. `CashBalance`
contains currency, available cash, settled cash, and total cash. A currency mismatch
without explicit FX context fails with `FX_CONTEXT_REQUIRED`.

## Mark and PnL authority

Approved `PortfolioMarketContext` marks are the valuation authority. Marks are
immutable, positive Decimal values with timezone-aware timestamps, complete
instrument identity, source identity, UUID, and canonical hash. The engine performs
no Provider fetch.

`Position.market_price` remains an audited source fact. When it differs from the
approved mark, valuation uses the approved mark and records
`APPROVED_MARK_DIFFERS`; it does not apply a percentage threshold. A future mark
fails closed. With no explicit maximum age, staleness is
`STALE_POLICY_UNSPECIFIED`; an explicitly configured maximum age is enforced without
installing a default threshold.

Realized PnL comes from the trusted aggregate accounting fact in the source
`PortfolioSnapshot`; it is never inferred from a mark. Per-position realized PnL is
preserved for audit. Unrealized PnL is recalculated as signed quantity multiplied by
approved mark minus average price. The source unrealized PnL is preserved and its
consistency with source market price is explicitly classified. FIFO, LIFO, and tax
lots remain `TAX_LOT_ACCOUNTING_OUT_OF_SCOPE`.

## Valuation formulas

All financial calculations use exact Decimal arithmetic with no rounding policy:

```text
position market value = signed quantity * approved mark
equity = total cash + sum(position market value)
NAV = equity                       # current single-currency, no-liability scope
gross exposure = sum(abs(position market value))
net exposure = sum(position market value)
signed weight = position market value / equity
absolute weight = abs(position market value) / abs(equity)
```

Zero equity produces explicit undefined ratios and weights—never NaN, infinity, or
silent zero values. Negative equity remains a deterministic valuation fact; trading
eligibility belongs to RiskPolicy.

## Canonical identity and RiskContext

Positions are ordered by symbol, exchange, side, and instrument UUID after mark
resolution. Duplicate symbol/side positions fail closed. Snapshot identity binds
portfolio identity, valuation timestamp, cash, canonical positions, marks, realized
PnL, and valuation policy. Equivalent input ordering produces the same hash; mark,
cash, position, policy, or timestamp changes produce a different identity.

`PortfolioValuation.to_portfolio_snapshot()` returns the existing core
`PortfolioSnapshot`, allowing M3-01 RiskContext to bind the deterministic portfolio
hash directly. M3-02 does not execute RiskEngine or create production RiskDecision.

## Frozen engineering artifacts

- state: `M3_PORTFOLIO_VALUATION_ENGINE_READY`
- Architecture Hash: `34a8ca03f8744810acbaff32076e1b6f1f50c115c8f31ccf3f7fc52e1163af46`
- Evaluation Hash: `c7c8d232622a26cfc9929498c69836b534bb991f58e8f2f2f1a3803776e7b025`
- database migration: `NONE`
- production, Provider, and 2027 side effects: `0`
