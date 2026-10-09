# M6-06 Local Provider Runtime Setup

M6-06 converts the M6-05 contracts into local setup and diagnostic tools. The
default provider doctor performs configuration inspection only and makes zero
network calls. `--smoke` is explicit and can access only market-data endpoints.

The Alpaca boundary accepts only the market-data endpoint and rejects the
Alpaca Trading API host. The Windows QMT gateway loads only XtData, has a
localhost default, rejects unauthenticated public binding, creates a new boot
identity on each restart, and exposes separate health and readiness states.

Current local discovery found neither complete QMT nor complete Alpaca
configuration. Real smokes therefore remain `NOT_RUN_CONFIGURATION_MISSING`;
the Windows-only QMT smoke is also `NOT_RUN_ENVIRONMENT_UNAVAILABLE` in the
current Mac task. These states are not real-provider PASS results.

Formal metadata, mappings, official market-rule evidence, and all four
instrument readiness records remain pending. Smoke evidence cannot create a
governance approval or activation authority. `PAPER_ACTIVATION_AUTHORIZED = NO`,
`PAPER_ENABLED = NO`, and `LIVE_ENABLED = NO`.
