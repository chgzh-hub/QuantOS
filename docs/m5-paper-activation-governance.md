# M5 Paper Activation Governance

Paper implementation readiness is not Paper operating authority.

Future activation requires a new immutable governance version, an opaque human
approver reference, an effective window, and exact binding to PaperAccount,
PaperVenue, PaperExecutionPolicy, PaperExecutionModelSet,
MarketDataAuthority, and RuntimePolicy. Any authority change invalidates the
old approval. Environment variables, tests, AI output, and prior runtime
history cannot approve PAPER.

Approval states are `NOT_AUTHORIZED`, `APPROVED`, `SUSPENDED`, `REVOKED`, and
`EXPIRED`. M5-06 creates only the model and approved-shape tests; it creates no
effective activation authority. An activation dry run may report that a
future request would pass technical review, but never changes execution mode.

PAPER and LIVE are distinct governance domains. A Paper approval can never be
used as LIVE authority.
