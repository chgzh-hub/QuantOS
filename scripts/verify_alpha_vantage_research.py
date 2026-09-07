"""Run the fixed M1-07 live import, Snapshot, and offline research smoke."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from quantos.backtest import (
    BacktestArtifactStore,
    BacktestConfig,
    BacktestQueryService,
    BacktestResultService,
    BacktestService,
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
    SQLAlchemyBacktestArtifactRepository,
    SQLAlchemyBacktestMetricsRepository,
    SQLAlchemyBacktestPersistenceUnitOfWork,
    SQLAlchemyBacktestRunRepository,
)
from quantos.config import load_settings
from quantos.core.enums import AdjustmentType, StrategyStatus, Timeframe
from quantos.core.models import Strategy, StrategySpecification, StrategyVersion
from quantos.core.strategy_hashing import hash_strategy_specification
from quantos.data import HistoricalBarsRequest
from quantos.data.adapters import (
    AlphaVantageDailyAdapter,
    ProviderInstrumentMappingRegistry,
)
from quantos.data.real_market.service import RealMarketDataImportService
from quantos.data.real_market.verification_scope import (
    ARCX_CALENDAR_SOURCE,
    ARCX_TRADING_DATES,
    LIVE_END,
    LIVE_START,
    SPY_KEY,
    live_arcx_sessions,
    live_dataset_request,
    live_spy_instrument,
    live_spy_mapping,
)
from quantos.data.reference import InstrumentReferenceService, LocalTradingCalendarStore
from quantos.data.snapshot import (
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
from quantos.persistence.repositories import (
    SQLAlchemyInstrumentRepository,
    SQLAlchemyStrategyRepository,
    SQLAlchemyStrategySpecificationRepository,
    SQLAlchemyStrategyVersionRepository,
)
from quantos.research import ResearchExperiment, ResearchExperimentService
from quantos.strategy.research import (
    BUY_AND_HOLD_CODE,
    SIMPLE_TREND_FILTER_CODE,
    buy_and_hold_specification,
    register_research_strategies,
    simple_trend_filter_specification,
)
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "data" / "parquet"
ARTIFACT_ROOT = DATA_ROOT / "research"
BENCHMARK_STRATEGY_ID = UUID("00000000-0000-0000-0000-000000001101")
TREND_STRATEGY_ID = UUID("00000000-0000-0000-0000-000000001102")
BENCHMARK_VERSION_ID = UUID("00000000-0000-0000-0000-000000001701")
TREND_VERSION_ID = UUID("00000000-0000-0000-0000-000000001702")
STRATEGY_GIT_COMMIT = "e293aaa6211ef14ca71b802ca4d02ba11ec05a25"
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


def stable_code_hash(runtime_id: str) -> str:
    return hashlib.sha256(f"QuantOS:{runtime_id}:1.0.0".encode()).hexdigest()


def research_governance() -> tuple[
    tuple[Strategy, Strategy],
    tuple[StrategyVersion, StrategyVersion],
    tuple[StrategySpecification, StrategySpecification],
]:
    benchmark = Strategy(
        strategy_id=BENCHMARK_STRATEGY_ID,
        strategy_code=BUY_AND_HOLD_CODE,
        name="Buy and Hold Mechanism Benchmark",
    )
    trend = Strategy(
        strategy_id=TREND_STRATEGY_ID,
        strategy_code=SIMPLE_TREND_FILTER_CODE,
        name="Simple Trend Filter Research",
    )
    benchmark_spec = buy_and_hold_specification(
        strategy_id=benchmark.strategy_id,
        quantity=Decimal("1"),
        version="1.0.7",
        symbols=("SPY",),
    )
    trend_spec = simple_trend_filter_specification(
        strategy_id=trend.strategy_id,
        sma_period=5,
        quantity=Decimal("1"),
        version="1.0.7",
        symbols=("SPY",),
    )
    benchmark_version = StrategyVersion(
        strategy_version_id=BENCHMARK_VERSION_ID,
        strategy_id=benchmark.strategy_id,
        version=benchmark_spec.version,
        status=StrategyStatus.TESTING,
        spec_hash=hash_strategy_specification(benchmark_spec),
        code_hash=stable_code_hash(BUY_AND_HOLD_CODE),
        git_commit=STRATEGY_GIT_COMMIT,
    )
    trend_version = StrategyVersion(
        strategy_version_id=TREND_VERSION_ID,
        strategy_id=trend.strategy_id,
        version=trend_spec.version,
        status=StrategyStatus.TESTING,
        spec_hash=hash_strategy_specification(trend_spec),
        code_hash=stable_code_hash(SIMPLE_TREND_FILTER_CODE),
        git_commit=STRATEGY_GIT_COMMIT,
    )
    return (
        (benchmark, trend),
        (benchmark_version, trend_version),
        (benchmark_spec, trend_spec),
    )


async def counts(session_factory: Any, models: Sequence[type[Any]]) -> tuple[int, ...]:
    async with session_factory() as session:
        values = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            values.append(int(value or 0))
        return tuple(values)


async def ensure_calendar(store: LocalTradingCalendarStore) -> None:
    expected = live_arcx_sessions()
    existing = await store.get_calendar(
        "ARCX",
        LIVE_START.date() - timedelta(days=1),
        LIVE_END.date() + timedelta(days=1),
    )
    if not existing:
        await store.write_sessions(expected, source=ARCX_CALENDAR_SOURCE)
        return
    if existing != expected:
        raise RuntimeError("Persistent ARCX Calendar conflicts with fixed M1-07 scope.")


async def ensure_governance(
    strategy_repository: SQLAlchemyStrategyRepository,
    version_repository: SQLAlchemyStrategyVersionRepository,
    specification_repository: SQLAlchemyStrategySpecificationRepository,
) -> tuple[StrategyVersion, StrategyVersion]:
    strategies, versions, specifications = research_governance()
    for strategy in strategies:
        existing = await strategy_repository.get_by_code(strategy.strategy_code)
        if existing is None:
            await strategy_repository.add(strategy)
        elif existing != strategy:
            raise RuntimeError("Existing Strategy identity conflicts with M1-07.")
    for version, specification in zip(versions, specifications, strict=True):
        existing_version = await version_repository.get_by_id(
            version.strategy_version_id
        )
        if existing_version is None:
            await version_repository.add(version)
        elif existing_version != version:
            raise RuntimeError("Existing StrategyVersion conflicts with M1-07.")
        existing_spec = await specification_repository.get_by_strategy_version(
            version.strategy_version_id
        )
        if existing_spec is None:
            assert version.spec_hash is not None
            await specification_repository.add(
                version.strategy_version_id, specification, version.spec_hash
            )
        elif hash_strategy_specification(existing_spec) != version.spec_hash:
            raise RuntimeError("Existing StrategySpecification conflicts with M1-07.")
    return versions


def metric_summary(pair: Any, *, benchmark: bool) -> dict[str, object]:
    result = pair.result
    metrics = result.benchmark_metrics if benchmark else result.strategy_metrics
    run = pair.benchmark_run_result if benchmark else pair.strategy_run_result
    return {
        "run_id": str(metrics.run_id),
        "processed_bars": run.processed_bars,
        "trades": metrics.trades_count,
        "ending_equity": str(metrics.end_equity),
        "total_return": str(metrics.total_return),
        "max_drawdown": str(metrics.max_drawdown),
        "sharpe": None if metrics.sharpe_ratio is None else str(metrics.sharpe_ratio),
        "turnover": None if metrics.turnover is None else str(metrics.turnover),
        "total_execution_cost": str(run.total_execution_cost),
        "input_hash": (
            result.benchmark_input_hash if benchmark else result.strategy_input_hash
        ),
        "result_hash": (
            result.benchmark_result_hash if benchmark else result.strategy_result_hash
        ),
        "metrics_hash": (
            result.benchmark_metrics_hash if benchmark else result.strategy_metrics_hash
        ),
    }


async def run_verification() -> dict[str, object]:
    if not os.getenv("QUANTOS_ALPHA_VANTAGE_API_KEY"):
        raise RuntimeError("Alpha Vantage credential is unavailable.")
    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        instrument_repository = SQLAlchemyInstrumentRepository(
            resources.session_factory
        )
        reference = InstrumentReferenceService(instrument_repository)
        instrument = live_spy_instrument()
        existing_instrument = await reference.get_instrument("SPY", "ARCX")
        instrument_created = existing_instrument is None
        if existing_instrument is None:
            await instrument_repository.add(instrument)
        elif existing_instrument != instrument:
            raise RuntimeError("Instrument Master conflicts with fixed SPY identity.")
        bar_store = LocalBarStore(DATA_ROOT)
        calendar_store = LocalTradingCalendarStore(DATA_ROOT)
        await ensure_calendar(calendar_store)
        mappings = ProviderInstrumentMappingRegistry((live_spy_mapping(),))
        adapter = AlphaVantageDailyAdapter.from_environment(
            mappings=mappings,
            calendar_store=calendar_store,
            timeout_seconds=15.0,
        )
        request = live_dataset_request()
        importer = RealMarketDataImportService(
            adapter=adapter,
            mappings=mappings,
            instrument_reference=reference,
            calendar_store=calendar_store,
            bar_store=bar_store,
        )
        first_import = await importer.import_dataset(request)
        if first_import.written_count <= 0:
            raise RuntimeError("First persistent M1-07 import wrote no new Bars.")
        second_import = await importer.import_dataset(request)
        if (
            second_import.written_count != 0
            or second_import.skipped_count != first_import.normalized_count
        ):
            raise RuntimeError("Persistent M1-07 re-import is not idempotent.")
        integrity = await bar_store.validate_store()
        if not integrity.is_valid:
            raise RuntimeError("Persistent Local DataHub integrity validation failed.")
        bars_request = HistoricalBarsRequest(
            symbols=("SPY",),
            exchange="ARCX",
            start=LIVE_START,
            end=LIVE_END,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
        current_bars = await bar_store.read_bars(bars_request)
        if len(current_bars) != first_import.normalized_count:
            raise RuntimeError("Persistent Bar count differs from import report.")
        sessions = live_arcx_sessions()
        session_by_close = {item.close_time: item for item in sessions}
        observed_dates = {
            session_by_close[item.timestamp].trading_date for item in current_bars
        }
        missing_dates = tuple(sorted(set(ARCX_TRADING_DATES) - observed_dates))
        snapshot_store = DatasetSnapshotStore(DATA_ROOT)
        snapshot_request = DatasetSnapshotRequest(
            name="spy-arcx-real-market-research-v1",
            description=(
                "Alpha Vantage live verified raw/NONE research-only dataset; "
                "not investment advice."
            ),
            created_by="human:m1-07-live-verification",
            instruments=(SPY_KEY,),
            start=LIVE_START,
            end=LIVE_END,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
        snapshot = await DatasetSnapshotBuilder(
            bar_store=bar_store,
            calendar_store=calendar_store,
            instrument_reference=reference,
            snapshot_store=snapshot_store,
        ).create(snapshot_request)
        reloaded_store = DatasetSnapshotStore(DATA_ROOT)
        reloaded = reloaded_store.require_valid(snapshot.snapshot_id)
        offline_provider = SnapshotDataProvider(snapshot.snapshot_id, reloaded_store)
        offline_result = await offline_provider.get_bars(bars_request)
        if len(offline_result.bars) != len(current_bars):
            raise RuntimeError("Offline Snapshot query count is inconsistent.")
        strategy_repository = SQLAlchemyStrategyRepository(resources.session_factory)
        version_repository = SQLAlchemyStrategyVersionRepository(
            resources.session_factory
        )
        specification_repository = SQLAlchemyStrategySpecificationRepository(
            resources.session_factory
        )
        benchmark_version, trend_version = await ensure_governance(
            strategy_repository, version_repository, specification_repository
        )
        registry = register_research_strategies(StrategyRuntimeRegistry())
        registry.freeze()
        backtests = BacktestService(
            strategies=strategy_repository,
            strategy_versions=version_repository,
            strategy_specifications=specification_repository,
            snapshot_store=reloaded_store,
            runtime_factory=StrategyRuntimeFactory(registry),
        )
        artifact_store = BacktestArtifactStore(ARTIFACT_ROOT)
        queries = BacktestQueryService(
            runs=SQLAlchemyBacktestRunRepository(resources.session_factory),
            metrics=SQLAlchemyBacktestMetricsRepository(resources.session_factory),
            artifacts=SQLAlchemyBacktestArtifactRepository(resources.session_factory),
            artifact_store=artifact_store,
        )
        research = ResearchExperimentService(
            backtests=backtests,
            results=BacktestResultService(
                artifacts=artifact_store,
                unit_of_work=SQLAlchemyBacktestPersistenceUnitOfWork(
                    resources.session_factory
                ),
            ),
            queries=queries,
            snapshot_store=reloaded_store,
        )
        config = BacktestConfig(
            start=LIVE_START,
            end=LIVE_END,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
            initial_cash=Decimal("10000"),
            base_currency="USD",
            seed=0,
            execution_costs=ExecutionCostConfig(
                commission=CommissionSpec(
                    model_type=CommissionModelType.PROPORTIONAL,
                    rate=Decimal("0.001"),
                ),
                slippage=SlippageSpec(
                    model_type=SlippageModelType.BPS,
                    bps=Decimal("5"),
                ),
            ),
        )
        declaration = ResearchExperiment(
            name="M1-07 fixed SPY live-data smoke",
            created_by="human:m1-07-live-verification",
            strategy_version_id=trend_version.strategy_version_id,
            benchmark_strategy_version_id=benchmark_version.strategy_version_id,
            dataset_snapshot_id=reloaded.snapshot_id,
            backtest_config=config,
            hypothesis="Live-data pipeline smoke only; no performance conclusion.",
        )
        fact_before = await counts(resources.session_factory, PRODUCTION_FACT_MODELS)
        research_before = await counts(resources.session_factory, RESEARCH_MODELS)
        first_pair = await research.execute_pair(declaration)
        second_pair = await research.execute_pair(declaration)
        fact_after = await counts(resources.session_factory, PRODUCTION_FACT_MODELS)
        research_after = await counts(resources.session_factory, RESEARCH_MODELS)
        if fact_before != fact_after:
            raise RuntimeError("Offline smoke changed production trading facts.")
        first_result = first_pair.result
        second_result = second_pair.result
        deterministic = (
            first_result.benchmark_input_hash == second_result.benchmark_input_hash
            and first_result.benchmark_result_hash
            == second_result.benchmark_result_hash
            and first_result.benchmark_metrics_hash
            == second_result.benchmark_metrics_hash
            and first_result.strategy_input_hash == second_result.strategy_input_hash
            and first_result.strategy_result_hash == second_result.strategy_result_hash
            and first_result.strategy_metrics_hash
            == second_result.strategy_metrics_hash
            and first_result.benchmark_run_id != second_result.benchmark_run_id
            and first_result.strategy_run_id != second_result.strategy_run_id
        )
        if not deterministic:
            raise RuntimeError("Real Snapshot smoke determinism validation failed.")
        files = await bar_store.list_files()
        samples = []
        for bar in (
            current_bars[0],
            current_bars[len(current_bars) // 2],
            current_bars[-1],
        ):
            samples.append(
                {
                    "trading_date": session_by_close[
                        bar.timestamp
                    ].trading_date.isoformat(),
                    "open": str(bar.open),
                    "high": str(bar.high),
                    "low": str(bar.low),
                    "close": str(bar.close),
                    "volume": str(bar.volume),
                }
            )
        return {
            "status": "succeeded",
            "credential": "present",
            "provider": "alpha_vantage",
            "instrument": "SPY@ARCX",
            "interval": {"start": LIVE_START.isoformat(), "end": LIVE_END.isoformat()},
            "raw_mode": "OHLCV/NONE",
            "instrument_created": instrument_created,
            "samples": samples,
            "import": {
                "request_hash": first_import.request_hash,
                "ingestion_id": str(first_import.ingestion_id),
                "content_hash": first_import.content_hash,
                "received": first_import.received_count,
                "normalized": first_import.normalized_count,
                "written": first_import.written_count,
                "skipped": first_import.skipped_count,
            },
            "reimport": {
                "ingestion_id": str(second_import.ingestion_id),
                "written": second_import.written_count,
                "skipped": second_import.skipped_count,
            },
            "coverage": {
                **first_import.coverage.instruments[0].model_dump(mode="json"),
                "missing_dates": [item.isoformat() for item in missing_dates[:10]],
            },
            "datahub": {
                "valid": integrity.is_valid,
                "files_checked": integrity.files_checked,
                "records_checked": integrity.records_checked,
                "bar_files": [
                    {
                        "relative_path": item.relative_path,
                        "sha256": item.content_hash,
                        "schema_version": item.schema_version,
                        "rows": item.record_count,
                        "source": item.source,
                    }
                    for item in files
                ],
            },
            "snapshot": {
                "snapshot_id": str(reloaded.snapshot_id),
                "snapshot_hash": reloaded.snapshot_hash,
                "created_at": reloaded.created_at.isoformat(),
                "instrument_fingerprint": reloaded.instrument_fingerprint.fingerprint,
                "valid": reloaded_store.validate(reloaded.snapshot_id).valid,
                "offline_bar_count": len(offline_result.bars),
                "components": [
                    {
                        "type": item.component_type.value,
                        "relative_path": item.relative_path,
                        "sha256": item.content_hash,
                        "rows": item.record_count,
                        "source": item.source,
                    }
                    for item in reloaded.components
                ],
            },
            "research": {
                "benchmark_first": metric_summary(first_pair, benchmark=True),
                "trend_first": metric_summary(first_pair, benchmark=False),
                "benchmark_second": metric_summary(second_pair, benchmark=True),
                "trend_second": metric_summary(second_pair, benchmark=False),
                "deterministic": deterministic,
                "provider_injected": False,
                "production_fact_delta": [
                    after - before
                    for before, after in zip(fact_before, fact_after, strict=True)
                ],
                "research_table_delta": [
                    after - before
                    for before, after in zip(
                        research_before, research_after, strict=True
                    )
                ],
            },
        }
    finally:
        await resources.engine.dispose()


def main() -> int:
    try:
        receipt = asyncio.run(run_verification())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
