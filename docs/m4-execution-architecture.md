# M4 Execution Architecture

M4-01 establishes an execution engineering boundary. It does not establish an
operational trading system. The state is `M4_EXECUTION_FOUNDATION_READY`; Order
lifecycle, Broker, PAPER, and LIVE remain unauthorized.

## Authority chain

The only legal chain is:

```text
durable RiskAuthorizationRecord
→ M3-08 ExecutionAuthorizationEnvelope
→ immutable ExecutionRequest
→ ExecutionEngine
→ durable ExecutionAttempt
```

A `RiskDecision.PASS`, Strategy output, cache entry, or caller assertion cannot
replace the durable authorization. ExecutionEngine does not call Strategy and
does not fork RiskEngine rules. Immediately before consumption, the repository
recovers the persisted evaluation, audit, authorization, and event history and
uses M3 `check_execution_eligibility` against current authority.

## Boundaries

- `ExecutionEngine` builds the deterministic request and applies environment,
  recovery, and durable-ledger gates.
- `ExecutionStartBundleRepository` owns the single PostgreSQL transaction.
- `OrderFactory` is a pure future conversion contract and is disabled in M4-01.
- `BrokerAdapter` is a protocol only; there is no implementation or call site.
- Existing `quantos.core.models.Order` and `Trade` remain the only core models.

`ExecutionRequest` binds authorization, envelope, effective intent, timestamp,
explicit execution policy/environment, and correlation identity. UUID5 identity
and SHA-256 semantic hash are deterministic; random process metadata, memory
addresses, and database sequence identifiers do not participate.

`ExecutionAttempt` is the first execution-side fact. Its only executable M4-01
state is `READY_FOR_ORDER_CREATION`, which means the foundation transaction
succeeded—not that an Order exists. `SUBMITTED` and `FILLED` are intentionally
absent.

## Environment authority

The default is `DISABLED`, and every start is blocked before persistence.
`SIMULATION` requires an explicit immutable `TESTING` policy and may create only
synthetic attempts and audits. Model validation rejects `PAPER` and `LIVE`.
Environment variables cannot upgrade authority.

## Traceability

M4-01 resolves the missing `execution_request_id` at the foundation level and
persists authorization → request → attempt → audit linkage. It does not claim
complete downstream traceability. These gaps remain:

- explicit strategy version on OrderIntent;
- risk decision/authorization fields on core Order;
- complete Trade upstream linkage;
- broker/client-order identity.

`ExecutionOrderLink` is an immutable application-level bridge for a future
Order, but M4-01 does not instantiate it with a production Order. Core models are
not duplicated or rewritten.

## Safety boundary

Production Order and Trade counts are zero. Broker and Provider calls are zero.
PAPER and LIVE actions are zero. Portfolio accounting is unchanged, 2027 remains
`NOT_FETCHED / NOT_OBSERVED`, and the unresolved kill-switch authorization
revocation policy remains explicitly unresolved.
