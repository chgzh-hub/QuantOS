# Turnover Control Readiness Amendment

## Historical State Is Preserved

M1-33 readiness hash
`43fb54ce0d01acef6183b6cda7caf83d742375ba8054b82f6d600c1ad28c9c3f`
remains immutable with state `NOT_READY`. M1-34 adds an append-only
amendment; it does not overwrite M1-33 or claim its semantics were previously
resolved.

The authority chain also preserves Exposure Control closure hash
`2df91cd8a4708d52b0633a1e241f3c3b160b15cb76848827c1eedc694b4c9b97`,
M1-32 Evaluation hash
`89fb167ac7afe3ecde5fdf486c4265a1a4c048a72306d478b6cf57bfa505820d`,
M1-32 provenance amendment hash
`52db9c01a8a28decc4800cade3c42470fa5404fe07ebabac9cf3270fb4595632`,
and the M1-16 Ledger hash.

## Resolved M1-33 Fields

The architecture-approved semantic specification resolves exactly:

- `UNIQUE_CONTROL_VARIABLE = turnover_hysteresis_band_bps`
- `CONTROLLED_OBJECT = RAW_REGIME_TRANSITION_ELIGIBILITY`
- `ENTRY_SEMANTICS = OFF_TO_ON_ONLY_ABOVE_UPPER_SMA_HYSTERESIS_THRESHOLD`
- `EXIT_SEMANTICS = ON_TO_OFF_AT_OR_BELOW_LOWER_SMA_HYSTERESIS_THRESHOLD`
- `TARGET_EXPOSURE_SEMANTICS = UNCHANGED_ON_1_OFF_0`
- `TIME_DEPENDENCE = NO_EXPLICIT_TIME_DEPENDENCE`
- `COST_DEPENDENCE = NONE`
- `PORTFOLIO_STATE_DEPENDENCE = NONE`
- `SIGNAL_EXECUTION_LAYER_BOUNDARY =
  STATEFUL_SIGNAL_REGIME_LAYER_EXECUTION_UNCHANGED`

These values are an M1-34 architecture supplement, not text retroactively
attributed to the M1-16 Ledger.

## Computed Readiness

Readiness is calculated from 20 validated conditions rather than hard-coded.
They require exact authority identity, preserved Ledger text, explicit
hysteresis and one-variable semantics, zero-band sequence equivalence,
threshold and equality boundaries, unchanged target mapping, initial state and
layer boundaries, explicit dependency exclusions, independence from the first
three hypotheses, no selected candidate values, explicit contamination, no
real research, and untouched 2027.

A synthetic negative test proves that an unsatisfied condition computes
`NOT_READY`.

All conditions are satisfied by the immutable specification, so the amendment
computes:

`READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE`

## Authorization Boundary

This state authorizes only consideration of the next protocol-design
milestone. It does not authorize candidate values, runtime creation, real
Development, Validation, StrategyVersion creation, strategy approval, PAPER,
LIVE, Provider access, or 2027 access.

Nonzero hysteresis candidates remain unselected and unfrozen. They must be
preregistered by a later protocol before any real Development.

The deterministic amendment hash is
`219221d4ebb8c8bcecbd4f447d3a6995b48da8aac00e93fcbfaab49311518d95`.
