# QuantOS Codex Engineering Rules

## 1. Core Principle

QuantOS is a safety-first quantitative trading platform.

Correctness, reproducibility, auditability, risk isolation and testability take priority over development speed.

## 2. Architecture Boundaries

Strategy code MUST NOT:

- directly call broker APIs
- directly submit live orders
- bypass RiskEngine
- directly modify positions
- directly modify account balances
- directly access production database tables
- contain broker credentials
- contain data-provider credentials

All orders MUST follow:

Strategy → Signal → Portfolio → OrderIntent → RiskEngine → ExecutionEngine → BrokerAdapter.

## 3. Strategy Isolation

Strategies must use QuantOS abstractions.

Strategies may generate:

- signals
- target positions
- order intentions

Strategies may not execute broker operations directly.

The same strategy implementation must be usable for:

- backtesting
- paper trading
- live trading

without changing strategy logic.

## 4. Live Trading Protection

Experimental strategies MUST NOT be permitted to use live broker adapters.

Only strategy versions with APPROVED status may eventually become eligible for live execution.

Codex must never automatically approve a strategy.

Human approval is mandatory.

## 5. Risk Protection

RiskEngine may never be bypassed.

Every OrderIntent must generate a RiskDecision:

- PASS
- MODIFY
- REJECT

All decisions must be persisted.

## 6. Kill Switch

QuantOS must support three independent safety actions:

- STOP_NEW_ORDERS
- CANCEL_OPEN_ORDERS
- CLOSE_POSITIONS

Do not assume these operations are equivalent.

## 7. Backtesting Integrity

Never use future information.

Avoid:

- look-ahead bias
- survivorship bias
- data leakage
- accidental forward filling
- use of future constituent information

Backtest assumptions must explicitly model:

- transaction costs
- slippage
- trading calendar
- order execution
- unavailable securities
- liquidity constraints where appropriate

## 8. Strategy Versioning

Strategy behavior must be immutable once a version is approved.

Any behavioral change requires a new strategy version.

Persist:

- strategy version
- Git commit
- configuration hash
- data version
- backtest parameters

for reproducibility.

## 9. Testing

New core functionality requires automated tests.

Required test categories:

- unit tests
- integration tests
- backtest regression tests
- risk tests

Changes must not be considered complete while tests fail.

## 10. Security

Never commit:

- broker credentials
- API keys
- database passwords
- signing keys
- secrets

Use environment variables or an approved secret-management mechanism.

`.env` must remain ignored by Git.

Provide `.env.example` without real secrets.

## 11. Auditability

Important events must have auditable records.

At minimum persist:

- signals
- risk decisions
- order submissions
- broker responses
- fills
- cancellations
- position changes
- strategy state transitions
- system errors

## 12. Development Discipline

Prefer small, reviewable changes.

Before implementing a major architectural change:

1. inspect existing architecture
2. explain the proposed change
3. identify affected modules
4. add/update tests
5. implement
6. run tests
7. summarize the result

Do not silently restructure core architecture.

## 13. Scope Control

Do not introduce:

- Kubernetes
- Kafka
- microservice decomposition
- distributed computing infrastructure
- high-frequency trading infrastructure

unless explicitly requested.

QuantOS v0.1 should remain a modular monolith.

## 14. Financial Safety

Backtest performance must never be described as guaranteed future performance.

Do not optimize a strategy solely to maximize historical return.

Always preserve out-of-sample testing capability.

## 15. Definition of Done

A feature is complete only when:

- implementation exists
- tests pass
- errors are handled
- logging exists
- configuration is documented
- no architecture rule above is violated

## 16. Market Data Boundaries

Strategy code must never call vendor market-data SDKs directly.

External market data must be normalized through QuantOS DataProvider and Adapter boundaries.

Missing market data must not be silently forward-filled.

Trading calendars must not be guessed from weekdays.

## 17. Historical Data Safety

Historical market data must not be silently overwritten.

Conflicting Bars with the same identity must fail safe.

Standardized Parquet data must pass quality validation before persistence.

Strategy code must not access Parquet paths or DuckDB directly.

The first local DataHub is single-writer and must not claim multi-process write
safety without an explicit future design.

## 18. Market Data Ingestion Safety

Raw vendor data must never be written directly to standardized storage.

Ingestion must pass normalization and quality gates before commit.

Failed ingestion must not leave partially committed standardized data.

Raw provider responses must not be logged wholesale.

## 19. Reference Data Safety

PostgreSQL `instruments` is the authoritative Instrument Master. Do not create
another writable Instrument source without an explicit synchronization design.

Trading calendars must contain explicit timezone-aware sessions and an
independent trading date. Never infer trading dates from weekdays or UTC dates.

Reference writes must pass strict quality validation and commit the manifest
last. Duplicate identities, UUID rebinding, conflicting facts, and overlapping
sessions must fail closed without silently changing stored facts.

## 20. Corporate Action and Adjustment Safety

PostgreSQL `instruments` remains the authoritative Instrument identity. Corporate
Action and Adjustment Factor ingestion must verify UUID plus symbol/exchange
through `InstrumentReferenceService` before writing Reference Parquet.

Stored Adjustment Factors are direction-specific cumulative facts. All adjusted
prices must use exactly `adjusted_price = raw_price * factor`.

Never derive BACKWARD from FORWARD (or the reverse) by taking a reciprocal.
Never default a missing factor to one. For an adjusted request, a missing
calendar session or factor must fail closed.

Resolve a Bar's trading date only from an explicit Trading Session satisfying
`open_time <= timestamp < close_time`; never use `bar.timestamp.date()` as a
trading-date substitute. A future-effective factor must never affect an earlier
Bar.

Adjustment must create new immutable Bars, adjust OHLC only, preserve volume,
retain Decimal precision without tick-size rounding, and never write adjusted
Bars into the standard raw `LocalBarStore`. Strategy and Backtest code must use
the declared `DataProvider` adjustment contract rather than reading Reference
stores directly.

## 21. Dataset Snapshot Safety

Backtests must use an explicit immutable Dataset Snapshot and must never
silently read the latest mutable DataHub state. Snapshots must pin stable
content hashes and reference immutable Bar, Calendar, Corporate Action, and
Adjustment Factor files without falling back to current manifests.

Historical files referenced by any Dataset Snapshot must not be overwritten or
deleted. Instrument facts used by research must be frozen with the Snapshot;
PostgreSQL remains the current authoritative Instrument Master, and the frozen
JSON is a historical research input only.

## 22. Backtest Runtime Safety

Backtests must use `SnapshotDataProvider` only. Current mutable DataHub providers
must never be substituted or used as a fallback.

Backtest market time must come from `BacktestClock`, never wall-clock time.
Strategy code must not access future market data or receive a DataProvider,
filesystem path, database session, or cache client through its runtime context.

Backtest OrderIntents must pass `BacktestRiskGate` before simulated execution.
Strategies must never create Orders or Trades directly and must not receive the
mutable accounting, risk, or execution components through their Context.

Every result must be reproducible from an explicit StrategyVersion, immutable
DatasetSnapshot, and canonical BacktestConfig. Archived, draft, or otherwise
incomplete strategy versions must not start new backtests.

## 23. Backtest Execution and Accounting Safety

An intent created after observing Bar T must not fill on Bar T. Simulated fills
may use only the first subsequently observed eligible Bar for the same symbol,
exchange, and timeframe.

Portfolio state may change only through simulated Trades. Backtest financial
state and calculations must use Decimal and must never use float.

Backtests are long-only, cash-only, unlevered, and single-base-currency, with no
short selling or partial fills. M1-03 costs must come only from explicit
ExecutionCostConfig assumptions. Simulations must never be represented as
production execution or connected to a Broker.

## 24. Backtest Performance and Persistence Safety

Backtest performance metrics must be derived only from deterministic persisted
run facts. Execution result identity and analytics identity must remain
separate, and metrics must never be represented as guaranteed future
performance.

Backtest artifacts must be immutable and integrity-checked. Simulated Orders
and Trades must never be written into production trading fact tables. Failed
persistence must not leave orphaned Backtest artifacts or partial database
metadata.

## 25. Point-in-Time History Safety

Strategy historical data access must be point-in-time and mediated by
BacktestHistory. Strategy code must never query SnapshotDataProvider directly.
At market time T, strategy code must not access Bars with timestamps greater
than T.

