"""Execute the frozen M1-19 Development matrix and deterministic replay offline."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast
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
from quantos.research.hypothesis_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    EXECUTION_COST_HASH,
    M1_17_FOUNDATION_HASH,
    SIGNAL_PERSISTENCE_HYPOTHESIS_HASH,
    VALIDATION_SNAPSHOT_HASH,
    ValidationAccessGuard,
)
from quantos.research.signal_persistence_development_artifacts import (
    SignalPersistenceDevelopmentEvaluationStore,
)
from quantos.research.signal_persistence_development_models import (
    BenchmarkRunFacts,
    CandidateComparison,
    CandidateSelection,
    EconomicMetrics,
    MechanismMetrics,
    StrategyRunFacts,
    compare_candidate,
    finalize_evaluation,
    select_candidate,
    summarize_candidate,
)
from quantos.strategy.research import register_research_strategies
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_17_ROOT = RESEARCH_ROOT / "m1-17"
M1_18_ROOT = RESEARCH_ROOT / "m1-18"
M1_19_ROOT = RESEARCH_ROOT / "m1-19"
BACKTEST_ROOT = RESEARCH_ROOT
EXPECTED_HEAD = "25065d26cbf70971382aeb891e6cfd397bf30ffe"
EXPECTED_PROTOCOL_HASH = (
    "9923c1b60d79ac9cbc5c0156e31d7e9b29719b856f8de003cc71e0bb09337ccf"
)
DEVELOPMENT_SNAPSHOT_ID = UUID("154c3547-57fc-4b3e-a0a4-6ef49db2b109")
VALIDATION_SNAPSHOT_ID = UUID("09d04311-f0a6-46aa-8207-3af975cd3e1f")
STRATEGY_VERSION_ID = UUID("104d10ad-7c67-412d-bec1-e5970ac33c5e")
BENCHMARK_VERSION_ID = UUID("491fb4ce-fa52-4018-964d-43b77c5b13de")
EXPECTED_SPEC_HASH = (
    "ce2107cdeb37336a3ee35786e5aa5a03fb55acc8b7f64301bc12a952007d3327"
)
EXPECTED_CODE_HASH = (
    "ba29aeebb51723ee9f2a5c18b9a151f2ed95b819bb22d8824799f3cc09a3a2fb"
)
INSTRUMENTS = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))
CANDIDATES = (1, 2, 3)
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


def _load_authority() -> tuple[Any, dict[str, Any], dict[str, Any]]:
    protocol = HypothesisDevelopmentProtocolStore(M1_18_ROOT).load()
    qualification = json.loads((M1_17_ROOT / "qualification.json").read_text())
    binding = json.loads((M1_17_ROOT / "binding.json").read_text())
    if (
        protocol.protocol_hash != EXPECTED_PROTOCOL_HASH
        or protocol.hypothesis_hash != SIGNAL_PERSISTENCE_HYPOTHESIS_HASH
        or protocol.foundation_hash != M1_17_FOUNDATION_HASH
        or protocol.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
        or protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or protocol.validation_state != "VALIDATION_RESERVED_UNOPENED"
        or binding.get("binding_hash") != M1_17_FOUNDATION_HASH
        or qualification.get("development_snapshot", {}).get("snapshot_id")
        != str(DEVELOPMENT_SNAPSHOT_ID)
        or qualification.get("development_snapshot", {}).get("snapshot_hash")
        != DEVELOPMENT_SNAPSHOT_HASH
        or qualification.get("validation_snapshot", {}).get("snapshot_id")
        != str(VALIDATION_SNAPSHOT_ID)
        or qualification.get("validation_snapshot", {}).get("snapshot_hash")
        != VALIDATION_SNAPSHOT_HASH
    ):
        raise RuntimeError("M1-19 frozen authority identity mismatch.")
    ValidationAccessGuard.require_development_access(
        snapshot_hash=protocol.development_snapshot_hash,
        range_=protocol.development_range,
    )
    return protocol, qualification, binding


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
    from quantos.backtest import compute_execution_cost_hash

    if compute_execution_cost_hash(costs) != EXECUTION_COST_HASH:
        raise RuntimeError("M1-19 frozen execution-cost identity mismatch.")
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
        raise RuntimeError("M1-19 mechanism turnover is unavailable.")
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
    symbol: str,
    exchange: str,
    candidate: int,
    parameter_hash: str,
) -> tuple[Any, StrategyRunFacts]:
    governed = await service.execute_strategy_version(
        strategy_version_id=STRATEGY_VERSION_ID,
        dataset_snapshot_id=DEVELOPMENT_SNAPSHOT_ID,
        config=_config(symbol, exchange),
        parameter_overrides={"confirmation_bars": candidate},
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A formal Development strategy run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful Development run has no result hash.")
    facts = StrategyRunFacts(
        instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
        exchange=cast(Literal["ARCX", "XNAS"], exchange),
        candidate=cast(Literal[1, 2, 3], candidate),
        candidate_parameter_hash=parameter_hash,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        mechanism=_mechanism(execution, metrics),
        economic=_economic(execution, metrics),
    )
    return governed, facts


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
    facts = BenchmarkRunFacts(
        instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
        exchange=cast(Literal["ARCX", "XNAS"], exchange),
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        economic=_economic(execution, metrics),
    )
    return governed, facts


async def execute_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    protocol, _, _ = _load_authority()
    count_2027 = _year_2027_metadata_count()
    if count_2027 != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    artifact_store = SignalPersistenceDevelopmentEvaluationStore(M1_19_ROOT)
    if artifact_store.path.exists():
        raise RuntimeError("M1-19 Development evaluation already exists.")
    snapshot_count_before = len(
        tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json"))
    )
    historical_before = {
        path.relative_to(RESEARCH_ROOT).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in RESEARCH_ROOT.rglob("*.json")
        if not path.is_relative_to(M1_19_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }
    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    development_snapshot = snapshot_store.require_valid(DEVELOPMENT_SNAPSHOT_ID)
    if development_snapshot.snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH:
        raise RuntimeError("Frozen Development Snapshot changed.")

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
        if version is None or benchmark_version is None:
            raise RuntimeError("Frozen governed StrategyVersion is absent.")
        if (
            version.status is not StrategyStatus.TESTING
            or version.spec_hash != EXPECTED_SPEC_HASH
            or version.code_hash != EXPECTED_CODE_HASH
            or benchmark_version.status is not StrategyStatus.TESTING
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
            artifacts=BacktestArtifactStore(BACKTEST_ROOT),
            unit_of_work=SQLAlchemyBacktestPersistenceUnitOfWork(
                resources.session_factory
            ),
        )
        parameter_hashes = {
            item.confirmation_bars: item.parameter_hash for item in protocol.candidates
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
            raise RuntimeError("M1-19 deterministic replay differs.")
        by_key = {
            (item.instrument, item.candidate): item
            for item in formal_strategy_facts
        }
        comparisons = cast(
            tuple[CandidateComparison, ...],
            tuple(
                compare_candidate(
                    by_key[(symbol, 1)], by_key[(symbol, candidate)]
                )
                for candidate in (2, 3)
                for symbol, _ in INSTRUMENTS
            ),
        )
        decisions = cast(
            tuple[CandidateSelection, CandidateSelection],
            (
                summarize_candidate(2, comparisons),
                summarize_candidate(3, comparisons),
            ),
        )
        selected = select_candidate(decisions)
        reason = (
            "candidate 2 satisfied the multi-instrument mechanism criterion; "
            "the pre-registered smaller-change preference applies"
            if selected == 2
            else (
                "only candidate 3 satisfied the multi-instrument mechanism criterion"
                if selected == 3
                else (
                    "neither candidate satisfied the multi-instrument "
                    "mechanism criterion"
                )
            )
        )
        source_hashes = {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in (
                ROOT / "quantos/strategy/research/signal_persistence.py",
                ROOT / "quantos/backtest/service.py",
                ROOT / "quantos/backtest/data_feed.py",
                ROOT / "quantos/research/signal_persistence_development_models.py",
            )
        }
        evaluation = finalize_evaluation(
            {
                "protocol_hash": protocol.protocol_hash,
                "hypothesis_hash": protocol.hypothesis_hash,
                "foundation_binding_hash": protocol.foundation_hash,
                "development_snapshot_hash": development_snapshot.snapshot_hash,
                "strategy_version_id": version.strategy_version_id,
                "candidate_parameter_hashes": tuple(
                    parameter_hashes[item] for item in CANDIDATES
                ),
                "universe": ("SPY", "QQQ", "IWM"),
                "formal_strategy_runs": formal_strategy_facts,
                "formal_benchmark_runs": formal_benchmark_facts,
                "replay_strategy_runs": replay_strategy_facts,
                "replay_benchmark_runs": replay_benchmark_facts,
                "comparisons": comparisons,
                "candidate_decisions": decisions,
                "selected_candidate": selected,
                "selection_reason": reason,
                "development_state": (
                    "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT"
                ),
                "validation_state": "VALIDATION_RESERVED_UNOPENED",
                "validation_strategy_runs": 0,
                "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
                "year_2027_metadata_count": 0,
                "provider_calls": 0,
                "code_provenance": (
                    f"base_git:{EXPECTED_HEAD};sources:"
                    + json.dumps(source_hashes, sort_keys=True, separators=(",", ":"))
                ),
            }
        )
        all_runs = (
            formal_strategy
            + formal_benchmarks
            + replay_strategy
            + replay_benchmarks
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
            raise RuntimeError("M1-19 evaluation disk reload differs.")
        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        expected_research_delta = (24, 24, 48)
        research_delta = tuple(
            after - before
            for before, after in zip(research_before, research_after, strict=True)
        )
        if (
            production_after != production_before
            or research_delta != expected_research_delta
            or governance_after != governance_before
            or any(len(item.artifact_ids) != 2 for item in persisted)
        ):
            raise RuntimeError("M1-19 persistence deltas are invalid.")
        version_after = await versions.get_by_id(STRATEGY_VERSION_ID)
        if version_after is None or version_after.status is not StrategyStatus.TESTING:
            raise RuntimeError("Strategy governance status changed during M1-19.")
    finally:
        await resources.engine.dispose()

    snapshot_count_after = len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))
    historical_after = {
        path.relative_to(RESEARCH_ROOT).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in RESEARCH_ROOT.rglob("*.json")
        if not path.is_relative_to(M1_19_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }
    if historical_before != historical_after:
        raise RuntimeError("Historical authority artifacts changed during M1-19.")
    if snapshot_count_after != snapshot_count_before:
        raise RuntimeError("M1-19 created a prohibited Dataset Snapshot.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 final metadata gate failed.")
    return {
        "status": "succeeded",
        "evaluation": artifact_store.load().model_dump(mode="json"),
        "formal_strategy_runs": 9,
        "formal_benchmark_runs": 3,
        "replay_strategy_runs": 9,
        "replay_benchmark_runs": 3,
        "backtest_delta": {"formal": 12, "replay": 12, "total": 24},
        "metrics_delta": {"formal": 12, "replay": 12, "total": 24},
        "artifact_metadata_delta": 48,
        "production_delta": [0 for _ in PRODUCTION_MODELS],
        "governance_delta": [0 for _ in GOVERNANCE_MODELS],
        "snapshot_delta": 0,
        "provider_calls": 0,
        "validation_strategy_runs": 0,
        "year_2027_metadata_count": 0,
    }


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
