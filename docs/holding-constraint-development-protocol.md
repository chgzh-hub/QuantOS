# Holding Constraint Development Protocol

M1-24 freezes the independent Holding Constraint Development protocol before
any real-market Development execution. It creates one governed `TESTING`
StrategyVersion and an immutable reservation artifact; it does not run a
Strategy, Benchmark, Backtest, Metrics calculation, or Provider request.

## Hypothesis

Without changing SMA5 entry or using Signal Persistence, a finite minimum
holding constraint on a filled LONG position may reduce premature exits, short
round trips, turnover, and modeled execution cost. It may also delay a valid
exit and increase downside exposure. The protocol does not assume that holding
constraints improve returns.

Hypothesis hash:
`a383114b7db79f2c4bcb95066665b9437087da8f11b23386bf4afedcc784c6a2`.

## Independence

The runtime contains no `confirmation_bars`, pending-regime confirmation,
Signal Persistence Candidate 2, or Candidate 3 behavior. It starts from
`simple_trend_filter_target_percent@1.0.0` and changes only exit eligibility.

Combining minimum holding with Signal Persistence would require a separate,
explicitly preregistered combination hypothesis.

## Baseline

The baseline is `minimum_holding_bars=0`, `sma_period=5`, and
`target_percent=1`. Synthetic tests prove that candidate 0 emits the same BUY
and SELL target-position transitions as the original baseline runtime.

## Candidate Set

The immutable candidate set is:

`minimum_holding_bars ∈ {0, 2, 3}`

No other value is accepted by the runtime or protocol.

## Why 0/2/3

- 0 is the no-constraint baseline.
- 2 is the smallest non-trivial constraint under the exact counter semantics.
- 3 is a finite stronger constraint.
- 1 is excluded because E1 already satisfies a minimum of one, creating a risk
  of behavioral degeneration toward baseline rather than meaningful exit
  suppression.
- 5 is excluded because it approaches mechanical elimination of the existing
  five-evaluation-bar whipsaw definition and risks making that metric partly
  self-proving.

These choices come from runtime semantics, not historical performance.

## Holding Counter

The counter starts only after an entry has actually filled and the runtime first
observes the LONG position. Its unit is a formal post-entry evaluation bar:

- E0, the entry execution Bar, does not count.
- E1 changes the counter from 0 to 1.
- E2 changes it from 1 to 2.
- Warmup, calendar days, elapsed hours, and execution delay do not count.
- Every instrument owns an isolated position state and counter.

## Off-by-One Examples

For minimum 2, raw OFF at E1 is suppressed; raw OFF at E2 is eligible to emit
an exit intent. For minimum 3, E1 and E2 are suppressed, while E3 is eligible.
The resulting intent remains subject to `NEXT_BAR_CLOSE`, so eligibility is
not execution.

## Exit Gate

Holding Constraint is an exit-eligibility gate. When the current raw regime is
OFF, an exit target is emitted only if the counter is at least the frozen
minimum. Once mature, the unchanged baseline `close <= visible SMA5` exit
semantics resume. The mechanism never forces entry or permanent holding.

## Suppressed Exits

`suppressed_exit_count` counts each evaluation callback where current raw OFF
would have produced a baseline exit but the minimum has not been met. A
suppressed exit is discarded, not queued. If raw OFF recovers to ON before
maturity, no deferred exit remains. After a filled exit, the holding counter
resets; the next filled entry starts a separate cycle.

## Fixed Variables

The protocol fixes SMA5, target percent 1, baseline entry, USD 10,000 per
independent run, fully invested buy-and-hold Benchmark, `NEXT_BAR_CLOSE`,
`TARGET_PERCENT v1`, raw/NONE adjustment, corporate-action accounting v1,
long-only, cash-only, no leverage, and no shorting.

Commission remains 0.001 proportional and slippage remains 5 bps adverse.
Execution-cost hash:
`62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`.

## Development Dataset

Development uses Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`,
evaluation range `[2010-01-01, 2018-01-01)`, and 2009-12 technical context.
Its status is `REUSED_OBSERVED_RESEARCH_DATASET`.

Validation Snapshot identity
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
is recorded only. Holding Constraint Validation status remains
`NOT_EXECUTED_FOR_HOLDING_CONSTRAINT`.

## Cross-Hypothesis Contamination

The market history was observed under Hypothesis 1 and is not globally unseen.
Reuse remains permissible because Hypothesis 2 was listed in M1-16, its
mechanism is independent, and the complete candidate set is frozen before its
first Development execution. This disclosure must remain attached to future
results.

## Metrics

Primary mechanism metrics include short-cycle count and ratio, round trips,
average holding duration, turnover, execution cost, raw-regime transition
count, eligible-position transition count, time invested, average capital
deployed, and suppressed exits. Raw regime and eligible position transitions
must remain distinct.

Economic metrics include total return, CAGR, maximum drawdown, volatility,
Sharpe, dividend income, and ending equity. They cannot override mechanism
selection.

## Selection Rule

A candidate must not increase short-cycle count, short-cycle ratio, turnover,
or execution cost, and its average holding duration must not decrease. The
direction must hold on at least two of SPY, QQQ, and IWM.

- If only 2 qualifies, select 2.
- If only 3 qualifies, select 3.
- If both qualify, select 2 as the smaller behavioral change.
- If neither qualifies, select NONE.

Return, CAGR, Sharpe, or Benchmark-relative return cannot alter this rule.

## Anti-Combination Rule

Poor Holding Constraint evidence cannot be rescued by adding
`confirmation_bars=2`. Such a combination is a new hypothesis requiring a
new StrategyVersion and protocol.

## Future Holdout Protection

2027 remains `NOT_FETCHED / NOT_OBSERVED`, with local metadata count zero.
Protection means no premature request, read, Snapshot, or evaluation; it does
not assert that complete 2027 data currently exists.

## Frozen identities

- Runtime: `simple_trend_filter_min_holding_target_percent@1.0.0`
- StrategyVersion:
  `18f5c6e1-7c79-45d1-a973-75feeaf8b9ac` (`TESTING`)
- Parameter hash 0:
  `9d5d3c99e4e96e0220383c7fb59360ad7eeac2916c8e69b3a7a0ad2a280039a0`
- Parameter hash 2:
  `bdda49a2cfbd8f9c0ffb7f7f7879d1e7429f6cb1ad2c8e5bcd57fcf4c9bbf88a`
- Parameter hash 3:
  `36aec58c240b81e53450f8a7899a9caf36fcc23f7e8e1199dd89c209028ae763`
- Protocol hash:
  `cbb8f1a69b15548154e1d8f73cf6300ca0a52eb252fe5ebfc4a7f6c7e0c29b3e`
- Reservation: `HOLDING_CONSTRAINT_DEVELOPMENT_RESERVED`

This protocol is not executable by itself and grants no approval, PAPER, LIVE,
or investment authority.
