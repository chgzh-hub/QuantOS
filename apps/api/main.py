"""FastAPI application with dependency-aware infrastructure readiness."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from quantos.cache import check_redis_health, close_redis_client, create_redis_client
from quantos.config import Settings, load_settings
from quantos.core.enums import Environment
from quantos.core.exceptions import ConfigurationError, QuantOSError
from quantos.db import check_database_health, create_database_resources
from quantos.events import EventBus
from quantos.logging import configure_logging
from quantos.services import ServiceManager
from quantos.services.ops_monitor import (
    OpsMonitorService,
    render_ops_dashboard_html,
)

logger = structlog.get_logger(__name__)

DatabaseHealthCheck = Callable[[AsyncEngine], Awaitable[bool]]
RedisHealthCheck = Callable[[Redis], Awaitable[bool]]


def create_app(
    settings: Settings | None = None,
    *,
    database_health_check: DatabaseHealthCheck = check_database_health,
    redis_health_check: RedisHealthCheck = check_redis_health,
) -> FastAPI:
    """Create a configured FastAPI application."""
    active_settings = settings or load_settings()
    configure_logging(
        active_settings.log_level,
        json_output=active_settings.environment is Environment.PRODUCTION,
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        database = create_database_resources(active_settings)
        redis_client = create_redis_client(active_settings)
        event_bus = EventBus()
        service_manager = ServiceManager()
        application.state.database = database
        application.state.redis_client = redis_client
        application.state.event_bus = event_bus
        application.state.service_manager = service_manager
        try:
            await service_manager.start_all()
            yield
        finally:
            try:
                await service_manager.stop_all()
            finally:
                event_bus.clear()
                try:
                    await close_redis_client(redis_client)
                finally:
                    await database.engine.dispose()

    application = FastAPI(
        title=active_settings.app_name,
        version=active_settings.app_version,
        debug=active_settings.debug,
        lifespan=lifespan,
    )

    @application.exception_handler(ConfigurationError)
    async def handle_configuration_error(
        _request: Request, _error: ConfigurationError
    ) -> JSONResponse:
        logger.error("configuration_error")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Application configuration error."},
        )

    @application.exception_handler(QuantOSError)
    async def handle_quantos_error(
        _request: Request, error: QuantOSError
    ) -> JSONResponse:
        logger.warning("quantos_error", error_type=type(error).__name__)
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Request could not be processed."},
        )

    @application.exception_handler(Exception)
    async def handle_unexpected_error(
        _request: Request, error: Exception
    ) -> JSONResponse:
        logger.error("unhandled_exception", error_type=type(error).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error."},
        )

    @application.get("/health")
    async def health() -> dict[str, str]:
        return {
            "status": "ok",
            "service": active_settings.app_name,
            "version": active_settings.app_version,
            "environment": active_settings.environment.value,
        }

    @application.get("/ready")
    async def ready(request: Request) -> JSONResponse:
        database = request.app.state.database
        redis_client = request.app.state.redis_client
        postgres_ok, redis_ok = await asyncio.gather(
            database_health_check(database.engine),
            redis_health_check(redis_client),
        )
        content = {
            "status": "ready" if postgres_ok and redis_ok else "not_ready",
            "postgres": "ok" if postgres_ok else "unavailable",
            "redis": "ok" if redis_ok else "unavailable",
        }
        response_status = (
            status.HTTP_200_OK
            if postgres_ok and redis_ok
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return JSONResponse(status_code=response_status, content=content)

    ops_monitor = OpsMonitorService()
    application.state.us_observability = ops_monitor.observability_registry

    @application.get("/ops/overview")
    async def ops_overview() -> dict[str, Any]:
        return ops_monitor.overview(
            app_name=active_settings.app_name,
            app_version=active_settings.app_version,
            environment=active_settings.environment.value,
        )

    @application.get("/ops/providers")
    async def ops_providers() -> dict[str, Any]:
        return ops_monitor.providers_snapshot()

    @application.get("/ops/preflight")
    async def ops_preflight() -> dict[str, Any]:
        return ops_monitor.preflight_snapshot()

    @application.get("/ops/us-observability")
    async def ops_us_observability() -> dict[str, Any]:
        return ops_monitor.us_observability_snapshot()

    @application.get("/ops/kill-switch")
    async def ops_kill_switch() -> dict[str, Any]:
        return ops_monitor.kill_switch_snapshot()

    @application.get("/ops/dashboard", response_class=HTMLResponse)
    async def ops_dashboard() -> HTMLResponse:
        return HTMLResponse(content=render_ops_dashboard_html())

    return application


app = create_app()
