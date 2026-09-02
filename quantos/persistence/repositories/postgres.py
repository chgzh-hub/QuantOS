"""PostgreSQL repositories using short-lived SQLAlchemy async sessions."""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
    SystemStateRecord,
    Trade,
)
from quantos.core.time import utc_now
from quantos.db.session import session_scope
from quantos.persistence.exceptions import DuplicateEntityError, RepositoryError
from quantos.persistence.mappers import (
    audit_record_to_domain,
    audit_record_to_orm,
    idempotency_key_to_domain,
    idempotency_key_to_orm,
    instrument_to_domain,
    instrument_to_orm,
    order_intent_to_domain,
    order_intent_to_orm,
    order_to_domain,
    order_to_orm,
    portfolio_snapshot_to_domain,
    portfolio_snapshot_to_orm,
    position_to_domain,
    position_to_orm,
    risk_decision_to_domain,
    risk_decision_to_orm,
    signal_to_domain,
    signal_to_orm,
    system_state_record_to_domain,
    system_state_record_to_orm,
    trade_to_domain,
    trade_to_orm,
)
from quantos.persistence.models import (
    AuditRecordORM,
    IdempotencyKeyORM,
    InstrumentORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    SystemStateRecordORM,
    TradeORM,
)
from quantos.persistence.repositories.interfaces import (
    AuditRepository,
    IdempotencyRepository,
    InstrumentRepository,
    OrderIntentRepository,
    OrderRepository,
    PortfolioSnapshotRepository,
    PositionRepository,
    RiskDecisionRepository,
    SignalRepository,
    SystemStateRepository,
    TradeRepository,
)


class _SQLAlchemyRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) == "23505":
                raise DuplicateEntityError(
                    "An entity with the same identity already exists."
                ) from None
            raise RepositoryError("The database rejected the entity.") from None
        except SQLAlchemyError:
            raise RepositoryError("The database operation failed.") from None


