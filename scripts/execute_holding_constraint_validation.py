"""Execute one sealed M1-27 Holding Constraint Validation and exact replay."""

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
    EconomicMetrics,
    MechanismMetrics,
)
from quantos.research.holding_constraint_readiness_artifacts import (
    HypothesisClosureReadinessStore,
)
from quantos.research.holding_constraint_validation_artifacts import (
    HoldingConstraintValidationProtocolStore,
)
from quantos.research.holding_constraint_validation_execution_artifacts import (
    HoldingConstraintValidationExecutionStore,
)
from quantos.research.holding_constraint_validation_execution_models import (
    HoldingConstraintValidationEvaluation,
    HoldingValidationBenchmarkRunFacts,
    HoldingValidationEvaluationAttempt,
    HoldingValidationObservationRecord,
    HoldingValidationStrategyRunFacts,
    compare_holding_validation_runs,
    finalize_holding_validation_evaluation,
    finalize_holding_validation_replay,
)
from quantos.research.holding_constraint_validation_models import (
    BENCHMARK_CODE_HASH,
    BENCHMARK_SPEC_HASH,
    BENCHMARK_VERSION_ID,
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    EXECUTION_COST_HASH,
    FROZEN_VALIDATION_PROTOCOL_HASH,
    FROZEN_VALIDATION_SEAL_HASH,
    HYPOTHESIS_1_CLOSURE_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    READINESS_HASH,
    SELECTED_PARAMETER_HASH,
    SPY_CANONICAL_V2_HASH,
    STRATEGY_CODE_HASH,
    STRATEGY_GIT_COMMIT,
    STRATEGY_SPEC_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_UNIVERSE,
    HoldingConstraintValidationAccessGuard,
    HoldingConstraintValidationExecutionAuthorization,
    HoldingConstraintValidationProtocol,
    HoldingConstraintValidationSeal,
    ValidationInstrument,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.strategy.research import register_research_strategies
from quantos.strategy.research.holding_constraint import HoldingConstraintParameters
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
M1_23_ROOT = RESEARCH_ROOT / "m1-23"
M1_24_ROOT = RESEARCH_ROOT / "m1-24"
M1_25_ROOT = RESEARCH_ROOT / "m1-25"
M1_26_ROOT = RESEARCH_ROOT / "m1-26"
M1_27_ROOT = RESEARCH_ROOT / "m1-27"
M1_27_BASE_COMMIT = "40ce20419d3a330ecdaf780c61e4b055698f5ba7"
VALIDATION_SNAPSHOT_ID = UUID("09d04311-f0a6-46aa-8207-3af975cd3e1f")
INSTRUMENTS = VALIDATION_UNIVERSE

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
        values: list[int] = []
        for model in models:
            count = await session.scalar(select(func.count()).select_from(model))
            values.append(int(count or 0))
        return tuple(values)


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
        if not path.is_relative_to(M1_27_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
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


def _load_authority() -> tuple[
    HoldingConstraintValidationProtocol, HoldingConstraintValidationSeal
]:
    closure_store = HypothesisClosureReadinessStore(M1_23_ROOT)
    closure = closure_store.load_closure()
    readiness = closure_store.load_readiness()
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    development_protocol = HoldingConstraintDevelopmentProtocolStore(
        M1_24_ROOT
    ).load()
    development_evaluation = HoldingConstraintDevelopmentEvaluationStore(
        M1_25_ROOT
    ).load()
    validation_store = HoldingConstraintValidationProtocolStore(M1_26_ROOT)
    protocol = validation_store.load_protocol()
    seal = validation_store.load_seal()
    qualification = json.loads((M1_17_ROOT / "qualification.json").read_text())
    action_versions = qualification.get("validation_revision_binding", {}).get(
        "action_versions", []
    )
    action_hashes = {
        item.get("canonical_hash")
        for item in action_versions
        if isinstance(item, dict)
    }
    if (
        closure.closure_hash != HYPOTHESIS_1_CLOSURE_HASH
        or readiness.readiness_hash != READINESS_HASH
        or readiness.hypothesis_hash != HYPOTHESIS_HASH
        or ledger.ledger_hash != LEDGER_HASH
        or development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or development_evaluation.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or protocol.protocol_hash != FROZEN_VALIDATION_PROTOCOL_HASH
        or seal.seal_hash != FROZEN_VALIDATION_SEAL_HASH
        or protocol.hypothesis_hash != HYPOTHESIS_HASH
        or protocol.readiness_hash != READINESS_HASH
        or protocol.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or protocol.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or protocol.validation_state != "NOT_EXECUTED_FOR_HOLDING_CONSTRAINT"
        or seal.protocol_state != "VALIDATION_PROTOCOL_SEALED_UNOPENED"
        or seal.first_validation_strategy_bar_consumed
        or protocol.selected_candidate.minimum_holding_bars != 2
        or protocol.selected_candidate.parameter_hash != SELECTED_PARAMETER_HASH
        or protocol.comparator.minimum_holding_bars != 0
        or protocol.comparator.parameter_hash != COMPARATOR_PARAMETER_HASH
        or protocol.candidate_3.parameter_hash != CANDIDATE_3_PARAMETER_HASH
        or protocol.candidate_3.role != "NOT_AUTHORIZED_FOR_VALIDATION"
        or protocol.universe != VALIDATION_UNIVERSE
        or protocol.spy_revision_binding_hash != SPY_CANONICAL_V2_HASH
        or SPY_CANONICAL_V2_HASH not in action_hashes
        or qualification.get("validation_snapshot", {}).get("snapshot_id")
        != str(VALIDATION_SNAPSHOT_ID)
        or qualification.get("validation_snapshot", {}).get("snapshot_hash")
        != VALIDATION_SNAPSHOT_HASH
    ):
        raise RuntimeError("M1-27 frozen authority identity mismatch.")
    return protocol, seal


def _costs() -> ExecutionCostConfig:
    value = ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal("0.001"),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal("5"),
        ),
    )
    if compute_execution_cost_hash(value) != EXECUTION_COST_HASH:
        raise RuntimeError("M1-27 frozen execution-cost identity mismatch.")
    return value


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


