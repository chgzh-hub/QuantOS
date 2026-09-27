# M2 to M3 Portfolio/Risk Handoff

M2-08 freezes architecture requirements for M3; it does not implement M3. The
handoff state is `READY_FOR_M3_PORTFOLIO_RISK_ENGINEERING`, not
`READY_FOR_LIVE_RISK` and not `STRATEGY_APPROVED`.

## Existing domain contracts

M3 must reuse the existing immutable core models rather than creating parallel
business objects:

- `OrderIntent` in `quantos/core/models/order.py`
- `RiskDecision` in `quantos/core/models/risk.py`
- `Position` in `quantos/core/models/position.py`
- `PortfolioSnapshot` in `quantos/core/models/portfolio.py`

Each model identity in the handoff contains its canonical source path and a
deterministic JSON-schema hash.

`OrderIntent` currently contains `order_intent_id`, `strategy_id`, `symbol`,
`side`, `order_type`, `intent_type`, `created_at`, `quantity`,
`target_quantity`, `target_percent`, and `limit_price`. It supports exactly
`QUANTITY`, `TARGET_POSITION`, and `TARGET_PERCENT`; only the value matching the
intent type may be present. A LIMIT intent requires a positive limit price.
Financial values use `Decimal`, and `created_at` must be timezone-aware UTC.

The current core model does not explicitly carry `strategy_version` on
`OrderIntent`. `Order` links `order_intent_id` but not an explicit
`risk_decision_id`, while `Trade` links `order_id` without directly carrying all
upstream identities. These are recorded M3 traceability gaps; M2-08 does not
silently refactor the domain.

## TARGET_PERCENT initial path

For the Assembly engineering reference:

```text
FINAL_ON  => target_percent = 1
FINAL_OFF => target_percent = 0
```

Strategy proposes a desired target only. It does not calculate current-to-target
quantity, cash feasibility, leverage, concentration, risk limits, order slicing,
or broker execution.

## Portfolio boundary

Portfolio must provide auditable current positions, cash, equity/NAV, market
value, gross and net exposure, realized and unrealized PnL, position weights, and
target-to-current delta inputs. It does not generate strategy signals, submit to
a broker, or bypass approval governance.

`PortfolioSnapshot` keeps positions in an immutable tuple and all financial
values as `Decimal`. Existing `Position` semantics remain generic: LONG quantity
is non-negative, SHORT quantity is non-positive, and NET quantity is signed.
Current long-only, cash-only, no-leverage, and no-short behavior is a policy
constraint, not a permanent domain capability restriction.

## Non-bypassable RiskEngine boundary

Every intent entering an `ExecutionEngine` must have a bound `RiskDecision`:

```text
OrderIntent → RiskEngine → RiskDecision → ExecutionEngine
```

- PASS permits the original intent to continue.
- MODIFY requires at least one explicit modified field.
- REJECT cannot enter normal execution.

Strategy cannot create a pre-approved `Order`, call `ExecutionEngine` directly,
or call `BrokerAdapter` directly. Human approval remains higher-level governance;
AI, system processes, and automation cannot auto-approve.

## RiskPolicy requirements

M3 must introduce an explicit, versioned, deterministic, auditable `RiskPolicy`
or equivalent concept. A policy becomes immutable after use and cannot hide
thresholds in environment-dependent configuration. Given the same `OrderIntent`,
Portfolio state, approved Market context, and policy, RiskEngine must return the
same decision unless the policy explicitly identifies a dynamic external input.

M2-08 reserves rule categories only:

- Position/Exposure: position size, target percent, gross exposure, net exposure
- Capital: sufficient cash and the current no-leverage policy
- Order: positive quantity, price sanity, duplicate intent, stale intent
- Portfolio: concentration, symbol availability, holdings consistency
- Operational: kill switch, trading state, strategy permission

No production threshold is selected here. RiskEngine may consume approved market
context but cannot call a Provider itself.

## Idempotency, traceability, and operations

M3 must prevent duplicated effect from repeated intent handling, repeated risk
evaluation, retry after interruption, and duplicate Event delivery. The required
trace is `StrategyVersion → Signal → OrderIntent → RiskDecision → Order → Trade`,
including strategy ID/version and every intent, decision, order, and trade ID.

`EventBus` is in-process notification only. Domain truth, database persistence,
and EventBus notification are distinct; EventBus is not a persistent audit
ledger. New services reuse `ApplicationService` and `ServiceManager`, including
start/stop, idempotent lifecycle, startup rollback, and best-effort shutdown.

M3's initial conceptual boundaries are `PortfolioService`, `RiskEngine`,
`RiskRule`, `RiskContext`, `RiskEvaluation`, and `IntentNormalizationService`.
Kill-switch names are reserved as `STOP_NEW_ORDERS`, `CANCEL_OPEN_ORDERS`, and
`CLOSE_POSITIONS`; no live broker action is implemented.

## Research independence and Artifact

Portfolio/Risk correctness does not depend on C4 or any other strategy being
empirically validated. Synthetic `OrderIntent` fixtures and C4-generated
synthetic target states remain `ENGINEERING_ONLY`.

The append-only `M2ToM3PortfolioRiskHandoff` is bound to the M2 closure hash. Its
handoff hash is
`c20754330b5700ce8b7551421ef3be35c055be60bb6e1fedda5b6cd14ec178e9`.
