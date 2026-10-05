# M5 Paper Startup and Shutdown Runbook

The executable startup checklist runs in this order:

1. Verify runtime configuration authority.
2. Verify database availability.
3. Verify migrations are current.
4. Aggregate M3/M4 Risk and Execution readiness.
5. Verify Paper venue integrity.
6. Verify Paper runtime integrity.
7. Scan recovery state.
8. Scan reconciliation state.
9. Verify model-set authority.
10. Verify market-data authority.
11. Reload and verify governance.
12. Verify kill-switch state is known.
13. Evaluate the activation gate.

M5-06 always returns `activation_allowed=false`.

The executable shutdown checklist first stops new intake, classifies
PROCESSING events, persists a checkpoint, inspects open orders and ambiguous
operations, inspects recovery/reconciliation, records the Market Session
decision, captures final integrity, and then stops Runtime. Shutdown does not
cancel open orders and does not close a Market Session. Cancellation requires
an explicit operator request routed through the formal cancellation service.

Restart must reload durable governance and cannot infer authorization from a
previously running process.
