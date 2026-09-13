# Signal Persistence Validation Protocol

## Development Evidence

M1-20 loads the immutable M1-19 Development evaluation with hash
`49dfc6fdf3a7b08f9b17088e479beb7e0cc9518a43cc8258828567a8cdc433bf`.
Its state is `OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT`; the underlying
M1-18 protocol hash remains
`9923c1b60d79ac9cbc5c0156e31d7e9b29719b856f8de003cc71e0bb09337ccf`.
M1-20 does not rerun Development.

## Selected Candidate

The only Development-selected Validation candidate is Candidate 2:
`confirmation_bars=2`, parameter hash
`1670aeeb9e883eec41cc3e3068bfee4f21619f32c5f726d4aff7e30da0a92379`.
Its status is `DEVELOPMENT_SELECTED_FOR_POSSIBLE_VALIDATION`, not approved.

## Why Candidate 2

Candidates 2 and 3 each supported the preregistered mechanism direction on all
3 of 3 Development instruments. The M1-18 smaller-change preference therefore
requires Candidate 2. Return, Sharpe, CAGR, drawdown, volatility, and benchmark
outperformance cannot replace or reopen that selection.

## Validation Dataset

Future Validation is bound only to Snapshot
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`.
The evaluation interval is `[2018-01-01T00:00:00Z, 2022-01-01T00:00:00Z)`;
2017-12 is technical context only. The state remains
`VALIDATION_RESERVED_UNOPENED`. This independent Validation is not a final
strict untouched holdout.

## Baseline Comparator

Candidate 1 semantics (`confirmation_bars=1`) are frozen only as
`FIXED_BASELINE_COMPARATOR`, with parameter hash
`64b40d9f0691caf173489f956f251839ec0ae44e0ce2019340a0f8c325f5fa8b`.
It supplies the counterfactual needed to test mechanism direction and cannot
participate in a second selection stage.

## Run Matrix

If separately authorized in M1-21, the matrix will contain:

- Candidate 2 selected Validation: SPY/ARCX, QQQ/XNAS, IWM/ARCX — 3 runs.
- Candidate 1 fixed comparator: SPY/ARCX, QQQ/XNAS, IWM/ARCX — 3 runs.
- `fully_invested_buy_and_hold@1.0.0`: one per instrument — 3 runs.
- Candidate 3: 0 runs.

Each Strategy, comparator, and Benchmark run has independent 10,000 USD capital.
This is not a shared-capital Portfolio backtest. M1-20 itself executes none of
these runs.

## Fixed Variables

- `sma_period=5`
- `target_percent=1`
- selected `confirmation_bars=2`; fixed comparator `confirmation_bars=1`
- initial cash 10,000 USD per independent run
- proportional commission `0.001`
- adverse slippage `5 bps`
- `TARGET_PERCENT v1`
- `NEXT_BAR_CLOSE`
- raw / `Adjustment.NONE`
- explicit Corporate Action accounting v1
- long-only, cash-only, no leverage, no short

The canonical cost hash is
`62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`.

## Mechanism Metrics

The primary metrics remain regime transitions, short-cycle count and ratio,
round-trip count, average holding duration, turnover, execution cost, time
invested, and average capital deployed. A whipsaw is a closed cycle exiting
within five evaluation Bars after entry.

## Validation Criterion

For each instrument, Candidate 2 must be no greater than its Candidate 1
comparator on all four preregistered dimensions: regime transitions,
short-cycle ratio, turnover, and execution cost. Equality counts as
non-increase. At least 2 of 3 instruments must support that direction for
`MECHANISM_CONFIRMED`; otherwise the only decision is
`MECHANISM_NOT_CONFIRMED`.

## Economic Metrics

Total return, CAGR, max drawdown, volatility, Sharpe, dividend income, and
ending equity will be recorded as `DESCRIPTIVE_ONLY`. They cannot alter the
mechanism decision. Better return cannot rescue a mechanism failure, and lower
return does not erase mechanism confirmation; any trade-off must be reported.

## No Candidate Rescue

Candidate 3 has parameter hash
`89dcd9a9f8659b00a97a3e8906253f6e2dd95b15ed6e0e05204f9d959d0d57e7`
and status `NOT_AUTHORIZED_FOR_VALIDATION`. It cannot be opened if Candidate 2
does not confirm. Any later use would require a new protocol that truthfully
acknowledges the already-observed Validation interval.

## Anti-Tuning

After Validation begins, confirmation, SMA, costs, target, entry/exit,
whipsaw window, universe, benchmark, dates, and decision criterion cannot
change. Validation cannot test candidates 1/2/3 again to choose a winner.

## Validation Seal

Protocol version 1 has deterministic hash
`b3700c3bdca58bde91332107190190a733014652682a5a7c449cfc2c33fe671b`.
The immutable Seal hash is
`4ce3c1478aa7d00cd0ff1a3736d365537ecbd503846d90e6dc632f4d167b5c40`.
The Seal records `VALIDATION_PROTOCOL_SEALED`, no consumed Validation Strategy
Bar, and no execution authorization. Future access requires exact Protocol,
Seal, Snapshot, range, and authorization identities; a generic boolean bypass
is not accepted.

## Corporate Action Binding

Validation uses only Corporate Action facts frozen by its Snapshot. In
particular, SPY's 2021-12-17 cash dividend is explicitly bound to canonical v2,
hash `0b44401739408c82d7dded112a88c4ff553b7326ce444ff6db7c85ce3ed20ec1`.
The current DataHub global latest value is not an execution authority.

## Warmup Semantics

2017-12 may only populate SMA history. It cannot advance the persistence
counter or confirmed regime, call the strategy for evaluation, create an
intent or trade, alter capital, or contribute Metrics. Evaluation callbacks
begin at 2018-01-01.

## 2027 Protection

2027 remains `NOT_FETCHED / NOT_OBSERVED` and is only a potential future strict
holdout candidate. M1-20 makes no Provider call, acquires no 2027 data, and does
not finalize or execute a 2027 protocol.

## Post-Validation Governance

Even `MECHANISM_CONFIRMED` cannot approve, rank, paper-trade, or live-enable the
StrategyVersion, which remains `TESTING`. Validation does not automatically
authorize 2027. A later governance decision must summarize Development and
Validation evidence before any separate 2027 preregistration decision.

## M1-20 Side-Effect Boundary

Development runs, Validation selected runs, Validation comparator runs,
Validation Benchmark runs, Provider calls, Backtest/Metric/Snapshot/governance
deltas, and production side effects are all zero. M1-20 writes only the ignored
local Protocol and Seal research artifacts plus repository code, tests, and
documentation; it creates no Validation execution authorization.
