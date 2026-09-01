"""SQLAlchemy ORM models for approved core persistence tables."""

from quantos.persistence.models.core import (
    InstrumentORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    TradeORM,
)


def register_models() -> None:
    """Explicitly document that importing this module registers Base metadata."""

__all__ = [
    "InstrumentORM",
    "OrderIntentORM",
    "OrderORM",
    "PortfolioSnapshotORM",
    "PositionORM",
    "RiskDecisionORM",
    "SignalORM",
    "TradeORM",
    "register_models",
]
