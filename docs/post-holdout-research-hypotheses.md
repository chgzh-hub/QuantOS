# QuantOS Post-Holdout Research Hypotheses

## Purpose and boundary

M1-16 converts already-observed M1-14 and M1-15 facts into explicit, falsifiable
research hypotheses. It is a design milestone, not a strategy experiment. It does
not run a Backtest, calculate new Metrics, create a StrategyVersion or Snapshot,
call a market-data Provider, or inspect 2026/2027 prices.

Every hypothesis remains `PROPOSED`. A proposal is not evidence that a mechanism
works, a recommendation to trade, or a promise of future performance. Future work
must separately authorize governance objects, obtain independent data, and
pre-register execution before testing anything described here.

## Observed Evidence

The only quantitative motivation comes from the immutable M1-14 Formal Result and
the M1-15 Attribution bound to it:

- Formal Result Hash:
  `c12d400db41a373314b0a1fb41d223fe505eb44d7b07cd800fe8720d6a5f4ffb`
- Attribution Hash:
  `1cda1b0c0e2ea7402119f670a04efa12822e3de186fbed590b97931dc5c6b898`
- 20 of 31 closed trade cycles met the fixed five-bar short-cycle definition.
- The strategy produced 62 regime transitions, 31 entries, and 31 exits.
- It was invested for 61.2% of evaluated bars, with average capital deployed of
  about 59.23%.
- Observed turnover was about 59.80 and execution cost was about USD 896.77 under
  the pre-registered assumptions.
- It received 2 of 4 scheduled dividend entitlements; the benchmark received 4 of
  4.

These are historical facts from one consumed holdout. They motivate questions;
they do not validate any new mechanism.

## Why Whipsaw Matters

Twenty short cycles out of 31 closed cycles is enough to formulate a Signal
Persistence hypothesis. The falsifiable mechanism claim is narrow: a future,
predeclared persistence-only variant should reduce both the short-cycle ratio and
regime transitions on independent data. It might also reduce turnover and cost.
Confirmation can, however, delay entries and exits and miss rapid reversals. The
observed count is therefore motivation, not proof, and it does not justify choosing
a different moving-average period after seeing results.

## Holding Constraint

The observed median holding duration was five bars and the average was about 4.94
bars. A distinct Holding Constraint hypothesis asks whether one predeclared
minimum-holding or exit-confirmation rule increases average holding duration and
reduces short cycles. The downside must be retained: delaying an exit can increase
drawdown or loss during an abrupt decline. This mechanism must not be combined with
Signal Persistence in its first experiment.

## Exposure Tradeoff

The strategy was invested for 61.2% of evaluation bars. Exposure Control asks
whether one independently specified exposure rule changes time invested and
average capital deployed in its declared direction, then reports risk and return
facts without reducing them to a pass/fail return target. Lower exposure may reduce
volatility or drawdown, but cash also has an opportunity cost in rising markets.
Neither side of this tradeoff is automatically superior.

## Cost Mechanism

The observed high turnover and execution cost support a Turnover Control
hypothesis. The only acceptable mechanism evidence is lower turnover and lower
execution cost under the same commission and slippage assumptions. Lowering
assumed costs is forbidden because it changes the model rather than behavior.
Reduced turnover or cost does not automatically demonstrate superior returns;
reduced responsiveness can itself be harmful.

## Dividend Continuity

The strategy missed two of four scheduled dividend entitlements. Economic Carry
asks whether holding continuity increases incidental entitlement continuity on
independent data. It must not inspect future corporate actions or target known
ex-dates. Holding for a dividend can add price risk larger than the payment, so
dividend income is an accounting outcome and not an optimization objective.

## One-Factor-at-a-Time

The first future sequence is fixed by principal behavioral mechanism:

1. Signal Persistence
2. Holding Constraint
3. Exposure Control
4. Turnover Control
5. Economic Carry

Each template has exactly one independent mechanism. The baseline rule,
`sma_period=5`, target allocation, long-only/cash-only behavior, initial cash,
commission, slippage, `NEXT_BAR_CLOSE`, benchmark, calendar, corporate-action
accounting, and all other mechanisms remain fixed. A later governed version may be
created only after explicit authorization; the M1-16 templates are non-executable.

