"""Acquire and qualify M1-17 data without invoking research execution."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import tempfile
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal, cast

from sqlalchemy import func, select

from quantos.config import load_settings
from quantos.core.enums import AdjustmentType, Timeframe
from quantos.core.models import Bar, Instrument
from quantos.data import HistoricalBarsRequest
from quantos.data.adapters import (
    ProviderInstrumentMappingRegistry,
    TiingoDataProviderError,
    TiingoEodAdapter,
    TiingoEodDataset,
    TiingoJsonTransport,
    TiingoMetadata,
    TiingoUrllibJsonTransport,
)
from quantos.data.normalization import BarNormalizer
from quantos.data.quality import BarQualityValidator
from quantos.data.real_market.independent_research_artifacts import (
    IndependentResearchDatasetArtifactStore,
)
from quantos.data.real_market.independent_research_calendar import (
    CALENDAR_AUTHORITY_URLS,
    CALENDAR_LIBRARY_VERSION,
    CALENDAR_SOURCE,
    EARLY_CLOSE_DATES,
    EXPECTED_SESSIONS_BY_YEAR,
    SPECIAL_CLOSURES,
    calendar_hash,
    reviewed_us_equity_sessions,
)
from quantos.data.real_market.independent_research_models import (
    AnnualSessionExpectation,
    CalendarIdentity,
    CorporateActionComponent,
    DatasetEvaluationRange,
    DatasetFoundationSideEffects,
    DatasetSnapshotReference,
    HistoricalContaminationFact,
    IndependentDatasetEligibility,
    IndependentResearchDatasetQualification,
    InstrumentYearCoverage,
    ProviderInstrumentIdentity,
    ResearchDatasetContextExtension,
    ResearchDatasetFoundationBinding,
    compute_qualification_hash,
)
from quantos.data.real_market.independent_research_qualification import (
    corporate_action_component,
    qualify_instrument_coverage,
    warmup_evidence,
)
from quantos.data.real_market.independent_research_scope import (
    ACQUISITION_END,
    ACQUISITION_ORDER,
    DEVELOPMENT_END,
    DEVELOPMENT_SNAPSHOT_END,
    DEVELOPMENT_SNAPSHOT_START,
    DEVELOPMENT_START,
    M1_16_LEDGER_HASH,
    REVIEWED_REVISION_REGISTRY_HASH,
    SPY_2021_12_17_CANONICAL_V2_HASH,
    SPY_2021_12_17_LOGICAL_ACTION_ID,
    TECHNICAL_CONTEXT_START,
    VALIDATION_END,
    VALIDATION_SNAPSHOT_END,
    VALIDATION_SNAPSHOT_START,
    VALIDATION_START,
    acquisition_dataset_request,
    acquisition_ingestion_request,
    acquisition_research_range,
    independent_research_instruments,
    independent_research_mappings,
)
from quantos.data.real_market.tiingo_service import TiingoMultiYearImportService
from quantos.data.reference import (
    CorporateActionQualityValidator,
    InstrumentReferenceService,
    LocalCorporateActionStore,
    LocalTradingCalendarStore,
    ReferenceNormalizer,
    validate_bars_against_reference,
)
from quantos.data.revision import (
    CanonicalActionVersionReference,
    CanonicalCorporateActionSnapshotBinding,
    HistoricalRevisionRegistryStore,
)
from quantos.data.snapshot import (
    DatasetSnapshot,
    DatasetSnapshotBuilder,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    InstrumentKey,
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
    StrategyApprovalRecordORM,
    StrategySpecificationORM,
    StrategyVersionORM,
    TradeORM,
)
from quantos.persistence.repositories import SQLAlchemyInstrumentRepository
from quantos.research.hash_identity import (
    validate_frozen_research_business_hashes,
)
from quantos.research.holdout_artifacts import HoldoutProtocolArtifactStore
from quantos.research.holdout_attribution_artifacts import (
    HoldoutAttributionArtifactStore,
)
from quantos.research.holdout_dataset_artifacts import HoldoutDatasetArtifactStore
from quantos.research.holdout_execution_artifacts import (
    StrictHoldoutExecutionArtifactStore,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import HypothesisStatus

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
OUTPUT_ROOT = RESEARCH_ROOT / "m1-17"
REVISION_ROOT = RESEARCH_ROOT / "m1-17r" / "revision-governance"
REVISION_OUTPUT_ROOT = OUTPUT_ROOT / "revision-governance"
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
GOVERNANCE_MODELS = (
    StrategyVersionORM,
    StrategySpecificationORM,
    StrategyApprovalRecordORM,
)


class IndependentResearchProviderFailure(RuntimeError):
    def __init__(
        self,
        *,
        stage: str,
        provider_calls: int,
        http_status: int | None,
        failure_code: str,
    ) -> None:
        self.stage = stage
        self.provider_calls = provider_calls
        self.http_status = http_status
        self.failure_code = failure_code
        super().__init__("M1-17 Provider stage failed safely.")


def _safe_tiingo_failure_code(error: TiingoDataProviderError) -> str:
    known = {
        "Tiingo request failed safely.": "TRANSPORT",
        "Tiingo response content type is invalid.": "CONTENT_TYPE",
        "Tiingo EOD response schema is invalid.": "EOD_SCHEMA",
        "Tiingo EOD record is malformed.": "EOD_RECORD",
        "Tiingo EOD record falls outside the requested range.": "RANGE",
        "Tiingo response contains a duplicate trading date.": "DUPLICATE",
        "Tiingo returned no records in the declared range.": "EMPTY",
        "Tiingo Bar has no matching explicit Trading Session.": "CALENDAR",
    }
    return known.get(str(error), "ADAPTER_VALIDATION")


class CountingTiingoTransport(TiingoJsonTransport):
    """Count calls without retaining URLs, credentials, or payloads."""

    def __init__(self) -> None:
        self.calls = 0
        self._inner = TiingoUrllibJsonTransport()

    async def get_json(self, url: str, *, token: str, timeout_seconds: float) -> object:
        self.calls += 1
        return await self._inner.get_json(
            url, token=token, timeout_seconds=timeout_seconds
        )


async def _fetch_dataset_with_one_transport_retry(
    *,
    adapter: TiingoEodAdapter,
    key: InstrumentKey,
    transport: CountingTiingoTransport,
) -> TiingoEodDataset:
    for attempt in range(2):
        try:
            return await adapter.fetch_dataset(acquisition_ingestion_request(key))
        except TiingoDataProviderError as error:
            failure_code = _safe_tiingo_failure_code(error)
            if failure_code == "TRANSPORT" and attempt == 0:
                await asyncio.sleep(1)
                continue
            raise IndependentResearchProviderFailure(
                stage=f"{key.symbol}_dataset",
                provider_calls=transport.calls,
                http_status=error.http_status,
                failure_code=failure_code,
            ) from None
    raise RuntimeError("Bounded Tiingo retry did not terminate.")


async def _counts(session_factory: Any, models: Sequence[type[Any]]) -> tuple[int, ...]:
    async with session_factory() as session:
        result = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            result.append(int(value or 0))
        return tuple(result)


def _ledger_preflight() -> str:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    if (
        ledger.ledger_hash != M1_16_LEDGER_HASH
        or len(ledger.hypotheses) != 5
        or any(
            item.status is not HypothesisStatus.PROPOSED for item in ledger.hypotheses
        )
    ):
        raise RuntimeError("M1-16 Hypothesis Ledger integrity failed.")
    return ledger.ledger_hash


def _business_hash_preflight() -> dict[str, str]:
    observed = {
        "protocol_hash": (
            HoldoutProtocolArtifactStore(RESEARCH_ROOT / "m1-12")
            .load()
            .protocol.protocol_hash
        ),
        "bound_dataset_hash": (
            HoldoutDatasetArtifactStore(RESEARCH_ROOT / "m1-13")
            .load()
            .binding.bound_dataset_hash
        ),
        "formal_result_hash": (
            StrictHoldoutExecutionArtifactStore(RESEARCH_ROOT / "m1-14")
            .load_formal_result()
            .result_hash
        ),
        "attribution_hash": (
            HoldoutAttributionArtifactStore(RESEARCH_ROOT / "m1-15")
            .load()
            .attribution_hash
        ),
        "ledger_hash": _ledger_preflight(),
    }
    validate_frozen_research_business_hashes(observed)
    return observed


def _manifest_document() -> dict[str, object]:
    document = json.loads((DATA_ROOT / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("files"), list):
        raise RuntimeError("DataHub manifest metadata is malformed.")
    return document


def _year_metadata_count(document: dict[str, object], year: int) -> int:
    files = document["files"]
    assert isinstance(files, list)
    return sum(
        1
        for item in files
        if isinstance(item, dict) and item.get("partition_year") == year
    )


def _research_hashes() -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(RESEARCH_ROOT.rglob("*.json")):
        if OUTPUT_ROOT in path.parents:
            continue
        result[path.relative_to(RESEARCH_ROOT).as_posix()] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return result


def _snapshot_hashes(store: DatasetSnapshotStore) -> dict[str, str]:
    result: dict[str, str] = {}
    for snapshot in store.list():
        valid = store.require_valid(snapshot.snapshot_id)
        result[str(valid.snapshot_id)] = valid.snapshot_hash
    return result


async def _ensure_calendar(
    store: LocalTradingCalendarStore, exchange: str
) -> dict[str, int]:
    expected = reviewed_us_equity_sessions(exchange)
    existing = await store.get_calendar(exchange, date(2009, 12, 1), date(2021, 12, 31))
    expected_by_date = {item.trading_date: item for item in expected}
    existing_by_date = {item.trading_date: item for item in existing}
    if any(
        expected_by_date.get(key) != value for key, value in existing_by_date.items()
    ):
        raise RuntimeError("Stored Trading Calendar conflicts with reviewed authority.")
    missing = tuple(
        item for item in expected if item.trading_date not in existing_by_date
    )
    result = None
    if missing:
        result = await store.write_sessions(missing, source=CALENDAR_SOURCE)
    return {
        "existing": len(existing),
        "written": 0 if result is None else result.records_written,
        "skipped": 0 if result is None else result.records_skipped,
    }


async def _ensure_instruments(repository: SQLAlchemyInstrumentRepository) -> int:
    reference = InstrumentReferenceService(repository)
    missing: list[Instrument] = []
    for expected in independent_research_instruments():
        stored = await reference.get_instrument(expected.symbol, expected.exchange)
        if stored is None:
            missing.append(expected)
        elif stored != expected:
            raise RuntimeError(
                "Instrument Master conflicts with frozen M1-17 identity."
            )
    if missing:
        await repository.add_many(missing)
    return len(missing)


def _snapshot_request(kind: str) -> DatasetSnapshotRequest:
    if kind == "development":
        start, end = DEVELOPMENT_SNAPSHOT_START, DEVELOPMENT_SNAPSHOT_END
    elif kind == "validation":
        start, end = VALIDATION_SNAPSHOT_START, VALIDATION_SNAPSHOT_END
    else:
        raise ValueError("Unknown M1-17 Snapshot kind.")
    return DatasetSnapshotRequest(
        name=f"independent-research-{kind}-raw-v1",
        description=(
            "Frozen multi-instrument raw/NONE data with technical warmup context; "
            "dataset foundation only and not a strict holdout."
        ),
        created_by="human:m1-17-independent-research-data",
        instruments=ACQUISITION_ORDER,
        start=start,
        end=end,
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
    )


async def _ensure_two_snapshots(
    builder: DatasetSnapshotBuilder,
    store: DatasetSnapshotStore,
    request: DatasetSnapshotRequest,
) -> tuple[DatasetSnapshot, DatasetSnapshot, int]:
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
        raise RuntimeError("M1-17 Dataset Snapshot determinism failed.")
    return first, second, created


def _calendar_identity(exchange: Literal["ARCX", "XNAS"]) -> CalendarIdentity:
    sessions = reviewed_us_equity_sessions(exchange)
    return CalendarIdentity(
        exchange=exchange,
        source=CALENDAR_SOURCE,
        implementation_version=1,
        library_version=CALENDAR_LIBRARY_VERSION,
        authority_urls=CALENDAR_AUTHORITY_URLS,
        calendar_hash=calendar_hash(sessions),
        expected_by_year=tuple(
            AnnualSessionExpectation(year=year, expected_sessions=count)
            for year, count in EXPECTED_SESSIONS_BY_YEAR.items()
        ),
        special_closures=tuple(sorted(SPECIAL_CLOSURES)),
        early_closes=tuple(sorted(EARLY_CLOSE_DATES)),
    )


def _snapshot_reference(snapshot: DatasetSnapshot) -> DatasetSnapshotReference:
    return DatasetSnapshotReference(
        snapshot_id=snapshot.snapshot_id,
        snapshot_hash=snapshot.snapshot_hash,
        start=snapshot.scope.start,
        end=snapshot.scope.end,
        instruments=ACQUISITION_ORDER,
    )


async def _offline_bars(
    store: DatasetSnapshotStore, snapshot: DatasetSnapshot
) -> dict[InstrumentKey, tuple[Bar, ...]]:
    provider = SnapshotDataProvider(snapshot.snapshot_id, store)
    provider.require_valid_snapshot()
    result: dict[InstrumentKey, tuple[Bar, ...]] = {}
    for key in ACQUISITION_ORDER:
        response = await provider.get_bars(
            HistoricalBarsRequest(
                symbols=(key.symbol,),
                exchange=key.exchange,
                start=snapshot.scope.start,
                end=snapshot.scope.end,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.NONE,
            )
        )
        if not response.bars:
            raise RuntimeError("Offline Snapshot query returned no Bars.")
        result[key] = response.bars
    return result


async def _resume_existing_foundation(
    *, resources: Any, business_hashes: dict[str, str]
) -> dict[str, object] | None:
    artifact_store = IndependentResearchDatasetArtifactStore(OUTPUT_ROOT)
    present = (
        artifact_store.qualification_path.is_file(),
        artifact_store.binding_path.is_file(),
    )
    if not any(present):
        return None
    if not all(present):
        raise RuntimeError("M1-17 foundation artifacts are incomplete.")
    production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
    research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
    governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
    qualification = artifact_store.load_qualification()
    binding = artifact_store.load_binding()
    if (
        qualification.ledger_hash != business_hashes["ledger_hash"]
        or binding.ledger_hash != qualification.ledger_hash
        or binding.development_snapshot_hash
        != qualification.development_snapshot.snapshot_hash
        or binding.validation_snapshot_hash
        != qualification.validation_snapshot.snapshot_hash
        or binding.qualification_hash != qualification.qualification_hash
        or binding.revision_registry_hash != REVIEWED_REVISION_REGISTRY_HASH
    ):
        raise RuntimeError("M1-17 Foundation Binding identity changed.")
    registry_store = HistoricalRevisionRegistryStore(REVISION_ROOT)
    registry = registry_store.load_registry(binding.revision_registry_hash)
    revision_output = HistoricalRevisionRegistryStore(REVISION_OUTPUT_ROOT)
    development_revision = revision_output.load_binding(
        binding.development_revision_binding_hash
    )
    validation_revision = revision_output.load_binding(
        binding.validation_revision_binding_hash
    )
    if (
        development_revision != qualification.development_revision_binding
        or validation_revision != qualification.validation_revision_binding
        or development_revision.action_versions
        or validation_revision.action_versions
        != (
            CanonicalActionVersionReference(
                logical_action_id=SPY_2021_12_17_LOGICAL_ACTION_ID,
                canonical_version=2,
                canonical_hash=SPY_2021_12_17_CANONICAL_V2_HASH,
            ),
        )
        or registry.registry_hash != REVIEWED_REVISION_REGISTRY_HASH
    ):
        raise RuntimeError("M1-17 revision binding identity changed.")
    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    for snapshot in snapshot_store.list():
        snapshot_store.require_valid(snapshot.snapshot_id)
    development = snapshot_store.require_valid(
        qualification.development_snapshot.snapshot_id
    )
    validation = snapshot_store.require_valid(
        qualification.validation_snapshot.snapshot_id
    )
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    development_bars = await _offline_bars(snapshot_store, development)
    validation_bars = await _offline_bars(snapshot_store, validation)
    warmup = tuple(
        warmup_evidence(
            instrument=key,
            evaluation_start=DEVELOPMENT_START,
            bars=development_bars[key],
        )
        for key in ACQUISITION_ORDER
    ) + tuple(
        warmup_evidence(
            instrument=key,
            evaluation_start=VALIDATION_START,
            bars=validation_bars[key],
        )
        for key in ACQUISITION_ORDER
    )
    if warmup != qualification.warmup:
        raise RuntimeError("M1-17 offline warmup evidence changed.")
    integrity = (
        await LocalBarStore(DATA_ROOT).validate_store(),
        await LocalTradingCalendarStore(DATA_ROOT).validate_store(),
        await LocalCorporateActionStore(DATA_ROOT).validate_store(),
    )
    if not all(item.is_valid for item in integrity):
        raise RuntimeError("M1-17 DataHub integrity failed.")
    if _year_metadata_count(_manifest_document(), 2027) != 0:
        raise RuntimeError("2027 final metadata gate failed.")
    production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
    research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
    governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
    if (
        production_after != production_before
        or research_after != research_before
        or governance_after != governance_before
    ):
        raise RuntimeError("Offline M1-17 resume changed database facts.")
    return {
        "status": "succeeded",
        "mode": "offline-resume",
        "provider_calls": 0,
        "original_acquisition_provider_calls": (
            qualification.side_effects.provider_calls
        ),
        "historical_business_hashes": business_hashes,
        "qualification_hash": qualification.qualification_hash,
        "foundation_binding_hash": binding.binding_hash,
        "development_snapshot_hash": development.snapshot_hash,
        "validation_snapshot_hash": validation.snapshot_hash,
        "development_revision_binding_hash": (
            development_revision.binding_hash
        ),
        "validation_revision_binding_hash": validation_revision.binding_hash,
        "revision_registry_hash": registry.registry_hash,
        "development_eligibility": (
            qualification.development_eligibility.value
        ),
        "validation_eligibility": qualification.validation_eligibility.value,
        "coverage_groups": len(qualification.coverage),
        "expected_sessions": sum(
            item.expected for item in qualification.coverage
        ),
        "received_sessions": sum(
            item.received for item in qualification.coverage
        ),
        "year_2027": "NOT_FETCHED / NOT_OBSERVED",
        "strategy_invocations": 0,
        "benchmark_invocations": 0,
        "backtest_run_delta": 0,
        "metrics_delta": 0,
        "governance_delta": 0,
        "observation_delta": 0,
        "production_side_effects": 0,
        "snapshot_count": len(snapshot_store.list()),
    }


async def acquire_and_qualify() -> dict[str, object]:
    if not os.getenv("QUANTOS_DB_PASSWORD"):
        raise RuntimeError("PostgreSQL credential is unavailable.")
    if not os.getenv("QUANTOS_TIINGO_API_TOKEN"):
        raise RuntimeError("Tiingo credential is unavailable.")
    business_hashes = _business_hash_preflight()
    ledger_hash = business_hashes["ledger_hash"]
    revision_store = HistoricalRevisionRegistryStore(REVISION_ROOT)
    revision_registry = revision_store.load_registry(
        REVIEWED_REVISION_REGISTRY_HASH
    )
    spy_v2 = next(
        (
            item
            for item in revision_registry.canonical_versions
            if item.logical_action_id == SPY_2021_12_17_LOGICAL_ACTION_ID
            and item.canonical_version == 2
            and item.canonical_hash == SPY_2021_12_17_CANONICAL_V2_HASH
        ),
        None,
    )
    if spy_v2 is None:
        raise RuntimeError("Reviewed SPY canonical v2 identity is absent.")
    manifest_before = _manifest_document()
    if _year_metadata_count(manifest_before, 2027) != 0:
        raise RuntimeError("2027 local price metadata exists; M1-17 is blocked.")

    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        resumed = await _resume_existing_foundation(
            resources=resources, business_hashes=business_hashes
        )
        if resumed is not None:
            return resumed
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        observation_before = len(tuple(RESEARCH_ROOT.rglob("*observation*.json")))
        historical_hashes_before = _research_hashes()
        snapshot_store = DatasetSnapshotStore(DATA_ROOT)
        old_snapshots_before = _snapshot_hashes(snapshot_store)

        sessions = {
            exchange: reviewed_us_equity_sessions(exchange)
            for exchange in ("ARCX", "XNAS")
        }
        mappings = ProviderInstrumentMappingRegistry(independent_research_mappings())
        transport = CountingTiingoTransport()
        live: dict[InstrumentKey, TiingoEodDataset] = {}
        metadata: dict[InstrumentKey, TiingoMetadata] = {}
        coverages: list[InstrumentYearCoverage] = []
        actions: list[CorporateActionComponent] = []
        with tempfile.TemporaryDirectory(prefix="quantos-m1-17-preflight-") as temp:
            calendar = LocalTradingCalendarStore(Path(temp))
            for exchange in ("ARCX", "XNAS"):
                written = await calendar.write_sessions(
                    sessions[exchange], source=CALENDAR_SOURCE
                )
                if written.records_written != len(sessions[exchange]):
                    raise RuntimeError("Temporary reviewed Calendar is incomplete.")
            adapter = TiingoEodAdapter.from_environment(
                mappings=mappings,
                calendar_store=calendar,
                transport=transport,
                timeout_seconds=45.0,
            )
            for key in ACQUISITION_ORDER:
                try:
                    item_metadata = await adapter.fetch_metadata(
                        key.symbol, key.exchange
                    )
                except TiingoDataProviderError as error:
                    raise IndependentResearchProviderFailure(
                        stage=f"{key.symbol}_metadata",
                        provider_calls=transport.calls,
                        http_status=error.http_status,
                        failure_code=_safe_tiingo_failure_code(error),
                    ) from None
                if (
                    item_metadata.ticker != key.symbol
                    or item_metadata.start_date > TECHNICAL_CONTEXT_START.date()
                    or item_metadata.end_date
                    < (ACQUISITION_END - timedelta(days=1)).date()
                ):
                    raise RuntimeError("Tiingo listing metadata does not cover M1-17.")
                dataset = await _fetch_dataset_with_one_transport_retry(
                    adapter=adapter, key=key, transport=transport
                )
                normalized = BarNormalizer().normalize(dataset.bars)
                if normalized.rejected or not normalized.normalized:
                    raise RuntimeError("Tiingo Bars failed strict normalization.")
                bars = normalized.normalized
                if not BarQualityValidator().validate_bars(bars).is_valid:
                    raise RuntimeError("Tiingo Bars failed strict OHLCV quality.")
                coverages.extend(
                    qualify_instrument_coverage(
                        instrument=key, sessions=sessions[key.exchange], bars=bars
                    )
                )
                normalized_actions = ReferenceNormalizer().normalize_corporate_actions(
                    dataset.actions
                )
                if (
                    not CorporateActionQualityValidator()
                    .validate_actions(normalized_actions)
                    .is_valid
                ):
                    raise RuntimeError("Tiingo Corporate Actions failed quality.")
                actions.append(
                    corporate_action_component(
                        instrument=key,
                        actions=normalized_actions,
                        content_hash=dataset.action_content_hash,
                    )
                )
                live[key] = dataset
                metadata[key] = item_metadata

        repository = SQLAlchemyInstrumentRepository(resources.session_factory)
        instruments_added = await _ensure_instruments(repository)
        reference = InstrumentReferenceService(repository)
        for key in ACQUISITION_ORDER:
            bars = BarNormalizer().normalize(live[key].bars).normalized
            trading_dates = {
                index: item.timestamp.date() for index, item in enumerate(bars)
            }
            report = await validate_bars_against_reference(
                bars, reference, trading_dates=trading_dates
            )
            if not report.is_valid:
                raise RuntimeError("Tiingo Bars failed Instrument Master validation.")

        bar_store = LocalBarStore(DATA_ROOT)
        calendar_store = LocalTradingCalendarStore(DATA_ROOT)
        action_store = LocalCorporateActionStore(DATA_ROOT)
        calendar_import = {
            exchange: await _ensure_calendar(calendar_store, exchange)
            for exchange in ("ARCX", "XNAS")
        }
        persistent_adapter = TiingoEodAdapter.from_environment(
            mappings=mappings, calendar_store=calendar_store, timeout_seconds=45.0
        )
        importer = TiingoMultiYearImportService(
            adapter=persistent_adapter,
            mappings=mappings,
            instrument_reference=reference,
            calendar_store=calendar_store,
            bar_store=bar_store,
            action_store=action_store,
            revision_registry=revision_registry,
        )
        import_reports: dict[str, object] = {}
        for key in ACQUISITION_ORDER:
            request = acquisition_dataset_request(key)
            first = await importer.import_dataset(
                request=request,
                research_range=acquisition_research_range(key),
                prepared_dataset=live[key],
            )
            second = await importer.import_dataset(
                request=request,
                research_range=acquisition_research_range(key),
                prepared_dataset=live[key],
            )
            normalized_count = len(BarNormalizer().normalize(live[key].bars).normalized)
            action_count = len(live[key].actions)
            if (
                second.bars_written != 0
                or second.bars_skipped != normalized_count
                or second.actions_written != 0
                or second.actions_skipped != action_count
            ):
                raise RuntimeError("Immediate persistent re-import is not idempotent.")
            import_reports[f"{key.symbol}@{key.exchange}"] = {
                "first_bars_written": first.bars_written,
                "first_bars_skipped": first.bars_skipped,
                "first_actions_written": first.actions_written,
                "first_actions_skipped": first.actions_skipped,
                "second_bars_written": second.bars_written,
                "second_bars_skipped": second.bars_skipped,
                "second_actions_written": second.actions_written,
                "second_actions_skipped": second.actions_skipped,
                "revision_bindings": [
                    item.model_dump(mode="json")
                    for item in first.revision_bindings
                ],
            }
            if key == ACQUISITION_ORDER[0] and (
                first.revision_bindings
                != (
                    CanonicalActionVersionReference(
                        logical_action_id=SPY_2021_12_17_LOGICAL_ACTION_ID,
                        canonical_version=2,
                        canonical_hash=SPY_2021_12_17_CANONICAL_V2_HASH,
                    ),
                )
                or second.revision_bindings != first.revision_bindings
            ):
                raise RuntimeError("SPY reviewed canonical v2 was not selected.")

        os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
        del adapter, persistent_adapter, importer
        bar_integrity = await bar_store.validate_store()
        calendar_integrity = await calendar_store.validate_store()
        action_integrity = await action_store.validate_store()
        if not (
            bar_integrity.is_valid
            and calendar_integrity.is_valid
            and action_integrity.is_valid
        ):
            raise RuntimeError("Persistent DataHub integrity validation failed.")

        builder = DatasetSnapshotBuilder(
            bar_store=bar_store,
            calendar_store=calendar_store,
            instrument_reference=reference,
            snapshot_store=snapshot_store,
            action_store=action_store,
        )
        dev_first, dev_second, dev_created = await _ensure_two_snapshots(
            builder, snapshot_store, _snapshot_request("development")
        )
        val_first, val_second, val_created = await _ensure_two_snapshots(
            builder, snapshot_store, _snapshot_request("validation")
        )
        reloaded_store = DatasetSnapshotStore(DATA_ROOT)
        dev = reloaded_store.require_valid(dev_first.snapshot_id)
        dev_check = reloaded_store.require_valid(dev_second.snapshot_id)
        val = reloaded_store.require_valid(val_first.snapshot_id)
        val_check = reloaded_store.require_valid(val_second.snapshot_id)
        if (
            dev.snapshot_hash != dev_check.snapshot_hash
            or val.snapshot_hash != val_check.snapshot_hash
        ):
            raise RuntimeError("Reloaded M1-17 Snapshot determinism failed.")
        revision_output_store = HistoricalRevisionRegistryStore(
            REVISION_OUTPUT_ROOT
        )
        development_revision_binding = (
            CanonicalCorporateActionSnapshotBinding.create(
                snapshot_hash=dev.snapshot_hash,
                registry_hash=revision_registry.registry_hash,
                action_versions=(),
            )
        )
        validation_revision_binding = (
            CanonicalCorporateActionSnapshotBinding.create(
                snapshot_hash=val.snapshot_hash,
                registry_hash=revision_registry.registry_hash,
                action_versions=(
                    CanonicalActionVersionReference(
                        logical_action_id=spy_v2.logical_action_id,
                        canonical_version=spy_v2.canonical_version,
                        canonical_hash=spy_v2.canonical_hash,
                    ),
                ),
            )
        )
        revision_output_store.write_binding(development_revision_binding)
        revision_output_store.write_binding(validation_revision_binding)
        if (
            revision_output_store.load_binding(
                development_revision_binding.binding_hash
            )
            != development_revision_binding
            or revision_output_store.load_binding(
                validation_revision_binding.binding_hash
            )
            != validation_revision_binding
            or revision_store.load_registry(revision_registry.registry_hash)
            != revision_registry
        ):
            raise RuntimeError("Revision binding reload failed.")
        dev_bars = await _offline_bars(reloaded_store, dev)
        val_bars = await _offline_bars(reloaded_store, val)
        warmup = tuple(
            warmup_evidence(
                instrument=key,
                evaluation_start=DEVELOPMENT_START,
                bars=dev_bars[key],
            )
            for key in ACQUISITION_ORDER
        ) + tuple(
            warmup_evidence(
                instrument=key,
                evaluation_start=VALIDATION_START,
                bars=val_bars[key],
            )
            for key in ACQUISITION_ORDER
        )

        identities_list: list[ProviderInstrumentIdentity] = []
        for mapping in independent_research_mappings():
            if mapping.listing_date is None:
                raise RuntimeError("Frozen Instrument listing date is absent.")
            identity = ProviderInstrumentIdentity(
                instrument_id=mapping.instrument_id,
                instrument=mapping.instrument,
                provider_symbol=mapping.provider_symbol,
                provider_exchange_code=metadata[mapping.instrument].exchange_code,
                provider_start_date=metadata[mapping.instrument].start_date,
                provider_end_date=metadata[mapping.instrument].end_date,
                listing_date=mapping.listing_date,
            )
            identities_list.append(identity)
        identities = cast(
            tuple[
                ProviderInstrumentIdentity,
                ProviderInstrumentIdentity,
                ProviderInstrumentIdentity,
            ],
            tuple(identities_list),
        )
        values: dict[str, object] = {
            "ledger_hash": ledger_hash,
            "revision_registry_hash": revision_registry.registry_hash,
            "universe": ACQUISITION_ORDER,
            "acquisition_start": TECHNICAL_CONTEXT_START,
            "acquisition_end": ACQUISITION_END,
            "development_range": DatasetEvaluationRange(
                name="development",
                evaluation_start=DEVELOPMENT_START,
                evaluation_end=DEVELOPMENT_END,
                snapshot_start=DEVELOPMENT_SNAPSHOT_START,
                snapshot_end=DEVELOPMENT_SNAPSHOT_END,
            ),
            "validation_range": DatasetEvaluationRange(
                name="validation",
                evaluation_start=VALIDATION_START,
                evaluation_end=VALIDATION_END,
                snapshot_start=VALIDATION_SNAPSHOT_START,
                snapshot_end=VALIDATION_SNAPSHOT_END,
            ),
            "context_extension": ResearchDatasetContextExtension(
                original_evaluation_start=DEVELOPMENT_START,
                technical_context_start=TECHNICAL_CONTEXT_START,
            ),
            "instrument_identities": identities,
            "calendar_identities": (
                _calendar_identity("ARCX"),
                _calendar_identity("XNAS"),
            ),
            "coverage": tuple(coverages),
            "corporate_actions": tuple(actions),
            "development_snapshot": _snapshot_reference(dev),
            "validation_snapshot": _snapshot_reference(val),
            "development_revision_binding": development_revision_binding,
            "validation_revision_binding": validation_revision_binding,
            "warmup": warmup,
            "contamination": (
                HistoricalContaminationFact(
                    period="2009-12",
                    instrument_scope="SPY/QQQ/IWM",
                    state="TECHNICAL_CONTEXT_ONLY",
                    provenance=("M1-17 fixed warmup extension",),
                ),
                HistoricalContaminationFact(
                    period="2010-2020",
                    instrument_scope="SPY/QQQ/IWM",
                    state=(
                        "FETCHED / QUALIFIED / NOT_STRATEGY_EVALUATED_BY_NEW_HYPOTHESES"
                    ),
                    provenance=("snapshot and Backtest metadata audit",),
                ),
                HistoricalContaminationFact(
                    period="2021",
                    instrument_scope="SPY/QQQ/IWM",
                    state="FETCHED / QUALIFIED / PARTIAL_PRIOR_CONTEXT_OBSERVATION",
                    provenance=(
                        "SPY/ARCX 2021-12 was prior M1-10A warmup context",
                        "QQQ/IWM had no matching prior real-data metadata",
                        "no M1-16 hypothesis was executed",
                    ),
                ),
            ),
            "development_eligibility": (
                IndependentDatasetEligibility.ELIGIBLE_FOR_HYPOTHESIS_RESEARCH
            ),
            "validation_eligibility": (
                IndependentDatasetEligibility.ELIGIBLE_FOR_HYPOTHESIS_VALIDATION
            ),
            "offline_reproducible": True,
            "context_excluded_from_metrics": True,
            "side_effects": DatasetFoundationSideEffects(
                provider_calls=transport.calls
            ),
        }
        provisional = IndependentResearchDatasetQualification.model_construct(
            **values,  # type: ignore[arg-type]
            qualification_hash="0" * 64,
        )
        qualification = IndependentResearchDatasetQualification.model_validate(
            {**values, "qualification_hash": compute_qualification_hash(provisional)}
        )
        binding = ResearchDatasetFoundationBinding.create(
            ledger_hash=ledger_hash,
            development_snapshot_hash=dev.snapshot_hash,
            validation_snapshot_hash=val.snapshot_hash,
            qualification_hash=qualification.qualification_hash,
            revision_registry_hash=revision_registry.registry_hash,
            development_revision_binding_hash=(
                development_revision_binding.binding_hash
            ),
            validation_revision_binding_hash=(
                validation_revision_binding.binding_hash
            ),
        )
        artifact_store = IndependentResearchDatasetArtifactStore(OUTPUT_ROOT)
        artifact_store.write_qualification(qualification)
        artifact_store.write_binding(binding)
        if artifact_store.load_qualification() != qualification:
            raise RuntimeError("M1-17 qualification reload failed.")
        if artifact_store.load_binding() != binding:
            raise RuntimeError("M1-17 Foundation Binding reload failed.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        observation_after = len(tuple(RESEARCH_ROOT.rglob("*observation*.json")))
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
            or observation_after != observation_before
            or _research_hashes() != historical_hashes_before
        ):
            raise RuntimeError(
                "M1-17 changed prohibited historical or execution facts."
            )
        old_snapshots_after = {
            key: reloaded_store.require_valid(
                __import__("uuid").UUID(key)
            ).snapshot_hash
            for key in old_snapshots_before
        }
        if old_snapshots_after != old_snapshots_before:
            raise RuntimeError("An existing Dataset Snapshot changed.")
        if _year_metadata_count(_manifest_document(), 2027) != 0:
            raise RuntimeError("2027 final metadata gate failed.")

        return {
            "status": "succeeded",
            "credential": "present",
            "ledger_hash": ledger_hash,
            "historical_business_hashes": business_hashes,
            "revision_registry_hash": revision_registry.registry_hash,
            "provider": "tiingo",
            "provider_calls": transport.calls,
            "scope": {
                "acquisition_start": TECHNICAL_CONTEXT_START.isoformat(),
                "acquisition_end": ACQUISITION_END.isoformat(),
                "development_start": DEVELOPMENT_START.isoformat(),
                "development_end": DEVELOPMENT_END.isoformat(),
                "validation_start": VALIDATION_START.isoformat(),
                "validation_end": VALIDATION_END.isoformat(),
            },
            "metadata": {
                f"{key.symbol}@{key.exchange}": {
                    "provider_exchange_code": metadata[key].exchange_code,
                    "provider_start_date": metadata[key].start_date.isoformat(),
                    "provider_end_date": metadata[key].end_date.isoformat(),
                }
                for key in ACQUISITION_ORDER
            },
            "calendar": {
                "source": CALENDAR_SOURCE,
                "library_version": CALENDAR_LIBRARY_VERSION,
                "expected_by_year": EXPECTED_SESSIONS_BY_YEAR,
                "special_closures": [
                    item.isoformat() for item in sorted(SPECIAL_CLOSURES)
                ],
                "early_closes": [
                    item.isoformat() for item in sorted(EARLY_CLOSE_DATES)
                ],
                "persistent_import": calendar_import,
            },
            "coverage": [item.model_dump(mode="json") for item in coverages],
            "actions": [item.model_dump(mode="json") for item in actions],
            "imports": import_reports,
            "instrument_master_rows_added": instruments_added,
            "snapshots": {
                "development_id": str(dev.snapshot_id),
                "development_hash": dev.snapshot_hash,
                "development_determinism_id": str(dev_check.snapshot_id),
                "development_created_now": dev_created,
                "validation_id": str(val.snapshot_id),
                "validation_hash": val.snapshot_hash,
                "validation_determinism_id": str(val_check.snapshot_id),
                "validation_created_now": val_created,
            },
            "warmup": [item.model_dump(mode="json") for item in warmup],
            "qualification_hash": qualification.qualification_hash,
            "development_eligibility": qualification.development_eligibility.value,
            "validation_eligibility": qualification.validation_eligibility.value,
            "binding_hash": binding.binding_hash,
            "development_revision_binding_hash": (
                development_revision_binding.binding_hash
            ),
            "validation_revision_binding_hash": (
                validation_revision_binding.binding_hash
            ),
            "spy_canonical_version": spy_v2.canonical_version,
            "spy_canonical_hash": spy_v2.canonical_hash,
            "offline_reproducible": True,
            "datahub_integrity": True,
            "old_snapshot_count": len(old_snapshots_before),
            "historical_hash_count": len(historical_hashes_before),
            "strategy_invocations": 0,
            "benchmark_invocations": 0,
            "backtest_run_delta": 0,
            "metrics_delta": 0,
            "governance_delta": 0,
            "observation_delta": 0,
            "production_side_effects": 0,
            "year_2027": "NOT_FETCHED / NOT_OBSERVED",
        }
    finally:
        await resources.engine.dispose()


def main() -> int:
    try:
        result = asyncio.run(acquire_and_qualify())
    except Exception as error:
        failure: dict[str, object] = {
            "status": "failed",
            "error_type": type(error).__name__,
        }
        if isinstance(error, IndependentResearchProviderFailure):
            failure["stage"] = error.stage
            failure["provider_calls"] = error.provider_calls
            failure["failure_code"] = error.failure_code
            if error.http_status is not None:
                failure["http_status"] = error.http_status
        elif (
            isinstance(error, TiingoDataProviderError)
            and error.http_status is not None
        ):
            failure["http_status"] = error.http_status
        print(json.dumps(failure))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
