"""Async repository contracts that do not expose SQLAlchemy sessions."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from quantos.core.enums import AuditEntityType, OrderStatus, PositionSide
from quantos.core.models import (
    AuditRecord,
    IdempotencyAcquireResult,
    IdempotencyKey,
    Instrument,
    Order,
    OrderIntent,
    PortfolioSnapshot,
    Position,
    RiskDecision,
    Signal,
    Strategy,
    StrategyApprovalRecord,
    StrategySpecification,
    StrategyVersion,
    SystemStateRecord,
    Trade,
)


class InstrumentRepository(ABC):
    @abstractmethod
    async def add(self, entity: Instrument) -> Instrument: ...

    @abstractmethod
    async def add_many(
        self, entities: Sequence[Instrument]
    ) -> tuple[Instrument, ...]: ...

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


class AuditRepository(ABC):
    @abstractmethod
    async def append(self, record: AuditRecord) -> AuditRecord: ...

    @abstractmethod
    async def get_by_id(self, audit_id: UUID) -> AuditRecord | None: ...

    @abstractmethod
    async def list_by_correlation_id(
        self, correlation_id: UUID
    ) -> list[AuditRecord]: ...

    @abstractmethod
    async def list_by_entity(
        self, entity_type: AuditEntityType, entity_id: str
    ) -> list[AuditRecord]: ...

    @abstractmethod
    async def list_recent(self, limit: int = 100) -> list[AuditRecord]: ...


class SystemStateRepository(ABC):
    @abstractmethod
    async def append(self, record: SystemStateRecord) -> SystemStateRecord: ...

    @abstractmethod
    async def latest_for_component(
        self, component: str
    ) -> SystemStateRecord | None: ...

    @abstractmethod
    async def list_for_component(
        self, component: str
    ) -> list[SystemStateRecord]: ...

    @abstractmethod
    async def list_recent(self, limit: int = 100) -> list[SystemStateRecord]: ...


class IdempotencyRepository(ABC):
    @abstractmethod
    async def acquire(
        self, scope: str, key: str, expires_at: datetime, correlation_id: UUID
    ) -> IdempotencyAcquireResult: ...

    @abstractmethod
    async def exists(self, scope: str, key: str) -> bool: ...

    @abstractmethod
    async def get(self, scope: str, key: str) -> IdempotencyKey | None: ...

    @abstractmethod
    async def delete_expired(self, now: datetime) -> int: ...


class StrategyRepository(ABC):
    @abstractmethod
    async def add(self, entity: Strategy) -> Strategy: ...

    @abstractmethod
    async def get_by_id(self, strategy_id: UUID) -> Strategy | None: ...

    @abstractmethod
    async def get_by_code(self, strategy_code: str) -> Strategy | None: ...

    @abstractmethod
    async def list(self) -> list[Strategy]: ...


class StrategyVersionRepository(ABC):
    @abstractmethod
    async def add(self, entity: StrategyVersion) -> StrategyVersion: ...

    @abstractmethod
    async def get_by_id(
        self, strategy_version_id: UUID
    ) -> StrategyVersion | None: ...

    @abstractmethod
    async def get_by_strategy_and_version(
        self, strategy_id: UUID, version: str
    ) -> StrategyVersion | None: ...

    @abstractmethod
    async def list_by_strategy(self, strategy_id: UUID) -> list[StrategyVersion]: ...


class StrategySpecificationRepository(ABC):
    @abstractmethod
    async def add(
        self,
        strategy_version_id: UUID,
        entity: StrategySpecification,
        specification_hash: str,
    ) -> StrategySpecification: ...

    @abstractmethod
    async def get_by_strategy_version(
        self, strategy_version_id: UUID
    ) -> StrategySpecification | None: ...


class StrategyApprovalRepository(ABC):
    @abstractmethod
    async def append(
        self, entity: StrategyApprovalRecord
    ) -> StrategyApprovalRecord: ...

    @abstractmethod
    async def list_by_strategy_version(
        self, strategy_version_id: UUID
    ) -> list[StrategyApprovalRecord]: ...

    @abstractmethod
    async def latest(
        self, strategy_version_id: UUID
    ) -> StrategyApprovalRecord | None: ...
