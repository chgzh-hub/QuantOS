# Turnover Control Validation Protocol

## Hypothesis

Hypothesis 4, `Turnover Control`, retains the frozen prediction that a
turnover-control-only variant must lower both turnover and execution cost
under identical commission and slippage assumptions. Failure on either
criterion falsifies the per-instrument claim.

## Development Evidence

M1-36 Evaluation
`bb268dd473fe35816dbe6dc50f65e18505ffc75053004f9bc07545b417844166`
recorded one logical Development observation with no implementation anomaly.
Candidates 25 and 50 each supported the claim on SPY, QQQ, and IWM.

## Development Selection

Both nonzero candidates passed 3/3. The preregistered smaller-change rule
selected 25 bps. Candidate 25 is `DEVELOPMENT_SELECTED_FOR_VALIDATION`;
Candidate 50 is `DEVELOPMENT_SUPPORTED_NOT_SELECTED`.

## Why Candidate 25

Candidate 25 was selected solely because both candidates passed and the
frozen selection rule prefers the smaller structural change. Return, Sharpe,
CAGR, drawdown, and the larger turnover/cost reductions of Candidate 50 did
not affect selection.

## Why Candidate 50 Is Forbidden

Candidate 50 is `NOT_AUTHORIZED_FOR_VALIDATION`. Running it after a Candidate
25 Validation failure would be post-selection rescue. It must receive zero
Validation Strategy runs, metrics, performance reads, and comparisons.

## Validation Dataset

The exact Snapshot hash is
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`.
Its authoritative metadata starts at 2017-12-01 and ends at 2022-01-01.
Evaluation is `[2018-01-01, 2022-01-01)`; `[2017-12-01, 2018-01-01)` is
technical SMA context only and must not advance formal regime state.

## Cross-Hypothesis Contamination

- 2010–2017 was observed by Hypotheses 1, 2, 3, and H4 Development.
- 2018–2021 was observed by Hypotheses 1 and 2.
- Hypothesis 3 Validation was not executed.
- Hypothesis 4 Validation remains sealed and unopened.
- 2025 is `EVALUATED / STRICT_HOLDOUT_CONSUMED`.
- 2026 is `CONTAMINATED / PARTIALLY_EVALUATED`.

## Hypothesis-Specific Validation Meaning

The dataset is `MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET`. A future H4
execution is `HYPOTHESIS_SPECIFIC_VALIDATION`; it is not globally unseen,
strict holdout, pristine holdout, or an independent unseen market period.

## Candidate Set

The future Validation candidate set is exactly `{0, 25}`. Candidate 0 is the
fixed comparator. Candidate 25 is the sole nonzero Validation candidate.
Candidate 50 and every other band are prohibited.

## Runtime

Runtime is
`simple_trend_filter_turnover_hysteresis_target_percent@1.0.0`, bound to
StrategyVersion `b4b43e24-dd93-4d8b-aca9-f8839b1dd23d` in `TESTING`.

## Thresholds

- Candidate 0: upper = SMA5; lower = SMA5.
- Candidate 25: upper = `SMA5 * Decimal("1.0025")`; lower =
  `SMA5 * Decimal("0.9975")`.
- OFF→ON requires close strictly above upper.
- ON→OFF occurs at or below lower.
- Upper equality stays OFF; lower equality transitions OFF.

## Initial State

Each instrument starts formal Validation in `OFF`. Warmup supplies SMA history
only and does not advance regime state.

## Fixed Variables

SMA5, ON/OFF targets 1/0, previous regime state only, NEXT_BAR_CLOSE,
TARGET_PERCENT v1, 10,000 USD independent capital, commission 0.001
proportional, adverse slippage 5 bps, Adjustment.NONE, Corporate Action
Accounting v1, long-only, cash-only, no leverage, and no short are frozen.
Signal Persistence, Holding Constraint, Exposure Control, cooldown,
rebalance-frequency control, cost dependency, and portfolio-state dependency
are prohibited.

## Formal Matrix

| Instrument | Candidate 0 | Candidate 25 | Benchmark | Candidate 50 |
|---|---:|---:|---:|---:|
| SPY | 1 | 1 | 1 | 0 |
| QQQ | 1 | 1 | 1 | 0 |
| IWM | 1 | 1 | 1 | 0 |

Future formal execution is exactly 6 Strategy and 3 Benchmark runs. M1-37
executed none.

## Primary Metrics

Future execution must record raw and directional transitions, round trips,
average holding duration, time invested, average deployed capital, turnover,
and execution cost.

## Turnover Criterion

For each instrument, Candidate 25 turnover must be strictly lower than
Candidate 0 turnover. Equality or a higher value is failure.

## Cost Criterion

For each instrument, Candidate 25 execution cost must be strictly lower than
Candidate 0 execution cost. Equality or a higher value is failure.

## Per-Instrument Criterion

`TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED` requires no implementation
anomaly, strictly lower turnover, and strictly lower execution cost. Both
economic criteria are mandatory.

## Across-Instrument Criterion

At least 2 of 3 instruments must support the frozen per-instrument claim.

## Outcome States

- At least 2/3 support: `MECHANISM_CONFIRMED`.
- Fewer than 2/3 support: `MECHANISM_NOT_CONFIRMED`.
- Any implementation anomaly:
  `VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY`.

## No Rescue Rule

Candidate 25 failure cannot trigger Candidate 50, a wider band, a new
candidate, cooldown, rebalance-frequency control, a changed criterion, or a
new Development selection.

## Economic Non-Override

Return, CAGR, drawdown, volatility, Sharpe, dividend income, and ending equity
are `DESCRIPTIVE_ONLY`. They cannot change the H4 claim or trigger rescue.

## Benchmark Role

`fully_invested_buy_and_hold@1.0.0` supplies `ECONOMIC_CONTEXT_ONLY`. It is not
part of the Turnover Control Ledger claim.

## Authorization Model

M1-37 issued no authorization. M1-38 must create an exact, one-time immutable
authorization before the first H4 Validation performance bar is observed. It
must bind Protocol, Seal, Snapshot, selected/comparator/nonselected candidate
hashes and status, StrategyVersion/code provenance, exact matrices, costs,
issued/used state, and an authorization hash. Candidate 50, Provider, and 2027
access remain prohibited.

## Replay Model

After a future formal Evaluation is frozen, M1-38 must replay all 6 Strategy
and 3 Benchmark runs exactly. Replay uses the original logical authorization
and does not create a second logical observation.

## Validation Seal

- Protocol version: `1`
- Protocol hash:
  `0b96383df8ee4e613d059ef3daa7a6f1c6757d27b3b19c48cf923f14a58e01c4`
- Seal hash:
  `6727545dcedc57e8a1f5962547e219f692707b4d194a3fdade800fecf3232bb8`
- State: `VALIDATION_PROTOCOL_SEALED_UNOPENED`
- Authorization: `NOT_ISSUED`
- Validation observations: `0`

## 2027 Protection

2027 remains `NOT_FETCHED / NOT_OBSERVED`, with metadata count 0 and Provider
calls 0. M1-37 did not request, read, snapshot, or evaluate 2027 data.
