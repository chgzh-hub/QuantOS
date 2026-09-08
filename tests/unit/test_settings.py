"""Tests for validated QuantOS settings."""

import structlog
from pydantic import SecretStr
from pytest import CaptureFixture, MonkeyPatch, raises

from quantos.config import load_settings
from quantos.core.enums import Environment
from quantos.core.exceptions import ConfigurationError
from quantos.logging import configure_logging


def test_default_settings_can_load(monkeypatch: MonkeyPatch) -> None:
    for variable in (
        "QUANTOS_APP_NAME",
        "QUANTOS_APP_VERSION",
        "QUANTOS_ENV",
        "QUANTOS_LOG_LEVEL",
        "QUANTOS_DEBUG",
        "QUANTOS_DB_PASSWORD",
    ):
        monkeypatch.delenv(variable, raising=False)

    settings = load_settings()

    assert settings.app_name == "quantos-api"
    assert settings.app_version == "0.1.0"
    assert settings.environment is Environment.DEVELOPMENT
    assert settings.log_level == "INFO"
    assert settings.debug is False
    assert settings.db_host == "localhost"
    assert settings.db_port == 5432
    assert settings.db_name == "quantos"
    assert settings.db_user == "quantos"
    assert settings.db_password.get_secret_value() == ""
    assert settings.redis_host == "localhost"
    assert settings.redis_port == 6379
    assert settings.redis_db == 0


def test_local_infrastructure_settings_parse_and_mask_password() -> None:
    settings = load_settings().model_copy(
        update={"db_password": SecretStr("quantos-local-only")}
    )

    assert settings.database_url.drivername == "postgresql+asyncpg"
    assert settings.database_url.host == "localhost"
    assert settings.database_url.port == 5432
    assert "quantos-local-only" not in str(settings.database_url)


def test_invalid_settings_raise_clear_quantos_error(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUANTOS_DEBUG", "not-a-boolean")

    with raises(ConfigurationError, match="Invalid QuantOS configuration"):
        load_settings()


def test_invalid_database_port_is_rejected(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("QUANTOS_DB_PORT", "0")

    with raises(ConfigurationError, match="Invalid QuantOS configuration"):
        load_settings()


def test_invalid_redis_port_is_rejected(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("QUANTOS_REDIS_PORT", "70000")

    with raises(ConfigurationError, match="Invalid QuantOS configuration"):
        load_settings()


def test_structured_logging_redacts_sensitive_fields(
    capsys: CaptureFixture[str],
) -> None:
    configure_logging("INFO")
    logger = structlog.get_logger("quantos-test")

    logger.info("configuration_loaded", password="must-not-appear")
    captured = capsys.readouterr()

    assert "configuration_loaded" in captured.err
    assert "[info" in captured.err
    assert "must-not-appear" not in captured.err
    assert "[REDACTED]" in captured.err
