"""Portfolio application boundary and deterministic valuation implementation."""

from abc import ABC, abstractmethod
from datetime import datetime

from quantos.core.models import PortfolioSnapshot
from quantos.portfolio.engine import PortfolioValuationEngine
from quantos.portfolio.models import (
    CashBalance,
    PortfolioMarketContext,
    PortfolioValuation,
    PortfolioValuationPolicy,
)
from quantos.services import ApplicationService


class PortfolioService(ApplicationService, ABC):
    """Value internal QuantOS state without assuming future Broker truth."""

    @abstractmethod
    async def value_snapshot(
        self,
        *,
        snapshot: PortfolioSnapshot,
        cash: CashBalance,
        market_context: PortfolioMarketContext,
        policy: PortfolioValuationPolicy,
        valuation_timestamp: datetime,
    ) -> PortfolioValuation:
        """Return one immutable, deterministic portfolio state."""

    @abstractmethod
    def validate_snapshot_consistency(self, snapshot: PortfolioSnapshot) -> None:
        """Fail safe when source accounting facts are inconsistent."""


class DeterministicPortfolioService(PortfolioService):
    """Resource-free M3 valuation service with no persistence or external calls."""

    def __init__(self, engine: PortfolioValuationEngine | None = None) -> None:
        self._engine = engine or PortfolioValuationEngine()
        self._started = False

    @property
    def started(self) -> bool:
        return self._started

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self._started = False

    async def value_snapshot(
        self,
        *,
        snapshot: PortfolioSnapshot,
        cash: CashBalance,
        market_context: PortfolioMarketContext,
        policy: PortfolioValuationPolicy,
        valuation_timestamp: datetime,
    ) -> PortfolioValuation:
        return self._engine.value(
            snapshot=snapshot,
            cash=cash,
            market_context=market_context,
            policy=policy,
            valuation_timestamp=valuation_timestamp,
        )

    def validate_snapshot_consistency(self, snapshot: PortfolioSnapshot) -> None:
        self._engine.validate_snapshot_consistency(snapshot)
