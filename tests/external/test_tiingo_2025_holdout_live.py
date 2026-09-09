"""Opt-in live Tiingo 2025 schema and coverage test with no persistent writes."""

import asyncio
from pathlib import Path

import pytest

from quantos.data.adapters import ProviderInstrumentMappingRegistry, TiingoEodAdapter
from quantos.data.normalization import BarNormalizer
from quantos.data.quality import BarQualityValidator
from quantos.data.real_market.arcx_calendar_2025 import (
    ARCX_2025_CALENDAR_SOURCE,
    ARCX_2025_EXPECTED_SESSIONS,
    arcx_2025_sessions,
)
from quantos.data.real_market.holdout_scope import (
    TIINGO_2025_HOLDOUT_RANGE,
    tiingo_2025_holdout_ingestion_request,
)
from quantos.data.real_market.qualification import MultiYearDatasetCoverageReport
from quantos.data.real_market.verification_scope import live_spy_mapping
from quantos.data.reference import LocalTradingCalendarStore, ReferenceNormalizer
from quantos.research.holdout_dataset_models import SUPPORTED_HOLDOUT_ACTION_TYPES

pytestmark = pytest.mark.external


def test_tiingo_live_2025_holdout_schema_and_coverage(tmp_path: Path) -> None:
    async def scenario() -> None:
        calendar = LocalTradingCalendarStore(tmp_path)
        await calendar.write_sessions(
            arcx_2025_sessions(),
            source=ARCX_2025_CALENDAR_SOURCE,
        )
        adapter = TiingoEodAdapter.from_environment(
            mappings=ProviderInstrumentMappingRegistry((live_spy_mapping(),)),
            calendar_store=calendar,
            timeout_seconds=30.0,
        )
        dataset = await adapter.fetch_dataset(tiingo_2025_holdout_ingestion_request())
        normalized = BarNormalizer().normalize(dataset.bars)
        assert not normalized.rejected
        assert len(normalized.normalized) == ARCX_2025_EXPECTED_SESSIONS
        assert BarQualityValidator().validate_bars(normalized.normalized).is_valid
        coverage = MultiYearDatasetCoverageReport.create(
            research_range=TIINGO_2025_HOLDOUT_RANGE,
            sessions=arcx_2025_sessions(),
            bars=normalized.normalized,
        )
        assert coverage.is_complete
        assert coverage.missing_dates == ()
        assert coverage.duplicate_count == coverage.invalid_count == 0
        actions = ReferenceNormalizer().normalize_corporate_actions(dataset.actions)
        assert all(
            action.action_type in SUPPORTED_HOLDOUT_ACTION_TYPES for action in actions
        )

    asyncio.run(scenario())