Bars sharing the same backtest timestamp are simultaneously visible under
bar-close batch semantics. Warmup data may populate history only and must not
generate callbacks, orders, trades, portfolio changes, or performance
observations. Indicators must use only visible HistoryBuffer data. Insufficient
indicator history must be explicit and must not silently shorten the window.

## 26. Strategy Runtime Safety

Strategy runtime code must be registered explicitly. Do not use `eval`, `exec`,
arbitrary dynamic imports, entry-point discovery, or plugin-directory scanning.
The registry contains trusted application code and is not a Python sandbox.

Runtime parameters must be fully declared, strictly typed, validated, and
reproducibly canonicalized. Missing, extra, invalid, or credential-like
parameters must fail closed. Do not accept passwords, tokens, secrets, API keys,
private keys, or authorization values as strategy parameters.

Governed backtests must resolve StrategyVersion and StrategySpecification through
the StrategyRuntimeFactory. Every run must receive a fresh strategy instance;
mutable strategy state must never be shared across runs. Runtime version and the
canonical runtime-parameter hash are part of backtest input identity.

Strategy runtime code must not use uncontrolled global randomness. Any future
random behavior must use an explicit seed included in reproducible run inputs.

## 27. Strategy Research Safety

Every research strategy must be evaluated against an explicit benchmark under
the same immutable DatasetSnapshot and BacktestConfig. Benchmark calculations
must use the normal BacktestEngine, risk, execution, and accounting path rather
than shortcut return formulas.

Research strategies must use governed runtime registration and fully typed
StrategySpecification parameters. Research results must be reported together
with benchmark results and material simulation limitations, and must never
automatically approve or otherwise promote a Strategy governance status.

Do not introduce parameter optimization or repeated search over the same dataset
without an explicitly authorized anti-overfitting design. Research conclusions
must remain human interpretations of auditable facts, not automated investment
claims or promises.

## 28. Research Validation Safety

Strategy research datasets must be split chronologically; random shuffling of
time-series observations is prohibited.

Development, validation, and out-of-sample evaluation ranges must not overlap.

Strategy runtime version and parameters must remain fixed across all splits of
one validation experiment.

Out-of-sample results must not be used for automatic parameter tuning or strategy
approval.

Split backtests must start from independent portfolio/runtime state; only
historical market data may be used for warmup.

Research split snapshots must be derived from the immutable base DatasetSnapshot
and must never fall back to the current DataHub.

If a strategy is changed after reviewing validation or out-of-sample results,
the revised strategy requires a new governed version and a new research
experiment.

## 29. Transaction Cost Research Safety

Research backtests must use explicit transaction-cost and slippage assumptions;
zero-cost results must be identified as frictionless simulations.

Transaction costs and slippage are behavioral backtest inputs and must be
included in reproducible input identity.

Slippage must always move simulated execution prices against the trading side.

Simulated transaction costs must be applied through execution/accounting and
must not be subtracted again during analytics.

Benchmark and research strategy runs must use identical cost assumptions within
every fair comparison.

Cost stress scenarios must be predeclared and must not be searched or selected
based on performance.

Poor cost-stress results must not trigger automatic parameter retuning or
strategy approval/rejection.

## 30. Walk-Forward Temporal Research Safety

Walk-forward temporal robustness experiments must keep the same governed
StrategyVersion, runtime version, parameter hash, benchmark version, and cost
assumptions across every window.

Walk-forward evaluation windows must be chronological, non-overlapping, and
immutable once the plan is created.

Historical context may overlap prior evaluation windows only as market-data
warmup; portfolio, order, runtime state, metrics, and research decisions must
never carry across windows.

Walk-forward experiments must not optimize or retune strategy parameters
between windows.

Negative and underperforming windows must be retained and reported; selective
omission of unfavorable windows is prohibited.

Walk-forward results must not be converted into automatic strategy approval,
ranking, or robustness scores.

Changing strategy parameters or window boundaries after reviewing results
requires a new governed research experiment.

## 31. Parameter Sensitivity Research Safety

Parameter sensitivity studies must use a small predeclared neighborhood and
must not search for or select a best-performing parameter.

Only one strategy parameter may vary in an M1-05 sensitivity experiment. All
other strategy specification, runtime, code, dataset, window, benchmark, and
cost assumptions must remain fixed.

Each perturbed parameter value must correspond to its own governed
StrategyVersion and StrategySpecification. Parameter changes must not be
injected into an existing immutable version.

Sensitivity experiments must report LOWER, BASELINE, and UPPER perturbations in
fixed semantic order and must not rank or recommend them. Unfavorable
neighboring parameter results must be retained and reported.

Adding or changing perturbation values after reviewing results requires a new
immutable sensitivity plan and a new governed research experiment.

Parameter sensitivity results must not trigger automatic strategy retuning,
approval, rejection, or baseline replacement.

## 32. Real-Market Research Data Safety
External market data providers must be isolated behind explicit read-only
adapters; strategy and backtest code must never access provider SDKs directly.

Real-market research imports must use frozen, explicit InstrumentKey mappings
and must never infer exchange identity from symbol strings. Provider timestamps,
price units, and volume units must be normalized explicitly before Domain models
are created.

External historical data must pass existing normalization, quality, Instrument
Master validation, atomic ingestion, and immutable Snapshot boundaries before
research use. Provider-adjusted prices must never be mislabeled as raw data or
adjusted again by QuantOS.

Real-market research instruments must be predeclared. Selecting instruments
based on observed backtest performance is prohibited. Real-market backtest
metrics are research evidence only and must not be represented as Strategy
approval or expected future return.

## 33. Live Real-Market Verification Safety
Live external-provider verification must never expose provider credentials in
logs, URLs, exceptions, artifacts, reports, or Git.

Persistent real-market data may only be written through the formal import,
quality, reference-validation, and atomic-ingestion pipeline after successful
live schema verification. Provider metadata may be used for consistency checks
but must not override Instrument Master or Trading Calendar authority.

Real-market DatasetSnapshots must remain usable without network access after
creation. Extending or correcting a real Snapshot scope requires a new immutable
Snapshot rather than mutation.

A first real-market smoke backtest is a data-pipeline verification artifact, not
evidence that a Strategy is profitable or approved. Instruments, date ranges,
Strategy parameters, initial cash, and cost assumptions must be fixed before
observing smoke results.

## 34. Multi-Provider Historical Research Data Safety

QuantOS may support multiple read-only historical market-data providers, but
provider-specific code must remain isolated behind adapters and common domain
contracts.

Tiingo adjusted price fields must never be stored as raw/NONE Bars; raw OHLCV
and corporate-action facts must remain separate components.

Multi-year U.S. equity/ETF datasets must use explicit exchange calendars
including holidays, DST-aware closes, and published early closes.

Dividend and split facts must be preserved even when current portfolio
accounting cannot yet model their economic effects.

A multi-year raw dataset containing unsupported dividends or splits may be
archived in an immutable snapshot but must be blocked from economically complete
long-horizon strategy evaluation.

Provider selection, instrument, historical range, and research parameters must
not be changed after observing strategy performance.

Real-market provider data and credentials must never be committed to Git or
treated as redistribution-authorized data.

## 35. Corporate-Action Portfolio Accounting Safety

Long-horizon raw/NONE equity backtests must explicitly process authoritative frozen corporate-action facts; corporate actions must never be inferred from price gaps.

Cash dividends must enter portfolio cash on their effective/ex-date based on the position held at the start of that date and must not be represented as trade realized PnL.

Split and reverse-split accounting must transform position quantity and average cost while preserving total cost basis; raw market Bars must not be rewritten.

Corporate actions must be applied exactly once and only when the BacktestClock reaches their effective date; future action facts must not be exposed to strategies.

A split affecting an instrument with pending executable orders must fail closed until explicit order-adjustment semantics are implemented.

Explicit corporate-action accounting in M1-09 is valid only for raw/NONE snapshots; adjusted datasets must not also receive the same economic action effects.

Missing or unsupported corporate-action components must block economically complete long-horizon research rather than being treated as no-action data.

## 36. Real-Market Warmup Context Safety

A real-market evaluation that requires pre-start history must resolve that history from the same immutable Base DatasetSnapshot; it must never use evaluation Bars as substitute warmup.

Extending a frozen real-market scope requires a new immutable Snapshot. Existing Snapshots and their referenced component files must remain unchanged.

