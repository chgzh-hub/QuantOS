"""Extend the frozen SPY research dataset with pre-2022 warmup context."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pyarrow.parquet as pq  # type: ignore[import-untyped]
from sqlalchemy import func, select

from quantos.backtest import (
    CORPORATE_ACTION_ACCOUNTING_VERSION,
    CorporateActionLedger,
)
from quantos.config import load_settings
from quantos.core.enums import (
    AdjustmentType,
    CorporateActionAccountingMode,
    CorporateActionType,
    Timeframe,
)
from quantos.core.models import CorporateAction
from quantos.data import HistoricalBarsRequest
from quantos.data.adapters import ProviderInstrumentMappingRegistry, TiingoEodAdapter
from quantos.data.calendar import TradingCalendarRequest
from quantos.data.normalization import BarNormalizer
from quantos.data.quality import BarQualityValidator
from quantos.data.real_market.arcx_calendar_2021_12 import (
    ARCX_DECEMBER_2021_CALENDAR_SOURCE,
    ARCX_DECEMBER_2021_EXPECTED_SESSIONS,
    december_2021_arcx_sessions,
)
from quantos.data.real_market.arcx_calendar_2022_2024 import (
    ARCX_CALENDAR_SOURCE,
    multi_year_arcx_sessions,
)
from quantos.data.real_market.qualification import (
    CorporateActionSafetyReport,
    MultiYearDatasetCoverageReport,
    RealMarketResearchEligibilityGate,
    RealMarketResearchEligibilityStatus,
)
from quantos.data.real_market.tiingo_scope import (
    live_spy_instrument,
    live_spy_mapping,
)
from quantos.data.real_market.tiingo_service import TiingoMultiYearImportService
from quantos.data.real_market.warmup_context_scope import (
    M1_10_EVALUATION_END,
    M1_10_EVALUATION_START,
    TIINGO_EXTENDED_BASE_RANGE,
    TIINGO_WARMUP_CONTEXT_RANGE,
    WARMUP_CONTEXT_BARS_REQUIRED,
    WARMUP_CONTEXT_START,
    tiingo_warmup_context_dataset_request,
    tiingo_warmup_context_ingestion_request,
)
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
from quantos.research import (
    ResearchSplitType,
    ResearchTimeSplit,
    WarmupRangeResolver,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "data" / "parquet"
M1_07_SNAPSHOT_ID = UUID("ab318ad8-f0b5-4404-98e0-b1b77904b927")
M1_08_SNAPSHOT_ID = UUID("4e3e991f-79b0-4685-b2a4-a2931e197e02")
M1_08_SNAPSHOT_HASH = "bf4e296d65b7274009ed3a67c52134a5e887e5d1c72612436140a803d98ea71f"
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
        values = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            values.append(int(value or 0))
        return tuple(values)


async def _ensure_context_calendar(
    store: LocalTradingCalendarStore,
) -> dict[str, int]:
    expected = december_2021_arcx_sessions()
    existing = await store.get_calendar(
        "ARCX",
        WARMUP_CONTEXT_START.date(),
        (M1_10_EVALUATION_START - timedelta(microseconds=1)).date(),
    )
    expected_by_date = {item.trading_date: item for item in expected}
    existing_by_date = {item.trading_date: item for item in existing}
    for trading_date, session in existing_by_date.items():
        if expected_by_date.get(trading_date) != session:
            raise RuntimeError(
                "Persistent December 2021 ARCX Calendar conflicts with reviewed facts."
            )
    missing = tuple(
        item for item in expected if item.trading_date not in existing_by_date
    )
    result = None
    if missing:
        result = await store.write_sessions(
            missing,
            source=ARCX_DECEMBER_2021_CALENDAR_SOURCE,
        )
    return {
        "existing": len(existing),
        "written": 0 if result is None else result.records_written,
        "skipped": 0 if result is None else result.records_skipped,
    }


def _extended_snapshot_request() -> DatasetSnapshotRequest:
    return DatasetSnapshotRequest(
        name="spy-arcx-tiingo-warmup-context-raw-v1",
        description=(
            "Tiingo raw/NONE SPY research data with December 2021 history context "
            "for the fixed 2022-2024 evaluation protocol; no strategy evaluation."
        ),
        created_by="human:m1-10a-warmup-context",
        instruments=(TIINGO_EXTENDED_BASE_RANGE.instrument,),
        start=WARMUP_CONTEXT_START,
        end=M1_10_EVALUATION_END,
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
        and item.name == request.name
        and item.created_by == request.created_by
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
    first = store.require_valid(first.snapshot_id)
    second = store.require_valid(second.snapshot_id)
    if first.snapshot_id == second.snapshot_id:
        raise RuntimeError("Snapshot determinism requires distinct UUIDs.")
    if first.snapshot_hash != second.snapshot_hash:
        raise RuntimeError("Equivalent extended Snapshots have different hashes.")
    return first, second, created


def _read_frozen_actions(
    snapshot: DatasetSnapshot,
    store: DatasetSnapshotStore,
) -> tuple[CorporateAction, ...]:
    codec = CorporateActionParquetCodec()
    actions: list[CorporateAction] = []
    for component in snapshot.components:
        if component.component_type is DatasetComponentType.CORPORATE_ACTION_FILE:
            actions.extend(
                codec.table_to_actions(
                    pq.ParquetFile(store.component_path(component)).read()
                )
            )
    return tuple(
        sorted(
            (
                item
                for item in actions
                if item.symbol == "SPY"
                and item.exchange == "ARCX"
                and snapshot.scope.start.date()
                <= item.ex_date
                < snapshot.scope.end.date()
            ),
            key=lambda item: (
                item.ex_date,
                item.action_type.value,
                item.action_id.hex,
            ),
        )
    )


async def run_extension() -> dict[str, object]:
    if not os.getenv("QUANTOS_TIINGO_API_TOKEN"):
        raise RuntimeError("Tiingo credential is unavailable.")
    context_sessions = december_2021_arcx_sessions()
    if len(context_sessions) != ARCX_DECEMBER_2021_EXPECTED_SESSIONS:
        raise RuntimeError("Reviewed December 2021 Calendar is incomplete.")

    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        repository = SQLAlchemyInstrumentRepository(resources.session_factory)
        reference = InstrumentReferenceService(repository)
        instrument = live_spy_instrument()
        if await reference.get_instrument("SPY", "ARCX") != instrument:
            raise RuntimeError("Instrument Master does not match fixed SPY/ARCX facts.")

        snapshot_store_before = DatasetSnapshotStore(DATA_ROOT)
        m1_07_before = snapshot_store_before.require_valid(M1_07_SNAPSHOT_ID)
        m1_08_before = snapshot_store_before.require_valid(M1_08_SNAPSHOT_ID)
        if m1_08_before.snapshot_hash != M1_08_SNAPSHOT_HASH:
            raise RuntimeError("M1-08 Snapshot hash changed before context extension.")
        m1_07_hash = m1_07_before.snapshot_hash
        m1_08_manifest = (
            DATA_ROOT / "snapshots" / str(M1_08_SNAPSHOT_ID) / "snapshot.json"
        ).read_bytes()
        production_before = await _counts(
            resources.session_factory, PRODUCTION_FACT_MODELS
        )
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)

        mappings = ProviderInstrumentMappingRegistry((live_spy_mapping(),))
        import tempfile

        with tempfile.TemporaryDirectory(
            prefix="quantos-tiingo-warmup-preflight-"
        ) as temp:
            temporary_calendar = LocalTradingCalendarStore(Path(temp))
            write = await temporary_calendar.write_sessions(
                context_sessions,
                source=ARCX_DECEMBER_2021_CALENDAR_SOURCE,
            )
            if write.records_written != len(context_sessions):
                raise RuntimeError("Temporary Context Calendar could not be committed.")
            live_adapter = TiingoEodAdapter.from_environment(
                mappings=mappings,
                calendar_store=temporary_calendar,
                timeout_seconds=30.0,
            )
            metadata = await live_adapter.fetch_metadata("SPY", "ARCX")
            if (
                metadata.start_date > WARMUP_CONTEXT_START.date()
                or metadata.end_date < M1_10_EVALUATION_START.date()
            ):
                raise RuntimeError("Tiingo metadata does not cover Context range.")
            live_dataset = await live_adapter.fetch_dataset(
                tiingo_warmup_context_ingestion_request()
            )
            normalized = BarNormalizer().normalize(live_dataset.bars)
            if normalized.rejected or not normalized.normalized:
                raise RuntimeError("Tiingo Context Bars failed normalization.")
            context_bars = normalized.normalized
            if not BarQualityValidator().validate_bars(context_bars).is_valid:
                raise RuntimeError("Tiingo Context Bars failed quality validation.")
            if not (
                await validate_bars_against_reference(context_bars, reference)
            ).is_valid:
                raise RuntimeError("Tiingo Context Bars failed Instrument validation.")
            context_coverage = MultiYearDatasetCoverageReport.create(
                research_range=TIINGO_WARMUP_CONTEXT_RANGE,
                sessions=context_sessions,
                bars=context_bars,
            )
            if not context_coverage.is_complete:
                raise RuntimeError("Tiingo Context coverage is incomplete.")
            context_actions = ReferenceNormalizer().normalize_corporate_actions(
                live_dataset.actions
            )

        bar_store = LocalBarStore(DATA_ROOT)
        calendar_store = LocalTradingCalendarStore(DATA_ROOT)
        action_store = LocalCorporateActionStore(DATA_ROOT)
        calendar_import = await _ensure_context_calendar(calendar_store)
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
        request = tiingo_warmup_context_dataset_request()
        first_import = await importer.import_dataset(
            request=request,
            research_range=TIINGO_WARMUP_CONTEXT_RANGE,
            prepared_dataset=live_dataset,
        )
        second_import = await importer.import_dataset(
            request=request,
            research_range=TIINGO_WARMUP_CONTEXT_RANGE,
            prepared_dataset=live_dataset,
        )
        if (
            first_import.bars_written + first_import.bars_skipped != len(context_bars)
            or first_import.actions_written + first_import.actions_skipped
            != len(context_actions)
            or second_import.bars_written != 0
            or second_import.bars_skipped != len(context_bars)
            or second_import.actions_written != 0
            or second_import.actions_skipped != len(context_actions)
        ):
            raise RuntimeError("Context persistent import is not idempotent.")

        bar_integrity = await bar_store.validate_store()
        calendar_integrity = await calendar_store.validate_store()
        action_integrity = await action_store.validate_store()
        if not (
            bar_integrity.is_valid
            and calendar_integrity.is_valid
            and action_integrity.is_valid
        ):
            raise RuntimeError("Persistent DataHub integrity validation failed.")

        all_sessions = (*context_sessions, *multi_year_arcx_sessions())
        full_bars_request = HistoricalBarsRequest(
            symbols=("SPY",),
            exchange="ARCX",
            start=WARMUP_CONTEXT_START,
            end=M1_10_EVALUATION_END,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
        stored_bars = await bar_store.read_bars(full_bars_request)
        full_coverage = MultiYearDatasetCoverageReport.create(
            research_range=TIINGO_EXTENDED_BASE_RANGE,
            sessions=all_sessions,
            bars=stored_bars,
        )
        if not full_coverage.is_complete:
            raise RuntimeError("Extended persistent coverage is incomplete.")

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
            request=_extended_snapshot_request(),
        )
        reloaded_store = DatasetSnapshotStore(DATA_ROOT)
        reloaded = reloaded_store.require_valid(first_snapshot.snapshot_id)
        second_reloaded = reloaded_store.require_valid(second_snapshot.snapshot_id)
        provider = SnapshotDataProvider(reloaded.snapshot_id, reloaded_store)
        offline_bars = await provider.get_bars(full_bars_request)
        offline_sessions = await provider.get_trading_calendar(
            TradingCalendarRequest(
                exchange="ARCX",
                start=WARMUP_CONTEXT_START.date(),
                end=(M1_10_EVALUATION_END - timedelta(microseconds=1)).date(),
            )
        )
        if len(offline_bars.bars) != len(stored_bars) or len(
            offline_sessions.sessions
        ) != len(all_sessions):
            raise RuntimeError("Offline extended Snapshot read is inconsistent.")

        development = ResearchTimeSplit(
            split_type=ResearchSplitType.DEVELOPMENT,
            start=M1_10_EVALUATION_START,
            end=M1_10_EVALUATION_START.replace(year=2023),
        )
        split_config = await WarmupRangeResolver(reloaded_store).resolve(
            base_snapshot_id=reloaded.snapshot_id,
            split=development,
            warmup_bars=WARMUP_CONTEXT_BARS_REQUIRED,
        )
        selected_result = await provider.get_bars(
            HistoricalBarsRequest(
                symbols=("SPY",),
                exchange="ARCX",
                start=split_config.warmup_start,
                end=split_config.evaluation_start,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.NONE,
            )
        )
        selected_warmup = selected_result.bars
        if len(selected_warmup) < WARMUP_CONTEXT_BARS_REQUIRED or any(
            item.timestamp >= M1_10_EVALUATION_START for item in selected_warmup
        ):
            raise RuntimeError("Resolver selected invalid pre-evaluation Context Bars.")

        frozen_actions = _read_frozen_actions(reloaded, reloaded_store)
        context_frozen_actions = tuple(
            item
            for item in frozen_actions
            if item.ex_date < M1_10_EVALUATION_START.date()
        )
        ledger = CorporateActionLedger.from_snapshot(
            snapshot=reloaded,
            store=reloaded_store,
            mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
        )
        ledger.prepare(
            start=M1_10_EVALUATION_START,
            end=M1_10_EVALUATION_END,
            sessions=offline_sessions.sessions,
            instruments=reloaded_store.load_instruments(reloaded.snapshot_id),
            base_currency="USD",
        )
        if any(
            ledger.actions_for(exchange="ARCX", trading_date=item.ex_date)
            for item in context_frozen_actions
        ):
            raise RuntimeError("A Context action entered the evaluation ledger.")

        action_safety = CorporateActionSafetyReport.create(
            research_range=TIINGO_EXTENDED_BASE_RANGE,
            actions=frozen_actions,
            source="frozen_snapshot",
            action_component_hash=ledger.provenance.component_hash,
            data_available=True,
        )
        eligibility = RealMarketResearchEligibilityGate.evaluate(
            coverage=full_coverage,
            safety=action_safety,
            snapshot_hash=reloaded.snapshot_hash,
            calendar_valid=calendar_integrity.is_valid,
            snapshot_valid=reloaded_store.validate(reloaded.snapshot_id).valid,
            adjustment=AdjustmentType.NONE,
            corporate_action_accounting=(
                CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            ),
            corporate_action_accounting_version=(CORPORATE_ACTION_ACCOUNTING_VERSION),
            action_component_hash=ledger.provenance.component_hash,
        )
        economic_eligible = (
            RealMarketResearchEligibilityStatus.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
        )
        if eligibility.status is not economic_eligible:
            raise RuntimeError("Extended Snapshot is not research eligible.")

        m1_07_after = reloaded_store.require_valid(M1_07_SNAPSHOT_ID)
        m1_08_after = reloaded_store.require_valid(M1_08_SNAPSHOT_ID)
        if (
            m1_07_after.snapshot_hash != m1_07_hash
            or m1_08_after.snapshot_hash != M1_08_SNAPSHOT_HASH
            or (
                DATA_ROOT / "snapshots" / str(M1_08_SNAPSHOT_ID) / "snapshot.json"
            ).read_bytes()
            != m1_08_manifest
        ):
            raise RuntimeError("An existing frozen Snapshot changed.")

        production_after = await _counts(
            resources.session_factory, PRODUCTION_FACT_MODELS
        )
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        if production_after != production_before or research_after != research_before:
            raise RuntimeError("Context extension changed trading/research facts.")

        component_counts: dict[str, int] = {}
        for component in reloaded.components:
            key = component.component_type.value
            component_counts[key] = component_counts.get(key, 0) + 1
        return {
            "status": "succeeded",
            "credential": "present",
            "network_scope": "tiingo_adapter_only",
            "provider": "tiingo",
            "instrument": "SPY@ARCX",
            "context_range": {
                "start": WARMUP_CONTEXT_START.isoformat(),
                "end": M1_10_EVALUATION_START.isoformat(),
                "range_hash": TIINGO_WARMUP_CONTEXT_RANGE.range_hash,
            },
            "evaluation_range_unchanged": {
                "start": M1_10_EVALUATION_START.isoformat(),
                "end": M1_10_EVALUATION_END.isoformat(),
            },
            "live": {
                "provider_rows": live_dataset.provider_received_count,
                "bars": len(context_bars),
                "actions": len(context_actions),
                "bar_hash": live_dataset.bar_content_hash,
                "action_hash": live_dataset.action_content_hash,
            },
            "calendar": {
                "source": ARCX_DECEMBER_2021_CALENDAR_SOURCE,
                "context_sessions": len(context_sessions),
                "persistent_import": calendar_import,
                "december_24_closed": True,
                "early_closes": [],
                "evaluation_source": ARCX_CALENDAR_SOURCE,
            },
            "coverage": {
                "context": context_coverage.model_dump(mode="json"),
                "extended": full_coverage.model_dump(mode="json"),
            },
            "import": {
                "first": first_import.model_dump(mode="json"),
                "second": second_import.model_dump(mode="json"),
            },
            "old_snapshots": {
                "m1_07_id": str(m1_07_after.snapshot_id),
                "m1_07_hash": m1_07_after.snapshot_hash,
                "m1_08_id": str(m1_08_after.snapshot_id),
                "m1_08_hash": m1_08_after.snapshot_hash,
                "unchanged": True,
            },
            "new_snapshots": {
                "primary_id": str(reloaded.snapshot_id),
                "determinism_id": str(second_reloaded.snapshot_id),
                "hash": reloaded.snapshot_hash,
                "same_hash": reloaded.snapshot_hash == second_reloaded.snapshot_hash,
                "created_now": snapshots_created,
                "components": component_counts,
                "bars": len(offline_bars.bars),
                "sessions": len(offline_sessions.sessions),
                "actions": len(frozen_actions),
                "context_actions": len(context_frozen_actions),
            },
            "warmup": {
                "required": WARMUP_CONTEXT_BARS_REQUIRED,
                "resolved": len(selected_warmup),
                "start": split_config.warmup_start.isoformat(),
                "evaluation_start": split_config.evaluation_start.isoformat(),
                "timestamps": [item.timestamp.isoformat() for item in selected_warmup],
                "all_pre_evaluation": all(
                    item.timestamp < M1_10_EVALUATION_START for item in selected_warmup
                ),
            },
            "corporate_actions": {
                "total": len(frozen_actions),
                "context": len(context_frozen_actions),
                "dividends": sum(
                    item.action_type is CorporateActionType.CASH_DIVIDEND
                    for item in frozen_actions
                ),
                "splits": sum(
                    item.action_type
                    in {
                        CorporateActionType.SPLIT,
                        CorporateActionType.REVERSE_SPLIT,
                    }
                    for item in frozen_actions
                ),
                "component_hash": ledger.provenance.component_hash,
                "context_scheduled_for_evaluation": 0,
            },
            "eligibility": eligibility.model_dump(mode="json"),
            "integrity": {
                "bars": bar_integrity.is_valid,
                "calendar": calendar_integrity.is_valid,
                "actions": action_integrity.is_valid,
                "snapshots": (
                    reloaded_store.validate(reloaded.snapshot_id).valid
                    and reloaded_store.validate(second_reloaded.snapshot_id).valid
                ),
            },
            "strategy_evaluation": "not_run",
            "oos_observation_status": "2024 remains unobserved",
            "production_facts_unchanged": True,
            "research_runs_unchanged": True,
        }
    finally:
        await resources.engine.dispose()


def main() -> int:
    try:
        result = asyncio.run(run_extension())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
