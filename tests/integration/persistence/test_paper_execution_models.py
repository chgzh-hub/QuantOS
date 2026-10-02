"""M5-02 paper execution models integrated through M4 persistence authority."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal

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
from quantos.execution.submission_service import BrokerSubmissionService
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
from tests.integration.persistence.test_paper_broker_foundation import _paper_stack


def test_paper_v2_fill_flows_through_m4_trade_and_accounting(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        await _clear_all(resources.session_factory)
        try:
            setup = await _setup(resources.session_factory)
            orders = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            created = await _create(orders, setup)
            paper = _paper_stack(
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
                adapter=paper.adapter,
                policy=BrokerSubmissionPolicy.create_testing(
                    version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
                ),
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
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
                provenance={"fixture": "m5-02-integration", "provider_calls": 0},
            )
            context = PaperMarketContextV2.create(
                instrument_id=str(created.instruction.instrument_id),
                symbol=created.current_order.symbol,
                exchange=created.instruction.exchange,
                market_timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=4),
                received_timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=4),
                sequence=1,
                market_state=PaperMarketState.OPEN,
                authority=authority,
                freshness=freshness,
                bid=Decimal("9.99"),
                ask=Decimal("10"),
                bid_size=Decimal("1000"),
                ask_size=Decimal("1000"),
            )
            sequence = PaperMarketContextSequence.create((context,))
            randomness = PaperRandomnessPolicy.deterministic(model_version="2.0.0")
            fill = DeterministicPaperFillModelV2(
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
                fill=fill,
                slippage=slippage,
                latency=latency,
                commission=commission,
                randomness=randomness,
                authority=authority,
            )
            policy = PaperExecutionPolicyV2.create_testing(
                version="2.0.0",
                base_policy_hash=paper.adapter.policy.policy_hash,
                model_set=model_set,
            )
            execution_scenario = PaperExecutionScenarioV2.create(
                paper_account_hash=paper.adapter.account.account_hash,
                venue_identity_hash=paper.adapter.venue.venue_hash,
                policy=policy,
                model_set=model_set,
                sequence=sequence,
                randomness=randomness,
                decision_time=context.market_timestamp,
                fill_fractions=(Decimal("1"),),
            )
            assert submitted.broker_link is not None
            outcome = PaperExecutionModelEngineV2(
                fill_model=fill,
                slippage_model=slippage,
                latency_model=latency,
                commission_model=commission,
                model_set=model_set,
            ).evaluate(
                request=submitted.request,
                broker_order_id=submitted.broker_link.broker_order_id,
                adapter=paper.adapter.identity,
                context=context,
                freshness=freshness,
                authority=authority,
                policy=policy,
                scenario=execution_scenario,
                sequence=sequence,
                remaining_quantity=submitted.request.quantity,
                fill_sequence=1,
            )
            assert outcome.fill is not None
            identity_policy = FillIdentityPolicy.create_testing(version="1.0.0")
            fill_policy = BrokerFillPolicy.create_testing(
                version="1.0.0",
                adapter=paper.adapter.identity,
                identity_policy=identity_policy,
                created_at=SYNTHETIC_LIMIT_NOW,
            )
            accounting_policy = TradeAccountingPolicy.create_testing(
                version="1.0.0",
                name="M5-02 synthetic accounting",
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
            applied = await FillIngestionService(
                SQLAlchemyFillTradeRepository(resources.session_factory)
            ).ingest(
                fill=outcome.fill,
                fill_policy=fill_policy,
                identity_policy=identity_policy,
                prior_state=state,
                instrument=AccountingInstrumentIdentity(
                    instrument_id=created.instruction.instrument_id,
                    symbol=created.current_order.symbol,
                    exchange=created.instruction.exchange,
                    currency="USD",
                ),
                accounting_policy=accounting_policy,
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert applied.trade.order_id == outcome.fill.order_id
            assert applied.trade.price == outcome.fill.fill_price
            assert applied.trade.commission == Decimal("0.25")
            assert applied.accounting.state.sequence == 1
            assert current is not None
            assert current.current_order.status is OrderStatus.FILLED
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