Warmup context may populate point-in-time History only. It must not generate strategy callbacks, signals, orders, trades, portfolio changes, corporate-action cash flows, equity points, or metrics.

Adding pre-evaluation context to satisfy a previously declared history requirement must not change fixed evaluation boundaries, strategy parameters, instrument, costs, execution semantics, or corporate-action accounting.

If no strategy or performance result was observed before the context repair, the future OOS interval remains unobserved; the repair itself must not be represented as OOS evaluation.


## 37. First Real-Market OOS Research Safety

Chronological real-market research must lock the Base DatasetSnapshot, exact split boundaries, governed StrategyVersion and BenchmarkVersion provenance, runtime parameter hashes, execution settings, cost model, and corporate-action accounting before the first measured run.

Execution order is Benchmark then Strategy within DEVELOPMENT, VALIDATION, and OUT_OF_SAMPLE, with OOS strictly last. DEV or Validation results must never trigger parameter, rule, range, Benchmark, cost, or accounting changes inside the same plan.

Every split must start with fresh strategy, portfolio, order, history, and execution state. Warmup may populate point-in-time history only and must never create callbacks, economic effects, or measured metrics.

OOS execution requires a fail-closed immutable seal that revalidates the Base, plan, child Snapshots, runtime provenance, costs, accounting, and execution identities after Validation and immediately before OOS.

The first successful OOS evaluation must create a durable observation record. Once an interval has been observed, future research influenced by that result must not describe the interval as strict unseen OOS.

Two-round determinism requires distinct Run IDs but identical corresponding input, result, metrics, comparison, child Snapshot, and experiment-result hashes. Unfavorable evidence must remain present and must not cause alternate-parameter reruns.

Official frozen-Snapshot research is offline. Provider calls and Provider credentials are prohibited; database credentials may exist only in runtime configuration and must never enter output, files, artifacts, logs, or Git.

Research Backtest persistence is allowed, but production signal, intent, risk, order, trade, position, and portfolio facts must remain unchanged. Results must not create rankings, scores, governance approval, recommendations, or live eligibility.

## 38. Portfolio Target-Allocation Safety

Portfolio-level return research must distinguish fixed-quantity execution from target-allocation execution; historical fixed-quantity results must not be silently reinterpreted as fully invested portfolio performance.

TARGET_PERCENT intents must be sized only at the eligible execution Bar using then-current portfolio state, execution price, slippage, commission, and lot-size constraints; future fill prices must never be available to the strategy.

Target allocation must remain long-only and cash-only in M1-11; leverage, margin, shorting, and borrowing are prohibited.

Existing quantity-based strategy and benchmark runtime semantics must remain immutable; fully invested benchmark and target-percent strategy behavior require new runtime identities.

A target of 100% does not authorize negative cash; sizing must round down to affordable legal quantity after execution costs.

Dividend cash must not trigger automatic reinvestment or rebalance unless a future strategy explicitly requests it.

2024 is already observed historical evidence and must not be reused as strictly unseen OOS after M1-10.

M1-11 must not fetch or inspect 2025 strategy performance so that a future untouched holdout can be preserved.

## 39. Strict Holdout Pre-Registration Safety

A strict unseen holdout must be pre-registered before its market prices or strategy results are fetched or evaluated.

Once an interval is marked EVALUATED, it must never again be represented as strictly unseen.

Reserved holdout ranges must not be evaluated through ordinary research paths before the bound protocol execution stage.

Strategy runtime, parameters, benchmark, costs, execution, position sizing, corporate-action accounting, metrics, and evaluation boundaries must be frozen before holdout acquisition.

Dataset acquisition and qualification must remain separate from strategy evaluation.

Fetching holdout market data changes state from NOT_FETCHED to FETCHED_NOT_EVALUATED; it must not itself run any strategy.

Any behavioral code change after protocol freeze must trigger protocol integrity review before holdout execution.

M1-12 must not fetch, inspect, summarize, or infer 2025 SPY market performance.




## 40. Strict Holdout Dataset Acquisition Safety

Holdout dataset acquisition must never invoke Strategy, Benchmark, Backtest, or performance analytics.

A successfully acquired and qualified strict holdout transitions only from NOT_FETCHED to FETCHED_NOT_EVALUATED.

Holdout market prices may be parsed for schema and integrity checks but must not be summarized into performance statistics before formal evaluation.

Dataset eligibility must depend only on coverage, reference data, corporate-action support, integrity, reproducibility, warmup sufficiency, and frozen protocol compatibility.

The frozen pre-registration protocol hash must not change when a future dataset Snapshot is bound to it.

Ordinary research paths must remain blocked while a holdout is FETCHED_NOT_EVALUATED.

Provider or date-range substitution after holdout acquisition failure is prohibited unless the protocol is formally invalidated and reviewed.

Behavioral Strategy/Backtest/Sizing/Execution/Accounting/Analytics code must not change during the dataset-acquisition milestone.

## 41. Strict Holdout Formal Execution Safety

- A strict holdout must be executed only through an authorization bound to the exact frozen Protocol and Bound Dataset; ordinary research bypasses are prohibited.

- No holdout performance value may be exposed between Benchmark completion and Strategy completion during the first formal sealed execution.

- The holdout transitions to EVALUATED only after the complete pre-registered Benchmark, Strategy, Metrics, and Comparison workflow succeeds.

- If evaluation begins and later fails, the interval must not revert to NOT_FETCHED or FETCHED_NOT_EVALUATED as though it remained untouched.

- Deterministic replay after first evaluation is reproducibility validation, not a second unseen holdout experiment.

- Holdout execution must not modify frozen Strategy, Benchmark, Sizing, Cost, Execution, Accounting, Analytics, or dataset semantics.

- A holdout result, favorable or unfavorable, must not automatically alter Strategy governance or trading eligibility.

- After formal 2025 evaluation, no alternative parameter, cost, sizing, benchmark, or date-range run may be presented as the original strict holdout.

## 42. Post-Holdout Attribution Safety

- Post-holdout attribution must use only the already-observed formal holdout facts and must not create alternate strategy runs on the same holdout.

- Execution-cost attribution must distinguish accounting decomposition from a counterfactual zero-cost backtest.

- Exposure, cash drag, turnover, dividend capture, and signal-transition analysis may explain observed results but must not be used to relabel 2025 as unseen.

- Any parameter or strategy change motivated by the 2025 holdout must be tested only on a future independent research dataset, never revalidated as strict unseen on 2025.

- Post-mortem analysis must report unfavorable and favorable attribution facts symmetrically and must not cherry-pick periods.

- M1-15 must not create new Backtest Runs, Metrics, StrategyVersions, BenchmarkVersions, or Observation records.

## 43. Post-Holdout Hypothesis Safety

- New hypotheses motivated by an evaluated holdout must not be validated on that same holdout.

- Post-holdout strategy development must separate hypothesis generation from execution.

- Future experiments should vary one principal behavioral mechanism at a time.

- Reduced turnover or cost is a mechanism outcome, not automatic evidence of superior returns.

- A future strict holdout must remain untouched until its own protocol is preregistered.

- 2026 market data must not be fetched or inspected during M1-16.

## 44. Historical Provider Revision Safety

- Historical provider data may be revised; a changed provider response must never overwrite an immutable previously observed fact.
- Provider observations, revision conflicts, and reviewed canonical fact versions are distinct concepts.
- A new provider value must not automatically win merely because it is newer.
- Historical revisions require explicit review provenance and, when accepted, a new canonical version rather than mutation of the old version.
- Existing Snapshots must continue to bind the exact historical corporate-action versions they originally used.
- New Snapshots may bind a reviewed newer canonical version only explicitly.
- Unresolved corporate-action revisions must block economic research qualification.
- Issuer or similarly authoritative first-party evidence should be preferred when resolving historical fund distribution conflicts.


## 45. Independent Research Dataset Foundation Safety

- Independent hypothesis-research datasets must be acquired and qualified before any new post-holdout hypothesis is executed.
- Development and Validation evaluation boundaries must remain distinct from technical warmup context.
- Multi-instrument research universes must be predeclared as a complete set and must not be filtered based on observed performance.
- Dataset qualification must use per-instrument, per-year coverage rather than only aggregate record counts.
- Corporate-action components must be authoritative for every instrument, including explicit empty components.
- 2027 must remain untouched during independent Development/Validation dataset acquisition.
- Dataset acquisition must not invoke Strategy, Benchmark, Backtest, Metrics, or create new strategy governance versions.
- Historical data contamination must be recorded truthfully and must never be relabeled as unseen.

