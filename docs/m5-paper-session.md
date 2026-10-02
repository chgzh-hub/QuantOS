# M5-03 Paper Venue Session

`PaperVenueSession` deterministically binds venue, PaperAccount, execution policy,
execution model set, market-data authority, randomness policy, scenario authority,
and an explicit UTC opening time. Process IDs, row IDs, wall-clock calls, and
memory addresses never participate in identity.

Session authority is immutable. A policy, model-set, market-authority, randomness,
account, or venue change requires a new session. Restart reloads the exact prior
identity; it never silently rebinds an old session.

States are `OPEN`, `CLOSED`, `RECOVERY_REQUIRED`, and `FAILED`. Closing is blocked
while nonterminal venue orders exist. A closed session cannot accept orders,
fills, or cancellations and cannot be reopened; a new semantic session is
required. Multiple sessions may use one PaperAccount, while order identity is
scoped by the deterministic session identity.

Session opening and closing use explicit UTC fixture times. Database timestamps
are operational audit fields only and never determine economic results.
