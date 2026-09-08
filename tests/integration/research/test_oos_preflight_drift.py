"""M1-10 must stop before OOS when governed runtime identity drifts."""

import asyncio
from pathlib import Path
from uuid import UUID

import pytest

from quantos.backtest import BacktestRunInput
from quantos.config import Settings
from quantos.research import DatasetSnapshotSlicer, WarmupRangeResolver
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.oos_service import RealMarketOOSExperimentService
from tests.fixtures.research_validation import validation_governance
from tests.integration.research.test_real_market_oos import (
    RecordingPairs,
    _dataset,
    _plan,
)
from tests.integration.research.test_research_validation import (
    build_system,
    run_count,
)


class DriftedPreflightPairs(RecordingPairs):
    async def preflight_run_input(
        self,
        *,
        strategy_version_id: UUID,
        dataset_snapshot_id: UUID,
        config: object,
    ) -> BacktestRunInput:
        resolved = await super().preflight_run_input(
            strategy_version_id=strategy_version_id,
            dataset_snapshot_id=dataset_snapshot_id,
            config=config,
        )
        return resolved.model_copy(update={"runtime_parameter_hash": "0" * 64})


def test_runtime_drift_at_seal_blocks_both_oos_runs(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        fixture = await _dataset(tmp_path / "runtime-drift")
        governance = validation_governance()
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "runtime-drift-artifacts",
        )
        recording = DriftedPreflightPairs(system.pairs)
        service = RealMarketOOSExperimentService(
            pairs=recording,
            slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
            warmup=WarmupRangeResolver(fixture.snapshot_store),
            snapshot_store=fixture.snapshot_store,
        )
        before = await run_count(test_database_settings)

        with pytest.raises(ResearchProtocolError, match="provenance changed"):
            await service.run(
                _plan(fixture, governance), hypothesis="fixed", created_by="test"
            )

        assert len(recording.calls) == 4
        assert all("out_of_sample" not in item for item in recording.calls)
        assert await run_count(test_database_settings) == before + 4

    asyncio.run(scenario())