## 46. Hypothesis Development Protocol Safety

- A post-holdout hypothesis must have an immutable Development protocol before any Development strategy execution.
- Signal-persistence research may vary only the preregistered confirmation mechanism; SMA period, target allocation, costs, execution, accounting and benchmark remain fixed.
- Validation data must remain inaccessible during Development experimentation.
- Candidate sets must be frozen before Development results are observed and must not be expanded afterward.
- Candidate selection for Validation must prioritize the preregistered mechanism criteria rather than highest observed return.
- Multi-instrument Development results must be reported per instrument and may not select a candidate based on one favored symbol.
- A smaller behavioral change should be preferred when multiple candidates satisfy the same preregistered mechanism objective.
- 2027 remains protected and untouched.

## 47. Hypothesis Development Execution Safety

- Development execution must bind the exact frozen Protocol, Foundation, Snapshot, StrategyVersion, candidate set, costs, execution, sizing, and corporate-action identities.
- Each instrument and candidate must use independent capital; cross-instrument portfolio sharing is prohibited unless separately preregistered.
- Candidate mechanism comparisons must use the same-instrument candidate-1 baseline and the preregistered non-increase rules.
- Return, Sharpe, CAGR, drawdown, or benchmark outperformance must not override the mechanism-based candidate decision.
- Deterministic replay is reproducibility evidence and must not be described as a second logical observation.
- Once Development results are opened, the interval must remain recorded as observed for that hypothesis.
- Validation strategy Bars must remain inaccessible until a separate Validation protocol is frozen.
- A Development-selected candidate remains `TESTING`; selection does not approve trading or grant live eligibility.
- Provider calls, Snapshot mutation, production facts, and access to 2027 are prohibited during offline Development execution.

## 48. Hypothesis Validation Protocol Safety

- A Development-selected candidate must have an immutable Validation protocol before Validation market data is consumed by a strategy.
- Validation is confirmation, not a second parameter-selection stage.
- Only the Development-selected candidate may enter Validation.
- A preregistered baseline comparator may be executed solely for mechanism comparison and must never reopen candidate selection.
- A rejected Development candidate must not be used as a Validation rescue candidate.
- Validation economic performance must not override the preregistered mechanism criterion.
- Validation access requires exact protocol, seal, and Snapshot identities; generic bypass flags are prohibited.
- Validation results do not automatically approve a strategy or authorize 2027 access.

## 49. Hypothesis Validation Execution Safety

- Validation execution requires an immutable execution authorization bound to the exact protocol, seal, snapshot, candidate, comparator and universe.
- Validation execution permanently consumes the reserved Validation observation state for that hypothesis.
- A fixed baseline comparator is mechanism evidence only and must never reopen candidate selection.
- Replays must not create a second logical Validation observation.
- Candidate 3 remains unauthorized even if the selected candidate fails Validation.
- Economic performance and benchmark comparison cannot override the preregistered Validation mechanism decision.
- Development and Validation must never be combined post hoc to select a new best parameter.
- Validation confirmation does not authorize strategy approval, production use or 2027 access.

## 50. Evidence Synthesis and Strict-Holdout Readiness Safety

- Development and Validation evidence must be synthesized from frozen artifacts, never by recombining their market data for post-hoc optimization.
- Mechanism replication and economic attractiveness are separate judgments.
- A replicated mechanism does not automatically justify consuming a future strict holdout.
- Strict-holdout readiness must consider transaction costs, benchmark gap, cross-instrument consistency and remaining degrees of freedom.
- Once Development and Validation have been observed, Candidate 2 must not be tuned further under the same hypothesis.
- A DEFER decision must not be used as permission for hidden parameter optimization.
- 2027 must remain untouched during evidence synthesis.
- Strict-holdout readiness is not Strategy Approval, PAPER authorization or LIVE authorization.

## 51. Hypothesis Closure and Holding Constraint Readiness Safety

- A deferred strict-holdout decision must close further tuning of the evaluated candidate under the same hypothesis.
- A replicated mechanism with mixed economics may be archived without consuming a future strict holdout.
- New post-holdout hypotheses must remain mechanistically independent unless a combination hypothesis is explicitly preregistered.
- Holding Constraint research may alter only exit eligibility through a preregistered minimum holding mechanism.
- Holding Constraint must not silently inherit Signal Persistence behavior.
- Market datasets previously observed under another hypothesis must be labeled as cross-hypothesis observed rather than globally unseen.
- Cross-hypothesis dataset reuse is allowed only for preregistered Development research with explicit contamination disclosure.
- 2027 remains globally untouched and protected.

## 52. Holding Constraint Development Protocol Safety

- Holding Constraint must remain independent from Signal Persistence unless a future combination hypothesis is explicitly preregistered.
- The only variable allowed in Holding Constraint Development is minimum_holding_bars.
- Holding counters begin only after a filled entry and count formal post-entry evaluation bars.
- Warmup and entry-execution bars do not count toward minimum holding.
- Suppressed exits are discarded, not queued for later execution.
- Holding Constraint Development candidates are frozen to the preregistered bounded set before real-market execution.
- Cross-hypothesis observed datasets must not be described as globally unseen.
- Future 2027 protection means no premature future-data request or observation; it does not imply that 2027 data presently exists.

## 53. Holding Constraint Development Execution Safety

- Holding Constraint Development selection must use only the preregistered mechanism criteria against Candidate 0.
- Raw SMA regime transitions must remain invariant across Holding Constraint candidates on the same data.
- Average holding duration decreasing under a positive minimum holding constraint is an implementation anomaly.
- Suppressed exit count is mechanism evidence, not a standalone success criterion.
- Development return or Sharpe must never override Holding Constraint mechanism selection.
- Candidate expansion after Development observation is prohibited.
- Signal Persistence must not be introduced as a rescue mechanism.
- Development replay must not create a second logical research observation.

## 54. Holding Constraint Validation Protocol Safety

- Holding Constraint Validation must be preregistered and sealed before any hypothesis-specific Validation strategy data is consumed.
- Only the Development-selected minimum_holding_bars=2 candidate may enter Validation.
- minimum_holding_bars=0 is a fixed comparator, not a reopened candidate.
- Candidate 3 must not be used as a rescue candidate.
- Raw SMA regime transitions must remain invariant between comparator and selected Holding Constraint runs.
- Validation average holding duration decreasing relative to baseline is an implementation anomaly.
- Economic performance cannot override the preregistered Holding Constraint Validation mechanism decision.
- Holding Constraint Validation must not introduce Signal Persistence or any unregistered combination mechanism.

## 55. Holding Constraint Validation Execution Safety

- Holding Constraint Validation execution requires immutable authorization bound to the exact protocol, seal, snapshot, candidate, comparator and universe.
- The Validation observation becomes permanently consumed for Holding Constraint once formal strategy evaluation begins.
- Candidate 3 remains unauthorized even if Candidate 2 fails Validation.
- Raw SMA regime transitions must remain invariant between the comparator and selected Validation runs.
- An average holding decrease under Candidate 2 blocks normal Validation interpretation as an implementation anomaly.
- Economic performance and Benchmark comparison cannot override the preregistered mechanism decision.
- Signal Persistence or any combination mechanism must not be introduced during Holding Constraint Validation.
- Replay must not create a second logical Validation observation.

## 56. Holding Constraint Evidence Synthesis Safety

- Holding Constraint Development and Validation evidence must be synthesized from frozen artifacts only.
- Mechanism replication and economic attractiveness are separate judgments.
- A replicated Holding Constraint mechanism does not automatically justify consuming a future strict holdout.
- Candidate 2 must not be tuned further after both Development and Validation have been observed.
- Holding Constraint and Signal Persistence must not be combined post hoc without a new preregistered hypothesis.
- Cross-hypothesis observed datasets must remain explicitly labeled as observed.
- Future 2027 protection means preserving a future potentially clean evaluation period, not attempting to obtain nonexistent future market data.
- Future-holdout readiness does not imply Strategy Approval, PAPER or LIVE authorization.

## 57. Holding Constraint Closure and Exposure Control Readiness Safety

