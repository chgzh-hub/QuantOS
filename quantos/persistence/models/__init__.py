"""SQLAlchemy ORM models for approved core persistence tables."""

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


def register_models() -> None:
    """Explicitly document that importing this module registers Base metadata."""

__all__ = [
    "AuditRecordORM",
    "IdempotencyKeyORM",
    "InstrumentORM",
    "OrderIntentORM",
    "OrderORM",
    "PortfolioSnapshotORM",
    "PositionORM",
    "RiskDecisionORM",
    "SignalORM",
    "StrategyApprovalRecordORM",
    "StrategyORM",
    "StrategySpecificationORM",
    "StrategyVersionORM",
    "SystemStateRecordORM",
    "TradeORM",
    "register_models",
]
