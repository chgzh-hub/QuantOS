"""Qualify and persist the fixed M1-08A/B Tiingo multi-year dataset safely."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pyarrow.parquet as pq  # type: ignore[import-untyped]
from sqlalchemy import func, select

from quantos.config import load_settings
from quantos.core.enums import AdjustmentType, CorporateActionType, Timeframe
from quantos.core.models import CorporateAction
from quantos.data import HistoricalBarsRequest
from quantos.data.adapters import ProviderInstrumentMappingRegistry, TiingoEodAdapter
from quantos.data.normalization import BarNormalizer
from quantos.data.quality import BarQualityValidator
from quantos.data.real_market.arcx_calendar_2022_2024 import (
    ARCX_CALENDAR_SOURCE,
    ARCX_EARLY_CLOSE_DATES,
    ARCX_EXPECTED_SESSIONS_BY_YEAR,
    multi_year_arcx_sessions,
)
from quantos.data.real_market.qualification import (
    CorporateActionSafetyReport,
    MultiYearDatasetCoverageReport,
    RealMarketResearchDataset,
    RealMarketResearchEligibilityGate,
)
from quantos.data.real_market.tiingo_scope import (
    MULTI_YEAR_END,
    MULTI_YEAR_START,
    TIINGO_RESEARCH_RANGE,
    live_spy_instrument,
    live_spy_mapping,
    tiingo_dataset_request,
    tiingo_ingestion_request,
)
from quantos.data.real_market.tiingo_service import TiingoMultiYearImportService
from quantos.data.reference import (
    CorporateActionParquetCodec,
    InstrumentReferenceService,
    LocalCorporateActionStore,
    LocalTradingCalendarStore,
    ReferenceNormalizer,
    validate_bars_against_reference,
)
from quantos.data.snapshot import (
    DatasetComponentType,
    DatasetSnapshot,
    DatasetSnapshotBuilder,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    SnapshotDataProvider,
)
from quantos.data.storage import LocalBarStore
from quantos.db import create_database_resources
from quantos.persistence.models import (
    BacktestArtifactORM,
    BacktestMetricsORM,
    BacktestRunORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    TradeORM,
)
from quantos.persistence.repositories import SQLAlchemyInstrumentRepository

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "data" / "parquet"
M1_07_SNAPSHOT_ID = UUID("ab318ad8-f0b5-4404-98e0-b1b77904b927")
PRODUCTION_FACT_MODELS = (
    SignalORM,
    OrderIntentORM,
    RiskDecisionORM,
    OrderORM,
    TradeORM,
    PositionORM,
    PortfolioSnapshotORM,
)
RESEARCH_MODELS = (BacktestRunORM, BacktestMetricsORM, BacktestArtifactORM)


async def _counts(session_factory: Any, models: Sequence[type[Any]]) -> tuple[int, ...]:
    async with session_factory() as session:
        values: list[int] = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            values.append(int(value or 0))
        return tuple(values)


async def _ensure_persistent_calendar(
    store: LocalTradingCalendarStore,
) -> dict[str, int]:
    expected = multi_year_arcx_sessions()
    existing = await store.get_calendar(
        "ARCX",
        MULTI_YEAR_START.date(),
        (MULTI_YEAR_END - timedelta(microseconds=1)).date(),
    )
    expected_by_date = {item.trading_date: item for item in expected}
    existing_by_date = {item.trading_date: item for item in existing}
    for trading_date, session in existing_by_date.items():
        expected_session = expected_by_date.get(trading_date)
        if expected_session is None or expected_session != session:
            raise RuntimeError(
                "Persistent ARCX Calendar conflicts with reviewed facts."
            )
    missing = tuple(
        session for session in expected if session.trading_date not in existing_by_date
    )
    result = None
    if missing:
        result = await store.write_sessions(missing, source=ARCX_CALENDAR_SOURCE)
    return {
        "existing": len(existing),
        "written": 0 if result is None else result.records_written,
        "skipped": 0 if result is None else result.records_skipped,
    }


def _snapshot_request() -> DatasetSnapshotRequest:
    return DatasetSnapshotRequest(
        name="spy-arcx-tiingo-multi-year-raw-v1",
        description=(
            "Tiingo raw/NONE 2022-2024 archival research dataset with separate "
            "Corporate Action provenance; not approved for economic evaluation."
        ),
        created_by="human:m1-08ab-tiingo-qualification",
        instruments=(TIINGO_RESEARCH_RANGE.instrument,),
        start=MULTI_YEAR_START,
        end=MULTI_YEAR_END,
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
    )


def _matching_snapshots(
    store: DatasetSnapshotStore, request: DatasetSnapshotRequest
) -> list[DatasetSnapshot]:
    return [
        item
        for item in store.list()
        if item.scope == request
        and item.created_by == request.created_by
        and item.name == request.name
    ]


async def _ensure_two_snapshots(
    *,
    builder: DatasetSnapshotBuilder,
    store: DatasetSnapshotStore,
    request: DatasetSnapshotRequest,
) -> tuple[DatasetSnapshot, DatasetSnapshot, int]:
    matching = _matching_snapshots(store, request)
    created = 0
    while len(matching) < 2:
        matching.append(await builder.create(request))
        created += 1
    first, second = matching[:2]
    if (
        first.snapshot_id == second.snapshot_id
        or first.snapshot_hash != second.snapshot_hash
    ):
        raise RuntimeError("Dataset Snapshot determinism validation failed.")
    return first, second, created


def _read_frozen_actions(
    snapshot: DatasetSnapshot, store: DatasetSnapshotStore
) -> tuple[CorporateAction, ...]:
    codec = CorporateActionParquetCodec()
    actions: list[CorporateAction] = []
    for component in snapshot.components:
        if component.component_type is not DatasetComponentType.CORPORATE_ACTION_FILE:
            continue
        table = pq.ParquetFile(store.component_path(component)).read()
        actions.extend(codec.table_to_actions(table))
    return tuple(
        sorted(
            (
                action
                for action in actions
                if action.symbol == "SPY"
                and action.exchange == "ARCX"
                and MULTI_YEAR_START.date() <= action.ex_date < MULTI_YEAR_END.date()
            ),
            key=lambda item: (item.ex_date, item.action_type.value, item.action_id.hex),
        )
    )


async def run_qualification() -> dict[str, object]:
    if not os.getenv("QUANTOS_TIINGO_API_TOKEN"):
        raise RuntimeError("Tiingo credential is unavailable.")
    sessions = multi_year_arcx_sessions()
    if len(sessions) != sum(ARCX_EXPECTED_SESSIONS_BY_YEAR.values()):
        raise RuntimeError("Reviewed ARCX Calendar has an invalid session count.")

    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        instrument_repository = SQLAlchemyInstrumentRepository(
            resources.session_factory
        )
        reference = InstrumentReferenceService(instrument_repository)
        expected_instrument = live_spy_instrument()
        existing_instrument = await reference.get_instrument("SPY", "ARCX")
        if existing_instrument is None or existing_instrument != expected_instrument:
            raise RuntimeError("Instrument Master does not match fixed SPY/ARCX facts.")

        snapshot_store_before = DatasetSnapshotStore(DATA_ROOT)
        m1_07_before = snapshot_store_before.require_valid(M1_07_SNAPSHOT_ID)
        m1_07_hash_before = m1_07_before.snapshot_hash
        production_before = await _counts(
            resources.session_factory, PRODUCTION_FACT_MODELS
        )
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)

        mappings = ProviderInstrumentMappingRegistry((live_spy_mapping(),))
        with tempfile.TemporaryDirectory(prefix="quantos-tiingo-preflight-") as temp:
            temporary_root = Path(temp)
            temporary_calendar = LocalTradingCalendarStore(temporary_root)
            calendar_write = await temporary_calendar.write_sessions(
                sessions, source=ARCX_CALENDAR_SOURCE
            )
            if calendar_write.records_written != len(sessions):
                raise RuntimeError(
                    "Temporary reviewed Calendar could not be committed."
                )
            adapter = TiingoEodAdapter.from_environment(
                mappings=mappings,
                calendar_store=temporary_calendar,
                timeout_seconds=30.0,
            )
            metadata = await adapter.fetch_metadata("SPY", "ARCX")
            if (
                metadata.start_date > MULTI_YEAR_START.date()
                or metadata.end_date < (MULTI_YEAR_END - timedelta(days=1)).date()
            ):
                raise RuntimeError("Tiingo metadata does not cover the fixed range.")
            live_dataset = await adapter.fetch_dataset(tiingo_ingestion_request())
            normalized_result = BarNormalizer().normalize(live_dataset.bars)
            if normalized_result.rejected or not normalized_result.normalized:
                raise RuntimeError("Tiingo full-range Bars failed normalization.")
            normalized_bars = normalized_result.normalized
            if not BarQualityValidator().validate_bars(normalized_bars).is_valid:
                raise RuntimeError("Tiingo full-range Bars failed quality validation.")
            reference_report = await validate_bars_against_reference(
                normalized_bars, reference
            )
            if not reference_report.is_valid:
                raise RuntimeError("Tiingo Bars failed Calendar/Instrument validation.")
            coverage = MultiYearDatasetCoverageReport.create(
                research_range=TIINGO_RESEARCH_RANGE,
                sessions=sessions,
                bars=normalized_bars,
            )
            if not coverage.is_complete:
                raise RuntimeError("Tiingo fixed-range coverage is incomplete.")
            actions = ReferenceNormalizer().normalize_corporate_actions(
                live_dataset.actions
            )
            action_hash = live_dataset.action_content_hash
            safety_preflight = CorporateActionSafetyReport.create(
                research_range=TIINGO_RESEARCH_RANGE,
                actions=actions,
                source="tiingo:eod:v1",
                action_component_hash=action_hash,
            )

        bar_store = LocalBarStore(DATA_ROOT)
        calendar_store = LocalTradingCalendarStore(DATA_ROOT)
        action_store = LocalCorporateActionStore(DATA_ROOT)
        calendar_import = await _ensure_persistent_calendar(calendar_store)
        persistent_adapter = TiingoEodAdapter.from_environment(
            mappings=mappings,
            calendar_store=calendar_store,
            timeout_seconds=30.0,
        )
        importer = TiingoMultiYearImportService(
            adapter=persistent_adapter,
            mappings=mappings,
            instrument_reference=reference,
            calendar_store=calendar_store,
            bar_store=bar_store,
            action_store=action_store,
        )
        request = tiingo_dataset_request()
        first_import = await importer.import_dataset(
            request=request,
            research_range=TIINGO_RESEARCH_RANGE,
            prepared_dataset=live_dataset,
        )
        second_import = await importer.import_dataset(
            request=request,
            research_range=TIINGO_RESEARCH_RANGE,
            prepared_dataset=live_dataset,
        )
        if (
            second_import.bars_written != 0
            or second_import.bars_skipped != len(normalized_bars)
            or second_import.actions_written != 0
            or second_import.actions_skipped != len(actions)
        ):
            raise RuntimeError("Tiingo persistent re-import is not idempotent.")

        bar_integrity = await bar_store.validate_store()
        calendar_integrity = await calendar_store.validate_store()
        action_integrity = await action_store.validate_store()
        if not (
            bar_integrity.is_valid
            and calendar_integrity.is_valid
            and action_integrity.is_valid
        ):
            raise RuntimeError("Persistent DataHub integrity validation failed.")

        bars_request = HistoricalBarsRequest(
            symbols=("SPY",),
            exchange="ARCX",
            start=MULTI_YEAR_START,
            end=MULTI_YEAR_END,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
        stored_bars = await bar_store.read_bars(bars_request)
        stored_coverage = MultiYearDatasetCoverageReport.create(
            research_range=TIINGO_RESEARCH_RANGE,
            sessions=sessions,
            bars=stored_bars,
        )
        if not stored_coverage.is_complete:
            raise RuntimeError(
                "Persistent Tiingo coverage differs from live preflight."
            )

        current_actions = await action_store.list_corporate_actions(
            instrument_id=expected_instrument.instrument_id,
            start=MULTI_YEAR_START.date(),
            end=(MULTI_YEAR_END - timedelta(days=1)).date(),
        )
        safety = CorporateActionSafetyReport.create(
            research_range=TIINGO_RESEARCH_RANGE,
            actions=current_actions,
            source="tiingo:eod:v1",
            action_component_hash=action_hash,
        )
        if safety.report_hash != safety_preflight.report_hash:
            raise RuntimeError("Persistent Corporate Action safety facts changed.")

        snapshot_store = DatasetSnapshotStore(DATA_ROOT)
        builder = DatasetSnapshotBuilder(
            bar_store=bar_store,
            calendar_store=calendar_store,
            instrument_reference=reference,
            snapshot_store=snapshot_store,
            action_store=action_store,
        )
        (
            first_snapshot,
            second_snapshot,
            snapshots_created,
        ) = await _ensure_two_snapshots(
            builder=builder,
            store=snapshot_store,
            request=_snapshot_request(),
        )
        reloaded_store = DatasetSnapshotStore(DATA_ROOT)
        reloaded = reloaded_store.require_valid(first_snapshot.snapshot_id)
        second_reloaded = reloaded_store.require_valid(second_snapshot.snapshot_id)
        provider = SnapshotDataProvider(reloaded.snapshot_id, reloaded_store)
        offline = await provider.get_bars(bars_request)
        if len(offline.bars) != len(stored_bars):
            raise RuntimeError("Offline Snapshot Bar count is inconsistent.")
        frozen_actions = _read_frozen_actions(reloaded, reloaded_store)
        if frozen_actions != current_actions:
            raise RuntimeError("Offline frozen Corporate Actions are inconsistent.")

        eligibility = RealMarketResearchEligibilityGate.evaluate(
            coverage=stored_coverage,
            safety=safety,
            snapshot_hash=reloaded.snapshot_hash,
            calendar_valid=calendar_integrity.is_valid,
            snapshot_valid=reloaded_store.validate(reloaded.snapshot_id).valid,
            adjustment=AdjustmentType.NONE,
        )
        dataset = RealMarketResearchDataset(
            snapshot_id=str(reloaded.snapshot_id),
            snapshot_hash=reloaded.snapshot_hash,
            coverage_report=stored_coverage,
            corporate_action_safety=safety,
            eligibility=eligibility,
            range_hash=TIINGO_RESEARCH_RANGE.range_hash,
        )
        production_after = await _counts(
            resources.session_factory, PRODUCTION_FACT_MODELS
        )
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        if production_after != production_before or research_after != research_before:
            raise RuntimeError("Dataset qualification changed trading/research facts.")

        m1_07_after = reloaded_store.require_valid(M1_07_SNAPSHOT_ID)
        if m1_07_after.snapshot_hash != m1_07_hash_before:
            raise RuntimeError("Existing M1-07 Snapshot changed.")

        component_counts: dict[str, int] = {}
        for component in reloaded.components:
            key = component.component_type.value
            component_counts[key] = component_counts.get(key, 0) + 1
        dividend_samples = [
            {"date": item.ex_date.isoformat(), "amount": str(item.cash_amount)}
            for item in frozen_actions
            if item.action_type is CorporateActionType.CASH_DIVIDEND
        ][:5]
        split_samples = [
            {
                "date": item.ex_date.isoformat(),
                "factor": (
                    None
                    if item.ratio_numerator is None or item.ratio_denominator is None
                    else str(item.ratio_numerator / item.ratio_denominator)
                ),
            }
            for item in frozen_actions
            if item.action_type
            in {CorporateActionType.SPLIT, CorporateActionType.REVERSE_SPLIT}
        ][:5]
        return {
            "status": "succeeded",
            "credential": "present",
            "provider": "tiingo",
            "instrument": "SPY@ARCX",
            "fixed_range": {
                "start": MULTI_YEAR_START.isoformat(),
                "end": MULTI_YEAR_END.isoformat(),
                "range_hash": TIINGO_RESEARCH_RANGE.range_hash,
            },
            "live": {
                "provider_rows": live_dataset.provider_received_count,
                "filtered_rows": len(live_dataset.records),
                "bar_hash": live_dataset.bar_content_hash,
                "action_hash": live_dataset.action_content_hash,
                "metadata_start": metadata.start_date.isoformat(),
                "metadata_end": metadata.end_date.isoformat(),
            },
            "calendar": {
                "source": ARCX_CALENDAR_SOURCE,
                "total": len(sessions),
                "by_year": ARCX_EXPECTED_SESSIONS_BY_YEAR,
                "early_close_count": len(ARCX_EARLY_CLOSE_DATES),
                "early_close_dates": [
                    item.isoformat() for item in sorted(ARCX_EARLY_CLOSE_DATES)
                ],
                "persistent_import": calendar_import,
            },
            "coverage": stored_coverage.model_dump(mode="json"),
            "import": {
                "first": first_import.model_dump(mode="json"),
                "second": second_import.model_dump(mode="json"),
            },
            "actions": {
                "count": len(frozen_actions),
                "dividends": safety.dividend_count,
                "splits": safety.split_count,
                "dividend_samples": dividend_samples,
                "split_samples": split_samples,
                "safety": safety.model_dump(mode="json"),
            },
            "datahub": {
                "bars": bar_integrity.model_dump(mode="json"),
                "calendar": calendar_integrity.model_dump(mode="json"),
                "actions": action_integrity.model_dump(mode="json"),
            },
            "snapshot": {
                "snapshot_id": str(reloaded.snapshot_id),
                "snapshot_hash": reloaded.snapshot_hash,
                "second_snapshot_id": str(second_reloaded.snapshot_id),
                "second_snapshot_hash": second_reloaded.snapshot_hash,
                "created_now": snapshots_created,
                "valid": reloaded_store.validate(reloaded.snapshot_id).valid,
                "component_counts": component_counts,
                "offline_bars": len(offline.bars),
                "offline_first": offline.bars[0].timestamp.isoformat(),
                "offline_last": offline.bars[-1].timestamp.isoformat(),
                "offline_actions": len(frozen_actions),
                "current_datahub_drift": False,
            },
            "eligibility": dataset.eligibility.model_dump(mode="json"),
            "m1_07": {
                "snapshot_id": str(M1_07_SNAPSHOT_ID),
                "snapshot_hash": m1_07_after.snapshot_hash,
                "unchanged": True,
            },
            "database": {
                "production_fact_delta": [
                    after - before
                    for before, after in zip(
                        production_before, production_after, strict=True
                    )
                ],
                "research_fact_delta": [
                    after - before
                    for before, after in zip(
                        research_before, research_after, strict=True
                    )
                ],
            },
            "strategy_evaluation": "not_run",
            "performance_metrics": "not_computed",
        }
    finally:
        await resources.engine.dispose()


def main() -> int:
    try:
        result = asyncio.run(run_qualification())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
