"""Execute the frozen M1-36 Turnover Control matrix and offline replay."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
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
from quantos.research.turnover_control_development_evaluation_models import (
    BenchmarkRunFacts,
    CandidateDelta,
    StrategyRunFacts,
    TurnoverControlDevelopmentAccessGuard,
    TurnoverControlDevelopmentEvaluation,
    ZeroBandRealDataIdentity,
    compare_to_baseline,
    finalize_evaluation,
    finalize_replay,
    sequence_hash,
)
from quantos.research.turnover_control_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    EXECUTION_COST_HASH,
    HYPOTHESIS_4_HASH,
    M1_16_LEDGER_HASH,
    M1_34_READINESS_AMENDMENT_HASH,
    M1_34_SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_SNAPSHOT_HASH,
    CandidateClaimDecision,
    InstrumentClaimDecision,
    TurnoverEconomicMetrics,
    TurnoverMechanismMetrics,
    select_development_candidate,
)
from quantos.research.turnover_control_semantic_artifacts import (
    TurnoverControlSemanticArtifactStore,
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
EXPECTED_BASE_HEAD = "8644144b922e62a37113cca49f9210dbebbbf963"
EXPECTED_PROTOCOL_HASH = (
    "b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b"
)
DEVELOPMENT_SNAPSHOT_ID = UUID("154c3547-57fc-4b3e-a0a4-6ef49db2b109")
STRATEGY_VERSION_ID = UUID("b4b43e24-dd93-4d8b-aca9-f8839b1dd23d")
BENCHMARK_VERSION_ID = UUID("491fb4ce-fa52-4018-964d-43b77c5b13de")
Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
Regime = Literal["ON", "OFF"]
Candidate = Literal[0, 25, 50]
INSTRUMENTS: tuple[
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
] = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))
CANDIDATES: tuple[Literal[0], Literal[25], Literal[50]] = (0, 25, 50)
NONBASELINE_CANDIDATES: tuple[Literal[25], Literal[50]] = (25, 50)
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


async def _counts(
    session_factory: Any,
    models: Sequence[type[Any]],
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
        if not path.is_relative_to(M1_36_ROOT)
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


def _load_authority() -> Any:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    semantic_store = TurnoverControlSemanticArtifactStore(M1_34_ROOT)
    specification = semantic_store.load_specification()
    amendment = semantic_store.load_amendment()
    protocol = TurnoverControlDevelopmentProtocolStore(M1_35_ROOT).load()
    hypothesis = ledger.hypotheses[3]
    if (
        ledger.ledger_hash != M1_16_LEDGER_HASH
        or hypothesis.mechanism is not ResearchMechanism.TURNOVER_CONTROL
        or hypothesis.hypothesis_hash != HYPOTHESIS_4_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or ledger.future_sequence[3] is not ResearchMechanism.TURNOVER_CONTROL
        or specification.specification_hash != M1_34_SEMANTIC_SPECIFICATION_HASH
        or amendment.amendment_hash != M1_34_READINESS_AMENDMENT_HASH
        or amendment.new_readiness_state != "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        or protocol.protocol_hash != EXPECTED_PROTOCOL_HASH
        or protocol.hypothesis_hash != HYPOTHESIS_4_HASH
        or protocol.ledger_hash != M1_16_LEDGER_HASH
        or protocol.semantic_specification_hash != M1_34_SEMANTIC_SPECIFICATION_HASH
        or protocol.readiness_amendment_hash != M1_34_READINESS_AMENDMENT_HASH
        or protocol.development_reservation != "TURNOVER_CONTROL_DEVELOPMENT_RESERVED"
        or protocol.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
        or protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or protocol.validation_status != "NOT_EXECUTED_FOR_TURNOVER_CONTROL"
        or protocol.strategy_version_id != STRATEGY_VERSION_ID
        or protocol.strategy_version_status != "TESTING"
        or tuple(item.turnover_hysteresis_band_bps for item in protocol.candidates)
        != CANDIDATES
        or protocol.year_2027_state != "NOT_FETCHED / NOT_OBSERVED"
        or protocol.year_2027_metadata_count != 0
    ):
        raise RuntimeError("M1-36 frozen authority identity mismatch.")
    TurnoverControlDevelopmentAccessGuard.require_access(
        snapshot_hash=protocol.development_snapshot_hash,
        start=protocol.development_range.start,
        end_exclusive=protocol.development_range.end_exclusive,
    )
    return protocol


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
        raise RuntimeError("M1-36 frozen execution-cost identity mismatch.")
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


def _snapshot_by_hash(
    store: DatasetSnapshotStore,
    expected_hash: str,
) -> DatasetSnapshot:
    snapshot = store.require_valid(DEVELOPMENT_SNAPSHOT_ID)
    if snapshot.snapshot_hash != expected_hash:
        raise RuntimeError("Qualified Development Snapshot content hash changed.")
    return snapshot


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
    execution: BacktestExecution,
    metrics: BacktestMetrics,
) -> TurnoverEconomicMetrics:
    if metrics.annualized_volatility is None:
        raise RuntimeError("M1-36 annualized volatility is unavailable.")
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
    snapshot: DatasetSnapshot,
    symbol: str,
    exchange: str,
) -> RegimeStream:
    prepared = await BacktestDataFeed(
        SnapshotDataProvider(snapshot.snapshot_id, DatasetSnapshotStore(DATA_ROOT))
    ).prepare(snapshot=snapshot, config=_config(symbol, exchange))
    closes = [bar.close for bar in prepared.warmup_bars]
    runtimes = {
        candidate: TurnoverControlTrendFilterResearch(
            TurnoverControlParameters(
                sma_period=5,
                turnover_hysteresis_band_bps=candidate,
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
            raise RuntimeError("M1-36 Development warmup is insufficient.")
        with localcontext() as context:
            context.prec = 50
            visible_sma5 = sum(closes[-5:], Decimal("0")) / Decimal("5")
        baseline: Regime = "ON" if bar.close > visible_sma5 else "OFF"
        baseline_states.append(baseline)
        timestamps.append(bar.timestamp)
        equality_count += int(bar.close == visible_sma5)
        for candidate in CANDIDATES:
            current = runtimes[candidate].next_regime(
                previous_regime=previous[candidate],
                close=bar.close,
                visible_sma5=visible_sma5,
            )
            candidate_states[candidate].append(current)
            previous[candidate] = current
    if not prepared.bars or tuple(candidate_states[0]) != tuple(baseline_states):
        raise RuntimeError("MECHANISM_IMPLEMENTATION_ANOMALY: zero-band identity")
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
    off_to_on = 0
    on_to_off = 0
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
        raise RuntimeError("M1-36 mechanism observation series is incomplete.")
    raw, off_to_on, on_to_off = _transition_counts(states)
    if len(execution.signals) != raw or len(execution.order_intents) != raw:
        raise RuntimeError(
            "MECHANISM_IMPLEMENTATION_ANOMALY: runtime transitions differ"
        )
    timestamp_index = {point.timestamp: index for index, point in enumerate(points)}
    entry_index: int | None = None
    holding_bars: list[int] = []
    for record in execution.trades:
        index = timestamp_index[record.trade.timestamp]
        if record.trade.side is Side.BUY and entry_index is None:
            entry_index = index
        elif record.trade.side is Side.SELL and entry_index is not None:
            holding_bars.append(index - entry_index)
            entry_index = None
    round_trips = len(holding_bars)
    average_holding = (
        Decimal("0")
        if round_trips == 0
        else Decimal(sum(holding_bars)) / Decimal(round_trips)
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
        raise RuntimeError("M1-36 turnover is unavailable.")
    return TurnoverMechanismMetrics(
        raw_regime_transition_count=raw,
        off_to_on_transition_count=off_to_on,
        on_to_off_transition_count=on_to_off,
        round_trip_count=round_trips,
        average_holding_duration=average_holding,
        time_invested=time_invested,
        average_capital_deployed=average_deployed,
        turnover=metrics.turnover,
        execution_cost=execution.result.total_execution_cost,
    )


async def _strategy_run(
    service: BacktestService,
    snapshot_id: UUID,
    symbol: Instrument,
    exchange: Exchange,
    candidate: Candidate,
    parameter_hash: str,
    stream: RegimeStream,
) -> tuple[Any, StrategyRunFacts]:
    governed = await service.execute_strategy_version(
        strategy_version_id=STRATEGY_VERSION_ID,
        dataset_snapshot_id=snapshot_id,
        config=_config(symbol, exchange),
        parameter_overrides={"turnover_hysteresis_band_bps": candidate},
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A formal Turnover Control run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful Turnover Control run has no result hash.")
    if governed.run_input.runtime_parameter_hash != parameter_hash:
        raise RuntimeError("Runtime parameter hash differs from frozen candidate.")
    return governed, StrategyRunFacts(
        instrument=symbol,
        exchange=exchange,
        candidate=candidate,
        candidate_parameter_hash=parameter_hash,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        mechanism=_mechanism(execution, metrics, candidate, stream),
        economic=_economic(execution, metrics),
    )


async def _benchmark_run(
    service: BacktestService,
    snapshot_id: UUID,
    symbol: Instrument,
    exchange: Exchange,
) -> tuple[Any, BenchmarkRunFacts]:
    governed = await service.execute_strategy_version(
        strategy_version_id=BENCHMARK_VERSION_ID,
        dataset_snapshot_id=snapshot_id,
        config=_config(symbol, exchange),
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A formal M1-36 benchmark run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful benchmark has no result hash.")
    return governed, BenchmarkRunFacts(
        instrument=symbol,
        exchange=exchange,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        economic=_economic(execution, metrics),
    )


def _zero_identity(
    symbol: Instrument,
    stream: RegimeStream,
) -> ZeroBandRealDataIdentity:
    baseline_hash = sequence_hash(stream.baseline_states)
    candidate_hash = sequence_hash(stream.candidate_states[0])
    baseline_transitions = _transition_counts(stream.baseline_states)[0]
    candidate_transitions = _transition_counts(stream.candidate_states[0])[0]
    sequence_equal = stream.baseline_states == stream.candidate_states[0]
    return ZeroBandRealDataIdentity(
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
        complete_sequence_equal=sequence_equal,
        passed=(
            sequence_equal
            and baseline_hash == candidate_hash
            and baseline_transitions == candidate_transitions
        ),
    )


def _selection_reason(
    selected: object,
    decisions: tuple[CandidateClaimDecision, CandidateClaimDecision],
) -> str:
    if selected == "MECHANISM_IMPLEMENTATION_ANOMALY":
        return "A mechanism implementation anomaly blocks normal candidate selection."
    passes = tuple(
        item.state == "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS" for item in decisions
    )
    if selected == 25 and passes == (True, True):
        return (
            "Both candidates passed; the preregistered smaller-change rule selects "
            "25 bps."
        )
    if selected == 25:
        return "Candidate 25 alone satisfied the preregistered Ledger criterion."
    if selected == 50:
        return "Candidate 50 alone satisfied the preregistered Ledger criterion."
    return "Neither candidate satisfied both strict Ledger criteria."


def _source_provenance() -> str:
    source_paths = (
        ROOT / "quantos/strategy/research/turnover_control.py",
        ROOT / "quantos/backtest/service.py",
        ROOT / "quantos/backtest/data_feed.py",
        ROOT / "quantos/research/turnover_control_development_evaluation_models.py",
        ROOT / "scripts/execute_turnover_control_development.py",
    )
    source_hashes = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in source_paths
    }
    return f"base_git:{EXPECTED_BASE_HEAD};sources:" + json.dumps(
        source_hashes,
        sort_keys=True,
        separators=(",", ":"),
    )


def _build_evaluation(
    *,
    protocol: Any,
    strategy_runs: tuple[StrategyRunFacts, ...],
    benchmark_runs: tuple[BenchmarkRunFacts, ...],
    streams: Mapping[Instrument, RegimeStream],
) -> TurnoverControlDevelopmentEvaluation:
    by_key = {(item.instrument, item.candidate): item for item in strategy_runs}
    deltas = cast(
        tuple[CandidateDelta, ...],
        tuple(
            compare_to_baseline(
                by_key[(symbol, 0)],
                by_key[(symbol, candidate)],
            )
            for candidate in NONBASELINE_CANDIDATES
            for symbol, _ in INSTRUMENTS
        ),
    )
    decisions = cast(
        tuple[InstrumentClaimDecision, ...],
        tuple(
            InstrumentClaimDecision.create(
                instrument=symbol,
                candidate=candidate,
                baseline_mechanism=by_key[(symbol, 0)].mechanism,
                candidate_mechanism=by_key[(symbol, candidate)].mechanism,
                baseline_economic=by_key[(symbol, 0)].economic,
                candidate_economic=by_key[(symbol, candidate)].economic,
            )
            for candidate in NONBASELINE_CANDIDATES
            for symbol, _ in INSTRUMENTS
        ),
    )
    candidate_decisions = cast(
        tuple[CandidateClaimDecision, CandidateClaimDecision],
        tuple(
            CandidateClaimDecision.create(
                candidate,
                cast(
                    tuple[
                        InstrumentClaimDecision,
                        InstrumentClaimDecision,
                        InstrumentClaimDecision,
                    ],
                    tuple(item for item in decisions if item.candidate == candidate),
                ),
            )
            for candidate in NONBASELINE_CANDIDATES
        ),
    )
    zero_identity = cast(
        tuple[
            ZeroBandRealDataIdentity,
            ZeroBandRealDataIdentity,
            ZeroBandRealDataIdentity,
        ],
        tuple(_zero_identity(symbol, streams[symbol]) for symbol, _ in INSTRUMENTS),
    )
    selected = select_development_candidate(*candidate_decisions)
    anomaly = selected == "MECHANISM_IMPLEMENTATION_ANOMALY" or not all(
        item.passed for item in zero_identity
    )
    selected_value: object = (
        "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
        if anomaly
        else selected
    )
    return finalize_evaluation(
        {
            "hypothesis_hash": protocol.hypothesis_hash,
            "ledger_hash": protocol.ledger_hash,
            "semantic_specification_hash": protocol.semantic_specification_hash,
            "readiness_amendment_hash": protocol.readiness_amendment_hash,
            "development_protocol_hash": protocol.protocol_hash,
            "development_snapshot_hash": protocol.development_snapshot_hash,
            "strategy_version_id": protocol.strategy_version_id,
            "strategy_version_status": "TESTING",
            "runtime_identity": (
                "simple_trend_filter_turnover_hysteresis_target_percent@1.0.0"
            ),
            "candidate_parameter_hashes": tuple(
                item.parameter_hash for item in protocol.candidates
            ),
            "benchmark_identity": "fully_invested_buy_and_hold@1.0.0",
            "universe": ("SPY", "QQQ", "IWM"),
            "formal_strategy_runs": strategy_runs,
            "formal_benchmark_runs": benchmark_runs,
            "zero_band_identity": zero_identity,
            "candidate_deltas": deltas,
            "instrument_claim_decisions": decisions,
            "candidate_claim_decisions": candidate_decisions,
            "anomaly_state": (
                "MECHANISM_IMPLEMENTATION_ANOMALY"
                if anomaly
                else "NO_IMPLEMENTATION_ANOMALY"
            ),
            "selected_candidate": selected_value,
            "selection_rationale": _selection_reason(selected, candidate_decisions),
            "no_post_hoc_thresholds": True,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "benchmark_role": "ECONOMIC_CONTEXT_ONLY",
            "cross_hypothesis_contamination_disclosure": (
                "2010-2017 was observed by Hypotheses 1, 2, and 3.",
                "Hypothesis 4 Development reuse was frozen before execution.",
                "The Development dataset is not globally unseen.",
            ),
            "development_state": "OBSERVED_FOR_TURNOVER_CONTROL_DEVELOPMENT",
            "logical_observations": 1,
            "validation_state": "NOT_EXECUTED_FOR_TURNOVER_CONTROL",
            "validation_strategy_runs": 0,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "provider_calls": 0,
            "code_provenance": _source_provenance(),
        }
    )


async def execute_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    protocol = _load_authority()
    if set(TurnoverControlParameters.model_fields) != {
        "sma_period",
        "turnover_hysteresis_band_bps",
    }:
        raise RuntimeError("Turnover Control parameter surface contains leakage.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    artifact_store = TurnoverControlDevelopmentEvaluationStore(M1_36_ROOT)
    if artifact_store.evaluation_path.exists() or artifact_store.replay_path.exists():
        raise RuntimeError("M1-36 evidence already exists; replacement is prohibited.")

    historical_before = _historical_hashes()
    data_before = _core_data_metadata()
    snapshot_count_before = _snapshot_count()
    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    development_snapshot = _snapshot_by_hash(
        snapshot_store,
        DEVELOPMENT_SNAPSHOT_HASH,
    )
    streams: dict[Instrument, RegimeStream] = {}
    data_load: dict[str, dict[str, int]] = {}
    for symbol, exchange in INSTRUMENTS:
        stream = await _regime_stream(development_snapshot, symbol, exchange)
        streams[symbol] = stream
        data_load[symbol] = {
            "warmup_bars": stream.warmup_bar_count,
            "evaluation_bars": stream.evaluation_bar_count,
            "zero_band_equality_bars": stream.equality_bar_count,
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
            or specification.runtime.runtime_id != TURNOVER_CONTROL_CODE
            or specification.runtime.runtime_version != TURNOVER_CONTROL_VERSION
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
            item.turnover_hysteresis_band_bps: item.parameter_hash
            for item in protocol.candidates
        }

        formal_strategy: list[tuple[Any, StrategyRunFacts]] = []
        for symbol, exchange in INSTRUMENTS:
            for candidate in CANDIDATES:
                formal_strategy.append(
                    await _strategy_run(
                        service,
                        development_snapshot.snapshot_id,
                        symbol,
                        exchange,
                        candidate,
                        parameter_hashes[candidate],
                        streams[symbol],
                    )
                )
        formal_benchmarks = [
            await _benchmark_run(
                service,
                development_snapshot.snapshot_id,
                symbol,
                exchange,
            )
            for symbol, exchange in INSTRUMENTS
        ]
        formal_strategy_facts = tuple(item[1] for item in formal_strategy)
        formal_benchmark_facts = tuple(item[1] for item in formal_benchmarks)
        evaluation = _build_evaluation(
            protocol=protocol,
            strategy_runs=formal_strategy_facts,
            benchmark_runs=formal_benchmark_facts,
            streams=streams,
        )

        formal_persisted = []
        for governed, _ in formal_strategy + formal_benchmarks:
            formal_persisted.append(
                await result_service.persist(
                    execution=governed.execution,
                    run_input=governed.run_input,
                    strategy_version=governed.strategy_version,
                )
            )
        artifact_store.write_evaluation(evaluation)
        if artifact_store.load_evaluation() != evaluation:
            raise RuntimeError("M1-36 formal evaluation disk reload differs.")
        production_after_formal = await _counts(
            resources.session_factory,
            PRODUCTION_MODELS,
        )
        research_after_formal = await _counts(
            resources.session_factory,
            RESEARCH_MODELS,
        )
        governance_after_formal = await _counts(
            resources.session_factory,
            GOVERNANCE_MODELS,
        )
        formal_delta = tuple(
            after - before
            for before, after in zip(
                research_before,
                research_after_formal,
                strict=True,
            )
        )
        if (
            production_after_formal != production_before
            or formal_delta != (12, 12, 24)
            or governance_after_formal != governance_before
            or any(len(item.artifact_ids) != 2 for item in formal_persisted)
        ):
            raise RuntimeError("M1-36 formal persistence deltas are invalid.")
        if evaluation.anomaly_state != "NO_IMPLEMENTATION_ANOMALY":
            raise RuntimeError(
                "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
            )

        replay_strategy: list[tuple[Any, StrategyRunFacts]] = []
        for symbol, exchange in INSTRUMENTS:
            for candidate in CANDIDATES:
                replay_strategy.append(
                    await _strategy_run(
                        service,
                        development_snapshot.snapshot_id,
                        symbol,
                        exchange,
                        candidate,
                        parameter_hashes[candidate],
                        streams[symbol],
                    )
                )
        replay_benchmarks = [
            await _benchmark_run(
                service,
                development_snapshot.snapshot_id,
                symbol,
                exchange,
            )
            for symbol, exchange in INSTRUMENTS
        ]
        replay_strategy_facts = tuple(item[1] for item in replay_strategy)
        replay_benchmark_facts = tuple(item[1] for item in replay_benchmarks)
        replayed_evaluation = _build_evaluation(
            protocol=protocol,
            strategy_runs=replay_strategy_facts,
            benchmark_runs=replay_benchmark_facts,
            streams=streams,
        )
        if replayed_evaluation != evaluation:
            raise RuntimeError("M1-36 deterministic replay differs.")
        replay = finalize_replay(
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "formal_strategy_runs": formal_strategy_facts,
                "formal_benchmark_runs": formal_benchmark_facts,
                "replay_strategy_runs": replay_strategy_facts,
                "replay_benchmark_runs": replay_benchmark_facts,
                "replayed_evaluation_hash": replayed_evaluation.evaluation_hash,
                "strategy_result_hashes_equal": True,
                "strategy_metrics_hashes_equal": True,
                "benchmark_result_hashes_equal": True,
                "benchmark_metrics_hashes_equal": True,
                "decisions_equal": (
                    replayed_evaluation.instrument_claim_decisions
                    == evaluation.instrument_claim_decisions
                    and replayed_evaluation.candidate_claim_decisions
                    == evaluation.candidate_claim_decisions
                ),
                "selection_equal": (
                    replayed_evaluation.selected_candidate
                    == evaluation.selected_candidate
                ),
                "logical_observation_delta": 0,
            }
        )
        replay_persisted = []
        for governed, _ in replay_strategy + replay_benchmarks:
            replay_persisted.append(
                await result_service.persist(
                    execution=governed.execution,
                    run_input=governed.run_input,
                    strategy_version=governed.strategy_version,
                )
            )
        artifact_store.write_replay(evaluation, replay)
        if artifact_store.load_replay(evaluation) != replay:
            raise RuntimeError("M1-36 replay evidence disk reload differs.")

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
            or any(len(item.artifact_ids) != 2 for item in replay_persisted)
        ):
            raise RuntimeError("M1-36 final persistence deltas are invalid.")
        version_after = await versions.get_by_id(STRATEGY_VERSION_ID)
        if version_after is None or version_after.status is not StrategyStatus.TESTING:
            raise RuntimeError("Turnover Control StrategyVersion status changed.")
    finally:
        await resources.engine.dispose()

    if _historical_hashes() != historical_before:
        raise RuntimeError("Historical authority artifacts changed during M1-36.")
    if _core_data_metadata() != data_before:
        raise RuntimeError("Market or reference data changed during M1-36.")
    if _snapshot_count() != snapshot_count_before:
        raise RuntimeError("M1-36 created a prohibited Dataset Snapshot.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 final metadata gate failed.")
    final_evaluation = artifact_store.load_evaluation()
    final_replay = artifact_store.load_replay(final_evaluation)
    return {
        "status": "succeeded",
        "development_data_load": data_load,
        "evaluation": final_evaluation.model_dump(mode="json"),
        "replay_hash": final_replay.replay_hash,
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
