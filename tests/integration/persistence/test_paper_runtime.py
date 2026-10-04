"""M5-05 durable Paper runtime restart and event-ledger integration tests."""

from __future__ import annotations

import asyncio

from sqlalchemy import delete

from quantos.config import Settings
from quantos.db import create_database_resources
from quantos.execution.paper_runtime import (
    PaperRuntimeEventProcessingStatus,
    PaperRuntimeEventType,
    PaperRuntimeReplayResult,
    PaperRuntimeStatus,
)
from quantos.execution.paper_runtime_dispatch import PaperRuntimeServiceDispatcher
from quantos.execution.paper_runtime_service import PaperRuntimeCoordinator
from quantos.persistence.models.paper_runtime import (
    PaperRuntimeEventORM,
    PaperRuntimeSessionORM,
)
from quantos.persistence.models.paper_venue import (
    PaperVenueEventORM,
    PaperVenueFillORM,
    PaperVenueOrderORM,
    PaperVenueSessionORM,
)
from quantos.persistence.repositories.paper_runtime import (
    SQLAlchemyPaperRuntimeRepository,
)
from quantos.persistence.repositories.paper_venue import SQLAlchemyPaperVenueRepository
from tests.unit.execution.test_m5_paper_runtime import (
    MARKET_SESSION_ID,
    _clock,
    _policies,
    _Services,
)
from tests.unit.execution.test_m5_paper_venue import _session as _venue_session


async def _clear(factory: object) -> None:
    typed = factory
    async with typed() as session:  # type: ignore[operator]
        for model in (
            PaperRuntimeEventORM,
            PaperRuntimeSessionORM,
            PaperVenueEventORM,
            PaperVenueFillORM,
            PaperVenueOrderORM,
            PaperVenueSessionORM,
        ):
            await session.execute(delete(model))
        await session.commit()


def test_runtime_persists_restarts_and_resumes_without_duplicate_effects(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        await _clear(resources.session_factory)
        try:
            venue_repository = SQLAlchemyPaperVenueRepository(resources.session_factory)
            venue_session = await venue_repository.open_session(_venue_session())
            priority, policy = _policies()
            services = _Services()
            repository = SQLAlchemyPaperRuntimeRepository(resources.session_factory)
            coordinator = PaperRuntimeCoordinator(
                repository=repository,
                dispatcher=PaperRuntimeServiceDispatcher(services),
                policy=policy,
                priority_policy=priority,
            )
            runtime = await coordinator.create(
                venue_session_id=venue_session.session_id,
                market_session_ids=(MARKET_SESSION_ID,),
                paper_account_hash=venue_session.paper_account_hash,
                execution_policy_hash=venue_session.execution_policy_hash,
                execution_model_set_hash=venue_session.execution_model_set_hash,
                market_data_authority_hash=(venue_session.market_data_authority_hash),
                clock=_clock(),
            )
            await coordinator.start(runtime.runtime_session_id, clock=_clock())
            event = await coordinator.enqueue(
                runtime.runtime_session_id,
                event_type=PaperRuntimeEventType.ORDER_AVAILABLE_FOR_SUBMISSION,
                clock=_clock(1, 1),
                correlation_identity="integration-authorized-order",
                payload={"execution_request_hash": "a" * 64},
            )
            await coordinator.run_steps(runtime.runtime_session_id, max_events=1)

            restarted_repository = SQLAlchemyPaperRuntimeRepository(
                resources.session_factory
            )
            restarted = PaperRuntimeCoordinator(
                repository=restarted_repository,
                dispatcher=PaperRuntimeServiceDispatcher(services),
                policy=policy,
                priority_policy=priority,
            )
            before = await restarted_repository.snapshot(runtime.runtime_session_id)
            assert before.session.runtime_session_id == runtime.runtime_session_id
            assert before.session.venue_session_id == venue_session.session_id
            assert before.events[-1].runtime_event_id == event.runtime_event_id
            await restarted.run_until_idle(runtime.runtime_session_id)
            after = await restarted_repository.snapshot(runtime.runtime_session_id)
            assert all(
                record.status is PaperRuntimeEventProcessingStatus.COMPLETED
                for record in after.records
            )
            assert PaperRuntimeReplayResult.replay(after) == (
                PaperRuntimeReplayResult.replay(after)
            )
            stopped = await restarted.stop(
                runtime.runtime_session_id, clock=_clock(2, 2)
            )
            assert stopped.status is PaperRuntimeStatus.STOPPED
            assert (
                len(
                    [
                        item
                        for item in services.processed
                        if item.event_type
                        is PaperRuntimeEventType.ORDER_AVAILABLE_FOR_SUBMISSION
                    ]
                )
                == 1
            )
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
