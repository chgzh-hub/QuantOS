"""Execute the frozen M1-25 Development matrix and replay offline."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast
from uuid import UUID

from sqlalchemy import func, select

from quantos.backtest import (
    BacktestArtifactStore,
    BacktestConfig,
    BacktestDataFeed,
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
from quantos.data.snapshot import (
    DatasetSnapshot,
    DatasetSnapshotStore,
    SnapshotDataProvider,
)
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
from quantos.research.holding_constraint_development_artifacts import (
    HoldingConstraintDevelopmentProtocolStore,
)
from quantos.research.holding_constraint_development_evaluation_artifacts import (
    HoldingConstraintDevelopmentEvaluationStore,
)
from quantos.research.holding_constraint_development_models import (
    BenchmarkRunFacts,
    CandidateComparison,
    CandidateSelection,
    EconomicMetrics,
    HoldingConstraintDevelopmentAccessGuard,
    MechanismMetrics,
    RawTransitionIdentity,
    StrategyRunFacts,
    compare_candidate,
    finalize_evaluation,
    select_candidate,
    summarize_candidate,
)
from quantos.research.holding_constraint_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    EXECUTION_COST_HASH,
    HOLDING_CONSTRAINT_HYPOTHESIS_HASH,
    HOLDING_CONSTRAINT_READINESS_HASH,
    HYPOTHESIS_1_CLOSURE_HASH,
    M1_16_LEDGER_HASH,
    VALIDATION_SNAPSHOT_HASH,
)
from quantos.research.holding_constraint_readiness_artifacts import (
    HypothesisClosureReadinessStore,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.signal_persistence_development_artifacts import (
    SignalPersistenceDevelopmentEvaluationStore,
)
from quantos.strategy.research import register_research_strategies
from quantos.strategy.research.holding_constraint import (
    HoldingConstraintParameters,
)
from quantos.strategy.research.holding_constraint_specification import (
    HOLDING_CONSTRAINT_CODE,
    HOLDING_CONSTRAINT_VERSION,
)
from quantos.strategy.research.registry import FULLY_INVESTED_BUY_AND_HOLD_CODE
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_17_ROOT = RESEARCH_ROOT / "m1-17"
M1_19_ROOT = RESEARCH_ROOT / "m1-19"
M1_23_ROOT = RESEARCH_ROOT / "m1-23"
M1_24_ROOT = RESEARCH_ROOT / "m1-24"
M1_25_ROOT = RESEARCH_ROOT / "m1-25"
EXPECTED_BASE_HEAD = "bb64ded4b8bfb17c5f35136fe729dffc0a648d1b"
EXPECTED_PROTOCOL_HASH = (
    "cbb8f1a69b15548154e1d8f73cf6300ca0a52eb252fe5ebfc4a7f6c7e0c29b3e"
)
DEVELOPMENT_SNAPSHOT_ID = UUID("154c3547-57fc-4b3e-a0a4-6ef49db2b109")
VALIDATION_SNAPSHOT_ID = UUID("09d04311-f0a6-46aa-8207-3af975cd3e1f")
STRATEGY_VERSION_ID = UUID("18f5c6e1-7c79-45d1-a973-75feeaf8b9ac")
BENCHMARK_VERSION_ID = UUID("491fb4ce-fa52-4018-964d-43b77c5b13de")
INSTRUMENTS = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))
CANDIDATES = (0, 2, 3)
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


async def _counts(session_factory: Any, models: Sequence[type[Any]]) -> tuple[int, ...]:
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
        if not path.is_relative_to(M1_25_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _core_data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows: list[tuple[str, int, int]] = []
    for path in DATA_ROOT.rglob("*"):
        if not path.is_file() or path.is_relative_to(RESEARCH_ROOT):
            continue
        stat = path.stat()
        rows.append(
            (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
        )
    return tuple(sorted(rows))


def _snapshot_count() -> int:
    return len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))


def _load_authority() -> tuple[Any, dict[str, Any]]:
    closure_store = HypothesisClosureReadinessStore(M1_23_ROOT)
    closure = closure_store.load_closure()
    readiness = closure_store.load_readiness()
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    protocol = HoldingConstraintDevelopmentProtocolStore(M1_24_ROOT).load()
    qualification = json.loads((M1_17_ROOT / "qualification.json").read_text())
    if (
        closure.closure_hash != HYPOTHESIS_1_CLOSURE_HASH
        or readiness.readiness_hash != HOLDING_CONSTRAINT_READINESS_HASH
        or ledger.ledger_hash != M1_16_LEDGER_HASH
        or protocol.protocol_hash != EXPECTED_PROTOCOL_HASH
        or protocol.hypothesis_1_closure_hash != HYPOTHESIS_1_CLOSURE_HASH
        or protocol.readiness_hash != HOLDING_CONSTRAINT_READINESS_HASH
        or protocol.hypothesis_hash != HOLDING_CONSTRAINT_HYPOTHESIS_HASH
        or protocol.ledger_hash != M1_16_LEDGER_HASH
        or protocol.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
        or protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or protocol.strategy_version_id != STRATEGY_VERSION_ID
        or protocol.strategy_version_status != "TESTING"
        or tuple(item.minimum_holding_bars for item in protocol.candidates)
        != CANDIDATES
        or protocol.validation_status != "NOT_EXECUTED_FOR_HOLDING_CONSTRAINT"
        or protocol.signal_persistence_enabled
        or protocol.year_2027_state != "NOT_FETCHED / NOT_OBSERVED"
        or protocol.year_2027_metadata_count != 0
        or qualification.get("development_snapshot", {}).get("snapshot_id")
        != str(DEVELOPMENT_SNAPSHOT_ID)
        or qualification.get("development_snapshot", {}).get("snapshot_hash")
        != DEVELOPMENT_SNAPSHOT_HASH
        or qualification.get("validation_snapshot", {}).get("snapshot_id")
        != str(VALIDATION_SNAPSHOT_ID)
        or qualification.get("validation_snapshot", {}).get("snapshot_hash")
        != VALIDATION_SNAPSHOT_HASH
    ):
        raise RuntimeError("M1-25 frozen authority identity mismatch.")
    HoldingConstraintDevelopmentAccessGuard.require_access(
        snapshot_hash=protocol.development_snapshot_hash,
        start=protocol.development_range.start,
        end_exclusive=protocol.development_range.end_exclusive,
    )
    return protocol, qualification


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
        raise RuntimeError("M1-25 frozen execution-cost identity mismatch.")
    return costs


def _config(symbol: str, exchange: str) -> BacktestConfig:
    return BacktestConfig(
        start=datetime(2010, 1, 1, tzinfo=UTC),
        end=datetime(2018, 1, 1, tzinfo=UTC),
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
        initial_cash=Decimal("10000"),
        base_currency="USD",
        position_sizing_mode=PositionSizingMode.TARGET_PERCENT,
        position_sizing_version=1,
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
        instrument_scope=BacktestInstrumentScope(symbol=symbol, exchange=exchange),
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


async def _raw_regimes(
    snapshot: DatasetSnapshot, symbol: str, exchange: str
) -> tuple[dict[datetime, bool], int, int]:
    prepared = await BacktestDataFeed(
        SnapshotDataProvider(snapshot.snapshot_id, DatasetSnapshotStore(DATA_ROOT))
    ).prepare(snapshot=snapshot, config=_config(symbol, exchange))
    closes: list[Decimal] = []
    regimes: dict[datetime, bool] = {}
    for bar in (*prepared.warmup_bars, *prepared.bars):
        closes.append(bar.close)
        if bar.timestamp < _config(symbol, exchange).start:
            continue
        if len(closes) < 5:
            raise RuntimeError("M1-25 Development warmup is insufficient.")
        sma = sum(closes[-5:], Decimal("0")) / Decimal("5")
        regimes[bar.timestamp] = bar.close > sma
    if len(regimes) != len(prepared.bars):
        raise RuntimeError("M1-25 raw-regime series is incomplete.")
    return regimes, len(prepared.warmup_bars), len(prepared.bars)


def _raw_transition_count(regimes: Mapping[datetime, bool]) -> int:
    previous = False
    transitions = 0
    for current in regimes.values():
        if current != previous:
            transitions += 1
        previous = current
    return transitions


def _suppressed_exit_count(
    execution: BacktestExecution,
    candidate: int,
    regimes: Mapping[datetime, bool],
) -> int:
    observed_position = False
    post_entry_bars = 0
    suppressed = 0
    for point in execution.equity_points:
        raw_on = regimes.get(point.timestamp)
        if raw_on is None:
            raise RuntimeError("Raw regime is missing for an evaluation Bar.")
        held = point.market_value > 0
        if not held:
            if observed_position:
                observed_position = False
                post_entry_bars = 0
            continue
        if observed_position:
            post_entry_bars += 1
        else:
            observed_position = True
            post_entry_bars = 0
        if not raw_on and post_entry_bars < candidate:
            suppressed += 1
    return suppressed


def _mechanism(
    execution: BacktestExecution,
    metrics: BacktestMetrics,
    candidate: int,
    regimes: Mapping[datetime, bool],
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
            Decimal("0") if point.equity == 0 else point.market_value / point.equity
            for point in points
        ),
        start=Decimal("0"),
    ) / Decimal(len(points))
    if metrics.turnover is None:
        raise RuntimeError("M1-25 mechanism turnover is unavailable.")
    suppressed = _suppressed_exit_count(execution, candidate, regimes)
    if candidate == 0 and suppressed != 0:
        raise RuntimeError("Candidate 0 unexpectedly suppressed an exit.")
    return MechanismMetrics(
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
        raw_regime_transition_count=_raw_transition_count(regimes),
        eligible_position_transition_count=len(execution.trades),
        time_invested=time_invested,
        average_capital_deployed=deployment,
        suppressed_exit_count=suppressed,
    )


async def _strategy_run(
    service: BacktestService,
    symbol: str,
    exchange: str,
    candidate: int,
    parameter_hash: str,
    regimes: Mapping[datetime, bool],
) -> tuple[Any, StrategyRunFacts]:
    governed = await service.execute_strategy_version(
        strategy_version_id=STRATEGY_VERSION_ID,
        dataset_snapshot_id=DEVELOPMENT_SNAPSHOT_ID,
        config=_config(symbol, exchange),
        parameter_overrides={"minimum_holding_bars": candidate},
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A formal Holding Constraint run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful Holding Constraint run has no result hash.")
    return governed, StrategyRunFacts(
        instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
        exchange=cast(Literal["ARCX", "XNAS"], exchange),
        candidate=cast(Literal[0, 2, 3], candidate),
        candidate_parameter_hash=parameter_hash,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        mechanism=_mechanism(execution, metrics, candidate, regimes),
        economic=_economic(execution, metrics),
    )


async def _benchmark_run(
    service: BacktestService, symbol: str, exchange: str
) -> tuple[Any, BenchmarkRunFacts]:
    governed = await service.execute_strategy_version(
        strategy_version_id=BENCHMARK_VERSION_ID,
        dataset_snapshot_id=DEVELOPMENT_SNAPSHOT_ID,
        config=_config(symbol, exchange),
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A formal Development benchmark run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful benchmark has no result hash.")
    return governed, BenchmarkRunFacts(
        instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
        exchange=cast(Literal["ARCX", "XNAS"], exchange),
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        economic=_economic(execution, metrics),
    )


def _verify_baseline_identity(runs: tuple[StrategyRunFacts, ...]) -> tuple[str, ...]:
    previous = SignalPersistenceDevelopmentEvaluationStore(M1_19_ROOT).load()
    verified: list[str] = []
    for symbol, _ in INSTRUMENTS:
        current = next(
            item for item in runs if item.instrument == symbol and item.candidate == 0
        )
        baseline = next(
            item
            for item in previous.formal_strategy_runs
            if item.instrument == symbol and item.candidate == 1
        )
        current_mechanism = current.mechanism
        previous_mechanism = baseline.mechanism
        if (
            current.economic.model_dump() != baseline.economic.model_dump()
            or current_mechanism.short_cycle_count
            != previous_mechanism.short_cycle_count
            or current_mechanism.short_cycle_ratio
            != previous_mechanism.short_cycle_ratio
            or current_mechanism.round_trip_count != previous_mechanism.round_trip_count
            or current_mechanism.average_holding_duration
            != previous_mechanism.average_holding_duration
            or current_mechanism.turnover != previous_mechanism.turnover
            or current_mechanism.execution_cost != previous_mechanism.execution_cost
            or current_mechanism.time_invested != previous_mechanism.time_invested
            or current_mechanism.average_capital_deployed
            != previous_mechanism.average_capital_deployed
        ):
            raise RuntimeError("Candidate 0 differs from frozen baseline semantics.")
        verified.append(symbol)
    return tuple(verified)


async def execute_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    protocol, _ = _load_authority()
    if set(HoldingConstraintParameters.model_fields) != {
        "sma_period",
        "target_percent",
        "minimum_holding_bars",
    }:
        raise RuntimeError("Holding runtime parameter surface contains leakage.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    artifact_store = HoldingConstraintDevelopmentEvaluationStore(M1_25_ROOT)
    if artifact_store.path.exists():
        raise RuntimeError("M1-25 Development evaluation already exists.")

    historical_before = _historical_hashes()
    data_before = _core_data_metadata()
    snapshot_count_before = _snapshot_count()
    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    development_snapshot = snapshot_store.require_valid(DEVELOPMENT_SNAPSHOT_ID)
    if development_snapshot.snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH:
        raise RuntimeError("Frozen Development Snapshot changed.")
    regimes: dict[str, dict[datetime, bool]] = {}
    data_load: dict[str, dict[str, int]] = {}
    for symbol, exchange in INSTRUMENTS:
        series, warmup_count, evaluation_count = await _raw_regimes(
            development_snapshot, symbol, exchange
        )
        regimes[symbol] = series
        data_load[symbol] = {
            "warmup_bars": warmup_count,
            "evaluation_bars": evaluation_count,
        }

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
        version = await versions.get_by_id(STRATEGY_VERSION_ID)
        benchmark_version = await versions.get_by_id(BENCHMARK_VERSION_ID)
        specification = await specifications.get_by_strategy_version(
            STRATEGY_VERSION_ID
        )
        benchmark_specification = await specifications.get_by_strategy_version(
            BENCHMARK_VERSION_ID
        )
        if (
            version is None
            or benchmark_version is None
            or specification is None
            or specification.runtime is None
            or benchmark_specification is None
            or benchmark_specification.runtime is None
            or version.status is not StrategyStatus.TESTING
            or version.spec_hash != protocol.strategy_spec_hash
            or version.code_hash != protocol.strategy_code_hash
            or version.git_commit != protocol.strategy_git_commit
            or specification.runtime.runtime_id != HOLDING_CONSTRAINT_CODE
            or specification.runtime.runtime_version != HOLDING_CONSTRAINT_VERSION
            or benchmark_version.status is not StrategyStatus.TESTING
            or benchmark_specification.runtime.runtime_id
            != FULLY_INVESTED_BUY_AND_HOLD_CODE
        ):
            raise RuntimeError("Frozen StrategyVersion provenance changed.")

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
            artifacts=BacktestArtifactStore(RESEARCH_ROOT),
            unit_of_work=SQLAlchemyBacktestPersistenceUnitOfWork(
                resources.session_factory
            ),
        )
        parameter_hashes = {
            item.minimum_holding_bars: item.parameter_hash
            for item in protocol.candidates
        }
        formal_strategy: list[tuple[Any, StrategyRunFacts]] = []
        for symbol, exchange in INSTRUMENTS:
            for candidate in CANDIDATES:
                formal_strategy.append(
                    await _strategy_run(
                        service,
                        symbol,
                        exchange,
                        candidate,
                        parameter_hashes[candidate],
                        regimes[symbol],
                    )
                )
        formal_benchmarks = [
            await _benchmark_run(service, symbol, exchange)
            for symbol, exchange in INSTRUMENTS
        ]
        replay_strategy: list[tuple[Any, StrategyRunFacts]] = []
        for symbol, exchange in INSTRUMENTS:
            for candidate in CANDIDATES:
                replay_strategy.append(
                    await _strategy_run(
                        service,
                        symbol,
                        exchange,
                        candidate,
                        parameter_hashes[candidate],
                        regimes[symbol],
                    )
                )
        replay_benchmarks = [
            await _benchmark_run(service, symbol, exchange)
            for symbol, exchange in INSTRUMENTS
        ]
        formal_strategy_facts = tuple(item[1] for item in formal_strategy)
        formal_benchmark_facts = tuple(item[1] for item in formal_benchmarks)
        replay_strategy_facts = tuple(item[1] for item in replay_strategy)
        replay_benchmark_facts = tuple(item[1] for item in replay_benchmarks)
        if (
            formal_strategy_facts != replay_strategy_facts
            or formal_benchmark_facts != replay_benchmark_facts
        ):
            raise RuntimeError("M1-25 deterministic replay differs.")

        baseline_verified = _verify_baseline_identity(formal_strategy_facts)
        by_key = {
            (item.instrument, item.candidate): item for item in formal_strategy_facts
        }
        raw_identity = cast(
            tuple[RawTransitionIdentity, RawTransitionIdentity, RawTransitionIdentity],
            tuple(
                RawTransitionIdentity(
                    instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
                    candidate_0=by_key[
                        (symbol, 0)
                    ].mechanism.raw_regime_transition_count,
                    candidate_2=by_key[
                        (symbol, 2)
                    ].mechanism.raw_regime_transition_count,
                    candidate_3=by_key[
                        (symbol, 3)
                    ].mechanism.raw_regime_transition_count,
                    invariant=(
                        by_key[(symbol, 0)].mechanism.raw_regime_transition_count
                        == by_key[(symbol, 2)].mechanism.raw_regime_transition_count
                        == by_key[(symbol, 3)].mechanism.raw_regime_transition_count
                    ),
                )
                for symbol, _ in INSTRUMENTS
            ),
        )
        if not all(item.invariant for item in raw_identity):
            raise RuntimeError("MECHANISM_IMPLEMENTATION_ANOMALY")
        comparisons = cast(
            tuple[CandidateComparison, ...],
            tuple(
                compare_candidate(by_key[(symbol, 0)], by_key[(symbol, candidate)])
                for candidate in (2, 3)
                for symbol, _ in INSTRUMENTS
            ),
        )
        if any(item.average_holding_duration_anomaly for item in comparisons):
            raise RuntimeError("MECHANISM_IMPLEMENTATION_ANOMALY")
        decisions = cast(
            tuple[CandidateSelection, CandidateSelection],
            (
                summarize_candidate(2, comparisons),
                summarize_candidate(3, comparisons),
            ),
        )
        selected = select_candidate(decisions)
        reason = (
            "Candidate 2 satisfied the multi-instrument mechanism criterion; "
            "the preregistered smaller-change preference applies."
            if selected == 2
            else (
                "Only Candidate 3 satisfied the multi-instrument mechanism criterion."
                if selected == 3
                else (
                    "Neither candidate satisfied the preregistered "
                    "multi-instrument mechanism criterion."
                )
            )
        )
        source_paths = (
            ROOT / "quantos/strategy/research/holding_constraint.py",
            ROOT / "quantos/backtest/service.py",
            ROOT / "quantos/backtest/data_feed.py",
            ROOT / "quantos/research/holding_constraint_development_models.py",
        )
        source_hashes = {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in source_paths
        }
        evaluation = finalize_evaluation(
            {
                "hypothesis_1_closure_hash": closure_hash(protocol),
                "readiness_hash": protocol.readiness_hash,
                "development_protocol_hash": protocol.protocol_hash,
                "hypothesis_hash": protocol.hypothesis_hash,
                "ledger_hash": protocol.ledger_hash,
                "development_snapshot_hash": development_snapshot.snapshot_hash,
                "strategy_version_id": version.strategy_version_id,
                "strategy_version_status": "TESTING",
                "candidate_parameter_hashes": tuple(
                    parameter_hashes[item] for item in CANDIDATES
                ),
                "universe": ("SPY", "QQQ", "IWM"),
                "formal_strategy_runs": formal_strategy_facts,
                "formal_benchmark_runs": formal_benchmark_facts,
                "replay_strategy_runs": replay_strategy_facts,
                "replay_benchmark_runs": replay_benchmark_facts,
                "baseline_identity_verified": baseline_verified,
                "raw_transition_identity": raw_identity,
                "comparisons": comparisons,
                "candidate_decisions": decisions,
                "anomaly_state": "NO_IMPLEMENTATION_ANOMALY",
                "selected_candidate": selected,
                "selection_rationale": reason,
                "cross_hypothesis_contamination_disclosure": (
                    "2010-2017 was previously observed under Signal Persistence.",
                    "Reuse was preregistered before Holding Constraint execution.",
                    "The Development dataset is not globally unseen.",
                ),
                "development_state": ("OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT"),
                "logical_observations": 1,
                "validation_state": "NOT_EXECUTED_FOR_HOLDING_CONSTRAINT",
                "validation_strategy_runs": 0,
                "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
                "year_2027_metadata_count": 0,
                "provider_calls": 0,
                "code_provenance": (
                    f"base_git:{EXPECTED_BASE_HEAD};sources:"
                    + json.dumps(source_hashes, sort_keys=True, separators=(",", ":"))
                ),
            }
        )

        all_runs = (
            formal_strategy + formal_benchmarks + replay_strategy + replay_benchmarks
        )
        persisted = []
        for governed, _ in all_runs:
            persisted.append(
                await result_service.persist(
                    execution=governed.execution,
                    run_input=governed.run_input,
                    strategy_version=governed.strategy_version,
                )
            )
        artifact_store.write(evaluation)
        if artifact_store.load() != evaluation:
            raise RuntimeError("M1-25 evaluation disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        research_delta = tuple(
            after - before
            for before, after in zip(research_before, research_after, strict=True)
        )
        if (
            production_after != production_before
            or research_delta != (24, 24, 48)
            or governance_after != governance_before
            or any(len(item.artifact_ids) != 2 for item in persisted)
        ):
            raise RuntimeError("M1-25 persistence deltas are invalid.")
        version_after = await versions.get_by_id(STRATEGY_VERSION_ID)
        if version_after is None or version_after.status is not StrategyStatus.TESTING:
            raise RuntimeError("Holding StrategyVersion status changed.")
    finally:
        await resources.engine.dispose()

    if _historical_hashes() != historical_before:
        raise RuntimeError("Historical authority artifacts changed during M1-25.")
    if _core_data_metadata() != data_before:
        raise RuntimeError("Market or reference data changed during M1-25.")
    if _snapshot_count() != snapshot_count_before:
        raise RuntimeError("M1-25 created a prohibited Dataset Snapshot.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 final metadata gate failed.")
    return {
        "status": "succeeded",
        "development_data_load": data_load,
        "evaluation": artifact_store.load().model_dump(mode="json"),
        "formal_strategy_runs": 9,
        "formal_benchmark_runs": 3,
        "replay_strategy_runs": 9,
        "replay_benchmark_runs": 3,
        "logical_observations": 1,
        "backtest_delta": {"formal": 12, "replay": 12, "total": 24},
        "metrics_delta": {"formal": 12, "replay": 12, "total": 24},
        "artifact_metadata_delta": 48,
        "strategy_version_delta": 0,
        "approval_delta": 0,
        "snapshot_delta": 0,
        "bars_delta": 0,
        "corporate_actions_delta": 0,
        "production_delta": [0 for _ in PRODUCTION_MODELS],
        "provider_calls": 0,
        "validation_strategy_runs": 0,
        "year_2027_metadata_count": 0,
    }


def closure_hash(protocol: Any) -> str:
    """Keep the authority value explicit without touching historical artifacts."""
    return cast(str, protocol.hypothesis_1_closure_hash)


def main() -> int:
    try:
        result = asyncio.run(execute_offline())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
