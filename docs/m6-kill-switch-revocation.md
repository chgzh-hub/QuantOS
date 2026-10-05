# M6 Kill-Switch Authorization Revocation

M6-01 reuses the existing append-only `RiskAuthorization` ledger. It does not
create a second authorization or revocation system.

`STOP_NEW_ORDERS` enumerates currently eligible, unconsumed authorizations and
uses the existing row-locked repository `revoke()` operation. A dedicated
append-only audit record binds authorization identity, kill-switch event and
correlation identity, policy hash, before/after eligibility, and effective UTC
time. Exact audit retries are idempotent; conflicting retries fail closed.

Consume and revoke compete for the same database row lock. If consume commits
first, its historical execution start is retained and revoke cannot undo Orders,
Fills, Trades, or accounting. If revoke commits first, consume returns
`REVOKED`. A revoked authorization can never subsequently become consumed.

`CANCEL_OPEN_ORDERS` routes to the formal cancellation boundary; revoking
authorization is not cancellation. Automated `CLOSE_POSITIONS` remains
unimplemented and is explicitly different from cancellation. No liquidation
shortcut is provided.
