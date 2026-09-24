# M2 Strategy Assembly Architecture

M2-01 selects architecture through static semantic analysis only. It does not
read market performance, run a strategy, create a Snapshot, or access a
Provider.

## Authority and registry

The architecture binds the immutable M1-to-M2 handoff. Default assembly inputs
are limited to H1 Signal Persistence (`confirmation_bars=2`), H2 Holding
Constraint (`minimum_holding_bars=2`), and H4 Turnover Control
(`turnover_hysteresis_band_bps=25`). H3 is excluded and H5 remains a
research-only reference.

The original baseline remains
`simple_trend_filter_target_percent@1.0.0`, including visible SMA5 and
`close > SMA5` as the only raw ON rule.

## Alternatives and decision

Three alternatives were compared against semantic criteria:

- A: H4 → H1 → H2
- B: H1 → H4 → H2
- C: parallel H1/H4 voting, then H2

Only A preserves each mechanism's validated meaning while maintaining one
directed transition request, deterministic ownership, minimal complexity, and
no future information. B changes H1's input meaning and lets H4 override a
confirmed persistence result. C introduces a new voting mechanism and competing
ownership.

The selected architecture is therefore
`ASSEMBLY_ARCHITECTURE_V1 = H4_THEN_H1_THEN_H2`. No return, Sharpe, turnover,
cost, entitlement, benchmark, or other performance input was used.

## Frozen layer order

```text
Market Bars
    ↓
Raw SMA5 Regime
    ↓
H4 Price-Distance Hysteresis
    ↓
H1 Signal Persistence
    ↓
H2 Holding Eligibility
    ↓
Final Strategy State
    ↓
Target Percent
    ↓
Execution
```

Feature flags may independently disable H1, H2, or H4 for a preregistered
experiment. They do not expose parameter tuning, automatic ordering, or a
combination grid-search interface. With all three disabled, the semantic
sequence is baseline-equivalent.

The M2-01 artifacts live under `data/parquet/research/m2-01/`, remain local,
append-only, and excluded from Git.
