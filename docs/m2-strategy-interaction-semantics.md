# M2 Strategy Interaction Semantics

## State ownership

- H4 owns only the hysteresis regime.
- H1 owns only pending candidate state and consecutive confirmation count.
- H2 owns holding age and the latched exit request.
- Assembly owns the final ON/OFF regime.
- Portfolio quantity is an execution result, never the source of strategy state.

No layer may directly mutate another layer's state.

## H4 and H1

H4 reads visible close, visible SMA5, and its previous regime. From OFF it turns
ON only strictly above the 25 bps upper threshold. From ON it turns OFF at or
below the 25 bps lower threshold.

H1 consumes the resulting H4 regime request, not raw close/SMA5. A changed
candidate must repeat on two consecutive valid bars. H1 and H4 never vote and
neither one independently creates a final target.

## H2, latch, and holding age

H2 gates only confirmed ON-to-OFF requests. It never delays entry. An effective
entry bar starts at holding age one. Exit eligibility reads the age entering an
evaluation bar; if the strategy remains ON after evaluation, age increases by
one.

A confirmed exit blocked only by holding eligibility is latched. If H4 renews
an ON candidate, stale-exit execution pauses while H1 confirms that ON state.
Confirmed ON cancels the latch. If the upstream regime remains OFF, the latched
exit executes as soon as holding eligibility is satisfied.

This explicit pause is necessary to make cancellation reachable and prevents an
old exit from firing while renewed strength is undergoing the same two-bar
confirmation required everywhere else.

## Initialization and equality

SMA warmup advances no state and emits no target. The first valid SMA bar
initializes raw, H4, and final state from the baseline raw regime without a fake
transition. If initialized ON, holding age is one.

- Raw equality: OFF.
- H4 upper equality while OFF: remains OFF.
- H4 lower equality while ON: becomes OFF.
- H1 counts identical consecutive candidates.
- H2 reads only a confirmed transition request.

Final targets are fixed: `FINAL_ON → TARGET_PERCENT 1` and
`FINAL_OFF → TARGET_PERCENT 0`.

## Governance

The maximum conceptual space names Baseline, each single mechanism, three pair
combinations, and H1+H2+H4. It is not an experiment set. M2-02 must reduce and
preregister a small set before any evaluation. Parameter tuning, automatic
ordering, broad grid search, H3, H5, and 2027 access remain prohibited.
