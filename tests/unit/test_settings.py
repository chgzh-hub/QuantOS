"""Tests for validated QuantOS settings."""

import structlog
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
    ):
        monkeypatch.delenv(variable, raising=False)

    settings = load_settings()

    assert settings.app_name == "quantos-api"
    assert settings.app_version == "0.1.0"
    assert settings.environment is Environment.DEVELOPMENT
    assert settings.log_level == "INFO"
    assert settings.debug is False


def test_invalid_settings_raise_clear_quantos_error(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUANTOS_DEBUG", "not-a-boolean")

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