- A future-holdout DEFER decision freezes the evaluated Holding Constraint candidate under the same hypothesis.
- A replicated mechanism with mixed economics may be formally closed without consuming a future strict holdout.
- Hypothesis 3 must be loaded from the authoritative Research Hypothesis Ledger; missing mechanism details must not be invented.
- Exposure Control must remain independent from Signal Persistence and Holding Constraint unless a separate combination hypothesis is preregistered.
- Previously observed market datasets must be labeled as multi-hypothesis observed.
- Candidate parameters for a new hypothesis must be frozen before that hypothesis's real-market Development execution.
- Ambiguous hypothesis semantics must result in NOT_READY rather than silent assumption.
- Future 2027 protection means preserving future data, not attempting to access nonexistent future market observations.

## 58. Exposure Control Semantic Resolution Safety

- Exposure Control v1 changes only the fixed OFF-regime target exposure.
- ON-regime target remains 100%.
- Raw SMA5 regime semantics must remain unchanged.
- Exposure Control v1 must not use volatility, drawdown, PnL, or other dynamic inputs.
- Exposure Control must remain independent from Signal Persistence and Holding Constraint.
- The initial OFF regime uses the same frozen OFF-state target mapping; the mechanism is not path-dependent.
- M1-29 `NOT_READY` remains a historical fact and must be amended, never overwritten.
- Nonzero exposure candidates must be preregistered before real-market Development execution.

## 59. Exposure Control Development Protocol Safety

- Exposure Control Development changes only `off_state_target_percent`.
- Formal candidates are frozen before real-market Development.
- Raw SMA5 regime sequences must remain invariant across Exposure Control candidates.
- Exposure Control mechanism integrity and risk/opportunity-cost tradeoff support are separate judgments.
- Opportunity-cost support requires candidate total return not below the frozen baseline on that instrument.
- Risk preservation requires both volatility and max drawdown no worse than the fully invested benchmark under the preregistered definitions.
- If multiple candidates pass, the smaller OFF-state exposure change must be preferred.
- Return ranking, Sharpe, or CAGR must not override the preregistered candidate selection rule.
- Exposure Control must not inherit Signal Persistence or Holding Constraint.
- Future 2027 remains protected and untouched.

## 60. Exposure Control Development Execution Safety

- Exposure Control Development execution must use exactly the preregistered `{0, 0.25, 0.50}` set.
- Candidate selection is based on the frozen opportunity-cost and risk-preservation tradeoff, not return ranking.
- Candidate risk preservation requires both volatility and max drawdown boundaries relative to the fully invested benchmark.
- Raw SMA regime and ON/OFF bar sequences must be invariant across candidates.
- Exposure-mapping monotonicity violations are implementation anomalies.
- Turnover, cost, Sharpe, CAGR and dividends are descriptive and must not become post-hoc selection conditions.
- If both nonzero candidates pass, 0.25 must be selected.
- Candidate expansion after Development observation is prohibited.
- Exposure Control Development replay must not create a second logical observation.
- The authorized PortfolioAccounting precision fix is a pre-execution defect correction that preserves Accounting v1 semantics.
- The M1-32 provenance correction must remain append-only and linked to the untouched original Evaluation hash.
- A provenance correction must not repeat formal runs, rewrite persisted research rows or create another logical observation.

## 61. Exposure Control Closure and Turnover Control Readiness Safety

- Exposure Control Development selected NONE; no Exposure Control candidate is authorized for Validation.
- Failed Development tradeoff criteria must not be relaxed after observing results.
- Exposure Control candidates must not be expanded or rescued post hoc.
- A new hypothesis must be loaded from the authoritative Research Hypothesis Ledger before semantic design.
- Hypothesis 4 must not be inferred from its name or from observed turnover/cost results.
- Previously observed Development data must now be labeled as observed by Hypotheses 1, 2 and 3.
- Ambiguous new-hypothesis semantics must result in NOT_READY.
- Future 2027 remains protected and must not be accessed.

## 62. Turnover Control Semantic Resolution Safety

- Turnover Control v1 is a symmetric SMA5 hysteresis mechanism.
- The only control variable is turnover_hysteresis_band_bps.
- Turnover Control changes raw regime transition eligibility, not position sizing or execution.
- OFF→ON requires price strictly above the upper hysteresis threshold.
- ON→OFF occurs at or below the lower hysteresis threshold.
- A zero-width hysteresis band must exactly reproduce the original SMA5 baseline regime sequence.
- Turnover Control may depend on previous regime state but must not use counters, cooldowns, holding age, cost estimates or portfolio state.
- Turnover Control must remain independent from Signal Persistence, Holding Constraint and Exposure Control.
- M1-33 NOT_READY remains historical and must be amended, never overwritten.
- Nonzero hysteresis candidates must be preregistered before real Development.

## 63. Turnover Control Development Protocol Safety

- Turnover Control Development changes only turnover_hysteresis_band_bps.
- Formal candidates are exactly 0, 25 and 50 bps.
- Zero-band runtime must reproduce the baseline raw regime sequence exactly.
- Turnover Control may use previous regime state only; no counters, cooldown, cost state or portfolio state.
- Ledger support requires both strict turnover reduction and strict execution-cost reduction.
- Economic return, CAGR, Sharpe and drawdown must not become post-hoc claim criteria.
- If both nonzero candidates pass, 25 bps must be selected.
- Lower turnover or cost ranking must not override the smaller-change rule.
- Candidate expansion after Development observation is prohibited.
- Future 2027 remains protected.

## 64. Turnover Control Development Execution Safety

- M1-36 executes only the frozen M1-35 Turnover Control Development Protocol.
- Candidate 0 is the sole formal comparator for 25 and 50 bps.
- Turnover and execution cost must both be strictly lower than Candidate 0.
- Equality on either criterion is failure.
- Benchmark performance cannot affect the H4 claim.
- Economic performance cannot override claim or selection.
- If both candidates pass, 25 bps must be selected.
- A mechanism implementation anomaly must block normal selection rather than be recorded as NONE.
- Replay must not create a second logical observation.
- Development results must not be used to add new candidates.
- Turnover Control Validation remains unauthorized until a separate protocol freeze.
- Future 2027 must remain unobserved.

## 65. Turnover Control Validation Protocol Safety

- Turnover Control Validation may use only Candidate 25 and Candidate 0.
- Candidate 50 is not authorized for Validation and cannot be used as a rescue candidate.
- Validation is hypothesis-specific because the 2018–2021 dataset was already observed by earlier hypotheses.
- Validation must not be described as globally unseen or strict holdout.
- Candidate 25 must strictly lower both turnover and execution cost relative to Candidate 0.
- Equality on either criterion is failure.
- Benchmark and economic performance cannot affect the H4 Validation claim.
- At least 2 of 3 instruments are required for MECHANISM_CONFIRMED.
- Implementation anomalies block the Validation conclusion.
- Authorization must be issued before first H4 Validation performance observation.
- Replay does not consume another logical observation.
- Future 2027 remains protected.

## 66. Turnover Control Validation Execution Safety

- M1-38 may execute only the sealed M1-37 Turnover Control Validation Protocol.
- Validation authorization must be issued before the first H4 Validation performance observation.
- Authorization is single-use for the one formal Validation observation.
- Any result-affecting code change after authorization invalidates the authorization and blocks execution.
- Candidate 25 is the only nonzero Validation candidate.
- Candidate 50 must remain completely unobserved for H4 Validation and cannot be used as rescue.
- Candidate 25 must strictly lower both turnover and execution cost relative to Candidate 0.
- Equality on either criterion is Validation failure.
- At least 2 of 3 instruments are required for MECHANISM_CONFIRMED.
- Economic performance and Benchmark results cannot affect the H4 Validation outcome.
- Replay uses the existing observation and does not consume a second authorization.
- The 2018–2021 result is hypothesis-specific Validation, not a global strict holdout.
- Future 2027 remains protected.

## 67. Turnover Control Evidence Synthesis Safety

- H4 mechanism is replicated across Development and hypothesis-specific Validation.
- Mechanism confirmation must not be interpreted as Benchmark superiority or Strategy Approval.
- Candidate 25 is frozen after Development and Validation evidence synthesis.
- Candidate 50 cannot be rescued or authorized post hoc under H4.
- Future 2027 strict holdout remains deferred and protected.

## 68. Turnover Control Closure and Economic Carry Readiness Safety

