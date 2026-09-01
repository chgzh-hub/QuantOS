"""HTTP-level tests for the QuantOS API foundation."""

import asyncio

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from apps.api.main import create_app
from quantos.config import Settings
from quantos.core.enums import Environment
from quantos.core.exceptions import ConfigurationError, QuantOSError

_SENSITIVE_TERMS = ("password", "token", "secret", "traceback", "/users/")


async def healthy_database(_engine: AsyncEngine) -> bool:
    return True


async def unhealthy_database(_engine: AsyncEngine) -> bool:
    return False


async def healthy_redis(_client: Redis) -> bool:
    return True


async def unhealthy_redis(_client: Redis) -> bool:
    return False


def default_settings() -> Settings:
    """Create deterministic settings without reading process configuration."""
    return Settings(
        app_name="quantos-api",
        app_version="0.1.0",
        environment=Environment.DEVELOPMENT,
        log_level="INFO",
        debug=False,
    )


def get_response(application: FastAPI, path: str) -> Response:
    """Send an HTTP request directly to an ASGI application."""

    async def request() -> Response:
        transport = ASGITransport(app=application, raise_app_exceptions=False)
        async with application.router.lifespan_context(application):
            async with AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as client:
                return await client.get(path)

    return asyncio.run(request())


def test_health_returns_public_service_status() -> None:
    application = create_app(
        default_settings(),
        database_health_check=unhealthy_database,
        redis_health_check=unhealthy_redis,
    )
    response = get_response(application, "/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "quantos-api",
        "version": "0.1.0",
        "environment": "development",
    }


def test_ready_confirms_application_and_settings() -> None:
    application = create_app(
        default_settings(),
        database_health_check=healthy_database,
        redis_health_check=healthy_redis,
    )
    response = get_response(application, "/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "postgres": "ok",
        "redis": "ok",
    }


def test_ready_returns_503_when_postgres_is_unavailable() -> None:
    application = create_app(
        default_settings(),
        database_health_check=unhealthy_database,
        redis_health_check=healthy_redis,
    )

    response = get_response(application, "/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "postgres": "unavailable",
        "redis": "ok",
    }


def test_ready_returns_503_when_redis_is_unavailable() -> None:
    application = create_app(
        default_settings(),
        database_health_check=healthy_database,
        redis_health_check=unhealthy_redis,
    )

    response = get_response(application, "/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "postgres": "ok",
        "redis": "unavailable",
    }


def test_health_does_not_expose_sensitive_information() -> None:
    response_text = get_response(create_app(default_settings()), "/health").text.lower()

    assert all(term not in response_text for term in _SENSITIVE_TERMS)


def test_ready_does_not_expose_sensitive_information() -> None:
    application = create_app(
        default_settings(),
        database_health_check=unhealthy_database,
        redis_health_check=unhealthy_redis,
    )

    response_text = get_response(application, "/ready").text.lower()

    assert all(term not in response_text for term in _SENSITIVE_TERMS)


def test_quantos_error_response_is_sanitized() -> None:
    test_app = create_app(default_settings())

    @test_app.get("/_test/quantos-error")
    async def raise_quantos_error() -> None:
        raise QuantOSError("sensitive internal context")

    response = get_response(test_app, "/_test/quantos-error")

    assert response.status_code == 400
    assert response.json() == {"detail": "Request could not be processed."}
    assert "sensitive internal context" not in response.text


def test_configuration_error_response_is_sanitized() -> None:
    test_app = create_app(default_settings())

    @test_app.get("/_test/configuration-error")
    async def raise_configuration_error() -> None:
        raise ConfigurationError("sensitive configuration context")

    response = get_response(test_app, "/_test/configuration-error")

    assert response.status_code == 500
    assert response.json() == {"detail": "Application configuration error."}
    assert "sensitive configuration context" not in response.text


def test_unexpected_error_response_is_sanitized() -> None:
    test_app = create_app(default_settings())

    @test_app.get("/_test/unexpected-error")
    async def raise_unexpected_error() -> None:
        raise RuntimeError("sensitive runtime context")

    response = get_response(test_app, "/_test/unexpected-error")

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error."}
    assert "sensitive runtime context" not in response.text
