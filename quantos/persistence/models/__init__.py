"""SQLAlchemy ORM models for approved core persistence tables."""

from quantos.persistence.models.backtest import (
    BacktestArtifactORM,
    BacktestMetricsORM,
    BacktestRunORM,
)
from quantos.persistence.models.core import (
    AuditRecordORM,
    IdempotencyKeyORM,
    InstrumentORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    StrategyApprovalRecordORM,
    StrategyORM,
    StrategySpecificationORM,
    StrategyVersionORM,
    SystemStateRecordORM,
    TradeORM,
)
from quantos.persistence.models.execution import (
    ExecutionAttemptORM,
    ExecutionAuditRecordORM,
)
from quantos.persistence.models.order_lifecycle import (
    ExecutionOrderLinkORM,
    OrderLifecycleEventORM,
)
from quantos.persistence.models.recovery import (
    PortfolioAccountingStateORM,
    PortfolioAccountingTransitionORM,
)
from quantos.persistence.models.risk import (
    RiskAuditRecordORM,
    RiskAuthorizationEventORM,
    RiskAuthorizationORM,
    RiskEvaluationORM,
)


def register_models() -> None:
    """Explicitly document that importing this module registers Base metadata."""


__all__ = [
    "AuditRecordORM",
    "BacktestArtifactORM",
    "BacktestMetricsORM",
    "BacktestRunORM",
    "ExecutionAttemptORM",
    "ExecutionAuditRecordORM",
    "ExecutionOrderLinkORM",
    "IdempotencyKeyORM",
    "InstrumentORM",
    "OrderIntentORM",
    "OrderLifecycleEventORM",
    "OrderORM",
    "PortfolioAccountingStateORM",
    "PortfolioAccountingTransitionORM",
    "PortfolioSnapshotORM",
    "PositionORM",
    "RiskDecisionORM",
    "RiskAuditRecordORM",
    "RiskAuthorizationEventORM",
    "RiskAuthorizationORM",
    "RiskEvaluationORM",
    "SignalORM",
    "StrategyApprovalRecordORM",
    "StrategyORM",
    "StrategySpecificationORM",
    "StrategyVersionORM",
    "SystemStateRecordORM",
    "TradeORM",
    "register_models",
]
