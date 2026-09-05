"""Persist and recover M0-21 runtime provenance from PostgreSQL."""

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from quantos.backtest import PersistedBacktestRun, SQLAlchemyBacktestRunRepository
from quantos.config import Settings
from quantos.core.enums import BacktestRunStatus, StrategyStatus
from quantos.core.models import Strategy, StrategyVersion
from quantos.db import create_database_resources
from quantos.persistence.repositories import (
    SQLAlchemyStrategyRepository,
    SQLAlchemyStrategyVersionRepository,
)

NOW = datetime(2026, 9, 5, tzinfo=timezone.utc)


def test_runtime_provenance_round_trips(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        strategy_id = uuid4()
        version_id = uuid4()
        strategy = Strategy(
            strategy_id=strategy_id,
            strategy_code=f"m021_{uuid4().hex}",
            name="M0-21 Synthetic Persistence",
            created_at=NOW,
        )
        version = StrategyVersion(
            strategy_version_id=version_id,
            strategy_id=strategy_id,
            version="1.0.0",
            status=StrategyStatus.TESTING,
            spec_hash="1" * 64,
            code_hash="2" * 64,
            git_commit="3" * 40,
            created_at=NOW,
        )
        assert version.spec_hash is not None
        assert version.code_hash is not None
        assert version.git_commit is not None
        run = PersistedBacktestRun(
            run_id=uuid4(),
            strategy_id=strategy_id,
            strategy_version=version.version,
            strategy_version_id=version_id,
            strategy_spec_hash=version.spec_hash,
            strategy_code_hash=version.code_hash,
            git_commit=version.git_commit,
            input_hash_version=2,
            runtime_id="synthetic_counter_runtime",
            runtime_version="1.0.0",
            runtime_parameter_hash="4" * 64,
            dataset_snapshot_id=uuid4(),
            dataset_snapshot_hash="5" * 64,
            config_hash="6" * 64,
            input_hash="7" * 64,
            result_hash="8" * 64,
            status=BacktestRunStatus.SUCCEEDED,
            started_at=NOW,
            finished_at=NOW,
            processed_bars=0,
            trades_count=0,
            created_at=NOW,
        )
        resources = create_database_resources(test_database_settings)
        try:
            await SQLAlchemyStrategyRepository(resources.session_factory).add(strategy)
            await SQLAlchemyStrategyVersionRepository(
                resources.session_factory
            ).add(version)
            repository = SQLAlchemyBacktestRunRepository(resources.session_factory)
            await repository.add(run)
            restored = await repository.get(run.run_id)
        finally:
            await resources.engine.dispose()

        assert restored is not None
        assert restored.input_hash_version == 2
        assert restored.runtime_id == "synthetic_counter_runtime"
        assert restored.runtime_version == "1.0.0"
        assert restored.runtime_parameter_hash == "4" * 64

    asyncio.run(scenario())
