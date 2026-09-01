"""Tests for the initial QuantOS package foundation."""

import quantos
from quantos.core.enums import Environment, RunMode
from quantos.core.exceptions import ConfigurationError, QuantOSError, ValidationError


def test_package_version() -> None:
    """The package can be imported and exposes its initial version."""
    assert quantos.__version__ == "0.1.0"


def test_base_enums() -> None:
    """System-level enums expose stable string values."""
    assert Environment.DEVELOPMENT.value == "development"
    assert RunMode.BACKTEST.value == "backtest"
    assert RunMode.PAPER.value == "paper"
    assert RunMode.LIVE.value == "live"


def test_base_exceptions() -> None:
    """Base exceptions can be instantiated and share one root type."""
    errors = [
        ConfigurationError("invalid configuration"),
        ValidationError("invalid input"),
    ]

    assert all(isinstance(error, QuantOSError) for error in errors)
