"""M5-03 restart-safe durable paper venue through the existing M4 chain."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete

from quantos.config import Settings
from quantos.core.enums import OrderStatus
from quantos.db import create_database_resources
from quantos.execution.broker_fill import BrokerFillPolicy, FillIdentityPolicy
from quantos.execution.broker_submission import BrokerSubmissionPolicy
from quantos.execution.fill_service import FillIngestionService
from quantos.execution.paper import (
    PaperFillBehavior,
    PaperMarketState,
    PaperRandomnessPolicy,
)
from quantos.execution.paper_execution_models import (
    DeterministicPaperFillModelV2,
    FixedLatencySyntheticModelV2,
    NoSlippageSyntheticModel,
    PaperCommissionModelV2,
    PaperCommissionUnit,
    PaperExecutionModelEngineV2,
    PaperExecutionModelSet,
    PaperExecutionPolicyV2,
    PaperExecutionScenarioV2,
    PaperMarketContextSequence,
    PaperMarketContextV2,
    PaperMarketDataAuthority,
    PaperMarketFreshnessPolicy,
    PaperMarketSourceType,
    PaperPriceSourcePolicy,
)
from quantos.execution.paper_venue import (
    DurablePaperVenueOrderStatus,
    PaperVenueError,
    PaperVenueErrorCode,
    PaperVenueLocalFacts,
    PaperVenueOrder,
    PaperVenueReadinessState,
    PaperVenueReconciliationOutcome,
    PaperVenueSession,
)
from quantos.execution.paper_venue_service import (
    DurablePaperBrokerAdapter,
    PaperVenueRecoveryService,
    PaperVenueSessionService,
)
from quantos.execution.submission_service import BrokerSubmissionService
from quantos.persistence.models.paper_venue import (
    PaperVenueEventORM,
    PaperVenueFillORM,
    PaperVenueOrderORM,
    PaperVenueSessionORM,
)
from quantos.persistence.repositories.broker_fill import SQLAlchemyFillTradeRepository
from quantos.persistence.repositories.broker_submission import (
    SQLAlchemyBrokerSubmissionRepository,
)
from quantos.persistence.repositories.order_lifecycle import (
    SQLAlchemyOrderLifecycleRepository,
)
from quantos.persistence.repositories.paper_venue import (
    SQLAlchemyPaperVenueRepository,
)
from quantos.persistence.repositories.portfolio_recovery import (
    SQLAlchemyPortfolioAccountingStateRepository,
)
from quantos.portfolio.accounting_models import (
    AccountingInstrumentIdentity,
    PortfolioAccountingState,
    TradeAccountingPolicy,
)
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW
from tests.integration.persistence.test_broker_fill import PORTFOLIO_ID, _clear_all
from tests.integration.persistence.test_order_lifecycle import _create, _setup
from tests.integration.persistence.test_paper_broker_foundation import _paper_stack


async def _clear_venue(factory: object) -> None:
    typed = factory
    async with typed() as session:  # type: ignore[operator]
        for model in (
            PaperVenueEventORM,
            PaperVenueFillORM,
            PaperVenueOrderORM,
            PaperVenueSessionORM,
        ):
            await session.execute(delete(model))
        await session.commit()


def test_durable_restart_partial_fill_recovery_and_m4_accounting(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        await _clear_venue(resources.session_factory)
        await _clear_all(resources.session_factory)
        try:
            setup = await _setup(resources.session_factory)
            orders = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            created = await _create(orders, setup)
            legacy = _paper_stack(
                created,
                fill_behavior=PaperFillBehavior.NO_FILL,
                fractions=(),
            )
            freshness = PaperMarketFreshnessPolicy.create_testing(
                version="1.0.0", max_age_seconds=60
            )
            instrument_key = (
                f"{created.current_order.symbol}@{created.instruction.exchange}"
            )
            authority = PaperMarketDataAuthority.create_testing(
                version="1.0.0",
                source_type=PaperMarketSourceType.SYNTHETIC_QUOTE,
                allowed_instruments=(instrument_key,),
                market_data_schema_identity="paper-market-context-v2",
                freshness=freshness,
                provenance={"fixture": "m5-03-integration", "provider_calls": 0},
            )
            contexts = tuple(
                PaperMarketContextV2.create(
                    instrument_id=str(created.instruction.instrument_id),
                    symbol=created.current_order.symbol,
                    exchange=created.instruction.exchange,
                    market_timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=4 + index),
                    received_timestamp=SYNTHETIC_LIMIT_NOW
                    + timedelta(seconds=4 + index),
                    sequence=index + 1,
                    market_state=PaperMarketState.OPEN,
                    authority=authority,
                    freshness=freshness,
                    bid=Decimal("9.99"),
                    ask=Decimal("10"),
                    bid_size=Decimal("1000"),
                    ask_size=Decimal("1000"),
                )
                for index in range(3)
            )
            context_sequence = PaperMarketContextSequence.create(contexts)
            randomness = PaperRandomnessPolicy.deterministic(model_version="2.0.0")
            fill_model = DeterministicPaperFillModelV2(
                price_source_policy=PaperPriceSourcePolicy.QUOTE_REQUIRED
            )
            slippage = NoSlippageSyntheticModel()
            latency = FixedLatencySyntheticModelV2(
                submission_ms=10, fill_ms=20, cancellation_ms=10
            )
            commission = PaperCommissionModelV2(
                unit=PaperCommissionUnit.ABSOLUTE_CURRENCY_PER_FILL,
                value=Decimal("0.25"),
            )
            model_set = PaperExecutionModelSet.create(
                fill=fill_model,
                slippage=slippage,
                latency=latency,
                commission=commission,
                randomness=randomness,
                authority=authority,
            )
            policy = PaperExecutionPolicyV2.create_testing(
                version="2.0.0",
                base_policy_hash=legacy.adapter.policy.policy_hash,
                model_set=model_set,
            )
            venue_repository = SQLAlchemyPaperVenueRepository(resources.session_factory)
            venue_session = await PaperVenueSessionService(venue_repository).open(
                venue=legacy.adapter.venue,
                account=legacy.adapter.account,
                execution_policy=policy,
                execution_model_set_hash=model_set.model_set_hash,
                market_authority=authority,
                randomness=randomness,
                scenario_authority=legacy.adapter.scenario.scenario_hash,
                opened_at=SYNTHETIC_LIMIT_NOW,
            )
            model_engine = PaperExecutionModelEngineV2(
                fill_model=fill_model,
                slippage_model=slippage,
                latency_model=latency,
                commission_model=commission,
                model_set=model_set,
            )
            durable = DurablePaperBrokerAdapter(
                repository=venue_repository,
                session=venue_session,
                venue=legacy.adapter.venue,
                account=legacy.adapter.account,
                base_scenario=legacy.adapter.scenario,
                model_engine=model_engine,
            )
            submitted = await BrokerSubmissionService(
                repository=SQLAlchemyBrokerSubmissionRepository(
                    resources.session_factory
                ),
                order_repository=orders,
            ).submit(
                order_id=created.current_order.order_id,
                adapter=durable,
                policy=BrokerSubmissionPolicy.create_testing(
                    version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
                ),
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            assert submitted.broker_link is not None
            exact_retry = await durable.submit_order(submitted.request)
            assert exact_retry.broker_order_id == submitted.broker_link.broker_order_id
            conflicting = submitted.request.model_copy(
                update={"request_hash": "f" * 64}
            )
            with pytest.raises(PaperVenueError) as caught:
                await durable.submit_order(conflicting)
            assert caught.value.code is (
                PaperVenueErrorCode.PAPER_VENUE_ORDER_IDENTITY_CONFLICT
            )
            execution_scenario = PaperExecutionScenarioV2.create(
                paper_account_hash=legacy.adapter.account.account_hash,
                venue_identity_hash=legacy.adapter.venue.venue_hash,
                policy=policy,
                model_set=model_set,
                sequence=context_sequence,
                randomness=randomness,
                decision_time=contexts[-1].market_timestamp,
                fill_fractions=(Decimal("0.3"), Decimal("0.4"), Decimal("0.3")),
            )
            identity_policy = FillIdentityPolicy.create_testing(version="1.0.0")
            fill_policy = BrokerFillPolicy.create_testing(
                version="1.0.0",
                adapter=durable.identity,
                identity_policy=identity_policy,
                created_at=SYNTHETIC_LIMIT_NOW,
            )
            accounting_policy = TradeAccountingPolicy.create_testing(
                version="1.0.0",
                name="M5-03 durable synthetic accounting",
                base_currency="USD",
                created_at=SYNTHETIC_LIMIT_NOW,
            )
            state = PortfolioAccountingState.create_initial(
                portfolio_id=PORTFOLIO_ID,
                base_currency="USD",
                cash=Decimal("1000000"),
                accounting_timestamp=SYNTHETIC_LIMIT_NOW,
                policy=accounting_policy,
            )
            await SQLAlchemyPortfolioAccountingStateRepository(
                resources.session_factory
            ).persist_initial(state)
            instrument = AccountingInstrumentIdentity(
                instrument_id=created.instruction.instrument_id,
                symbol=created.current_order.symbol,
                exchange=created.instruction.exchange,
                currency="USD",
            )
            fill_service = FillIngestionService(
                SQLAlchemyFillTradeRepository(resources.session_factory)
            )
            remaining = submitted.request.quantity
            fill_ids: list[str] = []
            for index, context in enumerate(contexts):
                if index == 1:
                    reloaded_session = await venue_repository.get_session(
                        venue_session.session_id
                    )
                    assert reloaded_session is not None
                    durable = DurablePaperBrokerAdapter(
                        repository=SQLAlchemyPaperVenueRepository(
                            resources.session_factory
                        ),
                        session=reloaded_session,
                        venue=legacy.adapter.venue,
                        account=legacy.adapter.account,
                        base_scenario=legacy.adapter.scenario,
                        model_engine=model_engine,
                    )
                    status = await durable.get_order_status(
                        submitted.request.client_order_id
                    )
                    assert (
                        status.broker_order_id == submitted.broker_link.broker_order_id
                    )
                outcome = await durable.generate_and_persist_fill(
                    request=submitted.request,
                    context=context,
                    freshness=freshness,
                    authority=authority,
                    policy=policy,
                    scenario=execution_scenario,
                    sequence=context_sequence,
                    remaining_quantity=remaining,
                    fill_sequence=index + 1,
                )
                assert outcome.fill is not None
                fill_ids.append(outcome.fill.broker_fill_id)
                applied = await fill_service.ingest(
                    fill=outcome.fill,
                    fill_policy=fill_policy,
                    identity_policy=identity_policy,
                    prior_state=state,
                    instrument=instrument,
                    accounting_policy=accounting_policy,
                )
                state = applied.accounting.state
                remaining -= outcome.fill.fill_quantity
            snapshot = await venue_repository.snapshot(venue_session.session_id)
            assert len(snapshot.fills) == 3
            assert snapshot.orders[0].status is DurablePaperVenueOrderStatus.FILLED
            assert snapshot.orders[0].filled_quantity == submitted.request.quantity
            assert state.sequence == 3
            assert state.cumulative_commission == Decimal("0.75")
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert current is not None
            assert current.current_order.status is OrderStatus.FILLED
            local = PaperVenueLocalFacts(
                session_id=venue_session.session_id,
                submitted_client_order_ids=(submitted.request.client_order_id,),
                local_order_statuses={
                    str(created.current_order.order_id): OrderStatus.FILLED
                },
                broker_fill_ids=tuple(fill_ids),
                trade_broker_fill_ids=tuple(fill_ids),
            )
            _, reconciliation, plan, readiness, audit = await PaperVenueRecoveryService(
                venue_repository
            ).inspect(venue_session.session_id, local=local)
            assert reconciliation.outcome is PaperVenueReconciliationOutcome.CONSISTENT
            assert not plan.detected_issues
            assert readiness.state is (
                PaperVenueReadinessState.READY_FOR_ENGINEERING_SIMULATION
            )
            assert audit.fill_hashes == tuple(fill.fill_hash for fill in snapshot.fills)
            replayed = await durable.reemit_existing_fill(fill_ids[0])
            duplicate = await fill_service.ingest(
                fill=replayed,
                fill_policy=fill_policy,
                identity_policy=identity_policy,
                prior_state=state,
                instrument=instrument,
                accounting_policy=accounting_policy,
            )
            assert duplicate.accounting.state.sequence == 1
        finally:
            await _clear_venue(resources.session_factory)
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_session_close_blocks_open_orders_and_closed_session_rejects_submit(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        await _clear_venue(resources.session_factory)
        await _clear_all(resources.session_factory)
        try:
            setup = await _setup(resources.session_factory)
            orders = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            created = await _create(orders, setup)
            legacy = _paper_stack(
                created,
                fill_behavior=PaperFillBehavior.NO_FILL,
                fractions=(),
            )
            repository = SQLAlchemyPaperVenueRepository(resources.session_factory)
            value = PaperVenueSession.open(
                venue_identity_hash=legacy.adapter.venue.venue_hash,
                paper_account_hash=legacy.adapter.account.account_hash,
                execution_policy_hash="1" * 64,
                execution_model_set_hash="2" * 64,
                market_data_authority_hash="3" * 64,
                randomness_policy_hash="4" * 64,
                scenario_authority=legacy.adapter.scenario.scenario_hash,
                opened_at=SYNTHETIC_LIMIT_NOW,
            )
            await repository.open_session(value)
            submitted = await BrokerSubmissionService(
                repository=SQLAlchemyBrokerSubmissionRepository(
                    resources.session_factory
                ),
                order_repository=orders,
            ).submit(
                order_id=created.current_order.order_id,
                adapter=legacy.adapter,
                policy=BrokerSubmissionPolicy.create_testing(
                    version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
                ),
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            venue_order = PaperVenueOrder.accepted(
                session=value,
                request=submitted.request,
                venue_order_id="paper-close-semantics-test",
                accepted_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            await repository.submit_order(venue_order)
            with pytest.raises(PaperVenueError) as caught:
                await repository.close_session(
                    value.session_id,
                    closed_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=4),
                )
            assert caught.value.code is (
                PaperVenueErrorCode.PAPER_VENUE_SESSION_CLOSE_BLOCKED
            )
            await repository.cancel_order(
                session_id=value.session_id,
                client_order_id=venue_order.client_order_id,
                cancelled_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=5),
            )
            closed = await repository.close_session(
                value.session_id,
                closed_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=6),
            )
            assert closed.status.value == "closed"
            with pytest.raises(PaperVenueError) as caught:
                await repository.submit_order(venue_order)
            assert caught.value.code is PaperVenueErrorCode.PAPER_VENUE_SESSION_NOT_OPEN
        finally:
            await _clear_venue(resources.session_factory)
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
