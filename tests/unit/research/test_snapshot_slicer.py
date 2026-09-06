"""Parent-only child Snapshot and fixed-Bar warmup tests."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.core.models import Bar
from quantos.data.contracts import HistoricalBarsRequest
from quantos.data.snapshot import DatasetComponentType, SnapshotDataProvider
from quantos.research import (
    DatasetSnapshotSlicer,
    ResearchDatasetPlanError,
    ResearchSplitError,
    ResearchSplitType,
    ResearchWarmupInsufficientError,
    WarmupRangeResolver,
)
from tests.fixtures.research_validation import validation_dataset


def resolve_and_slice(fixture: object, kind: ResearchSplitType) -> object:
    from tests.fixtures.research_validation import ValidationDatasetFixture

    assert isinstance(fixture, ValidationDatasetFixture)
    split = next(
        item for item in fixture.plan.ordered_splits if item.split_type is kind
    )
    config = asyncio.run(
        WarmupRangeResolver(fixture.snapshot_store).resolve(
            base_snapshot_id=fixture.base_snapshot.snapshot_id,
            split=split,
            warmup_bars=fixture.plan.warmup_bars,
        )
    )
    return DatasetSnapshotSlicer(fixture.snapshot_store).slice(
        plan=fixture.plan,
        split=split,
        split_config=config,
    )


def test_child_uses_parent_components_scope_and_deterministic_identity(
    tmp_path: Path,
) -> None:
    fixture = validation_dataset(tmp_path)
    first = resolve_and_slice(fixture, ResearchSplitType.DEVELOPMENT)
    second = resolve_and_slice(fixture, ResearchSplitType.DEVELOPMENT)
    from quantos.research import SplitSnapshotReference

    assert isinstance(first, SplitSnapshotReference)
    assert isinstance(second, SplitSnapshotReference)
    child = fixture.snapshot_store.require_valid(first.snapshot_id)
    parent = fixture.base_snapshot
    child_pinned = {
        (item.component_type, item.relative_path, item.content_hash)
        for item in child.components
        if item.component_type is not DatasetComponentType.INSTRUMENT_MASTER
    }
    parent_pinned = {
        (item.component_type, item.relative_path, item.content_hash)
        for item in parent.components
        if item.component_type is not DatasetComponentType.INSTRUMENT_MASTER
    }

    assert child_pinned == parent_pinned
    assert child.scope.start == first.config.warmup_start
    assert child.scope.end == first.config.evaluation_end
    assert child.scope.instruments == parent.scope.instruments
    assert child.instrument_fingerprint == parent.instrument_fingerprint
    assert first.snapshot_id == second.snapshot_id
    assert first.snapshot_hash == second.snapshot_hash


def test_split_and_warmup_scope_change_child_hash(tmp_path: Path) -> None:
    fixture = validation_dataset(tmp_path)
    development = resolve_and_slice(fixture, ResearchSplitType.DEVELOPMENT)
    validation = resolve_and_slice(fixture, ResearchSplitType.VALIDATION)
    from quantos.research import SplitSnapshotReference

    assert isinstance(development, SplitSnapshotReference)
    assert isinstance(validation, SplitSnapshotReference)
    assert development.snapshot_hash != validation.snapshot_hash
    split = fixture.plan.development
    config = asyncio.run(
        WarmupRangeResolver(fixture.snapshot_store).resolve(
            base_snapshot_id=fixture.base_snapshot.snapshot_id,
            split=split,
            warmup_bars=3,
        )
    )
    alternate = DatasetSnapshotSlicer(fixture.snapshot_store).slice(
        plan=fixture.plan,
        split=split,
        split_config=config,
    )
    assert alternate.snapshot_hash != development.snapshot_hash


def test_warmup_resolver_uses_exact_prior_bars_and_excludes_evaluation(
    tmp_path: Path,
) -> None:
    fixture = validation_dataset(tmp_path)
    split = fixture.plan.development
    resolved = asyncio.run(
        WarmupRangeResolver(fixture.snapshot_store).resolve(
            base_snapshot_id=fixture.base_snapshot.snapshot_id,
            split=split,
            warmup_bars=5,
        )
    )

    expected = next(item.timestamp for item in fixture.bars if item.symbol == "TEST_A")
    assert resolved.warmup_start == expected
    assert resolved.warmup_start < resolved.evaluation_start
    with pytest.raises(ResearchWarmupInsufficientError, match="insufficient"):
        asyncio.run(
            WarmupRangeResolver(fixture.snapshot_store).resolve(
                base_snapshot_id=fixture.base_snapshot.snapshot_id,
                split=split,
                warmup_bars=6,
            )
        )


def test_warmup_resolver_handles_multiple_instruments(tmp_path: Path) -> None:
    fixture = validation_dataset(tmp_path, symbols=("TEST_A", "TEST_B"))
    resolved = asyncio.run(
        WarmupRangeResolver(fixture.snapshot_store).resolve(
            base_snapshot_id=fixture.base_snapshot.snapshot_id,
            split=fixture.plan.development,
            warmup_bars=5,
        )
    )

    assert resolved.warmup_start == min(item.timestamp for item in fixture.bars)


def test_warmup_resolver_counts_bars_across_calendar_gaps(tmp_path: Path) -> None:
    fixture = validation_dataset(
        tmp_path,
        symbols=("TEST_A", "TEST_B"),
        missing_indexes={"TEST_B": frozenset({4})},
    )
    resolved = asyncio.run(
        WarmupRangeResolver(fixture.snapshot_store).resolve(
            base_snapshot_id=fixture.base_snapshot.snapshot_id,
            split=fixture.plan.development,
            warmup_bars=4,
        )
    )

    first_test_b = min(
        item.timestamp for item in fixture.bars if item.symbol == "TEST_B"
    )
    assert resolved.warmup_start == first_test_b


def test_warmup_resolver_never_falls_back_to_current_datahub(
    tmp_path: Path,
) -> None:
    fixture = validation_dataset(tmp_path)
    split = fixture.plan.development
    asyncio.run(
        fixture.bar_store.write_bars(
            (
                Bar(
                    symbol="TEST_A",
                    exchange="TESTEX",
                    timestamp=split.start - timedelta(hours=12),
                    open=Decimal("999"),
                    high=Decimal("999"),
                    low=Decimal("999"),
                    close=Decimal("999"),
                    volume=Decimal("1000"),
                    timeframe=Timeframe.ONE_DAY,
                ),
            ),
            source="synthetic-current-warmup-drift",
        )
    )

    with pytest.raises(ResearchWarmupInsufficientError, match="insufficient"):
        asyncio.run(
            WarmupRangeResolver(fixture.snapshot_store).resolve(
                base_snapshot_id=fixture.base_snapshot.snapshot_id,
                split=split,
                warmup_bars=6,
            )
        )


def test_adjusted_child_keeps_factor_calendar_and_adjusts_once(tmp_path: Path) -> None:
    fixture = validation_dataset(tmp_path, adjustment=AdjustmentType.FORWARD)
    reference = resolve_and_slice(fixture, ResearchSplitType.DEVELOPMENT)
    from quantos.research import SplitSnapshotReference

    assert isinstance(reference, SplitSnapshotReference)
    child = fixture.snapshot_store.require_valid(reference.snapshot_id)
    component_types = {item.component_type for item in child.components}
    assert DatasetComponentType.ADJUSTMENT_FACTOR_FILE in component_types
    assert DatasetComponentType.TRADING_CALENDAR_FILE in component_types
    result = asyncio.run(
        SnapshotDataProvider(child.snapshot_id, fixture.snapshot_store).get_bars(
            HistoricalBarsRequest(
                symbols=("TEST_A",),
                exchange="TESTEX",
                start=reference.config.warmup_start,
                end=reference.config.evaluation_end,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.FORWARD,
            )
        )
    )
    raw = next(item for item in fixture.bars if item.symbol == "TEST_A")
    assert result.bars[0].close == raw.close * Decimal("0.5")


def test_current_datahub_drift_does_not_change_child(tmp_path: Path) -> None:
    fixture = validation_dataset(tmp_path)
    before = resolve_and_slice(fixture, ResearchSplitType.DEVELOPMENT)
    from quantos.research import SplitSnapshotReference

    assert isinstance(before, SplitSnapshotReference)
    drift_time = fixture.base_snapshot.scope.end + timedelta(days=400, hours=2)
    asyncio.run(
        fixture.bar_store.write_bars(
            (
                Bar(
                    symbol="UNRELATED",
                    exchange="OTHER",
                    timestamp=drift_time,
                    open=Decimal("1"),
                    high=Decimal("1"),
                    low=Decimal("1"),
                    close=Decimal("1"),
                    volume=Decimal("1"),
                    timeframe=Timeframe.ONE_DAY,
                ),
            ),
            source="synthetic-current-drift",
        )
    )
    after = resolve_and_slice(fixture, ResearchSplitType.DEVELOPMENT)
    assert isinstance(after, SplitSnapshotReference)
    assert after.snapshot_id == before.snapshot_id
    assert after.snapshot_hash == before.snapshot_hash


def test_parent_tamper_and_outside_scope_fail_closed(tmp_path: Path) -> None:
    fixture = validation_dataset(tmp_path)
    invalid_plan = fixture.plan.model_copy(
        update={
            "development": fixture.plan.development.model_copy(
                update={"start": fixture.base_snapshot.scope.start - timedelta(days=1)}
            )
        }
    )
    with pytest.raises(ResearchDatasetPlanError, match="outside"):
        DatasetSnapshotSlicer(fixture.snapshot_store).require_plan_base(invalid_plan)

    bar_component = next(
        item
        for item in fixture.base_snapshot.components
        if item.component_type is DatasetComponentType.BAR_FILE
    )
    fixture.snapshot_store.component_path(bar_component).write_bytes(b"tampered")
    with pytest.raises(ResearchDatasetPlanError, match="validation"):
        DatasetSnapshotSlicer(fixture.snapshot_store).require_plan_base(fixture.plan)


def test_slicer_rejects_undeclared_split_and_non_integer_warmup(
    tmp_path: Path,
) -> None:
    fixture = validation_dataset(tmp_path)
    undeclared = fixture.plan.development.model_copy(
        update={"split_id": fixture.plan.validation.split_id}
    )
    config = asyncio.run(
        WarmupRangeResolver(fixture.snapshot_store).resolve(
            base_snapshot_id=fixture.base_snapshot.snapshot_id,
            split=undeclared,
            warmup_bars=5,
        )
    )
    with pytest.raises(ResearchSplitError, match="not declared"):
        DatasetSnapshotSlicer(fixture.snapshot_store).slice(
            plan=fixture.plan,
            split=undeclared,
            split_config=config,
        )
    with pytest.raises(ResearchDatasetPlanError, match="integer"):
        asyncio.run(
            WarmupRangeResolver(fixture.snapshot_store).resolve(
                base_snapshot_id=fixture.base_snapshot.snapshot_id,
                split=fixture.plan.development,
                warmup_bars=True,
            )
        )