- H4 is formally closed as replicated with future holdout deferred.
- Candidate 25 is frozen and Candidate 50 cannot be rescued.
- H5 identity and semantics must come from the authoritative Ledger.
- Ambiguous H5 semantics must result in NOT_READY.
- No H5 candidate may be selected before protocol freeze.
- Future 2027 remains protected.


## 69. Economic Carry Semantic Resolution Safety

- Economic Carry v1 uses exit-only continuity grace.
- Entry remains the baseline immediate entry.
- Economic Carry must not depend on position age.
- Runtime must be blind to dividends and all corporate-action dates and amounts.
- Dividend entitlement is measured only after the strategy path is frozen.
- H5 must never target ex-dates or optimize dividend income.
- Baseline grace 0 must reproduce the original SMA5 strategy.
- Positive grace candidates must be preregistered without dividend-event alignment.
- M1-40 NOT_READY remains immutable history.
- Future 2027 remains protected.


## 70. Economic Carry Development Protocol Safety

- H5 Development candidates are exactly grace 0, 1 and 2.
- Candidate values must never be derived from dividend-event alignment.
- Runtime remains blind to all Corporate Action facts.
- H5 primary criterion is strict increase in dividend entitlement event count.
- Dividend income and returns cannot override the mechanism criterion.
- If grace 1 and grace 2 both pass, grace 1 must be selected.
- H5 Development does not require new benchmark runs.
- Future 2027 remains protected.

## 71. Economic Carry Development Execution Safety

- M1-43 executes only the frozen M1-42 Economic Carry Development Protocol.
- Formal Development candidates are exactly grace 0, 1 and 2.
- Corporate Action facts may enter accounting only after the Strategy position path is frozen.
- A strict increase in dividend entitlement event count over Candidate 0 is the sole primary claim criterion.
- Equality with Candidate 0 is ordinary non-support; a count below Candidate 0 is an implementation or accounting anomaly.
- Formal Benchmark runs are not required and cannot affect the H5 claim.
- If grace 1 and grace 2 both pass, grace 1 must be selected.
- Post-result candidate expansion is prohibited.
- Replay verifies the existing observation and must not create a second logical observation.
- H5 Validation remains unauthorized until a separate immutable protocol is frozen.
- Future 2027 remains protected and unobserved.

## 72. Economic Carry Validation Protocol Safety

- Economic Carry Validation may use only grace 0 and grace 1.
- Grace 2 is not authorized for Validation and cannot be used as rescue.
- Validation is hypothesis-specific, not a strict or globally unseen holdout.
- Runtime must remain blind to all Corporate Action facts.
- Entitlement event count must strictly increase for Validation support.
- Equality is ordinary Validation non-support.
- Entitlement below the comparator is an accounting or mechanism anomaly.
- H5 Validation requires no new Benchmark runs.
- One-time authorization must precede the first Validation performance observation.
- Replay verifies the original observation and creates no second observation.
- Future 2027 remains protected and unobserved.

## 73. Failed Validation Recovery Safety

- Missing Evaluation does not prove missing observation.
- Consumed Authorization can never be reused.
- Failed formal attempts require explicit exposure audit.
- Result-bearing transient computation counts as exposure.
- Uncertain exposure is fail-closed.
- Replacement authorization is allowed only after proven no-result exposure.
- Scientific protocol cannot be altered during recovery.
- Future 2027 cannot be used to rescue an engineering failure.

## 74. Failed Validation Synthesis and Closure Safety

- A failed result-bearing Validation attempt cannot be converted into a clean retry.
- Missing persistent Evaluation does not restore dataset innocence.
- Failed Validation results must not be reconstructed or recovered.
- Development support without valid Validation is not mechanism replication.
- Future strict holdout cannot be consumed to repair an engineering failure.
- Closed H5 may only be revisited through a new preregistered research cycle.

## 75. M1 Research Program Closure Safety

- Independent mechanism validation does not validate their combination.
- Only replicated mechanisms are eligible by default for M2 assembly consideration.
- Development-only or invalidated evidence cannot be silently promoted.
- Future unseen data is a scarce research resource.
- 2027 remains untouched until a future preregistered strategy-level decision.
- M1 research completion is not Strategy Approval or production readiness.

## 76. M1 Completion and M2 Handoff Safety

- M1 research artifacts are frozen after M1 completion.
- M2 may consider only H1, H2, and H4 by default.
- H3 is excluded and H5 remains research-only.
- Independent mechanism validation does not validate assembled combinations.
- M2 must preregister combination semantics before evaluation.
- Broad combination grid search is prohibited.
- 2027 remains a protected, scarce future strategy-level holdout candidate.
- The 15% annualized-return target remains aspirational only.


## 77. M2 Strategy Assembly Architecture Safety

- M2 may use only H1, H2, and H4 by default.
- Architecture must be chosen without performance data.
- H4, H1, and H2 have distinct state ownership.
- H2 affects exits only.
- Confirmed exit requests blocked by H2 must be latched and cancellable.
- Mechanism combinations require explicit preregistration.
- Broad combination or parameter grid search is prohibited.
- 2027 remains untouched.

## 78. M2 Strategy Assembly Development Preregistration Safety

- M2 first formal configuration set is C0–C4 only.
- H4 is the first-round assembly anchor.
- H3 and H5 remain excluded.
- No parameter tuning or combination expansion is allowed after preregistration.
- State-machine integrity precedes economic performance.
- C4 cannot be rescued by return or Sharpe if interaction-invalid.
- Redundant-state warnings block automatic C4 selection.
- Validation data is identity-bound only until separately preregistered.
## 79. M2 Strategy Assembly Redundancy Amendment Safety

- Redundancy criteria must be operationalized before Assembly Development results are observed.
- Original preregistration artifacts remain immutable; missing details require append-only amendments.
- C4 redundancy warnings cannot use return, Sharpe, drawdown, PnL, or benchmark performance.
- Excessive latch dependence threshold is frozen at >50%.
- Pathological holding extension threshold is frozen at >2x constituent reference.
- Near-duplicate H1/H4 requires exact 3/3 path equality.
- Any C4 redundancy warning blocks automatic C4 selection.
- 2027 remains untouched.


## 80. Failed Assembly Development Recovery Safety

- Failed Assembly Development attempts require explicit exposure audit.
- Transient state-path computation counts as research exposure.
- Missing Backtest rows do not prove absence of observation.
- Clean retry requires explicit recovery eligibility.
- Hidden failed-run results must never be reconstructed.
- Future 2027 cannot be used to repair Development engineering failures.


## 81. Assembly Failure Synthesis and Engineering Continuation Safety

- Failed/uncertain Assembly Development exposure prevents clean reuse of the same dataset.
- Engineering use of observed data must not be promoted to research evidence.
- C4 may serve only as an engineering integration reference unless a future preregistered empirical cycle supports it.
- Existing observed periods cannot be relabeled as clean holdouts.
- QuantOS engineering development may continue without an empirically selected strategy.
- 2027 remains protected.


## 82. Assembly Runtime Engineering Repair Safety

- Assembly engineering repairs must not be represented as research evidence.
- Historical failed code provenance must remain immutable.
- Formal execution failures must preserve sanitized exception identity and stage.
- Per-run exposure progression must be auditable.
- C4 remains engineering-only until a future preregistered empirical research cycle supports promotion.
- 2027 remains untouched.

## 83. M2 Engineering Closure and M3 Portfolio/Risk Safety

- Strategy must terminate at OrderIntent and must never call BrokerAdapter directly.
- RiskEngine is non-bypassable between OrderIntent and ExecutionEngine.
- Portfolio/Risk engineering must not depend on a strategy being empirically validated.
- Financial quantities, prices, weights, exposure, fees, and PnL use Decimal.
- Risk policies must be explicit, versioned, deterministic, and auditable.
- No arbitrary production risk threshold may be introduced without explicit policy authority.
- Current long-only/no-leverage rules are policy constraints, not permanent domain-model limitations.
- 2027 remains untouched.

## 84. M3 Portfolio/Risk Foundation Safety

- RiskEngine is non-bypassable.
- Machine risk PASS does not equal human approval or live authorization.
- RiskPolicy must be explicit, versioned, deterministic and auditable.
- Missing or invalid risk inputs must never default to PASS.
- Risk rule exceptions must fail safe.
- Risk evaluation ordering must be deterministic.
- Financial math uses Decimal.
- Current long-only/no-leverage behavior belongs to policy, not permanent domain semantics.

