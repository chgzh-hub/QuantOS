"""Chronological research split, plan, and settings model tests."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.research import (
    ResearchBacktestSettings,
    ResearchDatasetPlan,
    ResearchSplitType,
    ResearchTimeSplit,
)

UTC = timezone.utc
START = datetime(2026, 1, 1, tzinfo=UTC)


def split(kind: ResearchSplitType, start_day: int, end_day: int) -> ResearchTimeSplit:
    return ResearchTimeSplit(
        split_type=kind,
        start=START + timedelta(days=start_day),
        end=START + timedelta(days=end_day),
    )


def plan(*, warmup_bars: int = 5, validation_start: int = 30) -> ResearchDatasetPlan:
    return ResearchDatasetPlan.create(
        name="Fixed chronological plan",
        created_by="human:researcher",
        base_snapshot_id=UUID(int=1),
        base_snapshot_hash="a" * 64,
        development=split(ResearchSplitType.DEVELOPMENT, 0, validation_start),
        validation=split(ResearchSplitType.VALIDATION, validation_start, 50),
        out_of_sample=split(ResearchSplitType.OUT_OF_SAMPLE, 50, 70),
        warmup_bars=warmup_bars,
    )


def test_time_split_is_frozen_timezone_aware_and_left_closed_right_open() -> None:
    value = split(ResearchSplitType.DEVELOPMENT, 0, 30)

    assert value.contains(value.start)
    assert value.contains(value.end - timedelta(microseconds=1))
    assert not value.contains(value.end)
    with pytest.raises(ValidationError):
        value.end = START
    with pytest.raises(ValidationError):
        ResearchTimeSplit(
            split_type=ResearchSplitType.DEVELOPMENT,
            start=START.replace(tzinfo=None),
            end=START + timedelta(days=1),
        )


@pytest.mark.parametrize(
    ("development", "validation", "out_of_sample"),
    [
        (
            split(ResearchSplitType.DEVELOPMENT, 0, 31),
            split(ResearchSplitType.VALIDATION, 30, 50),
            split(ResearchSplitType.OUT_OF_SAMPLE, 50, 70),
        ),
        (
            split(ResearchSplitType.DEVELOPMENT, 0, 30),
            split(ResearchSplitType.VALIDATION, 29, 51),
            split(ResearchSplitType.OUT_OF_SAMPLE, 50, 70),
        ),
        (
            split(ResearchSplitType.DEVELOPMENT, 0, 29),
            split(ResearchSplitType.VALIDATION, 30, 50),
            split(ResearchSplitType.OUT_OF_SAMPLE, 50, 70),
        ),
        (
            split(ResearchSplitType.DEVELOPMENT, 0, 30),
            split(ResearchSplitType.VALIDATION, 30, 49),
            split(ResearchSplitType.OUT_OF_SAMPLE, 50, 70),
        ),
    ],
)
def test_plan_rejects_overlap_and_gap(
    development: ResearchTimeSplit,
    validation: ResearchTimeSplit,
    out_of_sample: ResearchTimeSplit,
) -> None:
    with pytest.raises(ValidationError, match="continuous"):
        ResearchDatasetPlan.create(
            name="Invalid plan",
            created_by="human:researcher",
            base_snapshot_id=UUID(int=1),
            base_snapshot_hash="a" * 64,
            development=development,
            validation=validation,
            out_of_sample=out_of_sample,
            warmup_bars=5,
        )


def test_split_rejects_reverse_and_zero_duration() -> None:
    with pytest.raises(ValidationError, match="earlier"):
        split(ResearchSplitType.DEVELOPMENT, 1, 1)
    with pytest.raises(ValidationError, match="earlier"):
        split(ResearchSplitType.DEVELOPMENT, 2, 1)


def test_plan_hash_is_deterministic_and_excludes_descriptive_ids() -> None:
    first = plan()
    second = ResearchDatasetPlan.create(
        name="Another label",
        created_by="another:human",
        base_snapshot_id=UUID(int=99),
        base_snapshot_hash=first.base_snapshot_hash,
        development=first.development.model_copy(update={"split_id": UUID(int=10)}),
        validation=first.validation.model_copy(update={"split_id": UUID(int=11)}),
        out_of_sample=first.out_of_sample.model_copy(update={"split_id": UUID(int=12)}),
        warmup_bars=first.warmup_bars,
    )

    assert first.plan_hash == second.plan_hash
    with pytest.raises(ValidationError):
        first.name = "mutated"


def test_plan_hash_changes_with_boundary_or_warmup() -> None:
    baseline = plan()
    changed_boundary = plan(validation_start=31)
    changed_warmup = plan(warmup_bars=6)

    assert baseline.plan_hash != changed_boundary.plan_hash
    assert baseline.plan_hash != changed_warmup.plan_hash


def test_plan_rejects_tampered_hash_and_wrong_split_type() -> None:
    baseline = plan()
    payload = baseline.model_dump()
    payload["plan_hash"] = "b" * 64
    with pytest.raises(ValidationError, match="hash"):
        ResearchDatasetPlan.model_validate(payload)
    with pytest.raises(ValidationError, match="types"):
        ResearchDatasetPlan.create(
            name="Wrong labels",
            created_by="human:researcher",
            base_snapshot_id=UUID(int=1),
            base_snapshot_hash="a" * 64,
            development=split(ResearchSplitType.VALIDATION, 0, 30),
            validation=split(ResearchSplitType.DEVELOPMENT, 30, 50),
            out_of_sample=split(ResearchSplitType.OUT_OF_SAMPLE, 50, 70),
            warmup_bars=5,
        )


def test_backtest_settings_build_split_specific_config_without_mutation() -> None:
    settings = ResearchBacktestSettings(
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
        initial_cash=Decimal("1000"),
        base_currency="cny",
        seed=7,
    )
    target = split(ResearchSplitType.VALIDATION, 30, 50)
    config = settings.to_config(target)

    assert config.start == target.start
    assert config.end == target.end
    assert config.initial_cash == Decimal("1000")
    assert config.base_currency == "CNY"
    assert config.seed == 7
    assert not hasattr(settings, "start")
    assert not hasattr(settings, "end")