class SQLAlchemyInstrumentRepository(_SQLAlchemyRepository, InstrumentRepository):
    async def add(self, entity: Instrument) -> Instrument:
        async with self._session() as session:
            session.add(instrument_to_orm(entity))
            await session.flush()
        return entity

    async def add_many(self, entities: Sequence[Instrument]) -> tuple[Instrument, ...]:
        frozen = tuple(entities)
        async with self._session() as session:
            session.add_all(instrument_to_orm(entity) for entity in frozen)
            await session.flush()
        return frozen

    async def get_by_id(self, entity_id: UUID) -> Instrument | None:
        async with self._session() as session:
            row = await session.get(InstrumentORM, entity_id)
            return None if row is None else instrument_to_domain(row)

    async def get_by_symbol_exchange(
        self, symbol: str, exchange: str
    ) -> Instrument | None:
        statement = select(InstrumentORM).where(
            InstrumentORM.symbol == symbol, InstrumentORM.exchange == exchange
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            return None if row is None else instrument_to_domain(row)

    async def list(self) -> list[Instrument]:
        statement = select(InstrumentORM).order_by(
            InstrumentORM.symbol, InstrumentORM.exchange
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [instrument_to_domain(row) for row in rows]


class SQLAlchemySignalRepository(_SQLAlchemyRepository, SignalRepository):
    async def add(self, entity: Signal) -> Signal:
        async with self._session() as session:
            session.add(signal_to_orm(entity))
            await session.flush()
        return entity

    async def get_by_id(self, entity_id: UUID) -> Signal | None:
        async with self._session() as session:
            row = await session.get(SignalORM, entity_id)
            return None if row is None else signal_to_domain(row)

    async def list_by_strategy(self, strategy_id: str) -> list[Signal]:
        statement = (
            select(SignalORM)
            .where(SignalORM.strategy_id == strategy_id)
            .order_by(SignalORM.timestamp, SignalORM.signal_id)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [signal_to_domain(row) for row in rows]

    async def list_by_symbol(self, symbol: str) -> list[Signal]:
        statement = (
            select(SignalORM)
            .where(SignalORM.symbol == symbol)
            .order_by(SignalORM.timestamp, SignalORM.signal_id)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [signal_to_domain(row) for row in rows]


class SQLAlchemyOrderIntentRepository(_SQLAlchemyRepository, OrderIntentRepository):
    async def add(self, entity: OrderIntent) -> OrderIntent:
        async with self._session() as session:
            session.add(order_intent_to_orm(entity))
            await session.flush()
        return entity

    async def get_by_id(self, entity_id: UUID) -> OrderIntent | None:
        async with self._session() as session:
            row = await session.get(OrderIntentORM, entity_id)
            return None if row is None else order_intent_to_domain(row)


class SQLAlchemyRiskDecisionRepository(_SQLAlchemyRepository, RiskDecisionRepository):
    async def add(self, entity: RiskDecision) -> RiskDecision:
        async with self._session() as session:
            session.add(risk_decision_to_orm(entity))
            await session.flush()
        return entity

    async def get_by_id(self, entity_id: UUID) -> RiskDecision | None:
        async with self._session() as session:
            row = await session.get(RiskDecisionORM, entity_id)
            return None if row is None else risk_decision_to_domain(row)

    async def list_by_order_intent(
        self, order_intent_id: UUID
    ) -> list[RiskDecision]:
        statement = (
            select(RiskDecisionORM)
            .where(RiskDecisionORM.order_intent_id == order_intent_id)
            .order_by(RiskDecisionORM.timestamp, RiskDecisionORM.risk_decision_id)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [risk_decision_to_domain(row) for row in rows]


class SQLAlchemyOrderRepository(_SQLAlchemyRepository, OrderRepository):
    async def add(self, entity: Order) -> Order:
        async with self._session() as session:
            session.add(order_to_orm(entity))
            await session.flush()
        return entity

    async def get_by_id(self, entity_id: UUID) -> Order | None:
        async with self._session() as session:
            row = await session.get(OrderORM, entity_id)
            return None if row is None else order_to_domain(row)

    async def list_by_strategy(self, strategy_id: str) -> list[Order]:
        statement = (
            select(OrderORM)
            .where(OrderORM.strategy_id == strategy_id)
            .order_by(OrderORM.created_at, OrderORM.order_id)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [order_to_domain(row) for row in rows]

    async def list_by_status(self, status: OrderStatus) -> list[Order]:
        statement = (
            select(OrderORM)
            .where(OrderORM.status == status.value)
            .order_by(OrderORM.created_at, OrderORM.order_id)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [order_to_domain(row) for row in rows]


class SQLAlchemyTradeRepository(_SQLAlchemyRepository, TradeRepository):
    async def add(self, entity: Trade) -> Trade:
        async with self._session() as session:
            session.add(trade_to_orm(entity))
            await session.flush()
        return entity

    async def get_by_id(self, entity_id: UUID) -> Trade | None:
        async with self._session() as session:
            row = await session.get(TradeORM, entity_id)
            return None if row is None else trade_to_domain(row)

    async def list_by_order(self, order_id: UUID) -> list[Trade]:
        statement = (
            select(TradeORM)
            .where(TradeORM.order_id == order_id)
            .order_by(TradeORM.timestamp, TradeORM.trade_id)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [trade_to_domain(row) for row in rows]

    async def list_by_symbol(self, symbol: str) -> list[Trade]:
        statement = (
            select(TradeORM)
            .where(TradeORM.symbol == symbol)
            .order_by(TradeORM.timestamp, TradeORM.trade_id)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [trade_to_domain(row) for row in rows]


class SQLAlchemyPositionRepository(_SQLAlchemyRepository, PositionRepository):
    async def upsert(self, portfolio_id: UUID, entity: Position) -> Position:
        statement = select(PositionORM).where(
            PositionORM.portfolio_id == portfolio_id,
            PositionORM.symbol == entity.symbol,
            PositionORM.position_side == entity.position_side.value,
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            if row is None:
                row = position_to_orm(entity, portfolio_id)
                session.add(row)
            else:
                row.quantity = entity.quantity
                row.average_price = entity.average_price
                row.market_price = entity.market_price
                row.unrealized_pnl = entity.unrealized_pnl
                row.realized_pnl = entity.realized_pnl
                row.updated_at = utc_now()
            await session.flush()
            return position_to_domain(row)

    async def get(
        self, portfolio_id: UUID, symbol: str, side: PositionSide
    ) -> Position | None:
        statement = select(PositionORM).where(
            PositionORM.portfolio_id == portfolio_id,
            PositionORM.symbol == symbol,
            PositionORM.position_side == side.value,
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            return None if row is None else position_to_domain(row)

    async def list(self, portfolio_id: UUID) -> list[Position]:
        statement = (
            select(PositionORM)
            .where(PositionORM.portfolio_id == portfolio_id)
            .order_by(PositionORM.symbol, PositionORM.position_side)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [position_to_domain(row) for row in rows]


class SQLAlchemyPortfolioSnapshotRepository(
    _SQLAlchemyRepository, PortfolioSnapshotRepository
):
    async def add(self, entity: PortfolioSnapshot) -> PortfolioSnapshot:
        async with self._session() as session:
            session.add(portfolio_snapshot_to_orm(entity))
            await session.flush()
        return entity

    async def latest(self, portfolio_id: UUID) -> PortfolioSnapshot | None:
        statement = (
            select(PortfolioSnapshotORM)
            .where(PortfolioSnapshotORM.portfolio_id == portfolio_id)
            .order_by(
                PortfolioSnapshotORM.timestamp.desc(),
                PortfolioSnapshotORM.portfolio_snapshot_id.desc(),
            )
            .limit(1)
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            return None if row is None else portfolio_snapshot_to_domain(row)

    async def list_by_time_range(
        self, portfolio_id: UUID, start: datetime, end: datetime
    ) -> list[PortfolioSnapshot]:
        statement = (
            select(PortfolioSnapshotORM)
            .where(
                PortfolioSnapshotORM.portfolio_id == portfolio_id,
                PortfolioSnapshotORM.timestamp >= start,
                PortfolioSnapshotORM.timestamp <= end,
            )
            .order_by(
                PortfolioSnapshotORM.timestamp,
                PortfolioSnapshotORM.portfolio_snapshot_id,
            )
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [portfolio_snapshot_to_domain(row) for row in rows]


class SQLAlchemyAuditRepository(_SQLAlchemyRepository, AuditRepository):
    async def append(self, record: AuditRecord) -> AuditRecord:
        async with self._session() as session:
            session.add(audit_record_to_orm(record))
            await session.flush()
        return record

    async def get_by_id(self, audit_id: UUID) -> AuditRecord | None:
        async with self._session() as session:
            row = await session.get(AuditRecordORM, audit_id)
            return None if row is None else audit_record_to_domain(row)

    async def list_by_correlation_id(
        self, correlation_id: UUID
    ) -> list[AuditRecord]:
        statement = (
            select(AuditRecordORM)
            .where(AuditRecordORM.correlation_id == correlation_id)
            .order_by(AuditRecordORM.timestamp, AuditRecordORM.audit_id)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [audit_record_to_domain(row) for row in rows]

    async def list_by_entity(
        self, entity_type: AuditEntityType, entity_id: str
    ) -> list[AuditRecord]:
        statement = (
            select(AuditRecordORM)
            .where(
                AuditRecordORM.entity_type == entity_type.value,
                AuditRecordORM.entity_id == entity_id,
            )
            .order_by(AuditRecordORM.timestamp, AuditRecordORM.audit_id)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [audit_record_to_domain(row) for row in rows]

    async def list_recent(self, limit: int = 100) -> list[AuditRecord]:
        if limit < 1:
            raise ValueError("limit must be positive")
        statement = (
            select(AuditRecordORM)
            .order_by(AuditRecordORM.timestamp.desc(), AuditRecordORM.audit_id.desc())
            .limit(limit)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [audit_record_to_domain(row) for row in rows]


class SQLAlchemySystemStateRepository(
    _SQLAlchemyRepository, SystemStateRepository
):
    async def append(self, record: SystemStateRecord) -> SystemStateRecord:
        async with self._session() as session:
            session.add(system_state_record_to_orm(record))
            await session.flush()
        return record

    async def latest_for_component(
        self, component: str
    ) -> SystemStateRecord | None:
        statement = (
            select(SystemStateRecordORM)
            .where(SystemStateRecordORM.component == component)
            .order_by(
                SystemStateRecordORM.timestamp.desc(),
                SystemStateRecordORM.state_id.desc(),
            )
            .limit(1)
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            return None if row is None else system_state_record_to_domain(row)

    async def list_for_component(
        self, component: str
    ) -> list[SystemStateRecord]:
        statement = (
            select(SystemStateRecordORM)
            .where(SystemStateRecordORM.component == component)
            .order_by(SystemStateRecordORM.timestamp, SystemStateRecordORM.state_id)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [system_state_record_to_domain(row) for row in rows]

    async def list_recent(self, limit: int = 100) -> list[SystemStateRecord]:
        if limit < 1:
            raise ValueError("limit must be positive")
        statement = (
            select(SystemStateRecordORM)
            .order_by(
                SystemStateRecordORM.timestamp.desc(),
                SystemStateRecordORM.state_id.desc(),
            )
            .limit(limit)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [system_state_record_to_domain(row) for row in rows]


class SQLAlchemyIdempotencyRepository(
    _SQLAlchemyRepository, IdempotencyRepository
):
    async def acquire(
        self, scope: str, key: str, expires_at: datetime, correlation_id: UUID
    ) -> IdempotencyAcquireResult:
        entity = IdempotencyKey(
            scope=scope,
            key=key,
            expires_at=expires_at,
            correlation_id=correlation_id,
        )
        row = idempotency_key_to_orm(entity)
        insert_statement = (
            postgresql_insert(IdempotencyKeyORM)
            .values(
                scope=row.scope,
                key=row.key,
                created_at=row.created_at,
                expires_at=row.expires_at,
                correlation_id=row.correlation_id,
            )
            .on_conflict_do_nothing(index_elements=["scope", "key"])
            .returning(IdempotencyKeyORM.correlation_id)
        )
        async with self._session() as session:
            inserted_correlation_id = (
                await session.execute(insert_statement)
            ).scalar_one_or_none()
            if inserted_correlation_id is not None:
                return IdempotencyAcquireResult(acquired=True)

            existing_statement = select(IdempotencyKeyORM.correlation_id).where(
                IdempotencyKeyORM.scope == scope,
                IdempotencyKeyORM.key == key,
            )
            existing_correlation_id = (
                await session.execute(existing_statement)
            ).scalar_one_or_none()
            return IdempotencyAcquireResult(
                acquired=False,
                existing_correlation_id=existing_correlation_id,
            )

    async def exists(self, scope: str, key: str) -> bool:
        statement = select(IdempotencyKeyORM.key).where(
            IdempotencyKeyORM.scope == scope,
            IdempotencyKeyORM.key == key,
        )
        async with self._session() as session:
            return (await session.execute(statement)).scalar_one_or_none() is not None

    async def get(self, scope: str, key: str) -> IdempotencyKey | None:
        statement = select(IdempotencyKeyORM).where(
            IdempotencyKeyORM.scope == scope,
            IdempotencyKeyORM.key == key,
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            return None if row is None else idempotency_key_to_domain(row)

    async def delete_expired(self, now: datetime) -> int:
        statement = (
            delete(IdempotencyKeyORM)
            .where(IdempotencyKeyORM.expires_at <= now)
            .returning(IdempotencyKeyORM.key)
        )
        async with self._session() as session:
            deleted_keys = (await session.scalars(statement)).all()
            return len(deleted_keys)
