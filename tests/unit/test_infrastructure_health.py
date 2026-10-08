"""Tests for database and Redis infrastructure primitives."""

import asyncio
from typing import cast
from unittest.mock import AsyncMock, MagicMock

from pydantic import SecretStr
from pytest import CaptureFixture
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from quantos.cache import check_redis_health
from quantos.config import Settings
from quantos.db import Base, check_database_health, create_database_resources
from quantos.logging import configure_logging


def test_database_resources_are_lazy_and_register_only_approved_tables() -> None:
    settings = Settings(db_password=SecretStr("quantos-local-only"))
    resources = create_database_resources(settings)

    assert isinstance(resources.engine, AsyncEngine)
    assert set(Base.metadata.tables) == {
        "audit_records",
        "backtest_artifacts",
        "backtest_metrics",
        "backtest_runs",
        "execution_attempts",
        "execution_audit_records",
        "execution_order_links",
        "execution_recovery_audit_records",
        "order_lifecycle_events",
        "order_submission_records",
        "order_submission_events",
        "broker_order_links",
        "broker_fill_events",
        "order_cancel_records",
        "order_cancel_events",
        "order_cancel_audit_records",
        "broker_order_reconciliation_records",
        "fill_processing_records",
        "trade_execution_links",
        "fill_execution_audit_records",
        "idempotency_keys",
        "instruments",
        "order_intents",
        "orders",
        "paper_activation_authorities",
        "paper_instrument_allowlists",
        "paper_market_feed_sessions",
        "provider_instrument_mappings",
        "dual_market_operational_configurations",
        "operational_provider_validation_audits",
        "paper_gateway_identities",
        "paper_gateway_audits",
        "paper_market_feed_audits",
        "paper_governance_approval_events",
        "paper_governance_approvals",
        "paper_market_session_events",
        "paper_market_sessions",
        "paper_runtime_events",
        "paper_runtime_sessions",
        "paper_venue_events",
        "paper_venue_fills",
        "paper_venue_orders",
        "paper_venue_sessions",
        "portfolio_accounting_states",
        "portfolio_accounting_transitions",
        "portfolio_snapshots",
        "positions",
        "risk_audit_records",
        "risk_authorization_events",
        "risk_authorizations",
        "risk_authorization_revocation_audits",
        "risk_decisions",
        "risk_evaluations",
        "signals",
        "strategies",
        "strategy_approval_records",
        "strategy_specifications",
        "strategy_versions",
        "system_state_records",
        "trades",
    }

    asyncio.run(resources.engine.dispose())


def test_database_health_success() -> None:
    connection = AsyncMock()
    context_manager = MagicMock()
    context_manager.__aenter__ = AsyncMock(return_value=connection)
    context_manager.__aexit__ = AsyncMock(return_value=None)
    engine_mock = MagicMock()
    engine_mock.connect.return_value = context_manager

    result = asyncio.run(check_database_health(cast(AsyncEngine, engine_mock)))

    assert result is True
    connection.execute.assert_awaited_once()


def test_database_health_failure_does_not_log_password(
    capsys: CaptureFixture[str],
) -> None:
    configure_logging("INFO")
    engine_mock = MagicMock()
    engine_mock.connect.side_effect = RuntimeError("quantos-local-only")

    result = asyncio.run(check_database_health(cast(AsyncEngine, engine_mock)))
    captured = capsys.readouterr()

    assert result is False
    assert "postgres_health_check_failed" in captured.err
    assert "quantos-local-only" not in captured.err


def test_redis_health_success() -> None:
    client_mock = MagicMock()
    client_mock.ping = AsyncMock(return_value=True)

    result = asyncio.run(check_redis_health(cast(Redis, client_mock)))

    assert result is True
    client_mock.ping.assert_awaited_once()


def test_redis_health_failure_does_not_log_sensitive_configuration(
    capsys: CaptureFixture[str],
) -> None:
    configure_logging("INFO")
    client_mock = MagicMock()
    client_mock.ping = AsyncMock(side_effect=RuntimeError("quantos-local-only"))

    result = asyncio.run(check_redis_health(cast(Redis, client_mock)))
    captured = capsys.readouterr()

    assert result is False
    assert "redis_health_check_failed" in captured.err
    assert "quantos-local-only" not in captured.err
