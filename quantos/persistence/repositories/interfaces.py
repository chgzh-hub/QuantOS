"""Async repository contracts that do not expose SQLAlchemy sessions."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from quantos.core.enums import OrderStatus, PositionSide
from quantos.core.models import (
    Instrument,
    Order,
    OrderIntent,
    PortfolioSnapshot,
    Position,
    RiskDecision,
    Signal,
    Trade,
)


class InstrumentRepository(ABC):
    @abstractmethod
    async def add(self, entity: Instrument) -> Instrument: ...

    @abstractmethod
    async def get_by_id(self, entity_id: UUID) -> Instrument | None: ...

    @abstractmethod
    async def get_by_symbol_exchange(
        self, symbol: str, exchange: str
    ) -> Instrument | None: ...

    @abstractmethod
    async def list(self) -> list[Instrument]: ...


class SignalRepository(ABC):
    @abstractmethod
    async def add(self, entity: Signal) -> Signal: ...

    @abstractmethod
    async def get_by_id(self, entity_id: UUID) -> Signal | None: ...

    @abstractmethod
    async def list_by_strategy(self, strategy_id: str) -> list[Signal]: ...

    @abstractmethod
    async def list_by_symbol(self, symbol: str) -> list[Signal]: ...


class OrderIntentRepository(ABC):
    @abstractmethod
    async def add(self, entity: OrderIntent) -> OrderIntent: ...

    @abstractmethod
    async def get_by_id(self, entity_id: UUID) -> OrderIntent | None: ...


class RiskDecisionRepository(ABC):
    @abstractmethod
    async def add(self, entity: RiskDecision) -> RiskDecision: ...

    @abstractmethod
    async def get_by_id(self, entity_id: UUID) -> RiskDecision | None: ...

    @abstractmethod
    async def list_by_order_intent(
        self, order_intent_id: UUID
    ) -> list[RiskDecision]: ...


class OrderRepository(ABC):
    @abstractmethod
    async def add(self, entity: Order) -> Order: ...

    @abstractmethod
    async def get_by_id(self, entity_id: UUID) -> Order | None: ...

    @abstractmethod
    async def list_by_strategy(self, strategy_id: str) -> list[Order]: ...

    @abstractmethod
    async def list_by_status(self, status: OrderStatus) -> list[Order]: ...


class TradeRepository(ABC):
    @abstractmethod
    async def add(self, entity: Trade) -> Trade: ...

    @abstractmethod
    async def get_by_id(self, entity_id: UUID) -> Trade | None: ...

    @abstractmethod
    async def list_by_order(self, order_id: UUID) -> list[Trade]: ...

    @abstractmethod
    async def list_by_symbol(self, symbol: str) -> list[Trade]: ...


class PositionRepository(ABC):
    @abstractmethod
    async def upsert(self, portfolio_id: UUID, entity: Position) -> Position: ...

    @abstractmethod
    async def get(
        self, portfolio_id: UUID, symbol: str, side: PositionSide
    ) -> Position | None: ...

    @abstractmethod
    async def list(self, portfolio_id: UUID) -> list[Position]: ...


class PortfolioSnapshotRepository(ABC):
    @abstractmethod
    async def add(self, entity: PortfolioSnapshot) -> PortfolioSnapshot: ...

    @abstractmethod
    async def latest(self, portfolio_id: UUID) -> PortfolioSnapshot | None: ...

    @abstractmethod
    async def list_by_time_range(
        self, portfolio_id: UUID, start: datetime, end: datetime
    ) -> list[PortfolioSnapshot]: ...
