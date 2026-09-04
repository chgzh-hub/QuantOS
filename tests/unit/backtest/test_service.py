"""BacktestService authoritative provenance construction tests."""

import asyncio
from pathlib import Path

import pytest

from quantos.backtest import BacktestService, BacktestStrategyError
from quantos.core.enums import BacktestRunStatus
from tests.unit.backtest.helpers import (
    MemoryStrategyVersionRepository,
    NoOpStrategy,
    make_config,
    make_strategy_version,
    snapshot_fixture,
)


def test_service_builds_authoritative_same_input_with_unique_run_ids(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    service = BacktestService(
        strategy_versions=MemoryStrategyVersionRepository((version,)),
        snapshot_store=fixture.store,
    )

    first = asyncio.run(
        service.build_run_input(
            strategy_version_id=version.strategy_version_id,
            dataset_snapshot_id=fixture.snapshot.snapshot_id,
            config=make_config(),
        )
    )
    second = asyncio.run(
        service.build_run_input(
            strategy_version_id=version.strategy_version_id,
            dataset_snapshot_id=fixture.snapshot.snapshot_id,
            config=make_config(),
        )
    )

    assert first.run_id != second.run_id
    assert first.input_hash == second.input_hash
    assert first.strategy_code_hash == version.code_hash
    assert first.dataset_snapshot_hash == fixture.snapshot.snapshot_hash


def test_service_runs_synchronously_without_queue_or_persistence(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    service = BacktestService(
        strategy_versions=MemoryStrategyVersionRepository((version,)),
        snapshot_store=fixture.store,
    )

    result = asyncio.run(
        service.run(
            strategy_version_id=version.strategy_version_id,
            dataset_snapshot_id=fixture.snapshot.snapshot_id,
            config=make_config(),
            strategy=NoOpStrategy(),
        )
    )

    assert result.status is BacktestRunStatus.SUCCEEDED


def test_service_rejects_unknown_strategy_version(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    service = BacktestService(
        strategy_versions=MemoryStrategyVersionRepository(()),
        snapshot_store=fixture.store,
    )

    with pytest.raises(BacktestStrategyError, match="not found"):
        asyncio.run(
            service.build_run_input(
                strategy_version_id=version.strategy_version_id,
                dataset_snapshot_id=fixture.snapshot.snapshot_id,
                config=make_config(),
            )
        )
