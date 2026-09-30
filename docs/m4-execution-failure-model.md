# M4 Execution Failure Model

M4-01 is fail-safe: uncertainty blocks Order creation. Machine-safe codes are
returned or raised without embedding credentials, database details, payloads, or
free-form authority claims.

## Gate and authority failures

- `AUTHORIZATION_NOT_ELIGIBLE`
- `AUTHORIZATION_ALREADY_CONSUMED`
- `AUTHORIZATION_LEDGER_UNAVAILABLE`
- `AUTHORITY_MISMATCH`
- `RECOVERY_NOT_READY`
- `ENVIRONMENT_DISABLED`
- `ENVIRONMENT_NOT_AUTHORIZED`

Policy/accounting/valuation/market/operational changes map to authority mismatch
and require risk reevaluation. Cache cannot substitute for the ledger. The
current unresolved kill-switch revocation policy is not silently solved here.

## Identity and recovery anomalies

- `EXECUTION_IDENTITY_CONFLICT`
- `CONSUMED_WITHOUT_EXECUTION_FACT`
- `EXECUTION_FACT_WITH_UNCONSUMED_AUTHORIZATION`

These conditions block and require recovery or governance. No new attempt is
created to hide inconsistent durable history.

## Transaction and downstream boundaries

- `EXECUTION_TRANSACTION_FAILED`
- `ORDER_FACTORY_NOT_ENABLED`

Database integrity, validation, or persistence uncertainty fails as a sanitized
transaction failure and rolls back the start boundary. The OrderFactory remains
disabled, so a successful attempt cannot become a production Order in M4-01.

## Retry and restart

Exact semantic retry returns the durable existing attempt. A conflicting retry
fails. Post-commit acknowledgement loss is therefore recoverable without double
execution. Restart reconstructs the request, attempt, and audit from immutable
JSON payloads and verifies their identities.

The failure model covers only authorization → execution-attempt. It is not a
broker submission/fill audit and defines no broker retry behavior, client-order
identity, Order state machine, or Trade accounting behavior.
