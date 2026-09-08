"""Governed BacktestService runtime construction tests."""

import asyncio
import inspect
from pathlib import Path

import pytest

from quantos.backtest import BacktestService, BacktestStrategyError
from quantos.core.enums import BacktestRunStatus
from quantos.core.models import StrategyVersion
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry
from tests.fixtures.strategy_runtime import (
    MemoryStrategyRepository,
    MemoryStrategySpecificationRepository,
    make_definition,
    make_specification,
    make_strategy,
    make_version,
)
from tests.unit.backtest.helpers import (
    MemoryStrategyVersionRepository,
    SnapshotFixture,
    make_config,
    snapshot_fixture,
)


def make_service(
    tmp_path: Path,
) -> tuple[BacktestService, SnapshotFixture, StrategyVersion]:
    fixture = snapshot_fixture(tmp_path)
    strategy = make_strategy()
    specification = make_specification()
    version = make_version(specification)
    registry = StrategyRuntimeRegistry()
    registry.register(make_definition())
    registry.freeze()
    service = BacktestService(
        strategies=MemoryStrategyRepository((strategy,)),
        strategy_versions=MemoryStrategyVersionRepository((version,)),
        strategy_specifications=MemoryStrategySpecificationRepository(
            ((version.strategy_version_id, specification),)
        ),
        snapshot_store=fixture.store,
        runtime_factory=StrategyRuntimeFactory(registry),
    )
    return service, fixture, version


def test_service_builds_authoritative_runtime_input_with_unique_run_ids(
    tmp_path: Path,
) -> None:
    service, fixture, version = make_service(tmp_path)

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
    assert first.input_hash_version == 4
    assert first.runtime_id == "synthetic_counter_runtime"
    assert first.runtime_version == "1.0.0"
    assert len(first.runtime_parameter_hash) == 64
    assert first.strategy_code_hash == version.code_hash


def test_service_runs_only_through_governed_factory(tmp_path: Path) -> None:
    service, fixture, version = make_service(tmp_path)

    result = asyncio.run(
        service.run_strategy_version(
            strategy_version_id=version.strategy_version_id,
            dataset_snapshot_id=fixture.snapshot.snapshot_id,
            config=make_config(),
        )
    )

    assert result.status is BacktestRunStatus.SUCCEEDED
    assert "strategy" not in inspect.signature(
        service.run_strategy_version
    ).parameters
    assert "strategy" not in inspect.signature(
        service.execute_strategy_version
    ).parameters
    assert not hasattr(service, "run")


def test_service_repeated_run_is_deterministic_and_state_isolated(
    tmp_path: Path,
) -> None:
    service, fixture, version = make_service(tmp_path)

    first = asyncio.run(
        service.run_strategy_version(
            strategy_version_id=version.strategy_version_id,
            dataset_snapshot_id=fixture.snapshot.snapshot_id,
            config=make_config(),
        )
    )
    second = asyncio.run(
        service.run_strategy_version(
            strategy_version_id=version.strategy_version_id,
            dataset_snapshot_id=fixture.snapshot.snapshot_id,
            config=make_config(),
        )
    )

    assert first.input_hash == second.input_hash
    assert first.result_hash == second.result_hash
    assert first.processed_bars == second.processed_bars == 2


def test_service_rejects_unknown_strategy_version(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    registry = StrategyRuntimeRegistry()
    registry.register(make_definition())
    registry.freeze()
    service = BacktestService(
        strategies=MemoryStrategyRepository((make_strategy(),)),
        strategy_versions=MemoryStrategyVersionRepository(()),
        strategy_specifications=MemoryStrategySpecificationRepository(()),
        snapshot_store=fixture.store,
        runtime_factory=StrategyRuntimeFactory(registry),
    )

    with pytest.raises(BacktestStrategyError, match="not found"):
        asyncio.run(
            service.build_run_input(
                strategy_version_id=make_version().strategy_version_id,
                dataset_snapshot_id=fixture.snapshot.snapshot_id,
                config=make_config(),
            )
        )
