"""Reserved holdout research-path guard tests."""

import asyncio
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import pytest

from quantos.backtest import (
    BacktestQueryService,
    BacktestResultService,
    BacktestService,
)
from quantos.core.enums import PositionSizingMode
from quantos.data.snapshot import DatasetSnapshotStore
from quantos.research import (
    HOLDOUT_END,
    HOLDOUT_START,
    HoldoutProtocolArtifactStore,
    HoldoutResearchGuard,
    ResearchExperimentService,
)
from quantos.research.exceptions import ResearchProtocolError
from tests.unit.backtest.helpers import make_config
from tests.unit.research.test_holdout_protocol import protocol


class BacktestProbe:
    def __init__(self) -> None:
        self.calls = 0

    async def build_run_input(self, **_kwargs: object) -> Any:
        self.calls += 1
        return None


def test_ordinary_research_preflight_cannot_enter_reserved_2025(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data"
    artifacts = HoldoutProtocolArtifactStore(data_root / "research" / "m1-12")
    artifacts.reserve(protocol())
    probe = BacktestProbe()
    service = ResearchExperimentService(
        backtests=cast(BacktestService, probe),
        results=cast(BacktestResultService, object()),
        queries=cast(BacktestQueryService, object()),
        snapshot_store=DatasetSnapshotStore(data_root),
    )
    config = make_config(
        start=HOLDOUT_START,
        end=HOLDOUT_END,
        position_sizing_mode=PositionSizingMode.TARGET_PERCENT,
        position_sizing_version=1,
    )

    with pytest.raises(ResearchProtocolError, match="reserved unseen holdout"):
        asyncio.run(
            service.preflight_run_input(
                strategy_version_id=uuid4(),
                dataset_snapshot_id=uuid4(),
                config=config,
            )
        )
    assert probe.calls == 0


def test_nonoverlapping_ordinary_range_is_not_blocked(tmp_path: Path) -> None:
    artifacts = HoldoutProtocolArtifactStore(tmp_path)
    artifacts.reserve(protocol())
    HoldoutResearchGuard(artifacts).require_ordinary_research_allowed(
        start=HOLDOUT_START.replace(year=2024),
        end=HOLDOUT_START,
    )


def test_bound_execution_remains_disabled_until_later_stage(tmp_path: Path) -> None:
    artifacts = HoldoutProtocolArtifactStore(tmp_path)
    lock = artifacts.reserve(protocol())
    guard = HoldoutResearchGuard(artifacts)

    with pytest.raises(ResearchProtocolError, match="Snapshot identity is absent"):
        guard.require_bound_execution_allowed(
            protocol_hash=lock.protocol.protocol_hash,
            dataset_snapshot_hash=None,
        )
    with pytest.raises(ResearchProtocolError, match="later execution stage"):
        guard.require_bound_execution_allowed(
            protocol_hash=lock.protocol.protocol_hash,
            dataset_snapshot_hash="d" * 64,
        )
