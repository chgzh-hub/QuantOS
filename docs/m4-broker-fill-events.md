# M4 Broker Fill Events

M4-04 accepts immutable, broker-neutral, Decimal-only fill events in SIMULATION. Identity authority is `adapter identity + broker order ID + broker fill/execution ID`; an absent strong broker fill ID fails closed. Execution and receipt times are distinct UTC facts, and core Trade uses the broker execution time.

Fill quantity is a positive delta. Price is positive and commission is explicitly known and non-negative. Exact duplicates return the existing semantic result; conflicting identities fail closed. Broker sequence is preferred; otherwise monotonic execution time is required. Late earlier fills require reconciliation/resequencing and are never silently sorted.
