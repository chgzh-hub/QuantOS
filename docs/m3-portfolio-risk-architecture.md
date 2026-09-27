# M3 Portfolio/Risk Architecture

M3-01 establishes the application boundary between strategy intent, portfolio state,
machine risk evaluation, and future execution. It is an engineering foundation only:
it does not approve a strategy, create a production order, call a broker, or enable
paper/live trading.

## Authority and canonical flow

The foundation is authorized by the frozen M2 engineering closure and M2-to-M3
handoff artifacts. The only permitted flow is:

```text
Strategy -> Signal / State -> OrderIntent -> RiskEngine -> RiskDecision
         -> ExecutionEngine -> BrokerAdapter
```

`RiskEngine` is non-bypassable. Strategy code ends at `OrderIntent`; neither a
strategy nor an `OrderIntent` may call `ExecutionEngine` or `BrokerAdapter` directly.
A machine `PASS` is not human approval, strategy approval, paper authorization, or
live authorization.

## Module boundaries

- `PortfolioService` owns the application-service boundary for obtaining immutable
  portfolio state and deterministic valuation facts.
- `IntentNormalizationService` translates `QUANTITY`, `TARGET_POSITION`, and
  `TARGET_PERCENT` intent semantics into one risk-facing representation. It does not
  create an order.
- `RiskContext` binds the intent, normalized intent, portfolio snapshot, approved
  market context, policy authority, evaluation time, idempotency identity, and
  traceability facts.
- `RiskPolicy` declares an explicit ordered registry of versioned rules and current
  policy constraints.
- `RiskRule` is deterministic and side-effect free.
- `RiskEngine` validates policy authority, evaluates rules in declared order,
  aggregates their outcomes, and produces one deterministic `RiskEvaluation` and
  `RiskDecision`.
- Execution and broker behavior are deliberately outside M3-01.

The existing `OrderIntent`, `RiskDecision`, `Position`, `PortfolioSnapshot`, and
`Event` domain objects are reused. `ApplicationService`, `ServiceManager`, and
`EventBus` remain infrastructure building blocks. EventBus is only in-process
notification and is not an audit source of truth.

## Portfolio boundary

`PortfolioService` exposes an asynchronous state/valuation contract but M3-01 does
not implement database access or event-driven portfolio mutation. The pure portfolio
math layer computes market value, equity, gross exposure, net exposure, and position
weights with `Decimal`. Undefined zero-equity weights raise an explicit error rather
than returning NaN, infinity, or a guessed value.

The generic math layer can represent negative positions. Long-only, cash-only,
no-leverage, and no-short behavior belongs to the current `RiskPolicy`; it is not a
permanent limitation of the domain model.

## Traceability gaps

M3-01 records rather than hides three existing linkage gaps:

1. `OrderIntent` has no explicit `strategy_version`.
2. `Order` has no explicit `risk_decision_id`.
3. `Trade` does not directly carry every upstream identity.

The first two must be resolved during domain review before execution integration;
the third must be resolved before persistent execution audit. M3-01 does not perform
a broad domain or database migration.

## Frozen architecture artifact

- readiness: `M3_PORTFOLIO_RISK_FOUNDATION_READY`
- architecture hash: `780328a7b316c6029c73d1b3f9fa842ddc1a5960d04044014423a3411c89b557`
- database migration: `NONE`
- production order, trade, approval, paper/live, provider, and 2027 access counts: `0`
