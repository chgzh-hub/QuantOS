"""Tests for FastAPI integration of process-local infrastructure."""

import asyncio

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from apps.api.main import create_app
from quantos.config import Settings
from quantos.core.enums import Environment, EventType
from quantos.core.events import Event
from quantos.events import EventBus
from quantos.services import ServiceManager, ServiceManagerState


async def healthy_database(_engine: AsyncEngine) -> bool:
    return True


async def healthy_redis(_client: Redis) -> bool:
    return True


def settings() -> Settings:
    return Settings(
        app_name="quantos-api",
        app_version="0.1.0",
        environment=Environment.DEVELOPMENT,
        log_level="INFO",
        debug=False,
    )


def test_lifespan_exposes_and_cleans_instance_local_infrastructure() -> None:
    async def scenario() -> None:
        application = create_app(settings())
        observed_bus: EventBus
        observed_manager: ServiceManager

        async with application.router.lifespan_context(application):
            observed_bus = application.state.event_bus
            observed_manager = application.state.service_manager
            assert isinstance(observed_bus, EventBus)
            assert isinstance(observed_manager, ServiceManager)
            assert observed_manager.count == 0
            assert observed_manager.state is ServiceManagerState.RUNNING

            async def handler(_event: Event) -> None:
                return None

            observed_bus.subscribe(EventType.BAR, handler)

        assert observed_bus.subscriber_count(EventType.BAR) == 0
        assert str(observed_manager.state) == ServiceManagerState.STOPPED.value

    asyncio.run(scenario())


def test_separate_apps_receive_separate_event_bus_instances() -> None:
    async def get_bus(application: FastAPI) -> EventBus:
        async with application.router.lifespan_context(application):
            bus: EventBus = application.state.event_bus
            return bus

    first = asyncio.run(get_bus(create_app(settings())))
    second = asyncio.run(get_bus(create_app(settings())))

    assert first is not second


def test_health_and_ready_remain_unchanged_inside_lifespan() -> None:
    async def scenario() -> None:
        application = create_app(
            settings(),
            database_health_check=healthy_database,
            redis_health_check=healthy_redis,
        )
        transport = ASGITransport(app=application)
        async with application.router.lifespan_context(application):
            async with AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as client:
                health = await client.get("/health")
                ready = await client.get("/ready")

        assert health.status_code == 200
        assert ready.status_code == 200
        assert health.json()["status"] == "ok"
        assert ready.json()["status"] == "ready"

    asyncio.run(scenario())
