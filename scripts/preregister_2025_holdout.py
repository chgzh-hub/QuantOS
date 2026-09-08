"""Pre-register the 2025 SPY holdout without fetching or evaluating it."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from quantos.backtest import (
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
)
from quantos.config import load_settings
from quantos.core.enums import StrategyStatus, Timeframe
from quantos.core.models import StrategySpecification
from quantos.core.strategy_hashing import (
    hash_strategy_code,
    hash_strategy_specification,
)
from quantos.data import HistoricalBarsRequest
from quantos.data.real_market.warmup_context_scope import (
    M1_10_BASE_SNAPSHOT_HASH,
    M1_10_BASE_SNAPSHOT_ID,
)
from quantos.data.reference.models import ReferenceManifest, ReferenceSchema
from quantos.data.snapshot import DatasetSnapshotStore, SnapshotDataProvider
from quantos.data.storage.models import ManifestDocument
from quantos.db import create_database_resources
from quantos.persistence.models import (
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
    SQLAlchemyStrategyRepository,
    SQLAlchemyStrategySpecificationRepository,
    SQLAlchemyStrategyVersionRepository,
)
from quantos.persistence.uow import SQLAlchemyStrategyGovernanceUnitOfWork
from quantos.research import (
    HOLDOUT_END,
    HOLDOUT_START,
    HoldoutObservation,
    HoldoutObservationState,
    HoldoutProtocolArtifactStore,
    HoldoutRuntimeLock,
    StrictHoldoutResearchProtocol,
    load_observation,
)
from quantos.services import StrategyVersionService
from quantos.strategy.research import (
    FULLY_INVESTED_BUY_AND_HOLD_CODE,
    TARGET_PERCENT_TREND_FILTER_CODE,
    fully_invested_buy_and_hold_specification,
    register_research_strategies,
    simple_trend_filter_target_percent_specification,
)
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
ARTIFACT_ROOT = DATA_ROOT / "research" / "m1-12"
M1_11_GIT_COMMIT = "4f6ebb7a399000ad501e30b4374a32f0e6bcc5bb"
OBSERVATION_PATH = (
    DATA_ROOT
    / "research"
    / "m1-10"
    / "observations"
    / "54cd58e8-91a4-4baf-b49b-659274f29210.json"
)
PRODUCTION_MODELS = (
    SignalORM,
    OrderIntentORM,
    RiskDecisionORM,
    OrderORM,
    TradeORM,
    PositionORM,
    PortfolioSnapshotORM,
)


def _metadata_preflight() -> dict[str, object]:
    bar_manifest = ManifestDocument.model_validate_json(
        (DATA_ROOT / "manifest.json").read_text(encoding="utf-8")
    )
    reference_manifest = ReferenceManifest.model_validate_json(
        (DATA_ROOT / "reference" / "manifest.json").read_text(encoding="utf-8")
    )
    bar_2025 = tuple(
        item
        for item in bar_manifest.files
        if item.exchange == "ARCX"
        and item.timeframe is Timeframe.ONE_DAY
        and item.partition_year == 2025
    )
    action_2025 = tuple(
        item
        for item in reference_manifest.files
        if item.exchange == "ARCX"
        and item.schema_name is ReferenceSchema.CORPORATE_ACTIONS
        and item.partition_year == 2025
    )
    calendar_2025 = tuple(
        item
        for item in reference_manifest.files
        if item.exchange == "ARCX"
        and item.schema_name is ReferenceSchema.TRADING_SESSIONS
        and item.partition_year == 2025
    )
    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    overlapping = tuple(
        item
        for item in snapshot_store.list()
        if any(
            key.symbol == "SPY" and key.exchange == "ARCX"
            for key in item.scope.instruments
        )
        and item.scope.start < HOLDOUT_END
        and HOLDOUT_START < item.scope.end
    )
    if bar_2025 or action_2025 or overlapping:
        raise RuntimeError("M1-12 holdout metadata contamination detected.")
    base = snapshot_store.require_valid(M1_10_BASE_SNAPSHOT_ID)
    if (
        base.snapshot_hash != M1_10_BASE_SNAPSHOT_HASH
        or base.scope.start != datetime(2021, 12, 1, tzinfo=UTC)
        or base.scope.end != HOLDOUT_START
    ):
        raise RuntimeError("M1-10A Base Snapshot scope or identity changed.")
    observation = load_observation(OBSERVATION_PATH)
    if observation.statement != "2024 has now been observed":
        raise RuntimeError("M1-10 observation history is absent.")
    return {
        "bar_partitions_2025": len(bar_2025),
        "corporate_action_partitions_2025": len(action_2025),
        "calendar_partitions_2025": len(calendar_2025),
        "snapshots_overlapping_2025": len(overlapping),
        "base_snapshot_valid": True,
        "observation_2024": observation.statement,
    }


async def _warmup_timestamps() -> tuple[str, ...]:
    store = DatasetSnapshotStore(DATA_ROOT)
    provider = SnapshotDataProvider(M1_10_BASE_SNAPSHOT_ID, store)
    result = await provider.get_bars(
        HistoricalBarsRequest(
            symbols=("SPY",),
            exchange="ARCX",
            start=datetime(2024, 12, 1, tzinfo=UTC),
            end=HOLDOUT_START,
            timeframe=Timeframe.ONE_DAY,
        )
    )
    selected = result.bars[-5:]
    if len(selected) != 5 or any(item.timestamp >= HOLDOUT_START for item in selected):
        raise RuntimeError("Existing 2024 context cannot provide five warmup Bars.")
    return tuple(item.timestamp.isoformat() for item in selected)


async def _counts(
    session_factory: Any,
    models: Sequence[type[Any]],
) -> tuple[int, ...]:
    async with session_factory() as session:
        values: list[int] = []
        for model in models:
            count = await session.scalar(select(func.count()).select_from(model))
            values.append(int(count or 0))
        return tuple(values)


async def _ensure_runtime(
    *,
    code: str,
    name: str,
    source: bytes,
    parameters: tuple[tuple[str, str | int], ...],
    specification_builder: Callable[..., StrategySpecification],
    service: StrategyVersionService,
    strategies: SQLAlchemyStrategyRepository,
    versions: SQLAlchemyStrategyVersionRepository,
    specifications: SQLAlchemyStrategySpecificationRepository,
    factory: StrategyRuntimeFactory,
) -> HoldoutRuntimeLock:
    strategy = await strategies.get_by_code(code)
    if strategy is None:
        strategy = await service.create_strategy(
            code,
            name,
            "Governed TESTING version frozen before 2025 holdout acquisition.",
        )
    expected_specification = specification_builder(
        strategy_id=strategy.strategy_id,
        version="1.0.0",
        symbols=("SPY",),
    )
    expected_spec_hash = hash_strategy_specification(expected_specification)
    expected_code_hash = hash_strategy_code(source)
    version = await versions.get_by_strategy_and_version(strategy.strategy_id, "1.0.0")
    if version is None:
        version = await service.create_version(
            strategy.strategy_id,
            "1.0.0",
            code_source=source,
            git_commit=M1_11_GIT_COMMIT,
            notes="Pre-registered for the untouched 2025 SPY strict holdout.",
        )
    stored_specification = await specifications.get_by_strategy_version(
        version.strategy_version_id
    )
    if version.status is StrategyStatus.DRAFT and stored_specification is None:
        version = await service.save_specification(
            version.strategy_version_id,
            expected_specification,
        )
        stored_specification = expected_specification
    if version.status is StrategyStatus.DRAFT:
        version = await service.transition(
            version.strategy_version_id,
            StrategyStatus.TESTING,
        )
    if (
        version.status is not StrategyStatus.TESTING
        or version.spec_hash != expected_spec_hash
        or version.code_hash != expected_code_hash
        or version.git_commit != M1_11_GIT_COMMIT
        or stored_specification is None
        or hash_strategy_specification(stored_specification) != expected_spec_hash
    ):
        raise RuntimeError("Governed holdout StrategyVersion provenance differs.")
    created = factory.create(
        strategy=strategy,
        strategy_version=version,
        specification=stored_specification,
    )
    return HoldoutRuntimeLock(
        strategy_version_id=version.strategy_version_id,
        strategy_specification_hash=created.provenance.strategy_spec_hash,
        strategy_code_hash=created.provenance.strategy_code_hash,
        git_commit=created.provenance.git_commit,
        runtime_id=created.provenance.runtime_id,
        runtime_version=created.provenance.runtime_version,
        runtime_parameter_hash=created.provenance.runtime_parameter_hash,
        parameters=parameters,
    )


async def preregister() -> dict[str, object]:
    metadata = _metadata_preflight()
    warmup = await _warmup_timestamps()
    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        before_runs = await _counts(
            resources.session_factory, (BacktestRunORM, BacktestMetricsORM)
        )
        before_production = await _counts(resources.session_factory, PRODUCTION_MODELS)
        strategies = SQLAlchemyStrategyRepository(resources.session_factory)
        versions = SQLAlchemyStrategyVersionRepository(resources.session_factory)
        specifications = SQLAlchemyStrategySpecificationRepository(
            resources.session_factory
        )
        service = StrategyVersionService(
            strategies,
            versions,
            SQLAlchemyStrategyGovernanceUnitOfWork(resources.session_factory),
        )
        registry = register_research_strategies(StrategyRuntimeRegistry())
        registry.freeze()
        factory = StrategyRuntimeFactory(registry)
        source = (
            ROOT / "quantos" / "strategy" / "research" / "target_percent.py"
        ).read_bytes()
        strategy = await _ensure_runtime(
            code=TARGET_PERCENT_TREND_FILTER_CODE,
            name="Simple Trend Filter Target Percent",
            source=source,
            parameters=(("sma_period", 5), ("target_percent", "1")),
            specification_builder=simple_trend_filter_target_percent_specification,
            service=service,
            strategies=strategies,
            versions=versions,
            specifications=specifications,
            factory=factory,
        )
        benchmark = await _ensure_runtime(
            code=FULLY_INVESTED_BUY_AND_HOLD_CODE,
            name="Fully Invested Buy and Hold Benchmark",
            source=source,
            parameters=(),
            specification_builder=fully_invested_buy_and_hold_specification,
            service=service,
            strategies=strategies,
            versions=versions,
            specifications=specifications,
            factory=factory,
        )
        costs = ExecutionCostConfig(
            commission=CommissionSpec(
                model_type=CommissionModelType.PROPORTIONAL,
                rate=Decimal("0.001"),
            ),
            slippage=SlippageSpec(
                model_type=SlippageModelType.BPS,
                bps=Decimal("5"),
            ),
        )
        protocol = StrictHoldoutResearchProtocol.create(
            name="M1-12 2025 SPY Strict Holdout Pre-Registration",
            created_by="human:m1-12-preregistration",
            strategy=strategy,
            benchmark=benchmark,
            execution_costs=costs,
        )
        observed_2024 = HoldoutObservation(
            start=datetime(2024, 1, 1, tzinfo=UTC),
            end=HOLDOUT_START,
            state=HoldoutObservationState.EVALUATED,
        )
        lock = HoldoutProtocolArtifactStore(ARTIFACT_ROOT).reserve(
            protocol,
            observed_intervals=(observed_2024,),
        )
        after_runs = await _counts(
            resources.session_factory, (BacktestRunORM, BacktestMetricsORM)
        )
        after_production = await _counts(resources.session_factory, PRODUCTION_MODELS)
        if before_runs != after_runs or before_production != after_production:
            raise RuntimeError("M1-12 created prohibited execution facts.")
        return {
            "status": "succeeded",
            "metadata_preflight": metadata,
            "warmup_timestamps": warmup,
            "strategy_version_id": str(lock.protocol.strategy.strategy_version_id),
            "benchmark_version_id": str(lock.protocol.benchmark.strategy_version_id),
            "strategy_status": lock.protocol.strategy.strategy_status.value,
            "benchmark_status": lock.protocol.benchmark.strategy_status.value,
            "protocol_hash": lock.protocol.protocol_hash,
            "cost_hash": lock.protocol.execution_cost_hash,
            "artifact_hash": lock.artifact_hash,
            "reservation_state": lock.reservation.state.value,
            "holdout_observation_state": lock.reservation.observation_state.value,
            "backtest_run_delta": tuple(
                after - before for before, after in zip(before_runs, after_runs)
            ),
            "production_fact_delta": tuple(
                after - before
                for before, after in zip(before_production, after_production)
            ),
            "provider_calls": 0,
        }
    finally:
        await resources.engine.dispose()


def main() -> int:
    try:
        result = asyncio.run(preregister())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
