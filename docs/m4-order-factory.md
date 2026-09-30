# M4-02 Order Factory

M4-02 converts one durable `READY_FOR_ORDER_CREATION` execution attempt into the
existing core `Order` model. The factory is pure: it has no database, provider,
RiskEngine, or Broker access.

The effective `ExecutionRequest` intent is authoritative. An
`ExecutableOrderInstruction` binds that intent and request to the already
authorized risk-context and projected-facts hashes. Its positive quantity comes
from the authorized projected quantity delta; target percentages and target
positions are never normalized again inside the factory.

`OrderFactoryPolicy` is immutable and limited to explicit TESTING/SIMULATION.
MARKET and LIMIT orders are allowed. Quantity must already be an exact
instrument lot multiple and LIMIT price an exact tick multiple. The factory
does not round, floor, quantize, change side, or otherwise modify economic
intent. A required economic change must return to risk evaluation and obtain a
new authorization.

Order identity is deterministic UUID5 over execution attempt, request,
instruction, and factory-policy identity. The database additionally enforces
one `execution_attempt_id` to at most one `order_id`. Creation writes the core
Order snapshot, `ExecutionOrderLink`, and initial CREATED event in one
transaction. A retry after acknowledgement loss returns that same Order.

M4-02 performs no Broker submission and creates no Trade.
