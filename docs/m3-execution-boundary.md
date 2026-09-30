# M3 Execution Boundary

M3-08 freezes requirements and grants no execution permission.

- `RiskDecision.PASS` in memory is not authority.
- Durable authorization, audit linkage, and current authority match are required.
- Eligibility is rechecked immediately before atomic single-use consumption.
- Risk cache never authorizes execution.
- Recovery/degraded/unavailable states block new execution handoff.
- Modified decisions may hand off only the effective modified intent.
- PAPER and LIVE must use the same Portfolio/Risk authorization boundary.
- Strategy and RiskEngine may never call BrokerAdapter directly.

The current execution environment is `DISABLED`. Future environments must be
explicitly governed as DISABLED, SIMULATION, PAPER, or LIVE; environment variables
must never silently escalate to LIVE.

STOP_NEW_ORDERS participates in the pre-consumption operational-state recheck.
CANCEL_OPEN_ORDERS and CLOSE_POSITIONS remain future execution-control concerns.
`KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED` remains unresolved.

M4 must address pre-submission crash recovery, post-submission acknowledgement
loss, Broker/client-order idempotency, consumed-authorization recovery, and order/
trade reconciliation without selecting a Broker in M3-08.
