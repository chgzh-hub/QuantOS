# Holding Constraint Validation Protocol

M1-26 freezes the hypothesis-specific Validation design before any Holding
Constraint Validation strategy bar is consumed. It does not execute Validation,
create an execution authorization, approve a strategy, or authorize trading.

## Development Evidence

The immutable M1-25 evaluation
`c5723fe9dd70671e4e2fd05978054c38ef36755cc811fe5ce096d17117593bd0`
records Candidate 2 support on SPY, QQQ, and IWM (3/3) and Candidate 3 support
on SPY and QQQ (2/3). Both met the preregistered threshold; the M1-24
smaller-change preference therefore selected Candidate 2. Economic outcomes
did not reopen selection.

## Selected Candidate

The only selected Validation candidate is `minimum_holding_bars=2`, parameter
hash `bdda49a2cfbd8f9c0ffb7f7f7879d1e7429f6cb1ad2c8e5bcd57fcf4c9bbf88a`,
with role `SELECTED_VALIDATION_CANDIDATE`.

## Baseline Comparator

`minimum_holding_bars=0`, parameter hash
`9d5d3c99e4e96e0220383c7fb59360ad7eeac2916c8e69b3a7a0ad2a280039a0`,
is the fixed no-holding comparator. It exists only to answer whether Candidate
2 preserves the preregistered mechanism direction; it is not another candidate
and does not reopen parameter selection.

## Validation Dataset

The sole permitted future Snapshot hash is
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`.
Its evaluation interval is `[2018-01-01, 2022-01-01)` for SPY/ARCX,
QQQ/XNAS, and IWM/ARCX. December 2017 is technical context only. M1-26 did
not load the Snapshot or read its price data.

## Cross-Hypothesis Contamination

The 2018–2021 history was already observed by Hypothesis 1, so it is not
globally unseen. Holding Constraint was entered in the M1-16 Ledger before its
Development execution, M1-24 was frozen before Development, Candidate 2 was
selected by the frozen mechanism rule, and this protocol was sealed before any
Hypothesis 2 Validation performance was opened. The planned observation is
therefore hypothesis-specific Validation, not a strict global holdout.

## Run Matrix

Future M1-27 execution is preregistered as exactly three Candidate 2 runs,
three Candidate 0 comparator runs, and three fully invested benchmark runs—one
of each role for SPY, QQQ, and IWM. Candidate 3 has zero runs. Every
instrument-role pair uses independent USD 10,000 capital; portfolios are not
shared. M1-26 executed none of these runs.

## Counter Semantics

The entry fill bar E0 does not count. The first formal held evaluation bar E1
sets the counter to 1; E2 sets it to 2, making a raw-OFF exit eligible for
Candidate 2. Warmup and calendar days do not count, and execution delay does
not add holding time. The counter increments once per held evaluation bar.

## Fixed Variables

The protocol fixes SMA period 5, target percent 1, Candidate 2 versus
Comparator 0, USD 10,000 independent initial cash, 0.001 proportional
commission, 5 bps adverse slippage, TARGET_PERCENT v1, NEXT_BAR_CLOSE,
Adjustment.NONE, corporate-action accounting v1, long-only, cash-only, no
leverage, and no shorting. Cost identity is
`62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`.

## Mechanism Metrics

The frozen metrics are short-cycle count and ratio, round-trip count, average
holding duration, turnover, execution cost, raw-regime transition count,
eligible-position transition count, time invested, average capital deployed,
and suppressed-exit count.

## Raw Transition Invariance

For each instrument, Candidate 0 and Candidate 2 must have identical raw SMA
regime-transition counts. A mismatch is `MECHANISM_IMPLEMENTATION_ANOMALY` and
blocks a normal Validation decision.

## Anomaly Rules

Candidate 2 average holding duration below the same-instrument Comparator 0 is
also an implementation anomaly. An anomaly cannot be hidden by otherwise
favorable metrics. Suppressed exits are discarded, never queued; a raw OFF→ON
transition leaves no deferred exit. The counter resets after an actual filled
exit, and every new entry starts independently.

## Validation Criterion

An instrument supports the mechanism only when Candidate 2 has short-cycle
count no higher, short-cycle ratio no higher, turnover no higher, execution
cost no higher, and average holding duration no lower than Comparator 0.
Equality is allowed. At least two of the three instruments must support the
direction for `MECHANISM_CONFIRMED`; otherwise it is
`MECHANISM_NOT_CONFIRMED`. Any anomaly yields
`VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY`.

## Economic Metrics

Total return, CAGR, max drawdown, annualized volatility, Sharpe ratio,
dividend income, and ending equity are `DESCRIPTIVE_ONLY`. They cannot rescue
a mechanism failure or negate a mechanism confirmation.

## Candidate 3 Prohibition

Candidate 3 (`minimum_holding_bars=3`, hash
`36aec58c240b81e53450f8a7899a9caf36fcc23f7e8e1199dd89c209028ae763`)
is `NOT_AUTHORIZED_FOR_VALIDATION`. It remains prohibited even if Candidate 2
is not confirmed.

## Anti-Combination

Signal Persistence, confirmation bars, pending confirmation, and combined
Holding Constraint plus persistence rescue are outside this protocol. Any such
combination requires a separately preregistered hypothesis.

## Validation Seal

Protocol version 1 is immutable and has deterministic hash
`12476a1528d0f31822873c6bcbba7766d697f93064f348da47478c9c5a9efc7e`.
The Seal hash is
`94d8969ec54791e86bee52d297cd9f3d1de0945fd691b38e7b6c0145a272118b`
and its state is `VALIDATION_PROTOCOL_SEALED_UNOPENED`. Protocol write,
reload, Seal write, and Seal reload completed before any Validation strategy
bar access. The access guard requires the exact Protocol, Seal, Snapshot,
StrategyVersion, candidate/comparator hashes, universe, range, and a future
immutable execution authorization; there is no generic bypass. M1-26 created
no execution authorization.

The Validation Snapshot binds SPY's 2021-12-17 cash dividend canonical v2,
hash `0b44401739408c82d7dded112a88c4ff553b7326ce444ff6db7c85ce3ed20ec1`.
Warmup creates no position, counter, suppressed exit, intent, trade, or metric.

## Future 2027 Protection

2027 remains `NOT_FETCHED / NOT_OBSERVED` with local price metadata count 0.
No provider call, 2027 read, or claim that complete 2027 data exists occurred.
The sealed Validation state remains `NOT_EXECUTED_FOR_HOLDING_CONSTRAINT`.

