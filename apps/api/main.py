"""Minimal FastAPI application for QuantOS infrastructure checks."""

import structlog
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from quantos.config import Settings, load_settings
from quantos.core.enums import Environment
from quantos.core.exceptions import ConfigurationError, QuantOSError
from quantos.logging import configure_logging

logger = structlog.get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create a configured FastAPI application."""
    active_settings = settings or load_settings()
    configure_logging(
        active_settings.log_level,
        json_output=active_settings.environment is Environment.PRODUCTION,
    )

    application = FastAPI(
        title=active_settings.app_name,
        version=active_settings.app_version,
        debug=active_settings.debug,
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
    async def ready() -> dict[str, str]:
        load_settings()
        return {"status": "ready"}

    return application


app = create_app()
