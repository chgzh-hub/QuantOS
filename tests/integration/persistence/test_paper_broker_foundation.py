"""M5-01 Paper adapter integration through the existing M4 execution chain."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal
from typing import NamedTuple

from quantos.config import Settings
from quantos.core.enums import OrderStatus
from quantos.db import create_database_resources
from quantos.execution.broker_cancellation import (
    BrokerCancelPolicy,
    BrokerOrderState,
    CancelState,
)
from quantos.execution.broker_fill import BrokerFillPolicy, FillIdentityPolicy
from quantos.execution.broker_submission import BrokerSubmissionPolicy
from quantos.execution.cancellation_service import OrderCancellationService
from quantos.execution.fill_service import FillIngestionService
from quantos.execution.order_lifecycle import OrderLifecycleBundle
from quantos.execution.paper import (
    DeterministicPaperFillModelV1,
    FixedCommissionSyntheticTestModel,
    PaperAccount,
    PaperBrokerAdapter,
    PaperExecutionPolicy,
    PaperExecutionScenario,
    PaperFillBehavior,
    PaperMarketContext,
    PaperMarketState,
    PaperRandomnessPolicy,
    PaperSubmissionBehavior,
    PaperVenueIdentity,
    ZeroLatencySyntheticTestModel,
)
from quantos.execution.submission_service import BrokerSubmissionService
from quantos.persistence.repositories.broker_cancellation import (
    SQLAlchemyBrokerCancellationRepository,
)
from quantos.persistence.repositories.broker_fill import SQLAlchemyFillTradeRepository
from quantos.persistence.repositories.broker_submission import (
    SQLAlchemyBrokerSubmissionRepository,
)
from quantos.persistence.repositories.order_lifecycle import (
    SQLAlchemyOrderLifecycleRepository,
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


class _PaperStack(NamedTuple):
    adapter: PaperBrokerAdapter
    context: PaperMarketContext


def _paper_stack(
    created: OrderLifecycleBundle,
    *,
    fill_behavior: PaperFillBehavior,
    fractions: tuple[Decimal, ...],
) -> _PaperStack:
    venue = PaperVenueIdentity.create(
        venue_name="M5-01 Synthetic Paper Venue",
        adapter_id="quantos.paper-broker",
        adapter_version="1.0.0",
    )
    account = PaperAccount.create(
        venue=venue,
        base_currency="USD",
        account_label="opaque-integration-account",
        created_at=SYNTHETIC_LIMIT_NOW,
    )
    fill = DeterministicPaperFillModelV1()
    latency = ZeroLatencySyntheticTestModel()
    commission = FixedCommissionSyntheticTestModel(per_fill=Decimal("0.25"))
    randomness = PaperRandomnessPolicy.deterministic()
    policy = PaperExecutionPolicy.create_testing(
        version="1.0.0",
        venue=venue,
        fill_model=fill.identity,
        latency_model=latency.identity,
        commission_model=commission.identity,
        randomness=randomness,
        market_context_policy_identity="m5-01-explicit-synthetic-context-v1",
        cancellation_semantics_identity="m5-01-deterministic-cancel-v1",
    )
    scenario = PaperExecutionScenario.create(
        account=account,
        venue=venue,
        policy=policy,
        fill_model=fill.identity,
        latency_model=latency.identity,
        commission_model=commission.identity,
        randomness=randomness,
        market_context_authority="m5-01-integration-context",
        submission_behavior=PaperSubmissionBehavior.ACCEPT,
        fill_behavior=fill_behavior,
        fill_fractions=fractions,
        fixture_timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
    )
    adapter = PaperBrokerAdapter(
        venue=venue,
        account=account,
        policy=policy,
        scenario=scenario,
        fill_model=fill,
        latency_model=latency,
        commission_model=commission,
        randomness=randomness,
    )
    context = PaperMarketContext.create(
        instrument_identity=str(created.instruction.instrument_id),
        symbol=created.current_order.symbol,
        exchange=created.instruction.exchange,
        timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=4),
        market_state=PaperMarketState.OPEN,
        reference_price=Decimal("10"),
        source_identity="m5-01-integration-context",
    )
    return _PaperStack(adapter=adapter, context=context)


def test_risk_to_order_paper_submission_fill_trade_and_accounting(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        await _clear_all(resources.session_factory)
        try:
            setup = await _setup(resources.session_factory)
            orders = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            created = await _create(orders, setup)
            stack = _paper_stack(
                created,
                fill_behavior=PaperFillBehavior.FULL_FILL,
                fractions=(Decimal("1"),),
            )
            submission_policy = BrokerSubmissionPolicy.create_testing(
                version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
            )
            submitted = await BrokerSubmissionService(
                repository=SQLAlchemyBrokerSubmissionRepository(
                    resources.session_factory
                ),
                order_repository=orders,
            ).submit(
                order_id=created.current_order.order_id,
                adapter=stack.adapter,
                policy=submission_policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            after_submit = await orders.get_by_order_id(created.current_order.order_id)
            assert (
                after_submit is not None
                and after_submit.current_order.status is OrderStatus.SUBMITTED
            )
            batch = stack.adapter.generate_fills(
                request=submitted.request, context=stack.context
            )
            assert len(batch.fills) == 1
            identity_policy = FillIdentityPolicy.create_testing(version="1.0.0")
            fill_policy = BrokerFillPolicy.create_testing(
                version="1.0.0",
                adapter=stack.adapter.identity,
                identity_policy=identity_policy,
                created_at=SYNTHETIC_LIMIT_NOW,
            )
            assert fill_policy.authority == ("PAPER_BROKER_ENGINEERING_SIMULATION_ONLY")
            accounting_policy = TradeAccountingPolicy.create_testing(
                version="1.0.0",
                name="M5-01 synthetic accounting",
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
            applied = await fill_service.ingest(
                fill=batch.fills[0],
                fill_policy=fill_policy,
                identity_policy=identity_policy,
                prior_state=state,
                instrument=instrument,
                accounting_policy=accounting_policy,
            )
            replay = await fill_service.ingest(
                fill=batch.fills[0],
                fill_policy=fill_policy,
                identity_policy=identity_policy,
                prior_state=applied.accounting.state,
                instrument=instrument,
                accounting_policy=accounting_policy,
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert replay == applied
            assert applied.trade.order_id == created.current_order.order_id
            assert applied.trade.commission == Decimal("0.25")
            assert applied.accounting.state.sequence == 1
            assert (
                current is not None
                and current.current_order.status is OrderStatus.FILLED
                and current.current_order.filled_quantity
                == created.current_order.quantity
            )
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_paper_cancel_uses_m4_cancellation_and_status_boundary(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        await _clear_all(resources.session_factory)
        try:
            setup = await _setup(resources.session_factory)
            orders = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            created = await _create(orders, setup)
            stack = _paper_stack(
                created,
                fill_behavior=PaperFillBehavior.NO_FILL,
                fractions=(),
            )
            submitted = await BrokerSubmissionService(
                repository=SQLAlchemyBrokerSubmissionRepository(
                    resources.session_factory
                ),
                order_repository=orders,
            ).submit(
                order_id=created.current_order.order_id,
                adapter=stack.adapter,
                policy=BrokerSubmissionPolicy.create_testing(
                    version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
                ),
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            cancellation = stack.adapter.cancellation_adapter()
            cancel_policy = BrokerCancelPolicy.create_testing(
                version="1.0.0",
                adapter=stack.adapter.identity,
                created_at=SYNTHETIC_LIMIT_NOW,
            )
            assert cancel_policy.authority == (
                "PAPER_BROKER_ENGINEERING_SIMULATION_ONLY"
            )
            result = await OrderCancellationService(
                repository=SQLAlchemyBrokerCancellationRepository(
                    resources.session_factory
                ),
                order_repository=orders,
                submission_repository=SQLAlchemyBrokerSubmissionRepository(
                    resources.session_factory
                ),
            ).cancel(
                order_id=created.current_order.order_id,
                adapter=cancellation,
                policy=cancel_policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=5),
            )
            report = await cancellation.get_broker_order_status(result.request)
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert submitted.broker_link is not None
            assert result.record.state is CancelState.CANCELLED
            assert report.state is BrokerOrderState.CANCELLED
            assert report.cancel_effective_at == result.record.cancel_effective_at
            assert (
                current is not None
                and current.current_order.status is OrderStatus.CANCELLED
            )
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
