"""Prove backtest outputs do not touch PostgreSQL business tables."""

import asyncio
from pathlib import Path

from sqlalchemy import text

from quantos.backtest import BacktestEngine
from quantos.config import Settings
from quantos.db import create_database_resources
from tests.unit.backtest.helpers import (
    IntentEmittingTestStrategy,
    SignalEmittingTestStrategy,
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)

_TABLES = (
    "signals",
    "order_intents",
    "risk_decisions",
    "orders",
    "trades",
    "positions",
    "portfolio_snapshots",
)


async def counts(settings: Settings) -> dict[str, int]:
    resources = create_database_resources(settings)
    try:
        async with resources.session_factory() as session:
            result: dict[str, int] = {}
            for table in _TABLES:
                value = await session.scalar(text(f'SELECT count(*) FROM "{table}"'))
                result[table] = int(value or 0)
            return result
    finally:
        await resources.engine.dispose()


def test_backtest_signal_and_intent_collection_has_no_database_writes(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    run_input = make_run_input(version, fixture.snapshot, make_config())
    before = asyncio.run(counts(test_database_settings))
    engine = BacktestEngine(fixture.provider)

    signal_result = asyncio.run(
        engine.run(
            run_input=run_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=SignalEmittingTestStrategy(version),
        )
    )
    intent_result = asyncio.run(
        engine.run(
            run_input=run_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=IntentEmittingTestStrategy(version),
        )
    )
    after = asyncio.run(counts(test_database_settings))

    assert signal_result.emitted_signals == 2
    assert intent_result.emitted_order_intents == 2
    assert after == before
