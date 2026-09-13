"""Execute one sealed M1-21 independent Validation and deterministic replay."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import func, select

from quantos.backtest import (
    BacktestArtifactStore,
    BacktestConfig,
    BacktestInstrumentScope,
    BacktestResultService,
    BacktestService,
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    PerformanceAnalyzer,
    SlippageModelType,
    SlippageSpec,
    SQLAlchemyBacktestPersistenceUnitOfWork,
    compute_execution_cost_hash,
)
from quantos.backtest.analytics import build_equity_curve
from quantos.backtest.engine import BacktestExecution
from quantos.backtest.performance_models import BacktestMetrics
from quantos.config import load_settings
from quantos.core.enums import (
    AdjustmentType,
    BacktestRunStatus,
    CorporateActionAccountingMode,
    PositionSizingMode,
    Side,
    StrategyStatus,
    Timeframe,
)
from quantos.data.snapshot import DatasetSnapshotStore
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
    StrategyVersionORM,
    TradeORM,
)
from quantos.persistence.repositories import (
    SQLAlchemyStrategyRepository,
    SQLAlchemyStrategySpecificationRepository,
    SQLAlchemyStrategyVersionRepository,
)
from quantos.research.hypothesis_development_artifacts import (
    HypothesisDevelopmentProtocolStore,
)
from quantos.research.signal_persistence_development_artifacts import (
    SignalPersistenceDevelopmentEvaluationStore,
)
from quantos.research.signal_persistence_development_models import (
    EconomicMetrics,
    MechanismMetrics,
)
from quantos.research.signal_persistence_validation_artifacts import (
    SignalPersistenceValidationProtocolStore,
)
from quantos.research.signal_persistence_validation_execution_artifacts import (
    SignalPersistenceValidationExecutionStore,
)
from quantos.research.signal_persistence_validation_execution_models import (
    SignalPersistenceValidationEvaluation,
    ValidationBenchmarkRunFacts,
    ValidationEvaluationAttempt,
    ValidationObservationRecord,
    ValidationStrategyRunFacts,
    compare_validation_runs,
    finalize_validation_evaluation,
    finalize_validation_replay,
)
from quantos.research.signal_persistence_validation_models import (
    BENCHMARK_CODE_HASH,
    BENCHMARK_SPEC_HASH,
    BENCHMARK_VERSION_ID,
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    EXECUTION_COST_HASH,
    FOUNDATION_BINDING_HASH,
    HYPOTHESIS_HASH,
    SELECTED_PARAMETER_HASH,
    SPY_CANONICAL_V2_HASH,
    STRATEGY_CODE_HASH,
    STRATEGY_SPEC_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    SignalPersistenceValidationAccessGuard,
    SignalPersistenceValidationProtocol,
    ValidationExecutionAuthorization,
    ValidationInstrument,
    ValidationProtocolSeal,
)
from quantos.strategy.research import register_research_strategies
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_18_ROOT = RESEARCH_ROOT / "m1-18"
M1_19_ROOT = RESEARCH_ROOT / "m1-19"
M1_20_ROOT = RESEARCH_ROOT / "m1-20"
M1_21_ROOT = RESEARCH_ROOT / "m1-21"
BACKTEST_ROOT = RESEARCH_ROOT
M1_21_BASE_COMMIT = "f4485dce348fa0f525317417f0dd1bab3e36c339"
EXPECTED_VALIDATION_PROTOCOL_HASH = (
    "b3700c3bdca58bde91332107190190a733014652682a5a7c449cfc2c33fe671b"
)
EXPECTED_VALIDATION_SEAL_HASH = (
    "4ce3c1478aa7d00cd0ff1a3736d365537ecbd503846d90e6dc632f4d167b5c40"
)
VALIDATION_SNAPSHOT_ID = UUID("09d04311-f0a6-46aa-8207-3af975cd3e1f")
INSTRUMENTS = (
    ValidationInstrument(symbol="SPY", exchange="ARCX"),
    ValidationInstrument(symbol="QQQ", exchange="XNAS"),
    ValidationInstrument(symbol="IWM", exchange="ARCX"),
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
RESEARCH_MODELS = (BacktestRunORM, BacktestMetricsORM, BacktestArtifactORM)
GOVERNANCE_MODELS = (StrategyVersionORM, StrategyApprovalRecordORM)


async def _counts(
    session_factory: Any, models: Sequence[type[Any]]
) -> tuple[int, ...]:
    async with session_factory() as session:
        counts: list[int] = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            counts.append(int(value or 0))
        return tuple(counts)


def _year_2027_metadata_count() -> int:
    manifest = json.loads((DATA_ROOT / "manifest.json").read_text())
    files = manifest.get("files")
    if not isinstance(files, list):
        raise RuntimeError("Local metadata manifest is malformed.")
    return sum(
        1
        for item in files
        if isinstance(item, dict) and item.get("partition_year") == 2027
    )


def _historical_hashes() -> dict[str, str]:
    return {
        path.relative_to(RESEARCH_ROOT).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in RESEARCH_ROOT.rglob("*.json")
        if not path.is_relative_to(M1_21_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_asset_hashes() -> dict[str, str]:
    return {
        path.relative_to(DATA_ROOT).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in DATA_ROOT.rglob("*")
        if path.is_file()
        and not path.is_relative_to(RESEARCH_ROOT)
        and not path.name.endswith(".tmp")
    }


def _load_authority() -> tuple[
    SignalPersistenceValidationProtocol, ValidationProtocolSeal
]:
    development_protocol = HypothesisDevelopmentProtocolStore(M1_18_ROOT).load()
    development_evaluation = SignalPersistenceDevelopmentEvaluationStore(
        M1_19_ROOT
    ).load()
    validation_store = SignalPersistenceValidationProtocolStore(M1_20_ROOT)
    protocol = validation_store.load_protocol()
    seal = validation_store.load_seal()
    if (
        development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or development_evaluation.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or protocol.hypothesis_hash != HYPOTHESIS_HASH
        or protocol.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or protocol.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or protocol.foundation_binding_hash != FOUNDATION_BINDING_HASH
        or protocol.protocol_hash != EXPECTED_VALIDATION_PROTOCOL_HASH
        or seal.seal_hash != EXPECTED_VALIDATION_SEAL_HASH
        or seal.protocol_hash != protocol.protocol_hash
        or protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or protocol.validation_state != "VALIDATION_RESERVED_UNOPENED"
        or seal.protocol_state != "VALIDATION_PROTOCOL_SEALED"
        or protocol.selected_candidate != 2
        or protocol.selected_parameter_hash != SELECTED_PARAMETER_HASH
        or protocol.fixed_baseline_comparator != 1
        or protocol.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
        or protocol.candidate_3_parameter_hash != CANDIDATE_3_PARAMETER_HASH
        or protocol.candidate_3_status != "NOT_AUTHORIZED_FOR_VALIDATION"
        or protocol.spy_revision_binding_hash != SPY_CANONICAL_V2_HASH
    ):
        raise RuntimeError("M1-21 frozen authority identity mismatch.")
    return protocol, seal


def _costs() -> ExecutionCostConfig:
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
    if compute_execution_cost_hash(costs) != EXECUTION_COST_HASH:
        raise RuntimeError("M1-21 frozen execution-cost identity mismatch.")
    return costs


def _config(instrument: ValidationInstrument) -> BacktestConfig:
    return BacktestConfig(
        start=datetime(2018, 1, 1, tzinfo=UTC),
        end=datetime(2022, 1, 1, tzinfo=UTC),
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
        initial_cash=Decimal("10000"),
        base_currency="USD",
        position_sizing_mode=PositionSizingMode.TARGET_PERCENT,
        position_sizing_version=1,
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
        instrument_scope=BacktestInstrumentScope(
            symbol=instrument.symbol, exchange=instrument.exchange
        ),
        seed=0,
        execution_costs=_costs(),
    )


def _metrics(execution: BacktestExecution) -> BacktestMetrics:
    curve = build_equity_curve(
        run_id=execution.result.run_id,
        points=execution.equity_points,
        initial_equity=Decimal("10000"),
    )
    return PerformanceAnalyzer().analyze(
        result=execution.result,
        curve=curve,
        realized_pnl_events=execution.realized_pnl_events,
        trades=execution.trades,
        trading_sessions=execution.trading_sessions,
        exchanges=execution.exchanges,
    )


def _economic(
    execution: BacktestExecution, metrics: BacktestMetrics
) -> EconomicMetrics:
    return EconomicMetrics(
        total_return=metrics.total_return,
        cagr=metrics.annualized_return,
        max_drawdown=metrics.max_drawdown,
        annualized_volatility=metrics.annualized_volatility,
        sharpe_ratio=metrics.sharpe_ratio,
        dividend_income=execution.result.dividend_income,
        ending_equity=execution.result.ending_equity,
    )


def _mechanism(
    execution: BacktestExecution, metrics: BacktestMetrics
) -> MechanismMetrics:
    timestamp_index = {
        point.timestamp: index for index, point in enumerate(execution.equity_points)
    }
    entry_index: int | None = None
    holding_bars: list[int] = []
    for record in execution.trades:
        index = timestamp_index[record.trade.timestamp]
        if record.trade.side is Side.BUY and entry_index is None:
            entry_index = index
        elif record.trade.side is Side.SELL and entry_index is not None:
            holding_bars.append(index - entry_index)
            entry_index = None
    short_cycles = sum(value <= 5 for value in holding_bars)
    round_trips = len(holding_bars)
    average_holding = (
        Decimal("0")
        if not holding_bars
        else Decimal(sum(holding_bars)) / Decimal(round_trips)
    )
    points = execution.equity_points
    invested = sum(point.market_value > 0 for point in points)
    time_invested = Decimal(invested) / Decimal(len(points))
    deployment = sum(
        (
            Decimal("0")
            if point.equity == 0
            else point.market_value / point.equity
            for point in points
        ),
        start=Decimal("0"),
    ) / Decimal(len(points))
    if metrics.turnover is None:
        raise RuntimeError("M1-21 mechanism turnover is unavailable.")
    return MechanismMetrics(
        regime_transitions=len(execution.signals),
        short_cycle_count=short_cycles,
        short_cycle_ratio=(
            Decimal("0")
            if round_trips == 0
            else Decimal(short_cycles) / Decimal(round_trips)
        ),
        round_trip_count=round_trips,
        average_holding_duration=average_holding,
        turnover=metrics.turnover,
        execution_cost=execution.result.total_execution_cost,
        time_invested=time_invested,
        average_capital_deployed=deployment,
    )


async def _strategy_run(
    service: BacktestService,
    *,
    protocol: SignalPersistenceValidationProtocol,
    seal: ValidationProtocolSeal,
    authorization: ValidationExecutionAuthorization,
    instrument: ValidationInstrument,
    role: Literal["SELECTED_CANDIDATE", "FIXED_BASELINE_COMPARATOR"],
    confirmation_bars: Literal[1, 2],
    parameter_hash: str,
) -> tuple[Any, ValidationStrategyRunFacts]:
    guard_role = (
        "SELECTED_VALIDATION"
        if role == "SELECTED_CANDIDATE"
        else "FIXED_BASELINE_COMPARATOR"
    )
    SignalPersistenceValidationAccessGuard.require_validation_access(
        protocol=protocol,
        seal=seal,
        authorization=authorization,
        snapshot_hash=VALIDATION_SNAPSHOT_HASH,
        range_=protocol.validation_range,
        confirmation_bars=confirmation_bars,
        role=guard_role,
        instrument=instrument,
        access_source="SNAPSHOT_ONLY",
    )
    governed = await service.execute_strategy_version(
        strategy_version_id=STRATEGY_VERSION_ID,
        dataset_snapshot_id=VALIDATION_SNAPSHOT_ID,
        config=_config(instrument),
        parameter_overrides={"confirmation_bars": confirmation_bars},
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A sealed Validation strategy run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful Validation run has no result hash.")
    facts = ValidationStrategyRunFacts(
        instrument=instrument.symbol,
        exchange=instrument.exchange,
        role=role,
        confirmation_bars=confirmation_bars,
        parameter_hash=parameter_hash,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        mechanism=_mechanism(execution, metrics),
        economic=_economic(execution, metrics),
    )
    return governed, facts


async def _benchmark_run(
    service: BacktestService,
    *,
    protocol: SignalPersistenceValidationProtocol,
    seal: ValidationProtocolSeal,
    authorization: ValidationExecutionAuthorization,
    instrument: ValidationInstrument,
) -> tuple[Any, ValidationBenchmarkRunFacts]:
    SignalPersistenceValidationAccessGuard.require_benchmark_access(
        protocol=protocol,
        seal=seal,
        authorization=authorization,
        snapshot_hash=VALIDATION_SNAPSHOT_HASH,
        range_=protocol.validation_range,
        instrument=instrument,
        access_source="SNAPSHOT_ONLY",
    )
    governed = await service.execute_strategy_version(
        strategy_version_id=BENCHMARK_VERSION_ID,
        dataset_snapshot_id=VALIDATION_SNAPSHOT_ID,
        config=_config(instrument),
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A sealed Validation benchmark run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful Validation benchmark has no result hash.")
    facts = ValidationBenchmarkRunFacts(
        instrument=instrument.symbol,
        exchange=instrument.exchange,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        economic=_economic(execution, metrics),
    )
    return governed, facts


def _evaluation(
    *,
    protocol: SignalPersistenceValidationProtocol,
    seal: ValidationProtocolSeal,
    authorization: ValidationExecutionAuthorization,
    selected: tuple[ValidationStrategyRunFacts, ...],
    comparator: tuple[ValidationStrategyRunFacts, ...],
    benchmarks: tuple[ValidationBenchmarkRunFacts, ...],
    code_provenance: str,
) -> SignalPersistenceValidationEvaluation:
    support = tuple(
        compare_validation_runs(selected=left, comparator=right)
        for left, right in zip(selected, comparator, strict=True)
    )
    supported_count = sum(item.supported for item in support)
    return finalize_validation_evaluation(
        {
            "hypothesis_hash": protocol.hypothesis_hash,
            "development_protocol_hash": protocol.development_protocol_hash,
            "development_evaluation_hash": protocol.development_evaluation_hash,
            "validation_protocol_hash": protocol.protocol_hash,
            "validation_seal_hash": seal.seal_hash,
            "authorization_hash": authorization.authorization_hash,
            "foundation_binding_hash": protocol.foundation_binding_hash,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "strategy_version_id": protocol.strategy_version_id,
            "selected_parameter_hash": protocol.selected_parameter_hash,
            "comparator_parameter_hash": protocol.comparator_parameter_hash,
            "candidate_3_parameter_hash": protocol.candidate_3_parameter_hash,
            "universe": protocol.universe,
            "evaluation_start": datetime(2018, 1, 1, tzinfo=UTC),
            "evaluation_end": datetime(2022, 1, 1, tzinfo=UTC),
            "formal_selected_runs": selected,
            "formal_comparator_runs": comparator,
            "formal_benchmark_runs": benchmarks,
            "instrument_support": support,
            "supported_count": supported_count,
            "final_mechanism_decision": (
                "MECHANISM_CONFIRMED"
                if supported_count >= 2
                else "MECHANISM_NOT_CONFIRMED"
            ),
            "economic_evidence_state": "DESCRIPTIVE_ONLY",
            "candidate_3_formal_runs": 0,
            "candidate_3_replay_runs": 0,
            "validation_observation_state": (
                "OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION"
            ),
            "logical_validation_observations": 1,
            "provider_calls": 0,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "code_provenance": code_provenance,
        }
    )


async def _matrix(
    service: BacktestService,
    *,
    protocol: SignalPersistenceValidationProtocol,
    seal: ValidationProtocolSeal,
    authorization: ValidationExecutionAuthorization,
) -> tuple[list[tuple[Any, object]], SignalPersistenceValidationEvaluation]:
    selected = [
        await _strategy_run(
            service,
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            instrument=instrument,
            role="SELECTED_CANDIDATE",
            confirmation_bars=2,
            parameter_hash=SELECTED_PARAMETER_HASH,
        )
        for instrument in INSTRUMENTS
    ]
    comparator = [
        await _strategy_run(
            service,
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            instrument=instrument,
            role="FIXED_BASELINE_COMPARATOR",
            confirmation_bars=1,
            parameter_hash=COMPARATOR_PARAMETER_HASH,
        )
        for instrument in INSTRUMENTS
    ]
    benchmarks = [
        await _benchmark_run(
            service,
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            instrument=instrument,
        )
        for instrument in INSTRUMENTS
    ]
    source_hashes = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in (
            ROOT / "quantos/strategy/research/signal_persistence.py",
            ROOT / "quantos/backtest/service.py",
            ROOT / "quantos/backtest/data_feed.py",
            ROOT
            / "quantos/research/signal_persistence_validation_execution_models.py",
        )
    }
    code_provenance = (
        f"base_git:{M1_21_BASE_COMMIT};sources:"
        + json.dumps(source_hashes, sort_keys=True, separators=(",", ":"))
    )
    evaluation = _evaluation(
        protocol=protocol,
        seal=seal,
        authorization=authorization,
        selected=tuple(item[1] for item in selected),
        comparator=tuple(item[1] for item in comparator),
        benchmarks=tuple(item[1] for item in benchmarks),
        code_provenance=code_provenance,
    )
    runs: list[tuple[Any, object]] = [*selected, *comparator, *benchmarks]
    return runs, evaluation


async def execute_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    store = SignalPersistenceValidationExecutionStore(M1_21_ROOT)
    if not store.is_empty():
        raise RuntimeError(
            "M1-21 already has execution state; automatic re-execution is prohibited."
        )
    protocol, seal = _load_authority()
    count_2027_before = _year_2027_metadata_count()
    if count_2027_before != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    snapshot_count_before = len(
        tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json"))
    )
    historical_before = _historical_hashes()
    data_assets_before = _data_asset_hashes()

    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    snapshot_metadata = snapshot_store.get(VALIDATION_SNAPSHOT_ID)
    if snapshot_metadata.snapshot_hash != VALIDATION_SNAPSHOT_HASH:
        raise RuntimeError("Frozen Validation Snapshot metadata identity changed.")

    resources = create_database_resources(load_settings())
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        strategies = SQLAlchemyStrategyRepository(resources.session_factory)
        versions = SQLAlchemyStrategyVersionRepository(resources.session_factory)
        specifications = SQLAlchemyStrategySpecificationRepository(
            resources.session_factory
        )
        strategy_version = await versions.get_by_id(STRATEGY_VERSION_ID)
        benchmark_version = await versions.get_by_id(BENCHMARK_VERSION_ID)
        if strategy_version is None or benchmark_version is None:
            raise RuntimeError("Frozen Validation StrategyVersion is absent.")
        if (
            strategy_version.status is not StrategyStatus.TESTING
            or strategy_version.spec_hash != STRATEGY_SPEC_HASH
            or strategy_version.code_hash != STRATEGY_CODE_HASH
            or benchmark_version.status is not StrategyStatus.TESTING
            or benchmark_version.spec_hash != BENCHMARK_SPEC_HASH
            or benchmark_version.code_hash != BENCHMARK_CODE_HASH
        ):
            raise RuntimeError("Frozen Validation runtime provenance changed.")

        authorization = ValidationExecutionAuthorization.create(
            protocol,
            seal,
            created_at=datetime.now(UTC),
            code_provenance=(
                f"base_git:{M1_21_BASE_COMMIT};purpose:sealed-validation"
            ),
        )
        store.write_authorization(authorization)
        if store.load_authorization() != authorization:
            raise RuntimeError("Validation authorization disk reload differs.")

        snapshot = snapshot_store.require_valid(VALIDATION_SNAPSHOT_ID)
        if snapshot.snapshot_hash != authorization.validation_snapshot_hash:
            raise RuntimeError("Authorized Validation Snapshot integrity differs.")

        registry = register_research_strategies(StrategyRuntimeRegistry())
        registry.freeze()
        service = BacktestService(
            strategies=strategies,
            strategy_versions=versions,
            strategy_specifications=specifications,
            snapshot_store=snapshot_store,
            runtime_factory=StrategyRuntimeFactory(registry),
        )
        result_service = BacktestResultService(
            artifacts=BacktestArtifactStore(BACKTEST_ROOT),
            unit_of_work=SQLAlchemyBacktestPersistenceUnitOfWork(
                resources.session_factory
            ),
        )

        attempt = ValidationEvaluationAttempt(
            started_at=datetime.now(UTC),
            authorization_hash=authorization.authorization_hash,
            validation_protocol_hash=protocol.protocol_hash,
            validation_seal_hash=seal.seal_hash,
            validation_snapshot_hash=snapshot.snapshot_hash,
            state="VALIDATION_EVALUATION_ATTEMPTED",
            fail_closed_observation_rule=(
                "must never revert to unopened after possible first Bar consumption"
            ),
        )
        store.write_attempt(attempt)
        if store.load_attempt() != attempt:
            raise RuntimeError("Validation attempt disk reload differs.")

        formal_runs, evaluation = await _matrix(
            service,
            protocol=protocol,
            seal=seal,
            authorization=authorization,
        )
        formal_persisted = [
            await result_service.persist(
                execution=governed.execution,
                run_input=governed.run_input,
                strategy_version=governed.strategy_version,
            )
            for governed, _ in formal_runs
        ]
        store.write_evaluation(evaluation)
        if store.load_evaluation() != evaluation:
            raise RuntimeError("Formal Validation evaluation disk reload differs.")
        observation = ValidationObservationRecord.create(
            evaluation, observed_at=datetime.now(UTC)
        )
        store.write_observation(observation)
        if store.load_observation() != observation or store.observation_count() != 1:
            raise RuntimeError("Logical Validation observation is inconsistent.")

        replay_runs, replayed_evaluation = await _matrix(
            service,
            protocol=protocol,
            seal=seal,
            authorization=authorization,
        )
        if evaluation != replayed_evaluation:
            raise RuntimeError("Validation deterministic replay facts differ.")
        replay_persisted = [
            await result_service.persist(
                execution=governed.execution,
                run_input=governed.run_input,
                strategy_version=governed.strategy_version,
            )
            for governed, _ in replay_runs
        ]
        replay = finalize_validation_replay(
            {
                "formal_evaluation_hash": evaluation.evaluation_hash,
                "replayed_evaluation_hash": replayed_evaluation.evaluation_hash,
                "replay_selected_runs": replayed_evaluation.formal_selected_runs,
                "replay_comparator_runs": (
                    replayed_evaluation.formal_comparator_runs
                ),
                "replay_benchmark_runs": (
                    replayed_evaluation.formal_benchmark_runs
                ),
                "instrument_support": replayed_evaluation.instrument_support,
                "final_mechanism_decision": (
                    replayed_evaluation.final_mechanism_decision
                ),
                "logical_observation_delta": 0,
                "candidate_3_runs": 0,
            }
        )
        store.write_replay(replay)
        if store.load_replay() != replay:
            raise RuntimeError("Validation replay disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        research_delta = tuple(
            after - before
            for before, after in zip(research_before, research_after, strict=True)
        )
        if (
            production_after != production_before
            or research_delta != (18, 18, 36)
            or governance_after != governance_before
            or any(
                len(item.artifact_ids) != 2
                for item in (*formal_persisted, *replay_persisted)
            )
        ):
            raise RuntimeError("M1-21 persistence deltas are invalid.")
        version_after = await versions.get_by_id(STRATEGY_VERSION_ID)
        if version_after is None or version_after.status is not StrategyStatus.TESTING:
            raise RuntimeError("Strategy governance status changed during M1-21.")
    finally:
        await resources.engine.dispose()

    if _historical_hashes() != historical_before:
        raise RuntimeError("Historical authority artifacts changed during M1-21.")
    if _data_asset_hashes() != data_assets_before:
        raise RuntimeError("Market-data assets changed during M1-21.")
    snapshot_count_after = len(
        tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json"))
    )
    count_2027_after = _year_2027_metadata_count()
    if snapshot_count_after != snapshot_count_before or count_2027_after != 0:
        raise RuntimeError("Snapshot or 2027 final gate failed.")
    final = store.load_evaluation()
    return {
        "status": "succeeded",
        "authorization_hash": store.load_authorization().authorization_hash,
        "evaluation_hash": final.evaluation_hash,
        "replay_hash": store.load_replay().replay_hash,
        "validation_state": final.validation_observation_state,
        "logical_observations": store.observation_count(),
        "final_mechanism_decision": final.final_mechanism_decision,
        "supported_count": final.supported_count,
        "formal_runs": {"selected": 3, "comparator": 3, "benchmark": 3},
        "replay_runs": {"selected": 3, "comparator": 3, "benchmark": 3},
        "candidate_3_runs": 0,
        "backtest_delta": {"formal": 9, "replay": 9, "total": 18},
        "metrics_delta": {"formal": 9, "replay": 9, "total": 18},
        "artifact_metadata_delta": 36,
        "production_delta": [0 for _ in PRODUCTION_MODELS],
        "governance_delta": [0 for _ in GOVERNANCE_MODELS],
        "snapshot_delta": 0,
        "data_mutation": 0,
        "provider_calls": 0,
        "year_2027_metadata_count": count_2027_after,
    }


def main() -> int:
    try:
        result = asyncio.run(execute_offline())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
