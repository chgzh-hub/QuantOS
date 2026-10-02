# M5-02 Paper Model Provenance

Every outcome binds the exact market-context hash, market-authority hash,
execution-model-set hash, scenario hash, fill/slippage/latency/commission model
hashes, and randomness-policy hash. It also records the market field used and the
reasons for quantity, price, time, and commission.

Model configuration participates in identity even when a version string is
unchanged. A version, configuration, authority, context, or seed-policy change
therefore changes the relevant model-set, scenario, outcome, or provenance
identity. The default path is deterministic; seeded policies bind the explicit
seed and scenario identity and never use global runtime RNG state.

The four M5-02 artifacts form a fail-closed chain:

1. `M5PaperMarketDataArchitecture`
2. `M5PaperExecutionModelDecision`
3. `M5PaperExecutionModelEvaluation`
4. `M5PaperModelProvenanceFoundation`

They preserve the M5-01 authority hashes, record 48 synthetic scenarios, and
declare `M5_PAPER_EXECUTION_MODELS_READY` with handoff
`READY_FOR_M5_PAPER_VENUE_STATE_AND_SESSION`.

This milestone proves deterministic integration, provenance, recovery inputs, and
scenario comparison only. It does not prove real fill probability, queue
position, liquidity, latency, transaction cost, or execution quality. It must not
be used to optimize H1/H2/H4 or make performance claims. PAPER and LIVE remain
disabled.
