# Exposure Control Readiness Amendment

## Historical State Is Preserved

M1-29 readiness hash
`c115da0d43eee6898c1570e29722af08342831b542d634de91e60942500521ba`
remains immutable with state `NOT_READY`. M1-30 adds an amendment; it does not
overwrite, relabel, or claim that M1-29 had resolved semantics.

The authority chain also preserves Holding Constraint closure hash
`88686b9e90b33952afc0b349fb77ba22b946d3482dc315bfde4db68db931d52e`,
M1-28 synthesis hash
`76e933107a8fce23e72769fc5c3028f2b1ebee1bf9ab9115e52fd059becff043`,
and M1-16 Ledger hash
`5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`.

## Resolved M1-29 Fields

The architecture-approved semantic specification resolves exactly:

- `exposure_control_variable = off_state_target_percent`
- `fixed_or_dynamic_exposure = FIXED`
- `on_state_target_behavior = TARGET_PERCENT_1`
- `off_state_target_behavior = TARGET_PERCENT_EQUALS_OFF_STATE_TARGET_PERCENT`
- `volatility_dependency = NONE`
- `entry_exit_signal_effect = RAW_SMA5_REGIME_UNCHANGED_TARGET_MAPPING_ONLY`

These values are an M1-30 supplement, not text retroactively attributed to the
M1-16 Ledger.

## New Readiness Evaluation

The amendment computes readiness from validated artifact fields. It can return
`READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE` only when the six fields are exact,
mechanism independence and contamination are explicit, candidate values remain
unselected, no real research has executed, and 2027 remains untouched.

Passing this gate authorizes only the next protocol-design milestone. It does
not authorize candidate execution, Development, Validation, a new
StrategyVersion, strategy approval, PAPER, LIVE, or future-data access.

The deterministic amendment hash is
`6a765eaad5fb32105985d4e8eb9443f33e6b831ef37d9e2b39505ba455232a3e`,
and its computed state is `READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE`.