## Dataset Independence

The design reserves full calendar 2027 as the next strict holdout candidate. It is
not used for development or validation. Proposed independent historical ranges are:

- Development: 2010-01-01 through 2017-12-31.
- Validation: 2018-01-01 through 2021-12-31.
- Predeclared universe: SPY, QQQ, and IWM together.

The ranges are selected as calendar ranges before acquiring or observing their
performance, not chosen by a favorable regime. The universe is also declared all
at once; instruments must not be selected after comparing results. This design
prioritizes one strategy across multiple instruments, not portfolio optimization.
Data availability, authoritative calendars, raw/NONE semantics, corporate actions,
quality, and immutable Snapshot requirements must be qualified in a later,
separately authorized milestone. M1-16 acquires no data.

## Why 2025 Cannot Validate New Ideas

M1-14 evaluated 2025 and M1-15 analyzed its observed facts. Any idea motivated by
those facts is contaminated with respect to that interval. Reusing 2025 to validate
a change would be post-holdout fitting, even if the change looked economically
reasonable. The year remains `EVALUATED / STRICT_HOLDOUT_CONSUMED` permanently.

## Why 2026 Lost Full-Year Strict Holdout Eligibility

M1-16 did not cause the loss of eligibility. Historical M1-07 had already fetched
real Alpha Vantage SPY/ARCX daily data for 2026-08 and produced real smoke,
Benchmark, and Strategy observations for that interval. The local manifest retains
that provenance. Therefore the natural year is correctly recorded as
`CONTAMINATED / PARTIALLY_EVALUATED`: this does not claim that every 2026 interval
was executed, but it prevents the whole year from being mislabeled untouched.

During M1-16, no 2026 Parquet was opened, no price was viewed, and no performance
was recalculated. Existing 2026 files remain unchanged. The months 2026-09 through
2026-12 must not simply be repackaged as “2026 strict holdout.” A future independent
sub-period would require its own explicit boundary and advance protocol; M1-16 does
not create such a protocol.

## Why 2027 Must Stay Untouched

The local manifest gate found no 2027 price metadata. Accordingly 2027 is recorded
as `NOT_FETCHED / NOT_OBSERVED` and
`FUTURE_STRICT_HOLDOUT_CANDIDATE`. M1-16 performs no Provider call, web search,
price access, Snapshot creation, Strategy run, or Benchmark run for 2027. If local
price metadata appears, registration must fail closed. The entire calendar year
should remain untouched until its own protocol is pre-registered.

## Metrics and interpretation

Every proposed experiment reports total return, CAGR, maximum drawdown, annualized
volatility, Sharpe ratio, turnover, execution cost, time invested, average capital
deployed, whipsaw count, and average holding duration. Regime transitions and
short-cycle ratio are required mechanism metrics. Economic Carry additionally
requires dividend-entitlement continuity.

There is no composite score and no “return greater than benchmark” success rule.
Falsification focuses first on whether the declared mechanism changed its direct
behavioral outcome. Risk and return facts must still be reported symmetrically,
including unfavorable results. No result automatically approves a strategy or
supports expected-return claims.

## Research Contamination Map

| Calendar year | Status | Research use |
| --- | --- | --- |
| 2022 | `OBSERVED / DEVELOPMENT` | historical development evidence |
| 2023 | `OBSERVED / VALIDATION` | historical validation evidence |
| 2024 | `OBSERVED / OOS` | consumed OOS evidence |
| 2025 | `EVALUATED / STRICT_HOLDOUT_CONSUMED` | consumed strict holdout |
| 2026 | `CONTAMINATED / PARTIALLY_EVALUATED` | M1-07 2026-08 provenance |
| 2027 | `NOT_FETCHED / NOT_OBSERVED` | `FUTURE_STRICT_HOLDOUT_CANDIDATE` |

The map is an audit fact, not permission to fetch or execute. Existing audit and
market-data files are not deleted, moved, hidden, or rewritten.
