# M5 Paper Operator Controls

Supported typed requests are:

- `REQUEST_START`
- `REQUEST_PAUSE`
- `REQUEST_RESUME`
- `REQUEST_STOP`
- `REQUEST_RECONCILIATION`
- `REQUEST_RECOVERY_CHECK`
- `REQUEST_SESSION_CLOSE`

Each request carries an opaque operator ID, explicit target, timestamp,
authority snapshot, reason, and deterministic identity. Commands are requests,
not state mutations. They route to Runtime, Market Session, Cancellation,
Reconciliation, or Recovery services; normal operation never uses raw database
updates.

Duplicate command identity is audited without repeating the routed action.
Operator audit records are immutable and contain no password, token, or other
authentication secret.

Operators must know how to inspect readiness blockers, open orders, fills,
Trades, accounting sequence, reconciliation, recovery, and kill switches
before requesting a state change.
