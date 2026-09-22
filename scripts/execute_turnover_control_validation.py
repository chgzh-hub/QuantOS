"""Execute the single sealed M1-38 Turnover Control Validation observation."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, localcontext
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
from quantos.data.snapshot.hashing import canonical_json_bytes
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
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    HypothesisStatus,
    ResearchMechanism,
)
from quantos.research.turnover_control_development_artifacts import (
    TurnoverControlDevelopmentProtocolStore,
)
from quantos.research.turnover_control_development_evaluation_artifacts import (
    TurnoverControlDevelopmentEvaluationStore,
)
from quantos.research.turnover_control_development_protocol import (
    TurnoverEconomicMetrics,
    TurnoverMechanismMetrics,
)
from quantos.research.turnover_control_semantic_artifacts import (
    TurnoverControlSemanticArtifactStore,
)
from quantos.research.turnover_control_validation_artifacts import (
    TurnoverControlValidationProtocolStore,
)
from quantos.research.turnover_control_validation_execution_artifacts import (
    TurnoverControlValidationExecutionStore,
)
from quantos.research.turnover_control_validation_execution_models import (
    TurnoverControlValidationAccessGuard,
    TurnoverControlValidationAuthorization,
    TurnoverControlValidationAuthorizationConsumption,
    TurnoverControlValidationEvaluation,
    TurnoverControlValidationObservation,
    TurnoverValidationBenchmarkRunFacts,
    TurnoverValidationInstrumentDecision,
    TurnoverValidationStrategyRunFacts,
    TurnoverValidationZeroBandIdentity,
    finalize_evaluation,
    finalize_replay,
    result_delta,
    sequence_hash,
    validation_outcome,
)
from quantos.research.turnover_control_validation_models import (
    BENCHMARK_CODE_HASH,
    BENCHMARK_SPEC_HASH,
    BENCHMARK_VERSION_ID,
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    EXECUTION_COST_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    NONSELECTED_PARAMETER_HASH,
    READINESS_AMENDMENT_HASH,
    SELECTED_PARAMETER_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    STRATEGY_CODE_HASH,
    STRATEGY_GIT_COMMIT,
    STRATEGY_SPEC_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_UNIVERSE,
    TurnoverControlValidationProtocol,
    TurnoverControlValidationSeal,
    ValidationInstrument,
    ValidationStrategyRunLock,
)
from quantos.strategy.research import register_research_strategies
from quantos.strategy.research.registry import FULLY_INVESTED_BUY_AND_HOLD_CODE
from quantos.strategy.research.turnover_control import (
    TurnoverControlParameters,
    TurnoverControlTrendFilterResearch,
)
from quantos.strategy.research.turnover_control_specification import (
    TURNOVER_CONTROL_CODE,
    TURNOVER_CONTROL_VERSION,
)
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_34_ROOT = RESEARCH_ROOT / "m1-34"
M1_35_ROOT = RESEARCH_ROOT / "m1-35"
M1_36_ROOT = RESEARCH_ROOT / "m1-36"
M1_37_ROOT = RESEARCH_ROOT / "m1-37"
M1_38_ROOT = RESEARCH_ROOT / "m1-38"
INITIAL_HEAD = "cd8eda880ea8cadf4c8e3803f98631a5880cac7e"
VALIDATION_PROTOCOL_HASH = (
    "0b96383df8ee4e613d059ef3daa7a6f1c6757d27b3b19c48cf923f14a58e01c4"
)
VALIDATION_SEAL_HASH = (
    "6727545dcedc57e8a1f5962547e219f692707b4d194a3fdade800fecf3232bb8"
)
VALIDATION_SNAPSHOT_ID = UUID("09d04311-f0a6-46aa-8207-3af975cd3e1f")
Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
Regime = Literal["ON", "OFF"]
Candidate = Literal[0, 25]
CANDIDATES: tuple[Literal[0], Literal[25]] = (0, 25)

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


@dataclass(frozen=True, slots=True)
class RegimeStream:
    warmup_bar_count: int
    evaluation_bar_count: int
    equality_bar_count: int
    timestamps: tuple[datetime, ...]
    baseline_states: tuple[Regime, ...]
    candidate_states: Mapping[Candidate, tuple[Regime, ...]]


async def _counts(session_factory: Any, models: Sequence[type[Any]]) -> tuple[int, ...]:
    async with session_factory() as session:
        values: list[int] = []
        for model in models:
            count = await session.scalar(select(func.count()).select_from(model))
            values.append(int(count or 0))
        return tuple(values)


def _current_git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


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
        if not path.is_relative_to(M1_38_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _core_data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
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
    TurnoverControlValidationProtocol, TurnoverControlValidationSeal
]:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    semantic_store = TurnoverControlSemanticArtifactStore(M1_34_ROOT)
    specification = semantic_store.load_specification()
    amendment = semantic_store.load_amendment()
    development_protocol = TurnoverControlDevelopmentProtocolStore(M1_35_ROOT).load()
    development_evaluation = TurnoverControlDevelopmentEvaluationStore(
        M1_36_ROOT
    ).load_evaluation()
    validation_store = TurnoverControlValidationProtocolStore(M1_37_ROOT)
    protocol = validation_store.load_protocol()
    seal = validation_store.load_seal(protocol)
    hypothesis = ledger.hypotheses[3]
    development_claims = {
        item.candidate: item
        for item in development_evaluation.candidate_claim_decisions
    }
    if (
        ledger.ledger_hash != LEDGER_HASH
        or hypothesis.mechanism is not ResearchMechanism.TURNOVER_CONTROL
        or hypothesis.hypothesis_hash != HYPOTHESIS_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or specification.specification_hash != SEMANTIC_SPECIFICATION_HASH
        or amendment.amendment_hash != READINESS_AMENDMENT_HASH
        or development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or development_evaluation.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or development_evaluation.selected_candidate != 25
        or development_claims[25].supported_instrument_count != 3
        or development_claims[50].supported_instrument_count != 3
        or protocol.protocol_hash != VALIDATION_PROTOCOL_HASH
        or seal.seal_hash != VALIDATION_SEAL_HASH
        or seal.protocol_state != "VALIDATION_PROTOCOL_SEALED_UNOPENED"
        or seal.authorization_state != "NOT_ISSUED"
        or seal.first_validation_performance_bar_consumed
        or protocol.validation_performance_access != 0
        or protocol.validation_observation_count != 0
        or protocol.validation_candidate_set != (0, 25)
        or protocol.nonselected_candidate.validation_status
        != "NOT_AUTHORIZED_FOR_VALIDATION"
    ):
        raise RuntimeError("M1-38 frozen authority identity mismatch.")
    return protocol, seal


def _costs() -> ExecutionCostConfig:
    value = ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL, rate=Decimal("0.001")
        ),
        slippage=SlippageSpec(model_type=SlippageModelType.BPS, bps=Decimal("5")),
    )
    if compute_execution_cost_hash(value) != EXECUTION_COST_HASH:
        raise RuntimeError("M1-38 execution-cost identity mismatch.")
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
        corporate_action_accounting=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
        instrument_scope=BacktestInstrumentScope(
            symbol=instrument.symbol, exchange=instrument.exchange
        ),
        seed=0,
        execution_costs=_costs(),
    )


def _code_provenance_hash() -> str:
    paths = (
        ROOT / "quantos/strategy/research/turnover_control.py",
        ROOT / "quantos/backtest/service.py",
        ROOT / "quantos/backtest/data_feed.py",
        ROOT / "quantos/backtest/engine.py",
        ROOT / "quantos/backtest/execution.py",
        ROOT / "quantos/backtest/portfolio.py",
        ROOT / "quantos/backtest/sizing.py",
        ROOT / "quantos/backtest/costs.py",
        ROOT / "quantos/backtest/corporate_actions.py",
        ROOT / "quantos/backtest/analytics.py",
        ROOT / "quantos/research/turnover_control_validation_models.py",
        ROOT / "quantos/research/turnover_control_validation_execution_models.py",
        ROOT / "quantos/research/turnover_control_validation_execution_artifacts.py",
        ROOT / "scripts/execute_turnover_control_validation.py",
    )
    payload = {
        "protocol_hash": VALIDATION_PROTOCOL_HASH,
        "seal_hash": VALIDATION_SEAL_HASH,
        "cost_hash": EXECUTION_COST_HASH,
        "sources": {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in paths
        },
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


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
) -> TurnoverEconomicMetrics:
    if metrics.annualized_volatility is None:
        raise RuntimeError("M1-38 annualized volatility is unavailable.")
    return TurnoverEconomicMetrics(
        total_return=metrics.total_return,
        cagr=metrics.annualized_return,
        max_drawdown=metrics.max_drawdown,
        annualized_volatility=metrics.annualized_volatility,
        sharpe_ratio=metrics.sharpe_ratio,
        dividend_income=execution.result.dividend_income,
        ending_equity=execution.result.ending_equity,
    )


async def _regime_stream(
    snapshot: DatasetSnapshot, instrument: ValidationInstrument
) -> RegimeStream:
    prepared = await BacktestDataFeed(
        SnapshotDataProvider(snapshot.snapshot_id, DatasetSnapshotStore(DATA_ROOT))
    ).prepare(snapshot=snapshot, config=_config(instrument))
    closes = [bar.close for bar in prepared.warmup_bars]
    runtimes = {
        candidate: TurnoverControlTrendFilterResearch(
            TurnoverControlParameters(
                sma_period=5, turnover_hysteresis_band_bps=candidate
            )
        )
        for candidate in CANDIDATES
    }
    previous: dict[Candidate, Regime] = {candidate: "OFF" for candidate in CANDIDATES}
    baseline_states: list[Regime] = []
    candidate_states: dict[Candidate, list[Regime]] = {
        candidate: [] for candidate in CANDIDATES
    }
    timestamps: list[datetime] = []
    equality_count = 0
    for bar in prepared.bars:
        closes.append(bar.close)
        if len(closes) < 5:
            raise RuntimeError("M1-38 Validation warmup is insufficient.")
        with localcontext() as context:
            context.prec = 50
            sma5 = sum(closes[-5:], Decimal("0")) / Decimal("5")
        baseline: Regime = "ON" if bar.close > sma5 else "OFF"
        baseline_states.append(baseline)
        timestamps.append(bar.timestamp)
        equality_count += int(bar.close == sma5)
        for candidate in CANDIDATES:
            current = runtimes[candidate].next_regime(
                previous_regime=previous[candidate], close=bar.close, visible_sma5=sma5
            )
            candidate_states[candidate].append(current)
            previous[candidate] = current
    if not prepared.bars or tuple(candidate_states[0]) != tuple(baseline_states):
        raise RuntimeError("VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY")
    return RegimeStream(
        warmup_bar_count=len(prepared.warmup_bars),
        evaluation_bar_count=len(prepared.bars),
        equality_bar_count=equality_count,
        timestamps=tuple(timestamps),
        baseline_states=tuple(baseline_states),
        candidate_states={
            candidate: tuple(states) for candidate, states in candidate_states.items()
        },
    )


def _transition_counts(states: Sequence[Regime]) -> tuple[int, int, int]:
    previous: Regime = "OFF"
    off_to_on = on_to_off = 0
    for current in states:
        if current != previous:
            if previous == "OFF":
                off_to_on += 1
            else:
                on_to_off += 1
        previous = current
    return off_to_on + on_to_off, off_to_on, on_to_off


def _mechanism(
    execution: BacktestExecution,
    metrics: BacktestMetrics,
    candidate: Candidate,
    stream: RegimeStream,
) -> TurnoverMechanismMetrics:
    states = stream.candidate_states[candidate]
    points = execution.equity_points
    if (
        not points
        or len(points) != len(states)
        or tuple(point.timestamp for point in points) != stream.timestamps
    ):
        raise RuntimeError("M1-38 mechanism series is incomplete.")
    raw, off_to_on, on_to_off = _transition_counts(states)
    if len(execution.signals) != raw or len(execution.order_intents) != raw:
        raise RuntimeError("VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY")
    index = {point.timestamp: position for position, point in enumerate(points)}
    entry: int | None = None
    holding: list[int] = []
    for record in execution.trades:
        position = index[record.trade.timestamp]
        if record.trade.side is Side.BUY and entry is None:
            entry = position
        elif record.trade.side is Side.SELL and entry is not None:
            holding.append(position - entry)
            entry = None
    average_holding = (
        Decimal("0") if not holding else Decimal(sum(holding)) / Decimal(len(holding))
    )
    time_invested = Decimal(sum(point.market_value > 0 for point in points)) / Decimal(
        len(points)
    )
    average_deployed = sum(
        (
            Decimal("0") if point.equity == 0 else point.market_value / point.equity
            for point in points
        ),
        start=Decimal("0"),
    ) / Decimal(len(points))
    if metrics.turnover is None:
        raise RuntimeError("M1-38 turnover is unavailable.")
    return TurnoverMechanismMetrics(
        raw_regime_transition_count=raw,
        off_to_on_transition_count=off_to_on,
        on_to_off_transition_count=on_to_off,
        round_trip_count=len(holding),
        average_holding_duration=average_holding,
        time_invested=time_invested,
        average_capital_deployed=average_deployed,
        turnover=metrics.turnover,
        execution_cost=execution.result.total_execution_cost,
    )


async def _strategy_run(
    service: BacktestService,
    snapshot_id: UUID,
    lock: ValidationStrategyRunLock,
    stream: RegimeStream,
) -> tuple[Any, TurnoverValidationStrategyRunFacts]:
    governed = await service.execute_strategy_version(
        strategy_version_id=STRATEGY_VERSION_ID,
        dataset_snapshot_id=snapshot_id,
        config=_config(lock.instrument),
        parameter_overrides={
            "turnover_hysteresis_band_bps": lock.turnover_hysteresis_band_bps
        },
    )
    execution = governed.execution
    if (
        execution.result.status is not BacktestRunStatus.SUCCEEDED
        or execution.result.result_hash is None
    ):
        raise RuntimeError("A formal M1-38 strategy run failed.")
    metrics = _metrics(execution)
    return governed, TurnoverValidationStrategyRunFacts(
        instrument=lock.instrument.symbol,
        exchange=lock.instrument.exchange,
        role=lock.role,
        turnover_hysteresis_band_bps=lock.turnover_hysteresis_band_bps,
        parameter_hash=lock.parameter_hash,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=execution.result.result_hash,
        metrics_hash=metrics.metrics_hash,
        mechanism=_mechanism(
            execution, metrics, lock.turnover_hysteresis_band_bps, stream
        ),
        economic=_economic(execution, metrics),
    )


async def _benchmark_run(
    service: BacktestService, snapshot_id: UUID, instrument: ValidationInstrument
) -> tuple[Any, TurnoverValidationBenchmarkRunFacts]:
    governed = await service.execute_strategy_version(
        strategy_version_id=BENCHMARK_VERSION_ID,
        dataset_snapshot_id=snapshot_id,
        config=_config(instrument),
    )
    execution = governed.execution
    if (
        execution.result.status is not BacktestRunStatus.SUCCEEDED
        or execution.result.result_hash is None
    ):
        raise RuntimeError("A formal M1-38 benchmark run failed.")
    metrics = _metrics(execution)
    return governed, TurnoverValidationBenchmarkRunFacts(
        instrument=instrument.symbol,
        exchange=instrument.exchange,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=execution.result.result_hash,
        metrics_hash=metrics.metrics_hash,
        economic=_economic(execution, metrics),
    )


def _zero_identity(
    symbol: Instrument, stream: RegimeStream
) -> TurnoverValidationZeroBandIdentity:
    baseline_hash = sequence_hash(stream.baseline_states)
    candidate_hash = sequence_hash(stream.candidate_states[0])
    baseline_transitions = _transition_counts(stream.baseline_states)[0]
    candidate_transitions = _transition_counts(stream.candidate_states[0])[0]
    equal = stream.baseline_states == stream.candidate_states[0]
    return TurnoverValidationZeroBandIdentity(
        instrument=symbol,
        evaluation_bar_count=stream.evaluation_bar_count,
        equality_bar_count=stream.equality_bar_count,
        baseline_sequence_hash=baseline_hash,
        candidate_0_sequence_hash=candidate_hash,
        baseline_transition_count=baseline_transitions,
        candidate_0_transition_count=candidate_transitions,
        first_evaluation_state=stream.candidate_states[0][0],
        final_state=stream.candidate_states[0][-1],
        equality_semantics_verified=True,
        complete_sequence_equal=equal,
        passed=equal
        and baseline_hash == candidate_hash
        and baseline_transitions == candidate_transitions,
    )


def _build_evaluation(
    *,
    protocol: TurnoverControlValidationProtocol,
    seal: TurnoverControlValidationSeal,
    authorization: TurnoverControlValidationAuthorization,
    consumption: TurnoverControlValidationAuthorizationConsumption,
    strategy_runs: tuple[TurnoverValidationStrategyRunFacts, ...],
    benchmark_runs: tuple[TurnoverValidationBenchmarkRunFacts, ...],
    streams: Mapping[str, RegimeStream],
) -> TurnoverControlValidationEvaluation:
    by_key = {
        (item.instrument, item.turnover_hysteresis_band_bps): item
        for item in strategy_runs
    }
    decisions = cast(
        tuple[
            TurnoverValidationInstrumentDecision,
            TurnoverValidationInstrumentDecision,
            TurnoverValidationInstrumentDecision,
        ],
        tuple(
            TurnoverValidationInstrumentDecision.create(
                instrument=instrument.symbol,
                comparator=by_key[(instrument.symbol, 0)].mechanism,
                candidate=by_key[(instrument.symbol, 25)].mechanism,
            )
            for instrument in VALIDATION_UNIVERSE
        ),
    )
    supported = sum(
        item.claim == "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED"
        for item in decisions
    )
    outcome = validation_outcome(decisions)
    criterion = (
        "VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
        if outcome.startswith("VALIDATION_BLOCKED")
        else "TURNOVER_CONTROL_VALIDATION_CRITERION_PASS"
        if supported >= 2
        else "TURNOVER_CONTROL_VALIDATION_CRITERION_FAIL"
    )
    return finalize_evaluation(
        {
            "hypothesis_hash": HYPOTHESIS_HASH,
            "ledger_hash": LEDGER_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": READINESS_AMENDMENT_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": protocol.protocol_hash,
            "validation_seal_hash": seal.seal_hash,
            "authorization_hash": authorization.authorization_hash,
            "authorization_consumption_hash": consumption.consumption_hash,
            "validation_code_provenance_hash": (
                authorization.validation_code_provenance_hash
            ),
            "comparator_parameter_hash": COMPARATOR_PARAMETER_HASH,
            "selected_parameter_hash": SELECTED_PARAMETER_HASH,
            "candidate_50_parameter_hash": NONSELECTED_PARAMETER_HASH,
            "candidate_50_status": "NOT_AUTHORIZED_FOR_VALIDATION",
            "strategy_version_id": STRATEGY_VERSION_ID,
            "runtime": "simple_trend_filter_turnover_hysteresis_target_percent@1.0.0",
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "validation_dataset_status": "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            "validation_classification": "HYPOTHESIS_SPECIFIC_VALIDATION",
            "fixed_variables": (
                "sma_period=5",
                "execution=NEXT_BAR_CLOSE",
                "position_sizing=TARGET_PERCENT_v1",
                "initial_cash=10000_USD_PER_RUN",
                "commission=0.001_proportional",
                "slippage=5_bps_adverse",
                "adjustment=NONE",
                "corporate_action_accounting=v1",
                "long_only_cash_only_no_leverage_no_short",
                "candidate_set={0,25};candidate_50=FORBIDDEN",
            ),
            "formal_strategy_runs": strategy_runs,
            "formal_benchmark_runs": benchmark_runs,
            "zero_band_identity": tuple(
                _zero_identity(instrument.symbol, streams[instrument.symbol])
                for instrument in VALIDATION_UNIVERSE
            ),
            "candidate_deltas": tuple(
                result_delta(
                    comparator=by_key[(instrument.symbol, 0)],
                    candidate=by_key[(instrument.symbol, 25)],
                )
                for instrument in VALIDATION_UNIVERSE
            ),
            "instrument_decisions": decisions,
            "supported_instrument_count": supported,
            "validation_criterion": criterion,
            "validation_outcome": outcome,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "benchmark_role": "ECONOMIC_CONTEXT_ONLY",
            "no_rescue_statement": "CANDIDATE_50_UNOBSERVED_AND_NOT_USED_FOR_RESCUE",
            "candidate_50_strategy_runs": 0,
            "candidate_50_performance_reads": 0,
            "candidate_50_metrics": 0,
            "provider_calls": 0,
            "observation_state": "OBSERVED_FOR_TURNOVER_CONTROL_VALIDATION",
            "logical_observation_count": 1,
            "contamination_status": (
                "2018_2021_MULTI_HYPOTHESIS_OBSERVED_"
                + "HYPOTHESIS_SPECIFIC_VALIDATION"
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
        }
    )


async def _matrix(
    service: BacktestService,
    *,
    snapshot_id: UUID,
    protocol: TurnoverControlValidationProtocol,
    streams: Mapping[str, RegimeStream],
) -> tuple[list[tuple[Any, object]], TurnoverControlValidationEvaluation | None]:
    strategy = [
        await _strategy_run(service, snapshot_id, lock, streams[lock.instrument.symbol])
        for lock in protocol.future_strategy_run_matrix
    ]
    benchmarks = [
        await _benchmark_run(service, snapshot_id, instrument)
        for instrument in protocol.future_benchmark_matrix
    ]
    return [*strategy, *benchmarks], None


async def execute_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    if _current_git_head() != INITIAL_HEAD:
        raise RuntimeError("M1-38 initial Git HEAD differs.")
    store = TurnoverControlValidationExecutionStore(M1_38_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-38 execution state exists; re-execution is prohibited.")
    protocol, seal = _load_authority()
    if set(TurnoverControlParameters.model_fields) != {
        "sma_period",
        "turnover_hysteresis_band_bps",
    }:
        raise RuntimeError("Turnover runtime parameter surface contains leakage.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local metadata exists; fail closed.")
    _costs()
    historical_before = _historical_hashes()
    data_before = _core_data_metadata()
    snapshots_before = _snapshot_count()
    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    metadata = snapshot_store.get(VALIDATION_SNAPSHOT_ID)
    if metadata.snapshot_hash != VALIDATION_SNAPSHOT_HASH:
        raise RuntimeError("Validation Snapshot metadata identity changed.")

    resources = create_database_resources(load_settings())
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if governance_before[0] != 8:
            raise RuntimeError("StrategyVersion total differs from frozen count 8.")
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
            or specification.runtime.runtime_id != TURNOVER_CONTROL_CODE
            or specification.runtime.runtime_version != TURNOVER_CONTROL_VERSION
            or benchmark_version.status is not StrategyStatus.TESTING
            or benchmark_version.spec_hash != BENCHMARK_SPEC_HASH
            or benchmark_version.code_hash != BENCHMARK_CODE_HASH
            or benchmark_specification.runtime.runtime_id
            != FULLY_INVESTED_BUY_AND_HOLD_CODE
        ):
            raise RuntimeError("Frozen M1-38 StrategyVersion authority changed.")

        provenance = _code_provenance_hash()
        authorization = TurnoverControlValidationAuthorization.create(
            protocol,
            seal,
            issued_at=datetime.now(UTC),
            validation_code_provenance_hash=provenance,
            initial_git_head=INITIAL_HEAD,
        )
        store.write_authorization(authorization)
        authorization = store.load_authorization()
        TurnoverControlValidationAccessGuard.require_authorization_gate(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            current_code_provenance_hash=_code_provenance_hash(),
            current_git_head=_current_git_head(),
        )
        consumption = TurnoverControlValidationAuthorizationConsumption.create(
            authorization, consumed_at=datetime.now(UTC)
        )
        store.write_consumption(consumption)
        consumption = store.load_consumption()
        for lock in protocol.future_strategy_run_matrix:
            TurnoverControlValidationAccessGuard.require_strategy_access(
                protocol=protocol,
                seal=seal,
                authorization=authorization,
                consumption=consumption,
                instrument=lock.instrument,
                parameter_hash=lock.parameter_hash,
                role=lock.role,
                current_code_provenance_hash=_code_provenance_hash(),
            )
        for instrument in protocol.future_benchmark_matrix:
            TurnoverControlValidationAccessGuard.require_benchmark_access(
                protocol=protocol,
                seal=seal,
                authorization=authorization,
                consumption=consumption,
                instrument=instrument,
                current_code_provenance_hash=_code_provenance_hash(),
            )

        snapshot = snapshot_store.require_valid(VALIDATION_SNAPSHOT_ID)
        if snapshot.snapshot_hash != authorization.validation_snapshot_hash:
            raise RuntimeError("Authorized Validation Snapshot differs.")
        streams: dict[str, RegimeStream] = {}
        data_load: dict[str, dict[str, int]] = {}
        for instrument in VALIDATION_UNIVERSE:
            stream = await _regime_stream(snapshot, instrument)
            streams[instrument.symbol] = stream
            data_load[instrument.symbol] = {
                "warmup_bars": stream.warmup_bar_count,
                "evaluation_bars": stream.evaluation_bar_count,
                "zero_band_equality_bars": stream.equality_bar_count,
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
        formal_runs, _ = await _matrix(
            service,
            snapshot_id=snapshot.snapshot_id,
            protocol=protocol,
            streams=streams,
        )
        formal_strategy = cast(
            tuple[TurnoverValidationStrategyRunFacts, ...],
            tuple(item[1] for item in formal_runs[:6]),
        )
        formal_benchmarks = cast(
            tuple[TurnoverValidationBenchmarkRunFacts, ...],
            tuple(item[1] for item in formal_runs[6:]),
        )
        evaluation = _build_evaluation(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            consumption=consumption,
            strategy_runs=formal_strategy,
            benchmark_runs=formal_benchmarks,
            streams=streams,
        )
        formal_persisted = [
            await result_service.persist(
                execution=item[0].execution,
                run_input=item[0].run_input,
                strategy_version=item[0].strategy_version,
            )
            for item in formal_runs
        ]
        store.write_evaluation(evaluation)
        observation = TurnoverControlValidationObservation.create(
            evaluation, observed_at=datetime.now(UTC)
        )
        store.write_observation(observation)
        if store.observation_count() != 1 or _code_provenance_hash() != provenance:
            raise RuntimeError("M1-38 formal observation integrity differs.")

        replay_runs, _ = await _matrix(
            service,
            snapshot_id=snapshot.snapshot_id,
            protocol=protocol,
            streams=streams,
        )
        replay_strategy = cast(
            tuple[TurnoverValidationStrategyRunFacts, ...],
            tuple(item[1] for item in replay_runs[:6]),
        )
        replay_benchmarks = cast(
            tuple[TurnoverValidationBenchmarkRunFacts, ...],
            tuple(item[1] for item in replay_runs[6:]),
        )
        replayed = _build_evaluation(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            consumption=consumption,
            strategy_runs=replay_strategy,
            benchmark_runs=replay_benchmarks,
            streams=streams,
        )
        if replayed != evaluation:
            raise RuntimeError("M1-38 deterministic Replay differs.")
        replay_persisted = [
            await result_service.persist(
                execution=item[0].execution,
                run_input=item[0].run_input,
                strategy_version=item[0].strategy_version,
            )
            for item in replay_runs
        ]
        replay = finalize_replay(
            {
                "formal_evaluation_hash": evaluation.evaluation_hash,
                "replayed_evaluation_hash": replayed.evaluation_hash,
                "replay_strategy_runs": replay_strategy,
                "replay_benchmark_runs": replay_benchmarks,
                "result_hashes_equal": True,
                "metrics_hashes_equal": True,
                "decisions_equal": True,
                "outcome_equal": True,
                "evaluation_hash_equal": True,
                "authorization_replay_uses": 0,
                "logical_observation_delta": 0,
                "candidate_50_runs": 0,
            }
        )
        store.write_replay(replay)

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
            or _code_provenance_hash() != provenance
        ):
            raise RuntimeError("M1-38 persistence or provenance delta differs.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _core_data_metadata() != data_before
    ):
        raise RuntimeError("Historical or market-data integrity changed during M1-38.")
    if _snapshot_count() != snapshots_before or _year_2027_metadata_count() != 0:
        raise RuntimeError("Snapshot or 2027 protection failed.")
    final = store.load_evaluation()
    return {
        "status": "succeeded",
        "data_load": data_load,
        "authorization_hash": store.load_authorization().authorization_hash,
        "authorization_consumption_hash": store.load_consumption().consumption_hash,
        "validation_code_provenance_hash": provenance,
        "evaluation_hash": final.evaluation_hash,
        "replay_hash": store.load_replay().replay_hash,
        "validation_outcome": final.validation_outcome,
        "supported_instrument_count": final.supported_instrument_count,
        "logical_observations": store.observation_count(),
        "formal_strategy_runs": 6,
        "formal_benchmark_runs": 3,
        "replay_strategy_runs": 6,
        "replay_benchmark_runs": 3,
        "backtest_delta": 18,
        "metrics_delta": 18,
        "artifact_metadata_delta": 36,
        "candidate_50": {"runs": 0, "performance_reads": 0, "metrics": 0, "rescue": 0},
        "provider_calls": 0,
        "snapshot_delta": 0,
        "data_mutation": 0,
        "production_delta": [0 for _ in PRODUCTION_MODELS],
        "strategy_version_delta": 0,
        "approval_delta": 0,
        "year_2027_metadata_count": 0,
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
