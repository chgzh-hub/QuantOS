"""Async repository contracts and PostgreSQL implementations."""

from quantos.persistence.repositories.interfaces import (
    InstrumentRepository,
    OrderIntentRepository,
    OrderRepository,
    PortfolioSnapshotRepository,
    PositionRepository,
    RiskDecisionRepository,
    SignalRepository,
    TradeRepository,
)
from quantos.persistence.repositories.postgres import (
    SQLAlchemyInstrumentRepository,
    SQLAlchemyOrderIntentRepository,
    SQLAlchemyOrderRepository,
    SQLAlchemyPortfolioSnapshotRepository,
    SQLAlchemyPositionRepository,
    SQLAlchemyRiskDecisionRepository,
    SQLAlchemySignalRepository,
    SQLAlchemyTradeRepository,
)

__all__ = [
    "InstrumentRepository",
    "OrderIntentRepository",
    "OrderRepository",
    "PortfolioSnapshotRepository",
    "PositionRepository",
    "RiskDecisionRepository",
    "SQLAlchemyInstrumentRepository",
    "SQLAlchemyOrderIntentRepository",
    "SQLAlchemyOrderRepository",
    "SQLAlchemyPortfolioSnapshotRepository",
    "SQLAlchemyPositionRepository",
    "SQLAlchemyRiskDecisionRepository",
    "SQLAlchemySignalRepository",
    "SQLAlchemyTradeRepository",
    "SignalRepository",
    "TradeRepository",
]