async def _raw_regimes(
    snapshot: DatasetSnapshot, instrument: ValidationInstrument
) -> tuple[dict[datetime, bool], int, int]:
    config = _config(instrument)
    prepared = await BacktestDataFeed(
        SnapshotDataProvider(snapshot.snapshot_id, DatasetSnapshotStore(DATA_ROOT))
    ).prepare(snapshot=snapshot, config=config)
    closes: list[Decimal] = []
    regimes: dict[datetime, bool] = {}
    for bar in (*prepared.warmup_bars, *prepared.bars):
        closes.append(bar.close)
        if bar.timestamp < config.start:
            continue
        if len(closes) < 5:
            raise RuntimeError("M1-27 Validation warmup is insufficient.")
        sma = sum(closes[-5:], Decimal("0")) / Decimal("5")
        regimes[bar.timestamp] = bar.close > sma
    if len(regimes) != len(prepared.bars):
        raise RuntimeError("M1-27 raw-regime series is incomplete.")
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
    minimum_holding_bars: int,
    regimes: Mapping[datetime, bool],
) -> int:
    observed_position = False
    post_entry_bars = 0
    suppressed = 0
    for point in execution.equity_points:
        raw_on = regimes.get(point.timestamp)
        if raw_on is None:
            raise RuntimeError("Raw regime is missing for a Validation Bar.")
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
        if not raw_on and post_entry_bars < minimum_holding_bars:
            suppressed += 1
    return suppressed


