# M4 Trade Traceability

The durable application chain is Authorization → ExecutionRequest → ExecutionAttempt → Order → Submission → ClientOrderID → BrokerOrderID → Fill → core Trade → AccountingTransition. `TradeExecutionLink` provides the reverse fill/Trade relationship without changing the existing core Trade model.

The remaining core-field gap is `APPLICATION_LEVEL_UPSTREAM_LINKAGE_READY_CORE_FIELDS_STILL_ABSENT`. OrderIntent strategy-version linkage remains unresolved. Cancellation/fill race authority remains `CANCEL_FILL_RACE_POLICY_UNRESOLVED`; uncertain late fills are blocked for reconciliation. Real broker, PAPER, and LIVE semantics remain unvalidated and out of scope.
