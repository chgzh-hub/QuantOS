"""Additional M1-10 component, child, and current-action drift gates."""

import asyncio
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest

from quantos.config import Settings
from quantos.core.enums import CorporateActionType
from quantos.core.models import CorporateAction
from quantos.data.reference import LocalCorporateActionStore
from quantos.data.snapshot import DatasetComponentType
from quantos.research import DatasetSnapshotSlicer, WarmupRangeResolver
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.oos_service import RealMarketOOSExperimentService
from tests.fixtures.research_validation import validation_governance
from tests.integration.research.test_real_market_oos import _dataset, _plan
from tests.integration.research.test_research_validation import (
    build_system,
    run_count,
)


@pytest.mark.parametrize(
    "component_type",
    (
        DatasetComponentType.BAR_FILE,
        DatasetComponentType.TRADING_CALENDAR_FILE,
        DatasetComponentType.CORPORATE_ACTION_FILE,
    ),
)
def test_each_pinned_component_tamper_fails_before_run(
    component_type: DatasetComponentType,
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        fixture = await _dataset(tmp_path / component_type.value)
        governance = validation_governance()
        plan = _plan(fixture, governance)
        component = next(
            item
            for item in fixture.base_snapshot.components
            if item.component_type is component_type
        )
        component_path = fixture.root / component.relative_path
        component_path.write_bytes(component_path.read_bytes() + b"tamper")
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / f"{component_type.value}-artifacts",
        )
        before = await run_count(test_database_settings)

        with pytest.raises(ResearchProtocolError):
            await RealMarketOOSExperimentService(
                pairs=system.pairs,
                slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
                warmup=WarmupRangeResolver(fixture.snapshot_store),
                snapshot_store=fixture.snapshot_store,
            ).run(plan, hypothesis="fixed", created_by="test")

        assert await run_count(test_database_settings) == before

    asyncio.run(scenario())


def test_base_manifest_tamper_fails_before_run(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        fixture = await _dataset(tmp_path / "base-manifest")
        governance = validation_governance()
        plan = _plan(fixture, governance)
        manifest = (
            fixture.root
            / "snapshots"
            / str(fixture.base_snapshot.snapshot_id)
            / "snapshot.json"
        )
        document = json.loads(manifest.read_text(encoding="utf-8"))
        document["snapshot_hash"] = "0" * 64
        manifest.write_text(json.dumps(document), encoding="utf-8")
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "base-manifest-artifacts",
        )
        before = await run_count(test_database_settings)

        with pytest.raises(ResearchProtocolError):
            await RealMarketOOSExperimentService(
                pairs=system.pairs,
                slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
                warmup=WarmupRangeResolver(fixture.snapshot_store),
                snapshot_store=fixture.snapshot_store,
            ).run(plan, hypothesis="fixed", created_by="test")

        assert await run_count(test_database_settings) == before

    asyncio.run(scenario())


def test_existing_child_manifest_tamper_fails_before_run(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        fixture = await _dataset(tmp_path / "child-manifest")
        governance = validation_governance()
        plan = _plan(fixture, governance)
        split = plan.dataset_plan.out_of_sample
        warmup = WarmupRangeResolver(fixture.snapshot_store)
        slicer = DatasetSnapshotSlicer(fixture.snapshot_store)
        config = await warmup.resolve(
            base_snapshot_id=plan.dataset_plan.base_snapshot_id,
            split=split,
            warmup_bars=plan.dataset_plan.warmup_bars,
        )
        child = slicer.slice(plan=plan.dataset_plan, split=split, split_config=config)
        manifest = fixture.root / "snapshots" / str(child.snapshot_id) / "snapshot.json"
        document = json.loads(manifest.read_text(encoding="utf-8"))
        document["snapshot_hash"] = "0" * 64
        manifest.write_text(json.dumps(document), encoding="utf-8")
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "child-manifest-artifacts",
        )
        before = await run_count(test_database_settings)

        with pytest.raises(ResearchProtocolError):
            await RealMarketOOSExperimentService(
                pairs=system.pairs,
                slicer=slicer,
                warmup=warmup,
                snapshot_store=fixture.snapshot_store,
            ).run(plan, hypothesis="fixed", created_by="test")

        assert await run_count(test_database_settings) == before

    asyncio.run(scenario())


def test_current_corporate_action_drift_does_not_change_frozen_experiment(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        fixture = await _dataset(tmp_path / "current-action-drift")
        governance = validation_governance()
        plan = _plan(fixture, governance)
        await LocalCorporateActionStore(fixture.root).write_corporate_actions(
            (
                CorporateAction(
                    instrument_id=UUID(int=2201),
                    symbol="TEST_A",
                    exchange="TESTEX",
                    action_type=CorporateActionType.CASH_DIVIDEND,
                    ex_date=(fixture.plan.validation.start + timedelta(days=10)).date(),
                    cash_amount=Decimal("9.99"),
                    currency="CNY",
                    source="fixture:current-action-drift",
                ),
            ),
            source="fixture:current-action-drift",
        )
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "current-action-drift-artifacts",
        )
        result = await RealMarketOOSExperimentService(
            pairs=system.pairs,
            slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
            warmup=WarmupRangeResolver(fixture.snapshot_store),
            snapshot_store=fixture.snapshot_store,
        ).run(plan, hypothesis="fixed", created_by="test")

        assert result.plan_hash == plan.plan_hash
        assert fixture.snapshot_store.validate(fixture.base_snapshot.snapshot_id).valid

    asyncio.run(scenario())