## 85. M3 Portfolio State and Valuation Safety

- Portfolio valuation must be deterministic and use Decimal.
- Approved market context is the valuation mark authority.
- Missing or future marks must fail safe.
- Portfolio valuation must preserve generic LONG/SHORT/NET domain semantics.
- Zero equity must never produce NaN/Infinity portfolio weights.
- Multi-currency valuation requires explicit FX context.
- Portfolio state is not assumed to equal future broker state.
- Valuation engineering must not create trading side effects.

## 86. M3 Portfolio Trade Accounting Safety

- Trade application and portfolio valuation are separate responsibilities.
- Trade accounting must be deterministic and idempotent.
- Duplicate trade IDs must never apply economic effects twice.
- Crossing zero must close the old side before opening the residual opposite side.
- Realized PnL uses execution price and accounting cost basis, not current market marks.
- Commissions must never be lost or silently embedded without explicit accounting policy.
- Trade accounting uses Decimal and no implicit rounding.
- Portfolio accounting must not call Provider or Broker.

## 87. M3 Core Risk Integration Safety

- RiskContext must bind accounting, valuation, market, policy, and operational identities.
- TARGET_PERCENT normalization must use approved marks and Decimal.
- RiskEngine must never infer missing prices or risk inputs.
- Current long-only and no-leverage restrictions must come from versioned RiskPolicy.
- Exact technical reevaluation must preserve idempotent semantic results.
- Risk cache is not an audit ledger.
- Kill-switch state must participate in risk-evaluation identity.
- A machine PASS is not human, PAPER, or LIVE authorization.

## 88. M3 Versioned Risk Limit Safety

- Risk limits must be explicit, versioned and auditable.
- Production risk-limit values must never be invented implicitly.
- RiskPolicy used for an evaluation is immutable; changes require a new effective policy identity.
- MODIFY is allowed only when the safe modification is deterministic and uniquely defined.
- Modified intents must be revalidated before they can become executable.
- Exposure rules must consume canonical projected portfolio facts rather than recomputing portfolio math.
- Risk-limit changes must invalidate stale risk-evaluation cache identities.
- M3 risk-limit framework does not authorize execution, PAPER, or LIVE.

## 89. M3 Risk Authorization Ledger Safety

- A Risk PASS in memory is never sufficient for execution eligibility.
- RiskEvaluation, RiskAuditRecord, and RiskAuthorizationRecord must be durably linked.
- Authorization persistence must be atomic and idempotent.
- Execution eligibility must verify current authority against authorization-bound authority.
- Authorization consumption must be single-use and concurrency-safe.
- Historical risk decisions must never be rewritten in place.
- Risk authorization is not human, PAPER, or LIVE authorization.
- EventBus is not the durable risk ledger.

## 90. M3 Portfolio/Risk Recovery Safety

- Durable portfolio/risk facts outrank in-memory caches.
- Recovery must never rewrite historical accounting or risk decisions.
- Authority mismatches must block execution eligibility until explicitly reconciled or reevaluated.
- Dependency outages must never default to execution eligibility.
- Recovery and reconciliation operations must be idempotent and auditable.
- Cache state is never durable authorization truth.
- Corruption or replay divergence must fail safe.
- Internal reconciliation does not mean broker reconciliation.

## 91. M3 to M4 Execution Handoff Safety

- ExecutionEngine may consume only durable, currently eligible RiskAuthorization authority.
- In-memory RiskDecision PASS is never execution authority.
- Risk authorization is single-use and must be consumed safely before execution-side effects.
- Execution must re-check authorization-bound authority before consumption.
- Risk cache is never sufficient for execution.
- Recovery/degraded states must block new execution eligibility.
- PAPER and LIVE must never bypass Portfolio/Risk authorization.
- M4 must reuse core Order and Trade domain models.

## 92. M4 Execution Foundation Safety

- ExecutionEngine may start only from durable currently eligible RiskAuthorization.
- Authorization consumption and first durable execution fact must be atomic or equivalently recoverable.
- Execution requests must be idempotent and deterministic.
- ExecutionEngine must not reimplement RiskEngine rules.
- DISABLED is the default execution environment.
- PAPER and LIVE require separate explicit governance.
- BrokerAdapter must never be callable directly by Strategy or RiskEngine.
- M4 execution engineering must preserve core Order and Trade domain models.

## 93. M4 Order Factory and Lifecycle Safety

- Orders may be created only from durable execution attempts authorized by consumed RiskAuthorization.
- One ExecutionAttempt may produce at most one Order.
- OrderFactory must never alter authorized economic intent.
- Order lifecycle transitions must use the explicit state machine.
- Order lifecycle history is append-only and replayable.
- Filled quantity must never exceed ordered quantity.
- Order terminal states must reject illegal further transitions.
- Broker-facing fills must not create Trade effects until the dedicated fill/accounting layer handles them.

- Broker submission must use a stable deterministic client-order identity.
- An ambiguous broker submission must never be blindly resubmitted.
- Database and broker side effects are not one ACID transaction.
- Durable submission intent must exist before external broker submission.
- Broker acknowledgement loss requires reconciliation, not duplicate submission.
- Local Order status changes must go through OrderLifecycleService.
- Broker adapters must expose broker-neutral typed outcomes.
- Real broker credentials and LIVE connectivity are out of scope until separately authorized.

- Broker fills must have a strong deterministic identity before Trade creation.
- One broker fill may create at most one core Trade.
- Fill retries must never duplicate Order fill quantity, Trade creation, or Portfolio accounting.
- Order filled quantity is cumulative; broker fill quantity is delta.
- Core Trade must use broker execution timestamp, not local receipt time.
- Fill-to-Trade processing must reuse PortfolioAccountingEngine rather than recompute accounting.
- Out-of-order or ambiguous fills must fail safe and require reconciliation.
- Real broker fills, PAPER, and LIVE remain separately governed.


## 94. M4 Order Cancellation and Reconciliation Safety

- Cancel requested is not the same as cancelled.
- A broker cancel rejection must not be confused with an Order rejection.
- Ambiguous cancellation must be reconciled before another broker cancel is sent.
- Broker status summaries must never fabricate missing fill or Trade facts.
- A confirmed broker FILLED/PARTIALLY_FILLED state requires corresponding fill facts before local economic state advances.
- Cancel/fill races must preserve already executed fills.
- Reconciliation must use lifecycle/fill services rather than directly rewriting Order state.
- Real broker cancel semantics remain unvalidated until separately authorized.

## 95. M4 Execution Recovery and Paper-Broker Readiness Safety

- Execution recovery must inspect and classify durable facts before performing repair.
- Ambiguous external broker side effects must be reconciled, never blindly retried.
- Duplicate execution inputs must never duplicate economic effects.
- Execution readiness is separate from application health.
- Unresolved submission, fill, cancellation, or accounting divergence must block execution readiness.
- PAPER must use the same RiskAuthorization and ExecutionEngine boundaries as future broker execution.
- PAPER and LIVE must remain disabled until separately governed.
- Recovery may rebuild local derived state but must not fabricate broker fills or rewrite economic history.

## 96. M4 Closure and Paper-Broker Handoff Safety

- Paper trading must reuse the same RiskAuthorization, ExecutionEngine, Order, Trade, and PortfolioAccounting boundaries as broker-neutral execution.
- PaperBrokerAdapter must implement the broker-neutral BrokerAdapter contract rather than bypassing execution services.
- Paper fills may only affect portfolio state through BrokerFillEvent → core Trade → PortfolioAccountingEngine.
- Implementing paper support does not automatically authorize PAPER execution.
- PAPER activation requires explicit versioned governance and must remain separate from LIVE authorization.
- Fake-broker validation does not establish real-broker compatibility.
- Real broker credentials must not be introduced until a separately authorized broker-integration milestone.

## 97. M5 Paper Broker Foundation Safety

- PaperBrokerAdapter must implement the existing broker-neutral BrokerAdapter contract.
- Paper execution must reuse RiskAuthorization, ExecutionEngine, core Order, BrokerFillEvent, core Trade, and PortfolioAccountingEngine.
- Paper adapters must never directly mutate Order, Trade, cash, positions, or PnL.
- Paper market context and execution models must be explicit, versioned, and auditable.
- Paper execution randomness must be deterministic or explicitly seeded and reproducible.
- Engineering paper models must not be represented as realistic market microstructure without evidence.
- Implementing paper broker support does not enable PAPER execution.
- PAPER and LIVE activation remain separate governance actions.


