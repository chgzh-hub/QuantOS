"""Acquire and qualify the frozen 2025 holdout without evaluating performance."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

import pyarrow.parquet as pq  # type: ignore[import-untyped]
from sqlalchemy import func, select

from quantos.config import load_settings
from quantos.core.enums import AdjustmentType, CorporateActionType, Timeframe
from quantos.core.models import Bar, CorporateAction
from quantos.core.strategy_hashing import hash_strategy_code
from quantos.core.time import utc_now
from quantos.data import HistoricalBarsRequest, TradingCalendarRequest
from quantos.data.adapters import (
    ProviderInstrumentMappingRegistry,
    TiingoEodAdapter,
    TiingoJsonTransport,
    TiingoUrllibJsonTransport,
)
from quantos.data.normalization import BarNormalizer
from quantos.data.quality import BarQualityValidator
from quantos.data.real_market.arcx_calendar_2025 import (
    ARCX_2025_CALENDAR_SOURCE,
    ARCX_2025_EARLY_CLOSE_DATES,
    ARCX_2025_EXPECTED_SESSIONS,
    ARCX_2025_HOLIDAYS,
    arcx_2025_sessions,
)
from quantos.data.real_market.holdout_scope import (
    HOLDOUT_SNAPSHOT_START,
    TIINGO_2025_HOLDOUT_RANGE,
    tiingo_2025_holdout_dataset_request,
    tiingo_2025_holdout_ingestion_request,
)
from quantos.data.real_market.qualification import MultiYearDatasetCoverageReport
from quantos.data.real_market.tiingo_service import TiingoMultiYearImportService
from quantos.data.real_market.verification_scope import (
    live_spy_instrument,
    live_spy_mapping,
)
from quantos.data.reference import (
    CorporateActionParquetCodec,
    CorporateActionQualityValidator,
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
from quantos.data.snapshot.hashing import canonical_json_bytes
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
    HOLDOUT_END,
    HOLDOUT_START,
    HoldoutObservationState,
    HoldoutProtocolArtifactStore,
    HoldoutProtocolLockArtifact,
    ResearchSplitType,
    ResearchTimeSplit,
    WarmupRangeResolver,
)
from quantos.research.holdout_dataset_artifacts import HoldoutDatasetArtifactStore
from quantos.research.holdout_dataset_models import (
    EXPECTED_WARMUP_TIMESTAMPS,
    SUPPORTED_HOLDOUT_ACTION_TYPES,
    BoundHoldoutDataset,
    HoldoutDatasetEligibility,
    HoldoutDatasetQualification,
)

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
PROTOCOL_ROOT = DATA_ROOT / "research" / "m1-12"
ARTIFACT_ROOT = DATA_ROOT / "research" / "m1-13"
EXPECTED_PROTOCOL_HASH = (
    "cdbd159e17191172f9926b83a373a466c7322757a85c0134bbdba71f1c631fa8"
)
EXPECTED_PROTOCOL_ARTIFACT_HASH = (
    "2105d0f3e22fb0281ccb4e67bc415fec2e29c2f59f75c21f3fd7ff2553a96cda"
)
OLD_SNAPSHOTS = {
    UUID("ab318ad8-f0b5-4404-98e0-b1b77904b927"): (
        "e3d5938c0811306e8f482bf855162d0b0e24af900f3e3691573cdc023dd1c558"
    ),
    UUID("4e3e991f-79b0-4685-b2a4-a2931e197e02"): (
        "bf4e296d65b7274009ed3a67c52134a5e887e5d1c72612436140a803d98ea71f"
    ),
    UUID("7f2681d2-0617-4dd8-a032-43f7feb6a74e"): (
        "600c86c8a8a93c7f6856464b6066f9ac844c85aa81e34819ded705de03b726a3"
    ),
}
PRODUCTION_MODELS = (
    SignalORM,
    OrderIntentORM,
    RiskDecisionORM,
    OrderORM,
    TradeORM,
    PositionORM,
    PortfolioSnapshotORM,
)
RESEARCH_MODELS = (BacktestRunORM, BacktestMetricsORM, BacktestArtifactORM)


class CountingTiingoTransport(TiingoJsonTransport):
    """Count Adapter-owned requests without retaining URLs, tokens, or payloads."""

    def __init__(self) -> None:
        self.calls = 0
        self._inner = TiingoUrllibJsonTransport()

    async def get_json(self, url: str, *, token: str, timeout_seconds: float) -> object:
        self.calls += 1
        return await self._inner.get_json(
            url,
            token=token,
            timeout_seconds=timeout_seconds,
        )


async def _counts(
    session_factory: Any,
    models: Sequence[type[Any]],
) -> tuple[int, ...]:
    async with session_factory() as session:
        result = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            result.append(int(value or 0))
        return tuple(result)


def _protocol_preflight() -> HoldoutProtocolLockArtifact:
    artifact = HoldoutProtocolArtifactStore(PROTOCOL_ROOT).load()
    protocol = artifact.protocol
    current_code_hash = hash_strategy_code(
        (ROOT / "quantos/strategy/research/target_percent.py").read_bytes()
    )
    if (
        artifact.artifact_hash != EXPECTED_PROTOCOL_ARTIFACT_HASH
        or protocol.protocol_hash != EXPECTED_PROTOCOL_HASH
        or artifact.reservation.observation_state
        is not HoldoutObservationState.NOT_FETCHED
        or current_code_hash != protocol.strategy.strategy_code_hash
        or current_code_hash != protocol.benchmark.strategy_code_hash
    ):
        raise RuntimeError("Frozen strict holdout Protocol integrity failed.")
    return artifact


def _old_snapshot_hashes(store: DatasetSnapshotStore) -> dict[str, str]:
    values: dict[str, str] = {}
    for snapshot_id, expected_hash in OLD_SNAPSHOTS.items():
        snapshot = store.require_valid(snapshot_id)
        if snapshot.snapshot_hash != expected_hash:
            raise RuntimeError("An existing real-market Snapshot changed.")
        values[str(snapshot_id)] = snapshot.snapshot_hash
    return values


async def _ensure_calendar(store: LocalTradingCalendarStore) -> dict[str, int]:
    expected = arcx_2025_sessions()
    existing = await store.get_calendar(
        "ARCX", HOLDOUT_START.date(), HOLDOUT_END.date()
    )
    expected_by_date = {item.trading_date: item for item in expected}
    existing_by_date = {item.trading_date: item for item in existing}
    for trading_date, session in existing_by_date.items():
        if expected_by_date.get(trading_date) != session:
            raise RuntimeError("Stored 2025 ARCX Calendar conflicts with authority.")
    missing = tuple(
        session for session in expected if session.trading_date not in existing_by_date
    )
    result = None
    if missing:
        result = await store.write_sessions(
            missing,
            source=ARCX_2025_CALENDAR_SOURCE,
        )
    return {
        "existing": len(existing),
        "written": 0 if result is None else result.records_written,
        "skipped": 0 if result is None else result.records_skipped,
    }


def _snapshot_request() -> DatasetSnapshotRequest:
    return DatasetSnapshotRequest(
        name="spy-arcx-2025-strict-holdout-raw-v1",
        description=(
            "Frozen 2024-12 warmup context plus raw/NONE 2025 holdout data; "
            "dataset acquisition only and not evaluated."
        ),
        created_by="human:m1-13-holdout-acquisition",
        instruments=(TIINGO_2025_HOLDOUT_RANGE.instrument,),
        start=HOLDOUT_SNAPSHOT_START,
        end=HOLDOUT_END,
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
    )


async def _ensure_two_snapshots(
    builder: DatasetSnapshotBuilder,
    store: DatasetSnapshotStore,
) -> tuple[DatasetSnapshot, DatasetSnapshot, int]:
    request = _snapshot_request()
    matching = [
        item
        for item in store.list()
        if item.scope == request
        and item.name == request.name
        and item.created_by == request.created_by
    ]
    created = 0
    while len(matching) < 2:
        matching.append(await builder.create(request))
        created += 1
    first, second = matching[:2]
    if (
        first.snapshot_id == second.snapshot_id
        or first.snapshot_hash != second.snapshot_hash
    ):
        raise RuntimeError("Holdout Snapshot determinism validation failed.")
    return first, second, created


def _read_frozen_actions(
    snapshot: DatasetSnapshot,
    store: DatasetSnapshotStore,
) -> tuple[CorporateAction, ...]:
    codec = CorporateActionParquetCodec()
    actions: list[CorporateAction] = []
    for component in snapshot.components:
        if component.component_type is DatasetComponentType.CORPORATE_ACTION_FILE:
            table = pq.ParquetFile(store.component_path(component)).read()
            actions.extend(codec.table_to_actions(table))
    return tuple(
        sorted(
            (
                action
                for action in actions
                if action.symbol == "SPY"
                and action.exchange == "ARCX"
                and HOLDOUT_START.date() <= action.ex_date < HOLDOUT_END.date()
            ),
            key=lambda item: (item.ex_date, item.action_type.value, item.action_id.hex),
        )
    )


def _calendar_hash() -> str:
    document = {
        "source": ARCX_2025_CALENDAR_SOURCE,
        "sessions": [
            session.model_dump(mode="json") for session in arcx_2025_sessions()
        ],
    }
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()


def _component_hash(
    snapshot: DatasetSnapshot,
    component_type: DatasetComponentType,
    year: int,
) -> str:
    matches = tuple(
        item
        for item in snapshot.components
        if item.component_type is component_type and item.year == year
    )
    if len(matches) != 1:
        raise RuntimeError("Required Holdout Snapshot component is not unique.")
    return matches[0].content_hash


async def _warmup_timestamps(
    snapshot: DatasetSnapshot,
    store: DatasetSnapshotStore,
) -> tuple[datetime, ...]:
    split = ResearchTimeSplit(
        split_type=ResearchSplitType.OUT_OF_SAMPLE,
        start=HOLDOUT_START,
        end=HOLDOUT_END,
    )
    resolved = await WarmupRangeResolver(store).resolve(
        base_snapshot_id=snapshot.snapshot_id,
        split=split,
        warmup_bars=5,
    )
    provider = SnapshotDataProvider(snapshot.snapshot_id, store)
    bars = await provider.get_bars(
        HistoricalBarsRequest(
            symbols=("SPY",),
            exchange="ARCX",
            start=resolved.warmup_start,
            end=HOLDOUT_START,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
    )
    timestamps = tuple(item.timestamp for item in bars.bars[-5:])
    if timestamps != EXPECTED_WARMUP_TIMESTAMPS:
        raise RuntimeError("Holdout warmup context differs from pre-registration.")
    return timestamps


def _action_counts(actions: tuple[CorporateAction, ...]) -> tuple[int, int, int]:
    dividends = sum(
        item.action_type is CorporateActionType.CASH_DIVIDEND for item in actions
    )
    splits = sum(
        item.action_type
        in {CorporateActionType.SPLIT, CorporateActionType.REVERSE_SPLIT}
        for item in actions
    )
    unsupported = sum(
        item.action_type not in SUPPORTED_HOLDOUT_ACTION_TYPES for item in actions
    )
    return dividends, splits, unsupported


async def acquire_and_qualify() -> dict[str, object]:
    if not os.getenv("QUANTOS_TIINGO_API_TOKEN"):
        raise RuntimeError("Tiingo credential is unavailable.")
    protocol_artifact = _protocol_preflight()
    sessions = arcx_2025_sessions()
    if len(sessions) != ARCX_2025_EXPECTED_SESSIONS:
        raise RuntimeError("Reviewed 2025 ARCX Calendar is incomplete.")

    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        snapshot_store = DatasetSnapshotStore(DATA_ROOT)
        old_before = _old_snapshot_hashes(snapshot_store)

        reference = InstrumentReferenceService(
            SQLAlchemyInstrumentRepository(resources.session_factory)
        )
        instrument = await reference.get_instrument("SPY", "ARCX")
        if instrument is None or instrument != live_spy_instrument():
            raise RuntimeError("Instrument Master does not match frozen SPY/ARCX.")
        mappings = ProviderInstrumentMappingRegistry((live_spy_mapping(),))
        calendar_store = LocalTradingCalendarStore(DATA_ROOT)
        calendar_import = await _ensure_calendar(calendar_store)

        transport = CountingTiingoTransport()
        adapter = TiingoEodAdapter.from_environment(
            mappings=mappings,
            calendar_store=calendar_store,
            transport=transport,
            timeout_seconds=30.0,
        )
        metadata = await adapter.fetch_metadata("SPY", "ARCX")
        if (
            metadata.start_date > HOLDOUT_START.date()
            or metadata.end_date < (HOLDOUT_END - timedelta(days=1)).date()
        ):
            raise RuntimeError("Tiingo metadata does not cover the frozen range.")
        live_dataset = await adapter.fetch_dataset(
            tiingo_2025_holdout_ingestion_request()
        )
        normalized = BarNormalizer().normalize(live_dataset.bars)
        if normalized.rejected or not normalized.normalized:
            raise RuntimeError("Tiingo Bars failed strict normalization.")
        bars: tuple[Bar, ...] = normalized.normalized
        quality = BarQualityValidator().validate_bars(bars)
        if not quality.is_valid:
            raise RuntimeError("Tiingo Bars failed strict OHLCV quality.")
        session_by_close = {item.close_time: item.trading_date for item in sessions}
        reference_quality = await validate_bars_against_reference(
            bars,
            reference,
            trading_dates={
                index: session_by_close[bar.timestamp]
                for index, bar in enumerate(bars)
                if bar.timestamp in session_by_close
            },
        )
        if not reference_quality.is_valid:
            raise RuntimeError("Tiingo Bars failed Instrument reference validation.")
        live_coverage = MultiYearDatasetCoverageReport.create(
            research_range=TIINGO_2025_HOLDOUT_RANGE,
            sessions=sessions,
            bars=bars,
        )
        if not live_coverage.is_complete:
            raise RuntimeError("Tiingo 2025 coverage is incomplete.")
        actions = ReferenceNormalizer().normalize_corporate_actions(
            live_dataset.actions
        )
        action_quality = CorporateActionQualityValidator().validate_actions(actions)
        if not action_quality.is_valid:
            raise RuntimeError("Tiingo Corporate Actions failed quality validation.")
        if any(
            action.action_type not in SUPPORTED_HOLDOUT_ACTION_TYPES
            for action in actions
        ):
            raise RuntimeError("Unsupported 2025 Corporate Action detected.")

        bar_store = LocalBarStore(DATA_ROOT)
        action_store = LocalCorporateActionStore(DATA_ROOT)
        importer = TiingoMultiYearImportService(
            adapter=adapter,
            mappings=mappings,
            instrument_reference=reference,
            calendar_store=calendar_store,
            bar_store=bar_store,
            action_store=action_store,
        )
        request = tiingo_2025_holdout_dataset_request()
        first_import = await importer.import_dataset(
            request=request,
            research_range=TIINGO_2025_HOLDOUT_RANGE,
            prepared_dataset=live_dataset,
        )
        second_import = await importer.import_dataset(
            request=request,
            research_range=TIINGO_2025_HOLDOUT_RANGE,
            prepared_dataset=live_dataset,
        )
        if (
            second_import.bars_written != 0
            or second_import.bars_skipped != len(bars)
            or second_import.actions_written != 0
            or second_import.actions_skipped != len(actions)
        ):
            raise RuntimeError("Holdout re-import is not idempotent.")

        # The remaining verification must be demonstrably offline in this process.
        os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
        bar_integrity = await bar_store.validate_store()
        calendar_integrity = await calendar_store.validate_store()
        action_integrity = await action_store.validate_store()
        if not (
            bar_integrity.is_valid
            and calendar_integrity.is_valid
            and action_integrity.is_valid
        ):
            raise RuntimeError("Persistent DataHub integrity validation failed.")
        stored_bars = await bar_store.read_bars(
            HistoricalBarsRequest(
                symbols=("SPY",),
                exchange="ARCX",
                start=HOLDOUT_START,
                end=HOLDOUT_END,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.NONE,
            )
        )
        stored_coverage = MultiYearDatasetCoverageReport.create(
            research_range=TIINGO_2025_HOLDOUT_RANGE,
            sessions=sessions,
            bars=stored_bars,
        )
        if not stored_coverage.is_complete:
            raise RuntimeError("Persistent holdout coverage is incomplete.")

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
            builder,
            snapshot_store,
        )
        reloaded_store = DatasetSnapshotStore(DATA_ROOT)
        reloaded = reloaded_store.require_valid(first_snapshot.snapshot_id)
        second_reloaded = reloaded_store.require_valid(second_snapshot.snapshot_id)
        if reloaded.snapshot_hash != second_reloaded.snapshot_hash:
            raise RuntimeError("Reloaded Snapshot determinism failed.")
        action_component_hash = _component_hash(
            reloaded,
            DatasetComponentType.CORPORATE_ACTION_FILE,
            2025,
        )
        calendar_component_hash = _component_hash(
            reloaded,
            DatasetComponentType.TRADING_CALENDAR_FILE,
            2025,
        )
        frozen_actions = _read_frozen_actions(reloaded, reloaded_store)
        if frozen_actions != actions:
            raise RuntimeError("Frozen Corporate Actions differ from qualified facts.")
        dividends, splits, unsupported = _action_counts(frozen_actions)
        warmup = await _warmup_timestamps(reloaded, reloaded_store)
        provider = SnapshotDataProvider(reloaded.snapshot_id, reloaded_store)
        offline_bars = await provider.get_bars(
            HistoricalBarsRequest(
                symbols=("SPY",),
                exchange="ARCX",
                start=HOLDOUT_START,
                end=HOLDOUT_END,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.NONE,
            )
        )
        offline_calendar = await provider.get_trading_calendar(
            TradingCalendarRequest(
                exchange="ARCX",
                start=HOLDOUT_START.date(),
                end=(HOLDOUT_END - timedelta(days=1)).date(),
            )
        )
        if (
            len(offline_bars.bars) != ARCX_2025_EXPECTED_SESSIONS
            or len(offline_calendar.sessions) != ARCX_2025_EXPECTED_SESSIONS
        ):
            raise RuntimeError("Offline Snapshot coverage differs from authority.")

        qualification = HoldoutDatasetQualification.create(
            created_at=utc_now(),
            created_by="human:m1-13-holdout-acquisition",
            protocol_hash=protocol_artifact.protocol.protocol_hash,
            expected_sessions=stored_coverage.expected_sessions,
            received_sessions=stored_coverage.received_bars,
            missing_count=len(stored_coverage.missing_dates),
            duplicate_count=stored_coverage.duplicate_count,
            invalid_count=stored_coverage.invalid_count,
            coverage_ratio=stored_coverage.coverage_ratio,
            calendar_source=ARCX_2025_CALENDAR_SOURCE,
            calendar_hash=_calendar_hash(),
            calendar_integrity=(
                calendar_integrity.is_valid and bool(calendar_component_hash)
            ),
            instrument_integrity=True,
            corporate_action_count=len(frozen_actions),
            cash_dividend_count=dividends,
            split_count=splits,
            unsupported_action_count=unsupported,
            action_types=tuple(
                sorted({item.action_type for item in frozen_actions}, key=str)
            ),
            action_component_hash=action_component_hash,
            authoritative_action_component=True,
            snapshot_id=reloaded.snapshot_id,
            snapshot_hash=reloaded.snapshot_hash,
            snapshot_integrity=reloaded_store.validate(reloaded.snapshot_id).valid,
            warmup_timestamps=warmup,
            offline_reproducible=True,
            protocol_integrity=True,
            eligibility=(
                HoldoutDatasetEligibility.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
            ),
        )
        binding = BoundHoldoutDataset.create(
            qualification=qualification,
            created_at=utc_now(),
            created_by="human:m1-13-holdout-acquisition",
        )
        artifact = HoldoutDatasetArtifactStore(ARTIFACT_ROOT).create(
            qualification,
            binding,
        )
        reloaded_artifact = HoldoutDatasetArtifactStore(ARTIFACT_ROOT).load()
        if reloaded_artifact != artifact:
            raise RuntimeError("Bound Holdout Dataset reload is inconsistent.")

        old_after = _old_snapshot_hashes(reloaded_store)
        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        if (
            old_after != old_before
            or production_after != production_before
            or research_after != research_before
        ):
            raise RuntimeError(
                "M1-13 changed prohibited historical or execution facts."
            )
        if HoldoutProtocolArtifactStore(PROTOCOL_ROOT).load() != protocol_artifact:
            raise RuntimeError("M1-12 Protocol artifact changed during acquisition.")

        return {
            "status": "succeeded",
            "credential": "present",
            "provider": "tiingo",
            "provider_calls": transport.calls,
            "protocol_hash": protocol_artifact.protocol.protocol_hash,
            "initial_state": HoldoutObservationState.NOT_FETCHED.name,
            "final_state": binding.final_state.name,
            "reservation_state": binding.reservation_state.name,
            "range": {
                "start": HOLDOUT_START.isoformat(),
                "end": HOLDOUT_END.isoformat(),
            },
            "calendar": {
                "source": ARCX_2025_CALENDAR_SOURCE,
                "expected_sessions": len(sessions),
                "holiday_count": len(ARCX_2025_HOLIDAYS),
                "early_close_count": len(ARCX_2025_EARLY_CLOSE_DATES),
                "early_close_dates": [
                    item.isoformat() for item in sorted(ARCX_2025_EARLY_CLOSE_DATES)
                ],
                "calendar_hash": _calendar_hash(),
                "persistent_import": calendar_import,
            },
            "acquisition": {
                "provider_rows": live_dataset.provider_received_count,
                "normalized_bars": len(bars),
                "first_import_bars_written": first_import.bars_written,
                "first_import_actions_written": first_import.actions_written,
                "second_import_bars_written": second_import.bars_written,
                "second_import_bars_skipped": second_import.bars_skipped,
                "second_import_actions_written": second_import.actions_written,
                "second_import_actions_skipped": second_import.actions_skipped,
            },
            "coverage": {
                "received": stored_coverage.received_bars,
                "expected": stored_coverage.expected_sessions,
                "missing": len(stored_coverage.missing_dates),
                "duplicate": stored_coverage.duplicate_count,
                "invalid": stored_coverage.invalid_count,
                "ratio": str(stored_coverage.coverage_ratio),
            },
            "actions": {
                "count": len(frozen_actions),
                "cash_dividend_count": dividends,
                "split_count": splits,
                "unsupported_count": unsupported,
            },
            "snapshot": {
                "snapshot_id": str(reloaded.snapshot_id),
                "snapshot_hash": reloaded.snapshot_hash,
                "determinism_snapshot_id": str(second_reloaded.snapshot_id),
                "determinism_snapshot_hash": second_reloaded.snapshot_hash,
                "created_now": snapshots_created,
                "valid": True,
                "offline_bars": len(offline_bars.bars),
                "offline_sessions": len(offline_calendar.sessions),
            },
            "warmup_timestamps": [item.isoformat() for item in warmup],
            "qualification_hash": qualification.qualification_hash,
            "eligibility": qualification.eligibility.value,
            "bound_dataset_hash": binding.bound_dataset_hash,
            "artifact_hash": artifact.artifact_hash,
            "old_snapshots": old_after,
            "backtest_run_delta": 0,
            "metrics_delta": 0,
            "performance_artifact_delta": 0,
            "production_fact_delta": [
                after - before
                for before, after in zip(
                    production_before,
                    production_after,
                    strict=True,
                )
            ],
            "strategy_invocations": 0,
            "benchmark_invocations": 0,
            "performance_calculation": "not_run",
            "network_isolated_reload": True,
        }
    finally:
        await resources.engine.dispose()


def main() -> int:
    try:
        result = asyncio.run(acquire_and_qualify())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
