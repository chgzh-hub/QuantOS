"""Application-service boundary for future Portfolio state providers."""

from abc import abstractmethod
from datetime import datetime
from uuid import UUID

from quantos.core.models import PortfolioSnapshot
from quantos.portfolio.math import PortfolioValuation
from quantos.services import ApplicationService


class PortfolioService(ApplicationService):
    """Provide auditable state and valuation without strategy or Broker behavior."""

    @abstractmethod
    async def current_snapshot(
        self, *, portfolio_id: UUID, as_of: datetime
    ) -> PortfolioSnapshot:
        """Return one immutable portfolio state at an explicit time."""

    @abstractmethod
    async def value_snapshot(self, snapshot: PortfolioSnapshot) -> PortfolioValuation:
        """Return deterministic valuation facts for a supplied snapshot."""