## 98. M5 Paper Execution Model Safety

- Paper execution prices must come from explicit versioned PaperMarketContext authority.
- Paper fill, slippage, latency, and commission behavior must be explicit, versioned, and auditable.
- Paper execution models must never use future market context to determine current fills.
- Risk valuation marks and paper execution prices are separate authorities and must not be conflated.
- Paper execution models must preserve Order limit-price protection.
- Paper model randomness must be deterministic or explicitly seeded and reproducible.
- Paper simulation assumptions must not be represented as realistic market behavior without evidence.
- PAPER and LIVE remain disabled until separately governed.


## 99. M5 Durable Paper Venue Safety

- Paper venue state is simulated external venue truth and must remain distinct from QuantOS core Order/Trade/Portfolio truth.
- Durable Paper venue sessions must bind immutable policy, model-set, market-authority, account, venue, and randomness authority.
- Paper venue restart recovery must reconcile durable venue facts with local submission/fill/cancel facts before acting.
- A durable venue fill may be re-emitted through the existing fill-ingestion path, but must never be fabricated or duplicated.
- Paper venue state must not directly mutate core Order, Trade, or PortfolioAccounting state.
- OPEN paper sessions must not silently change execution models or market authority.
- PAPER and LIVE remain disabled until separately governed.


## 100. M5 Paper Market-Session and Orderbook Safety

- Paper market-session state must be explicit and separate from durable PaperVenueSession identity.
- Paper orderbooks should be deterministic projections of durable venue facts rather than a second independent economic truth.
- Paper matching priority must be explicit, versioned, deterministic, and must not be represented as real exchange queue position.
- HALTED paper sessions must not generate new fills.
- Market-session closure must deterministically resolve session-bound orders according to explicit time-in-force policy.
- Paper venue matching must reuse versioned PaperExecutionModelSet and must not reimplement fill, slippage, latency, or commission economics.
- Internal paper orders must not self-match unless a separately governed exchange-simulation model is introduced.
- PAPER and LIVE remain disabled until separately governed.


## 101. M5 Paper Runtime Orchestration Safety

- Paper runtime orchestration must call existing Risk, Execution, Order, Fill, Trade, Accounting, Venue, and Reconciliation services rather than reimplement their business logic.
- Paper runtime event ordering must be explicit, deterministic, and safety-first.
- Economic event timestamps must come from explicit runtime/model clocks rather than uncontrolled wall-clock time.
- Runtime restart must inspect durable downstream facts before retrying an event that may already have caused an external or economic effect.
- Runtime pause or stop must not be interpreted as broker cancellation or market-session closure.
- Replay must verify durable orchestration history and must not duplicate economic side effects.
- PAPER and LIVE remain disabled until separately governed.


## 102. M5 Paper Operational Readiness Safety

- Paper technical readiness must remain separate from Paper activation authorization.
- PAPER activation requires explicit versioned human governance approval and must never be inferred from passing tests or environment variables.
- Paper startup must fail closed when durable execution, venue, runtime, reconciliation, or governance authority is not ready.
- Operator controls must call formal runtime, cancellation, reconciliation, and recovery services rather than mutate persistence directly.
- Shutdown or runtime stop must not be interpreted as automatic order cancellation.
- Paper operational incidents must preserve durable economic facts and must never reset the system by deleting Trade, Fill, Order, or Accounting history.
- PAPER and LIVE authorization remain separate governance domains.


## 103. M5 Paper Engineering Closure Safety

- Completing Paper engineering does not authorize or enable PAPER trading.
- PAPER activation must occur only in a separate explicitly authorized activation milestone with immutable human governance approval.
- Paper activation scope must be explicit and must not exceed approved instruments, order types, TIF, account, venue, policies, models, or effective window.
- Synthetic PaperMarketContext validation does not establish operational market-data readiness.
- Incomplete features such as GTC carry-forward or automated CLOSE_POSITIONS must remain explicit and must constrain activation scope.
- External broker paper/sandbox integration must be treated as a separate integration domain from the internal durable PaperBrokerAdapter.
- PAPER and LIVE remain separate governance domains.


## 104. Paper Activation Prerequisite and Governance Safety

- Completing Paper activation prerequisites does not authorize or enable Paper trading.
- Kill-switch revocation must reuse the durable RiskAuthorization ledger and must not create a parallel authorization system.
- STOP_NEW_ORDERS may revoke only available, unconsumed authorization; already-started execution and economic history must not be undone.
- Authorization revocation is not order cancellation, and order cancellation is not position liquidation.
- Automated CLOSE_POSITIONS must remain unsupported until a separately governed implementation exists.
- Synthetic engineering market context must never satisfy operational Paper market-feed readiness.
- Paper activation scope requires an explicit instrument and exchange allowlist and must never inherit a research universe implicitly.
- Governance approval requires an explicit human command, immutable authority bindings, and append-only lifecycle events.
- Any bound authority change must invalidate activation eligibility without rewriting historical approval.
- ACTIVE Paper authority must remain blocked until a separately authorized activation milestone.
- PAPER and LIVE authorization remain separate governance domains.

## 105. Operational Paper Feed and Explicit Scope Safety

- Operational Paper market data must come through an explicit provider-neutral authority boundary and must never be inferred from synthetic engineering fixtures.
- Provider connectivity alone does not imply market-feed readiness; freshness, schema, sequence, scope, and authority must also be valid.
- Instrument activation scope must be explicitly configured and must never be inherited automatically from research universes or provider capabilities.
- Market-feed outages or stale data must stop new market-dependent economic actions without deleting durable order, fill, trade, or accounting facts.
- Provider secrets must never be stored in domain artifacts, logs, Git, or governance records.
- PAPER activation remains separately governed.


## 106. CN/US Operational Feed Integration Safety

- A-share QMT/XtData integration must remain behind a gateway/provider boundary and must not require the macOS QuantOS core to import Windows-only SDKs.
- Market-data gateways must never perform strategy, risk, execution, trade, or portfolio-accounting decisions.
- Provider symbols must be mapped explicitly to canonical QuantOS instrument identities; provider symbols are not domain identities.
- CN and US market-rule authorities must remain explicit and versioned rather than being inferred from symbol strings.
- CN MARKET order semantics must remain unauthorized until an explicit mapping to supported exchange order semantics is governed.
- Operational readiness must be evaluated per provider and per market; one ready market must not imply dual-market readiness.
- Real provider credentials must never be committed, logged, persisted in artifacts, or exposed in test output.
- PAPER and LIVE remain disabled until separately governed.

## 107. Dual-Market Operational Configuration Safety

- Formal Paper instrument scope configuration is distinct from governance authorization to trade.
- Real provider readiness may only be claimed from actual sanitized provider-validation evidence, never from contract or fake-provider tests.
- Provider credentials must remain outside durable configuration records and artifacts.
- Dual-market readiness requires each market in the approved scope to satisfy its own provider, mapping, rule, freshness, and integrity checks.
- A ready US feed must not imply A-share readiness, and vice versa.
- PAPER remains disabled until separate explicit human governance and activation milestones.


## 108. Local Provider Runtime Setup Safety

- Provider configuration inspection must be offline by default and must reveal only presence or validation state.
- Provider secrets, lengths, prefixes, suffixes, fingerprints, raw responses, and account data must never enter output, logs, artifacts, persistence, documentation, or Git.
- Real provider smoke requires an explicit operator command and may call only market-data endpoints.
- Alpaca runtime validation must reject Trading API clients and endpoints.
- QMT/XtData remains a Windows gateway dependency; macOS QuantOS must not import the Windows SDK.
- The QMT gateway may load only market-data functionality and must not expose account, order, cancel, strategy, risk, or portfolio functions.
- Public or LAN gateway binding without explicit transport security and authentication must fail closed.
- Gateway health and readiness remain distinct; readiness requires current boot identity, active required subscriptions, and fresh market data.
- Passing a provider smoke does not create governance approval, activation authority, PAPER enablement, or LIVE enablement.

## 109. Repository Path Integrity Safety

The QuantOS repository must never be opened, referenced, patched, or executed from a path containing trailing whitespace. The historical legacy path /Users/QuantOS[space] is invalid. All tools must resolve the repository root before modifying files, and repository-owned configuration should use relative paths instead of user-specific absolute paths whenever possible.
