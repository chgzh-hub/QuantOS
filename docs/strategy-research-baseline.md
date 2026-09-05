# Baseline Strategy Research

M1-01 is QuantOS's first governed strategy-research experiment. Its purpose is
not to prove that a strategy makes money, find the highest return, or meet a
return target. A valid result may outperform, underperform, lose money, or be
statistically inconclusive.

## Objective

The objective is to demonstrate an auditable chain:

```text
research hypothesis
→ immutable StrategySpecification
→ explicit trusted Runtime
→ immutable DatasetSnapshot
→ deterministic Backtest
→ persisted results and metrics
→ benchmark comparison
→ human interpretation
```

Rules and parameters are fixed before the run. They must not be changed merely
to improve an observed result.

## Benchmark

`BuyAndHoldBenchmark` is a mechanism benchmark, not an investment recommendation
or capital-efficiency benchmark. For every scoped Instrument it emits one BUY
Signal and one fixed-quantity MARKET/QUANTITY OrderIntent on its first tradable
callback. It does not automatically sell and may finish with an open marked
position.

The `quantity` parameter is a strictly positive Decimal. Fixed quantity avoids
pretending that the current close is also the future execution price. The
benchmark uses the normal Runtime Factory, risk gate, execution simulator,
portfolio accounting, metrics, and persistence path. It never substitutes the
shortcut `end_price / start_price - 1`.

## Trend Hypothesis

The controlled hypothesis is: when the current close is above the visible
N-Bar simple moving average, holding a long position—and exiting when close is
at or below that average—may reduce downside exposure in some trending markets.

`SimpleTrendFilterResearch` has exactly two behavior parameters:

- `sma_period`: integer greater than 1;
- `quantity`: positive Decimal.

When flat, SMA ready, and `close > SMA`, it emits BUY Signal and Intent. When
long, SMA ready, and `close <= SMA`, it emits SELL Signal and an Intent for the
entire current position. It does nothing otherwise. It does not require a
previous-price crossing and performs no parameter search.

## Fair Comparison

`ResearchExperiment` contains one Dataset Snapshot ID and one BacktestConfig.
The Benchmark and research Strategy therefore run with the same:

- immutable Snapshot ID and content hash;
- start/end, timeframe, and adjustment convention;
- initial cash and base currency;
- `NEXT_BAR_CLOSE` execution mode and seed;
- risk, execution, accounting, fee, and slippage assumptions.

The Benchmark runs first, followed by the Strategy. Each gets a fresh Runtime,
Portfolio, HistoryBuffer, order simulator, and run ID. Run order cannot share
mutable state.

## Timing

A Signal and Intent emitted after observing Bar T cannot fill at T. The first
eligible fill is the same Instrument's next real Bar, T+1. The synthetic baseline
therefore buys the Benchmark at the second Bar rather than assuming entry at the
first close. Trend entry and exit use the same rule.

`BacktestOrders` exposes only immutable pending-order views during `on_bar`.
Strategies may check pending state by Instrument and Side, but cannot cancel,
modify, fill, or access the mutable simulator. Filled, rejected, and cancelled
orders are no longer pending, so a Strategy can evaluate again.

## Metrics

Research output always presents Strategy and Benchmark facts together:

- total and annualized return;
- maximum drawdown;
- annualized volatility;
- Sharpe ratio;
- turnover;
- trade count.

Delta means `strategy - benchmark`. Missing metrics remain `None`; they are not
converted to zero. No aggregate score or generic `better` flag is calculated.
Input, result, and metrics hashes remain separate and auditable.

The fixed artificial sequence `100, 102, 104, 106, 108, 105, 100, 95, 90`
validates the mechanism. With initial cash 1000 and quantity 1, the Benchmark
fills at 102 and ends at 988 with one trade; the trend filter fills at 106, exits
at 100, and ends at 994 with two trades. These values test arithmetic and timing;
they do not establish investment merit.

## No Optimization

M1-01 runs one declared parameter set. There is no grid search, parameter sweep,
best-period selection, Bayesian optimization, walk-forward search, or automatic
rerun based on the observed result. Multiple values may appear only in isolated
parameter-validation tests.

## No Approval

Research uses StrategyVersion status `TESTING`. Completing an Experiment does not
change Strategy governance status and never grants `APPROVED`. QuantOS returns
facts; a human must interpret limitations and separately perform any allowed
governance transition. Codex, AI, system actors, and automation cannot approve a
Strategy.

## Failure Semantics

The Benchmark executes and persists first. If it cannot start or complete, the
Experiment stops without running the research Strategy. If the Benchmark succeeds
but the Strategy cannot start or complete, the Benchmark Run remains as an
independent immutable fact. There is no cross-run database transaction and no
`research_experiments` table in M1-01.

## Limitations

- synthetic data only; no real-market claim;
- fee-free and no slippage;
- long-only, cash-only, and unlevered;
- no short selling or partial fills;
- no corporate-action transformation of an existing position;
- no parameter optimization or anti-overfitting evaluation yet;
- no broker, paper trading, live trading, or HTTP research API;
- research Runtime registration is trusted application code, not a Python sandbox.

`BuyAndHoldBenchmark` and `SimpleTrendFilterResearch` are research-only Runtime
implementations. Neither is investment advice, a live recommendation, an approved
Strategy, or a promise of future returns.
