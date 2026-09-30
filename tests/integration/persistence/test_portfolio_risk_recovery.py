"""PostgreSQL integration tests for M3-07 recovery and integrity."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4, uuid5

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from quantos.config import Settings
from quantos.core.enums import Side
from quantos.core.models import Trade
from quantos.db import create_database_resources
from quantos.persistence.exceptions import RepositoryError
from quantos.persistence.models import (
    ExecutionAttemptORM,
    ExecutionAuditRecordORM,
    PortfolioAccountingStateORM,
    PortfolioAccountingTransitionORM,
    RiskAuditRecordORM,
    RiskAuthorizationEventORM,
    RiskAuthorizationORM,
    RiskEvaluationORM,
)
from quantos.persistence.repositories.portfolio_recovery import (
    SQLAlchemyPortfolioAccountingStateRepository,
)
from quantos.persistence.repositories.risk_authorization import (
    SQLAlchemyRiskAuthorizationBundleRepository,
)
from quantos.portfolio.accounting_engine import PortfolioAccountingEngine
from quantos.portfolio.accounting_enums import AccountingPositionMode
from quantos.portfolio.accounting_models import (
    AccountingInstrumentIdentity,
    PortfolioAccountingState,
    PortfolioTradeApplication,
    TradeAccountingContext,
    TradeAccountingPolicy,
)
from quantos.portfolio.accounting_synthetic import (
    SYNTHETIC_ACCOUNTING_NOW,
    m3_testing_accounting_policy,
)
from quantos.recovery.integrity import RiskLedgerIntegrityChecker
from quantos.recovery.models import LedgerIntegrityStatus
from quantos.risk.authorization import (
    AuthorizationConsumptionState,
    AuthorizationRevocationReason,
    ConsumptionAttemptStatus,
    RiskAuthorizationStatus,
)
from quantos.risk.authorization_synthetic import synthetic_authorization_bundle
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW

RECOVERY_NAMESPACE = UUID("5ed5eb61-8582-56fb-93a3-a4cc8b463dc4")


async def _clear(session_factory: object) -> None:
    typed_factory = session_factory
    async with typed_factory() as session:  # type: ignore[operator]
        for model in (
            ExecutionAuditRecordORM,
            ExecutionAttemptORM,
            PortfolioAccountingTransitionORM,
            PortfolioAccountingStateORM,
            RiskAuthorizationEventORM,
            RiskAuthorizationORM,
            RiskAuditRecordORM,
            RiskEvaluationORM,
        ):
            await session.execute(delete(model))
        await session.commit()


def _accounting_fixture() -> tuple[
    TradeAccountingPolicy,
    PortfolioAccountingState,
    tuple[tuple[Trade, TradeAccountingContext, PortfolioTradeApplication], ...],
]:
    policy = m3_testing_accounting_policy()
    initial = PortfolioAccountingState.create_initial(
        portfolio_id=uuid5(RECOVERY_NAMESPACE, "portfolio"),
        base_currency="USD",
        cash=Decimal("10000"),
        accounting_timestamp=SYNTHETIC_ACCOUNTING_NOW,
        policy=policy,
    )
    specs = ((Side.BUY, "2", "100", "1"), (Side.SELL, "1", "120", "1"))
    state = initial
    values = []
    engine = PortfolioAccountingEngine()
    for index, (side, quantity, price, commission) in enumerate(specs):
        trade = Trade(
            trade_id=uuid5(RECOVERY_NAMESPACE, f"trade:{index}"),
            order_id=uuid5(RECOVERY_NAMESPACE, f"order:{index}"),
            symbol="AAA",
            side=side,
            quantity=Decimal(quantity),
            price=Decimal(price),
            timestamp=SYNTHETIC_ACCOUNTING_NOW + timedelta(seconds=index + 1),
            commission=Decimal(commission),
            strategy_id="synthetic-m3-07",
        )
        context = TradeAccountingContext.create(
            trade_id=trade.trade_id,
            instrument=AccountingInstrumentIdentity(
                instrument_id=uuid5(RECOVERY_NAMESPACE, "AAA:XNYS"),
                symbol="AAA",
                exchange="XNYS",
                currency="USD",
            ),
            position_mode=AccountingPositionMode.DIRECTIONAL,
        )
        application = engine.apply_trade(
            prior_state=state, trade=trade, context=context, policy=policy
        )
        values.append((trade, context, application))
        state = application.state
    return policy, initial, tuple(values)


async def _persist_fixture(
    repository: SQLAlchemyPortfolioAccountingStateRepository,
) -> tuple[
    PortfolioAccountingState,
    tuple[tuple[Trade, TradeAccountingContext, PortfolioTradeApplication], ...],
]:
    policy, initial, values = _accounting_fixture()
    await repository.persist_initial(initial)
    state = initial
    for trade, context, application in values:
        await repository.persist_transition(
            prior_state=state,
            application=application,
            trade=trade,
            context=context,
            policy=policy,
        )
        state = application.state
    return initial, values


class _FailBeforeTransitionRepository(SQLAlchemyPortfolioAccountingStateRepository):
    async def _before_transition_insert(
        self, session: AsyncSession, application: PortfolioTradeApplication
    ) -> None:
        raise RuntimeError("synthetic transaction failure")


def test_restart_recovery_replay_and_ack_loss_are_exact(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            first = SQLAlchemyPortfolioAccountingStateRepository(
                resources.session_factory
            )
            initial, values = await _persist_fixture(first)
            restarted = SQLAlchemyPortfolioAccountingStateRepository(
                resources.session_factory
            )
            history = await restarted.load_history(initial.portfolio_id)
            recovered = await restarted.recover_snapshot(
                initial.portfolio_id,
                recovered_at=SYNTHETIC_ACCOUNTING_NOW + timedelta(hours=1),
            )
            replayed = await restarted.replay(initial.portfolio_id)
            assert history.latest_state == values[-1][2].state
            assert recovered.state == history.latest_state
            assert replayed == history.latest_state
            assert history.latest_state.sequence == 2
            assert len(history.latest_state.applied_trades) == 2

            policy = m3_testing_accounting_policy()
            state_before_last = values[0][2].state
            trade, context, application = values[1]
            assert (
                await restarted.persist_transition(
                    prior_state=state_before_last,
                    application=application,
                    trade=trade,
                    context=context,
                    policy=policy,
                )
                == history.latest_state
            )
            async with resources.session_factory() as session:
                states = await session.scalar(
                    select(func.count()).select_from(PortfolioAccountingStateORM)
                )
                transitions = await session.scalar(
                    select(func.count()).select_from(PortfolioAccountingTransitionORM)
                )
                assert (states, transitions) == (3, 2)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_transaction_failure_rolls_back_resulting_state_and_transition(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            policy, initial, values = _accounting_fixture()
            repository = _FailBeforeTransitionRepository(resources.session_factory)
            await repository.persist_initial(initial)
            trade, context, application = values[0]
            with pytest.raises(RuntimeError, match="synthetic transaction failure"):
                await repository.persist_transition(
                    prior_state=initial,
                    application=application,
                    trade=trade,
                    context=context,
                    policy=policy,
                )
            async with resources.session_factory() as session:
                states = await session.scalar(
                    select(func.count()).select_from(PortfolioAccountingStateORM)
                )
                transitions = await session.scalar(
                    select(func.count()).select_from(PortfolioAccountingTransitionORM)
                )
                assert (states, transitions) == (1, 0)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_concurrent_duplicate_recovery_has_one_semantic_transition(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            policy, initial, values = _accounting_fixture()
            repository = SQLAlchemyPortfolioAccountingStateRepository(
                resources.session_factory
            )
            await repository.persist_initial(initial)
            trade, context, application = values[0]
            results = await asyncio.gather(
                *(
                    SQLAlchemyPortfolioAccountingStateRepository(
                        resources.session_factory
                    ).persist_transition(
                        prior_state=initial,
                        application=application,
                        trade=trade,
                        context=context,
                        policy=policy,
                    )
                    for _ in range(2)
                )
            )
            assert results[0] == results[1] == application.state
            async with resources.session_factory() as session:
                count = await session.scalar(
                    select(func.count()).select_from(PortfolioAccountingTransitionORM)
                )
                assert count == 1
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_accounting_payload_tamper_fails_closed(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            repository = SQLAlchemyPortfolioAccountingStateRepository(
                resources.session_factory
            )
            initial, _ = await _persist_fixture(repository)
            async with resources.session_factory() as session:
                latest = await session.scalar(
                    select(PortfolioAccountingStateORM)
                    .where(
                        PortfolioAccountingStateORM.portfolio_id == initial.portfolio_id
                    )
                    .order_by(PortfolioAccountingStateORM.sequence.desc())
                )
                assert latest is not None
                payload = dict(latest.state_payload)
                payload["cash"] = "999999"
                latest.state_payload = payload
                await session.commit()
            with pytest.raises(RepositoryError):
                await repository.load_history(initial.portfolio_id)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_risk_ledger_restart_consumed_revoked_expired_and_tamper(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            repository = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            bundle = synthetic_authorization_bundle("pass")
            await repository.persist_bundle(bundle)
            assert (
                await repository.consume(
                    bundle.authorization.authorization_id,
                    consumed_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
                    authority="execution:test",
                )
                is ConsumptionAttemptStatus.CONSUMED
            )
            restarted = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            consumed = await restarted.get_by_authorization_id(
                bundle.authorization.authorization_id,
                current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2),
            )
            assert consumed is not None
            assert consumed.state.consumption_state is (
                AuthorizationConsumptionState.CONSUMED
            )
            assert (
                await RiskLedgerIntegrityChecker(resources.session_factory).check(
                    checked_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2)
                )
            ).status is LedgerIntegrityStatus.VALID

            await _clear(resources.session_factory)
            revoked_bundle = synthetic_authorization_bundle("pass")
            await repository.persist_bundle(revoked_bundle)
            await repository.revoke(
                revoked_bundle.authorization.authorization_id,
                reason=AuthorizationRevocationReason.POLICY_CHANGED,
                revoked_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
                authority="governance:test",
            )
            revoked = await restarted.get_by_authorization_id(
                revoked_bundle.authorization.authorization_id,
                current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2),
            )
            assert revoked is not None
            assert revoked.state.status is RiskAuthorizationStatus.REVOKED

            await _clear(resources.session_factory)
            expiring = synthetic_authorization_bundle("pass", ttl_seconds=10)
            await repository.persist_bundle(expiring)
            expired = await restarted.get_by_authorization_id(
                expiring.authorization.authorization_id,
                current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
            )
            assert expired is not None
            assert expired.state.status is RiskAuthorizationStatus.EXPIRED

            async with resources.session_factory() as session:
                await session.execute(
                    update(RiskAuthorizationORM)
                    .where(
                        RiskAuthorizationORM.authorization_id
                        == expiring.authorization.authorization_id
                    )
                    .values(accounting_state_hash="f" * 64)
                )
                await session.commit()
            report = await RiskLedgerIntegrityChecker(resources.session_factory).check(
                checked_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=11)
            )
            assert report.status is LedgerIntegrityStatus.HASH_MISMATCH
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_schema_prevents_orphan_authorization_event(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            async with resources.session_factory() as session:
                session.add(
                    RiskAuthorizationEventORM(
                        event_id=uuid4(),
                        authorization_id=uuid4(),
                        event_type="consumed",
                        reason_code=None,
                        authority="synthetic:test",
                        event_at=SYNTHETIC_LIMIT_NOW,
                        event_hash="f" * 64,
                        event_payload={},
                    )
                )
                with pytest.raises(IntegrityError):
                    await session.commit()
                await session.rollback()
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
