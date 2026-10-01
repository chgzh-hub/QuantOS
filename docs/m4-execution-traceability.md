# M4-06 Execution Traceability

The durable application-level chain is queryable from RiskAuthorization through accounting. `ExecutionOrderLink`, `BrokerOrderLink`, and `TradeExecutionLink` connect the core `Order` and `Trade` objects to execution identities without changing those core domain models.

`ExecutionChainIntegrityChecker` verifies authorization/attempt, attempt/Order, Order/submission, submission/broker link, broker link/fill, fill/Trade, Trade/accounting, cumulative quantity, commission, and cancellation/reconciliation consistency. Foreign keys and unique constraints prevent most orphans; any payload/hash mismatch or missing linked fact fails closed.

Application links do not erase core-field gaps. The current traceability status retains these explicit limitations:

- OrderIntent strategy-version provenance remains application-level;
- core Order has no authorization field;
- core Trade has no upstream execution fields;
- execution request identity and deterministic client order identity are resolved;
- real broker identity semantics remain unvalidated.

The recovery audit is append-only. It records plan, issue, action, result, affected identities, timestamp, and audit hash. Durable economic history is never rewritten.
