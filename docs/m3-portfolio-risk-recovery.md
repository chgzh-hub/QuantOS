# M3-07 Portfolio/Risk Recovery

M3-03 provided a deterministic accounting transition engine, but its complete
state and applied-trade identities existed only in memory or synthetic governance
artifacts. Existing `positions` and `portfolio_snapshots` could not recover the
applied-trade ledger, sequence, policy identity, cumulative commissions, or exact
transition inputs. M3-07 therefore adds only the missing recovery boundary:
`portfolio_accounting_states` and `portfolio_accounting_transitions`.

Every state stores the validated immutable `PortfolioAccountingState` payload.
Every transition stores the exact `Trade`, accounting context, TESTING policy,
and resulting transition. State plus transition are committed atomically under a
portfolio advisory transaction lock. Exact retry returns the existing semantic
fact; conflict, partial history, or identity mismatch fails closed.

Restart recovery creates new repository/service instances, reads PostgreSQL,
validates normalized columns against self-validating payloads, and reconstructs a
`PortfolioRecoverySnapshot`. Recovery time belongs only to the recovery artifact;
it never changes the economic state hash. Deterministic replay starts from durable
sequence zero and must reproduce every transition and final state exactly.

Risk recovery continues to use the M3-06 PostgreSQL evaluation/audit/
authorization/event ledger. In-memory and Redis caches are never durable
authority. Consumed, revoked, and expired state is derived from persisted facts
after restart and cannot return to AVAILABLE because a cache was lost.
