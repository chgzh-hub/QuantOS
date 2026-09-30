# M4-02 Order Traceability

The durable chain is:

```text
authorization_id
→ execution_request_id
→ execution_attempt_id
→ order_id
```

`execution_order_links` stores the existing M4-01 `ExecutionOrderLink` plus the
factory instruction, policy, initial Order, and their hashes. Before creation,
the repository locks the execution attempt, checks its immutable request,
requires a durable CONSUMED authorization event, and verifies that the
instruction references the authorized original or modified context.

The core Order intentionally remains reused and does not gain authorization or
risk-decision fields. Therefore the prior Order authority gap is now
`APPLICATION_LEVEL_AUTHORIZATION_LINKAGE_READY_CORE_FIELD_ABSENT`, not fully
resolved. OrderIntent strategy-version linkage, Trade upstream linkage, and
broker/client-order identity remain unresolved. M4-02 has no Broker and creates
no Trade.

The resulting governance state is `M4_ORDER_LIFECYCLE_FOUNDATION_READY`. It is
not Broker submission, fill/accounting, PAPER, or LIVE readiness.