def _mechanism(
    execution: BacktestExecution,
    metrics: BacktestMetrics,
    minimum_holding_bars: int,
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
        raise RuntimeError("M1-27 mechanism turnover is unavailable.")
    suppressed = _suppressed_exit_count(
        execution, minimum_holding_bars, regimes
    )
    if minimum_holding_bars == 0 and suppressed != 0:
        raise RuntimeError("Comparator 0 unexpectedly suppressed an exit.")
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
    *,
    protocol: HoldingConstraintValidationProtocol,
    seal: HoldingConstraintValidationSeal,
    authorization: HoldingConstraintValidationExecutionAuthorization,
    instrument: ValidationInstrument,
    role: Literal[
        "SELECTED_VALIDATION_CANDIDATE", "FIXED_BASELINE_COMPARATOR"
    ],
    minimum_holding_bars: Literal[0, 2],
    parameter_hash: str,
    regimes: Mapping[datetime, bool],
) -> tuple[Any, HoldingValidationStrategyRunFacts]:
    HoldingConstraintValidationAccessGuard.require_access(
        protocol=protocol,
        seal=seal,
        authorization=authorization,
        snapshot_hash=VALIDATION_SNAPSHOT_HASH,
        strategy_version_id=STRATEGY_VERSION_ID,
        parameter_hash=parameter_hash,
        role=role,
        instrument=instrument,
        range_=protocol.validation_range,
        access_source="SNAPSHOT_ONLY",
    )
    governed = await service.execute_strategy_version(
        strategy_version_id=STRATEGY_VERSION_ID,
        dataset_snapshot_id=VALIDATION_SNAPSHOT_ID,
        config=_config(instrument),
        parameter_overrides={"minimum_holding_bars": minimum_holding_bars},
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A sealed Holding Validation strategy run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful Holding Validation run has no hash.")
    return governed, HoldingValidationStrategyRunFacts(
        instrument=instrument.symbol,
        exchange=instrument.exchange,
        role=role,
        minimum_holding_bars=minimum_holding_bars,
        parameter_hash=parameter_hash,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        mechanism=_mechanism(
            execution, metrics, minimum_holding_bars, regimes
        ),
        economic=_economic(execution, metrics),
    )


async def _benchmark_run(
    service: BacktestService,
    *,
    protocol: HoldingConstraintValidationProtocol,
    seal: HoldingConstraintValidationSeal,
    authorization: HoldingConstraintValidationExecutionAuthorization,
    instrument: ValidationInstrument,
) -> tuple[Any, HoldingValidationBenchmarkRunFacts]:
    HoldingConstraintValidationAccessGuard.require_benchmark_access(
        protocol=protocol,
        seal=seal,
        authorization=authorization,
        snapshot_hash=VALIDATION_SNAPSHOT_HASH,
        strategy_version_id=BENCHMARK_VERSION_ID,
        instrument=instrument,
        range_=protocol.validation_range,
        access_source="SNAPSHOT_ONLY",
    )
    governed = await service.execute_strategy_version(
        strategy_version_id=BENCHMARK_VERSION_ID,
        dataset_snapshot_id=VALIDATION_SNAPSHOT_ID,
        config=_config(instrument),
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A sealed Holding Validation benchmark run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful Validation benchmark has no hash.")
    return governed, HoldingValidationBenchmarkRunFacts(
        instrument=instrument.symbol,
        exchange=instrument.exchange,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        economic=_economic(execution, metrics),
    )


def _code_provenance() -> str:
    paths = (
        ROOT / "quantos/strategy/research/holding_constraint.py",
        ROOT / "quantos/backtest/service.py",
        ROOT / "quantos/backtest/data_feed.py",
        ROOT
        / "quantos/research/holding_constraint_validation_execution_models.py",
        ROOT / "scripts/execute_holding_constraint_validation.py",
    )
    hashes = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }
    return (
        f"base_git:{M1_27_BASE_COMMIT};sources:"
        + json.dumps(hashes, sort_keys=True, separators=(",", ":"))
    )


def _evaluation(
    *,
    protocol: HoldingConstraintValidationProtocol,
    seal: HoldingConstraintValidationSeal,
    authorization: HoldingConstraintValidationExecutionAuthorization,
    selected: tuple[HoldingValidationStrategyRunFacts, ...],
    comparator: tuple[HoldingValidationStrategyRunFacts, ...],
    benchmarks: tuple[HoldingValidationBenchmarkRunFacts, ...],
) -> HoldingConstraintValidationEvaluation:
    support = tuple(
        compare_holding_validation_runs(selected=left, comparator=right)
        for left, right in zip(selected, comparator, strict=True)
    )
    anomalies = any(item.anomaly != "NONE" for item in support)
    supported_count = sum(item.supported for item in support)
    final_decision = (
        "VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY"
        if anomalies
        else (
            "MECHANISM_CONFIRMED"
            if supported_count >= 2
            else "MECHANISM_NOT_CONFIRMED"
        )
    )
    return finalize_holding_validation_evaluation(
        {
            "hypothesis_hash": protocol.hypothesis_hash,
            "readiness_hash": protocol.readiness_hash,
            "development_protocol_hash": protocol.development_protocol_hash,
            "development_evaluation_hash": protocol.development_evaluation_hash,
            "validation_protocol_hash": protocol.protocol_hash,
            "validation_seal_hash": seal.seal_hash,
            "authorization_hash": authorization.authorization_hash,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "strategy_version_id": protocol.strategy_version_id,
            "selected_parameter_hash": protocol.selected_candidate.parameter_hash,
            "comparator_parameter_hash": protocol.comparator.parameter_hash,
            "candidate_3_parameter_hash": protocol.candidate_3.parameter_hash,
            "universe": protocol.universe,
            "evaluation_start": datetime(2018, 1, 1, tzinfo=UTC),
            "evaluation_end": datetime(2022, 1, 1, tzinfo=UTC),
            "formal_selected_runs": selected,
            "formal_comparator_runs": comparator,
            "formal_benchmark_runs": benchmarks,
            "instrument_support": support,
            "supported_count": supported_count,
            "implementation_anomaly_state": (
                "MECHANISM_IMPLEMENTATION_ANOMALY"
                if anomalies
                else "NO_IMPLEMENTATION_ANOMALY"
            ),
            "holding_gate_activation_state": (
                "OBSERVED_HOLDING_GATE_ACTIVATION"
                if any(item.mechanism.suppressed_exit_count > 0 for item in selected)
                else "NO_OBSERVED_HOLDING_GATE_ACTIVATION"
            ),
            "final_validation_decision": final_decision,
            "economic_evidence_state": "DESCRIPTIVE_ONLY",
            "cross_hypothesis_disclosure": (
                "2018-2021 market history was observed by Hypothesis 1.",
                "This is Holding Constraint hypothesis-specific Validation.",
                "It is not a globally unseen strict untouched holdout.",
            ),
            "candidate_3_formal_runs": 0,
            "candidate_3_replay_runs": 0,
            "candidate_3_untouched": True,
            "signal_persistence_runs": 0,
            "signal_persistence_untouched": True,
            "validation_observation_state": (
                "OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION"
            ),
            "logical_validation_observations": 1,
            "provider_calls": 0,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "code_provenance": _code_provenance(),
        }
    )


async def _matrix(
    service: BacktestService,
    *,
    protocol: HoldingConstraintValidationProtocol,
    seal: HoldingConstraintValidationSeal,
    authorization: HoldingConstraintValidationExecutionAuthorization,
    regimes: Mapping[str, Mapping[datetime, bool]],
) -> tuple[list[tuple[Any, object]], HoldingConstraintValidationEvaluation]:
    selected = [
        await _strategy_run(
            service,
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            instrument=instrument,
            role="SELECTED_VALIDATION_CANDIDATE",
            minimum_holding_bars=2,
            parameter_hash=SELECTED_PARAMETER_HASH,
            regimes=regimes[instrument.symbol],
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
            minimum_holding_bars=0,
            parameter_hash=COMPARATOR_PARAMETER_HASH,
            regimes=regimes[instrument.symbol],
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
    evaluation = _evaluation(
        protocol=protocol,
        seal=seal,
        authorization=authorization,
        selected=cast(
            tuple[HoldingValidationStrategyRunFacts, ...],
            tuple(item[1] for item in selected),
        ),
        comparator=cast(
            tuple[HoldingValidationStrategyRunFacts, ...],
            tuple(item[1] for item in comparator),
        ),
        benchmarks=cast(
            tuple[HoldingValidationBenchmarkRunFacts, ...],
            tuple(item[1] for item in benchmarks),
        ),
    )
    return [*selected, *comparator, *benchmarks], evaluation


async def execute_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    store = HoldingConstraintValidationExecutionStore(M1_27_ROOT)
    if not store.is_empty():
        raise RuntimeError(
            "M1-27 already has execution state; automatic re-execution is prohibited."
        )
    protocol, seal = _load_authority()
    if set(HoldingConstraintParameters.model_fields) != {
        "sma_period",
        "target_percent",
        "minimum_holding_bars",
    }:
        raise RuntimeError("Holding runtime parameter surface contains leakage.")
    _costs()
    year_2027_before = _year_2027_metadata_count()
    if year_2027_before != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")

    historical_before = _historical_hashes()
    data_before = _data_metadata()
    snapshots_before = _snapshot_count()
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
            or version.spec_hash != STRATEGY_SPEC_HASH
            or version.code_hash != STRATEGY_CODE_HASH
            or version.git_commit != STRATEGY_GIT_COMMIT
            or specification.runtime.runtime_id != HOLDING_CONSTRAINT_CODE
            or specification.runtime.runtime_version != HOLDING_CONSTRAINT_VERSION
            or benchmark_version.status is not StrategyStatus.TESTING
            or benchmark_version.spec_hash != BENCHMARK_SPEC_HASH
            or benchmark_version.code_hash != BENCHMARK_CODE_HASH
            or benchmark_specification.runtime.runtime_id
            != FULLY_INVESTED_BUY_AND_HOLD_CODE
        ):
            raise RuntimeError("Frozen M1-27 StrategyVersion authority changed.")

        authorization = HoldingConstraintValidationExecutionAuthorization.create(
            protocol,
            seal,
            created_at=datetime.now(UTC),
            code_provenance=(
                f"base_git:{M1_27_BASE_COMMIT};purpose:sealed-holding-validation"
            ),
        )
        store.write_authorization(authorization)
        if store.load_authorization() != authorization:
            raise RuntimeError("M1-27 authorization disk reload differs.")

        for instrument in INSTRUMENTS:
            for parameter_hash, role in (
                (SELECTED_PARAMETER_HASH, "SELECTED_VALIDATION_CANDIDATE"),
                (COMPARATOR_PARAMETER_HASH, "FIXED_BASELINE_COMPARATOR"),
            ):
                HoldingConstraintValidationAccessGuard.require_access(
                    protocol=protocol,
                    seal=seal,
                    authorization=authorization,
                    snapshot_hash=VALIDATION_SNAPSHOT_HASH,
                    strategy_version_id=STRATEGY_VERSION_ID,
                    parameter_hash=parameter_hash,
                    role=role,
                    instrument=instrument,
                    range_=protocol.validation_range,
                    access_source="SNAPSHOT_ONLY",
                )
            HoldingConstraintValidationAccessGuard.require_benchmark_access(
                protocol=protocol,
                seal=seal,
                authorization=authorization,
                snapshot_hash=VALIDATION_SNAPSHOT_HASH,
                strategy_version_id=BENCHMARK_VERSION_ID,
                instrument=instrument,
                range_=protocol.validation_range,
                access_source="SNAPSHOT_ONLY",
            )

        snapshot = snapshot_store.require_valid(VALIDATION_SNAPSHOT_ID)
        if snapshot.snapshot_hash != authorization.validation_snapshot_hash:
            raise RuntimeError("Authorized Validation Snapshot integrity differs.")
        attempt = HoldingValidationEvaluationAttempt(
            started_at=datetime.now(UTC),
            authorization_hash=authorization.authorization_hash,
            validation_protocol_hash=protocol.protocol_hash,
            validation_seal_hash=seal.seal_hash,
            validation_snapshot_hash=snapshot.snapshot_hash,
            state="HOLDING_CONSTRAINT_VALIDATION_EVALUATION_ATTEMPTED",
            fail_closed_observation_rule=(
                "must never revert to unopened after possible first Bar consumption"
            ),
        )
        store.write_attempt(attempt)
        if store.load_attempt() != attempt:
            raise RuntimeError("M1-27 attempt disk reload differs.")

        regimes: dict[str, dict[datetime, bool]] = {}
        data_load: dict[str, dict[str, int]] = {}
        for instrument in INSTRUMENTS:
            series, warmup_count, evaluation_count = await _raw_regimes(
                snapshot, instrument
            )
            regimes[instrument.symbol] = series
            data_load[instrument.symbol] = {
                "warmup_bars": warmup_count,
                "evaluation_bars": evaluation_count,
            }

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

        formal_runs, evaluation = await _matrix(
            service,
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            regimes=regimes,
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
            raise RuntimeError("M1-27 evaluation disk reload differs.")
        observation = HoldingValidationObservationRecord.create(
            evaluation, observed_at=datetime.now(UTC)
        )
        store.write_observation(observation)
        if store.load_observation() != observation or store.observation_count() != 1:
            raise RuntimeError("M1-27 logical observation is inconsistent.")

        replay_runs, replayed = await _matrix(
            service,
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            regimes=regimes,
        )
        if replayed != evaluation:
            raise RuntimeError("M1-27 deterministic replay facts differ.")
        replay_persisted = [
            await result_service.persist(
                execution=governed.execution,
                run_input=governed.run_input,
                strategy_version=governed.strategy_version,
            )
            for governed, _ in replay_runs
        ]
        replay = finalize_holding_validation_replay(
            {
                "formal_evaluation_hash": evaluation.evaluation_hash,
                "replayed_evaluation_hash": replayed.evaluation_hash,
                "replay_selected_runs": replayed.formal_selected_runs,
                "replay_comparator_runs": replayed.formal_comparator_runs,
                "replay_benchmark_runs": replayed.formal_benchmark_runs,
                "instrument_support": replayed.instrument_support,
                "implementation_anomaly_state": (
                    replayed.implementation_anomaly_state
                ),
                "final_validation_decision": replayed.final_validation_decision,
                "logical_observation_delta": 0,
                "candidate_3_runs": 0,
                "signal_persistence_runs": 0,
            }
        )
        store.write_replay(replay)
        if store.load_replay() != replay:
            raise RuntimeError("M1-27 replay disk reload differs.")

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
            raise RuntimeError("M1-27 persistence deltas are invalid.")
        version_after = await versions.get_by_id(STRATEGY_VERSION_ID)
        if version_after is None or version_after.status is not StrategyStatus.TESTING:
            raise RuntimeError("Holding governance status changed during M1-27.")
    finally:
        await resources.engine.dispose()

    if _historical_hashes() != historical_before:
        raise RuntimeError("Historical authority artifacts changed during M1-27.")
    if _data_metadata() != data_before:
        raise RuntimeError("Market or reference data changed during M1-27.")
    if _snapshot_count() != snapshots_before:
        raise RuntimeError("M1-27 created a prohibited Snapshot.")
    count_2027_after = _year_2027_metadata_count()
    if count_2027_after != 0:
        raise RuntimeError("2027 final metadata gate failed.")

    final = store.load_evaluation()
    return {
        "status": "succeeded",
        "data_load": data_load,
        "authorization_hash": store.load_authorization().authorization_hash,
        "evaluation_hash": final.evaluation_hash,
        "replay_hash": store.load_replay().replay_hash,
        "validation_state": final.validation_observation_state,
        "logical_observations": store.observation_count(),
        "final_validation_decision": final.final_validation_decision,
        "supported_count": final.supported_count,
        "implementation_anomaly_state": final.implementation_anomaly_state,
        "holding_gate_activation_state": final.holding_gate_activation_state,
        "formal_runs": {"selected": 3, "comparator": 3, "benchmark": 3},
        "replay_runs": {"selected": 3, "comparator": 3, "benchmark": 3},
        "candidate_3_runs": 0,
        "signal_persistence_runs": 0,
        "backtest_delta": {"formal": 9, "replay": 9, "total": 18},
        "metrics_delta": {"formal": 9, "replay": 9, "total": 18},
        "artifact_metadata_delta": 36,
        "production_delta": [0 for _ in PRODUCTION_MODELS],
        "governance_delta": [0 for _ in GOVERNANCE_MODELS],
        "snapshot_delta": 0,
        "data_mutation": 0,
        "provider_calls": 0,
        "year_2027_metadata_count": count_2027_after,
        "evaluation": final.model_dump(mode="json"),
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
