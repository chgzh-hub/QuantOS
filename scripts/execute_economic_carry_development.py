"""Execute the frozen M1-43 Economic Carry matrix and offline replay."""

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
    CorporateActionType,
    PositionSizingMode,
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
from quantos.research.economic_carry_development_artifacts import (
    EconomicCarryDevelopmentProtocolStore,
)
from quantos.research.economic_carry_development_evaluation_artifacts import (
    EconomicCarryDevelopmentEvaluationStore,
)
from quantos.research.economic_carry_development_evaluation_models import (
    DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES,
    CandidateDelta,
    CorporateActionBlindAudit,
    EconomicCarryDevelopmentAccessGuard,
    EconomicCarryDevelopmentEvaluation,
    GraceZeroRealDataIdentity,
    MechanismAccountingSanity,
    StrategyRunFacts,
    compare_to_baseline,
    finalize_evaluation,
    finalize_replay,
    sequence_hash,
)
from quantos.research.economic_carry_development_protocol import (
    ACCOUNTING_SEQUENCE,
    CORPORATE_ACTION_BINDING_HASH,
    CORPORATE_ACTION_COMPONENT_HASHES,
    CORPORATE_ACTION_QUALIFICATION_HASH,
    DEVELOPMENT_SNAPSHOT_HASH,
    EXECUTION_COST_HASH,
    FORBIDDEN_CORPORATE_ACTION_INPUTS,
    HYPOTHESIS_5_HASH,
    M1_16_LEDGER_HASH,
    M1_41_READINESS_AMENDMENT_HASH,
    M1_41_SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_SNAPSHOT_HASH,
    EconomicCarryCandidateClaimDecision,
    EconomicCarryEconomicMetrics,
    EconomicCarryEntitlementMetrics,
    EconomicCarryInstrumentClaimDecision,
    EconomicCarryMechanismDiagnostics,
    select_development_candidate,
)
from quantos.research.economic_carry_semantic_artifacts import (
    EconomicCarrySemanticArtifactStore,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    HypothesisStatus,
    ResearchMechanism,
)
from quantos.strategy.research import register_research_strategies
from quantos.strategy.research.economic_carry import (
    EconomicCarryParameters,
    EconomicCarryTrendFilterResearch,
)
from quantos.strategy.research.economic_carry_specification import (
    ECONOMIC_CARRY_CODE,
    ECONOMIC_CARRY_VERSION,
)
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_41_ROOT = RESEARCH_ROOT / "m1-41"
M1_42_ROOT = RESEARCH_ROOT / "m1-42"
M1_43_ROOT = RESEARCH_ROOT / "m1-43"
EXPECTED_BASE_HEAD = "d24312fe61937993cccc9d708532f7cf681d9011"
EXPECTED_PROTOCOL_HASH = (
    "3aea90eb7eb5f50f72be645ecf9947980a1e7f54fa6c560b89ceb628e9720b7d"
)
DEVELOPMENT_SNAPSHOT_ID = UUID("154c3547-57fc-4b3e-a0a4-6ef49db2b109")
STRATEGY_VERSION_ID = UUID("23cec8b4-b7d7-4967-bab1-6637eeb887e6")
Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
Regime = Literal["ON", "OFF"]
Candidate = Literal[0, 1, 2]
INSTRUMENTS: tuple[
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
] = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))
CANDIDATES: tuple[Literal[0], Literal[1], Literal[2]] = (0, 1, 2)
NONBASELINE_CANDIDATES: tuple[Literal[1], Literal[2]] = (1, 2)
EXPECTED_CA_HASH = dict(
    zip(
        ("SPY", "QQQ", "IWM"),
        DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES,
        strict=True,
    )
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


@dataclass(frozen=True, slots=True)
class RegimeStream:
    warmup_bar_count: int
    evaluation_bar_count: int
    equality_bar_count: int
    timestamps: tuple[datetime, ...]
    baseline_states: tuple[Regime, ...]
    candidate_states: Mapping[Candidate, tuple[Regime, ...]]
    exit_deferral_counts: Mapping[Candidate, int]
    deferred_exit_bar_counts: Mapping[Candidate, int]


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
        if not path.is_relative_to(M1_43_ROOT)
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
    semantic_store = EconomicCarrySemanticArtifactStore(M1_41_ROOT)
    specification = semantic_store.load_specification()
    amendment = semantic_store.load_amendment()
    protocol = EconomicCarryDevelopmentProtocolStore(M1_42_ROOT).load()
    hypothesis = ledger.hypotheses[4]
    if (
        ledger.ledger_hash != M1_16_LEDGER_HASH
        or hypothesis.mechanism is not ResearchMechanism.ECONOMIC_CARRY
        or hypothesis.hypothesis_hash != HYPOTHESIS_5_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or ledger.future_sequence[4] is not ResearchMechanism.ECONOMIC_CARRY
        or specification.specification_hash != M1_41_SEMANTIC_SPECIFICATION_HASH
        or amendment.amendment_hash != M1_41_READINESS_AMENDMENT_HASH
        or amendment.new_readiness_state != "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        or protocol.protocol_hash != EXPECTED_PROTOCOL_HASH
        or protocol.hypothesis_hash != HYPOTHESIS_5_HASH
        or protocol.ledger_hash != M1_16_LEDGER_HASH
        or protocol.semantic_specification_hash != M1_41_SEMANTIC_SPECIFICATION_HASH
        or protocol.readiness_amendment_hash != M1_41_READINESS_AMENDMENT_HASH
        or protocol.protocol_state != "ECONOMIC_CARRY_DEVELOPMENT_RESERVED"
        or protocol.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
        or protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or protocol.validation_status != "NOT_EXECUTED_FOR_ECONOMIC_CARRY"
        or protocol.strategy_version_id != STRATEGY_VERSION_ID
        or protocol.strategy_version_status != "TESTING"
        or tuple(item.exit_continuity_grace_bars for item in protocol.candidates)
        != CANDIDATES
        or protocol.formal_benchmark_run_count != 0
        or protocol.corporate_action_qualification_hash
        != CORPORATE_ACTION_QUALIFICATION_HASH
        or protocol.corporate_action_binding_hash != CORPORATE_ACTION_BINDING_HASH
        or protocol.corporate_action_component_hashes
        != CORPORATE_ACTION_COMPONENT_HASHES
        or protocol.year_2027_state != "NOT_FETCHED / NOT_OBSERVED"
        or protocol.year_2027_metadata_count != 0
    ):
        raise RuntimeError("M1-43 frozen authority identity mismatch.")
    EconomicCarryDevelopmentAccessGuard.require_access(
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
        raise RuntimeError("M1-43 frozen execution-cost identity mismatch.")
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
    store: DatasetSnapshotStore, expected_hash: str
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
    execution: BacktestExecution, metrics: BacktestMetrics
) -> EconomicCarryEconomicMetrics:
    if metrics.annualized_volatility is None or metrics.turnover is None:
        raise RuntimeError("M1-43 required economic metrics are unavailable.")
    return EconomicCarryEconomicMetrics(
        total_return=metrics.total_return,
        cagr=metrics.annualized_return,
        max_drawdown=metrics.max_drawdown,
        annualized_volatility=metrics.annualized_volatility,
        sharpe_ratio=metrics.sharpe_ratio,
        turnover=metrics.turnover,
        execution_cost=execution.result.total_execution_cost,
        ending_equity=execution.result.ending_equity,
    )


async def _regime_stream(
    snapshot: DatasetSnapshot, symbol: str, exchange: str
) -> RegimeStream:
    prepared = await BacktestDataFeed(
        SnapshotDataProvider(snapshot.snapshot_id, DatasetSnapshotStore(DATA_ROOT))
    ).prepare(snapshot=snapshot, config=_config(symbol, exchange))
    closes = [bar.close for bar in prepared.warmup_bars]
    runtimes = {
        candidate: EconomicCarryTrendFilterResearch(
            EconomicCarryParameters(sma_period=5, exit_continuity_grace_bars=candidate)
        )
        for candidate in CANDIDATES
    }
    previous: dict[Candidate, Regime] = {candidate: "OFF" for candidate in CANDIDATES}
    counts: dict[Candidate, int] = {candidate: 0 for candidate in CANDIDATES}
    exit_deferrals: dict[Candidate, int] = {candidate: 0 for candidate in CANDIDATES}
    deferred_bars: dict[Candidate, int] = {candidate: 0 for candidate in CANDIDATES}
    baseline_states: list[Regime] = []
    candidate_states: dict[Candidate, list[Regime]] = {
        candidate: [] for candidate in CANDIDATES
    }
    timestamps: list[datetime] = []
    equality_count = 0
    for bar in prepared.bars:
        closes.append(bar.close)
        if len(closes) < 5:
            raise RuntimeError("M1-43 Development warmup is insufficient.")
        with localcontext() as context:
            context.prec = 50
            visible_sma5 = sum(closes[-5:], Decimal("0")) / Decimal("5")
        raw_on = bar.close > visible_sma5
        baseline: Regime = "ON" if raw_on else "OFF"
        baseline_states.append(baseline)
        timestamps.append(bar.timestamp)
        equality_count += int(bar.close == visible_sma5)
        for candidate in CANDIDATES:
            prior_count = counts[candidate]
            current, next_count, deferred = runtimes[candidate].next_state(
                state=previous[candidate],
                consecutive_raw_off_count=prior_count,
                raw_on=raw_on,
            )
            if deferred:
                deferred_bars[candidate] += 1
                if prior_count == 0:
                    exit_deferrals[candidate] += 1
            candidate_states[candidate].append(current)
            previous[candidate] = current
            counts[candidate] = next_count
    if not prepared.bars or tuple(candidate_states[0]) != tuple(baseline_states):
        raise RuntimeError("DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY")
    return RegimeStream(
        warmup_bar_count=len(prepared.warmup_bars),
        evaluation_bar_count=len(prepared.bars),
        equality_bar_count=equality_count,
        timestamps=tuple(timestamps),
        baseline_states=tuple(baseline_states),
        candidate_states={
            candidate: tuple(states) for candidate, states in candidate_states.items()
        },
        exit_deferral_counts=exit_deferrals,
        deferred_exit_bar_counts=deferred_bars,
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


def _average_holding_duration(states: Sequence[Regime]) -> Decimal:
    durations: list[int] = []
    current = 0
    for state in states:
        if state == "ON":
            current += 1
        elif current:
            durations.append(current)
            current = 0
    if current:
        durations.append(current)
    return (
        Decimal("0")
        if not durations
        else Decimal(sum(durations)) / Decimal(len(durations))
    )


def _diagnostics(
    execution: BacktestExecution, candidate: Candidate, stream: RegimeStream
) -> EconomicCarryMechanismDiagnostics:
    states = stream.candidate_states[candidate]
    if (
        not execution.equity_points
        or len(execution.equity_points) != len(states)
        or tuple(point.timestamp for point in execution.equity_points)
        != stream.timestamps
    ):
        raise RuntimeError("M1-43 mechanism observation series is incomplete.")
    raw_transitions = _transition_counts(stream.baseline_states)[0]
    executed, _, executed_off = _transition_counts(states)
    if len(execution.signals) != executed or len(execution.order_intents) != executed:
        raise RuntimeError("DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY")
    invested = sum(state == "ON" for state in states)
    return EconomicCarryMechanismDiagnostics(
        raw_regime_transition_count=raw_transitions,
        executed_state_transition_count=executed,
        executed_off_transition_count=executed_off,
        exit_deferral_count=stream.exit_deferral_counts[candidate],
        deferred_exit_bar_count=stream.deferred_exit_bar_counts[candidate],
        continuous_invested_bar_count=invested,
        time_invested=Decimal(invested) / Decimal(len(states)),
        average_holding_duration=_average_holding_duration(states),
    )


def _entitlement(execution: BacktestExecution) -> EconomicCarryEntitlementMetrics:
    entitled = tuple(
        event
        for event in execution.corporate_action_events
        if event.action_type is CorporateActionType.CASH_DIVIDEND
        and event.quantity_before > 0
    )
    income = sum((event.dividend_income for event in entitled), start=Decimal("0"))
    if income != execution.result.dividend_income:
        raise RuntimeError("M1-43 dividend entitlement accounting is inconsistent.")
    return EconomicCarryEntitlementMetrics(
        dividend_entitlement_event_count=len(entitled),
        dividend_entitled_share_quantity=sum(
            (event.quantity_before for event in entitled), start=Decimal("0")
        ),
        dividend_income=income,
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
        parameter_overrides={"exit_continuity_grace_bars": candidate},
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A formal Economic Carry run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful Economic Carry run has no result hash.")
    if governed.run_input.runtime_parameter_hash != parameter_hash:
        raise RuntimeError("Runtime parameter hash differs from frozen candidate.")
    expected_component = EXPECTED_CA_HASH[symbol]
    if (
        governed.run_input.corporate_action_component_hash != expected_component
        or execution.result.corporate_action_component_hash != expected_component
        or execution.result.corporate_action_accounting_version != 1
    ):
        raise RuntimeError("M1-43 frozen Corporate Action identity changed.")
    return governed, StrategyRunFacts(
        instrument=symbol,
        exchange=exchange,
        candidate=candidate,
        candidate_parameter_hash=parameter_hash,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        corporate_action_component_hash=expected_component,
        corporate_action_accounting_version=1,
        corporate_action_source="tiingo:eod:v1",
        strategy_corporate_action_reads=0,
        position_path_frozen_before_accounting=True,
        diagnostics=_diagnostics(execution, candidate, stream),
        entitlement=_entitlement(execution),
        economic=_economic(execution, metrics),
    )


def _zero_identity(
    symbol: Instrument, stream: RegimeStream
) -> GraceZeroRealDataIdentity:
    baseline_hash = sequence_hash(stream.baseline_states)
    candidate_hash = sequence_hash(stream.candidate_states[0])
    baseline_transitions = _transition_counts(stream.baseline_states)[0]
    candidate_transitions = _transition_counts(stream.candidate_states[0])[0]
    sequence_equal = stream.baseline_states == stream.candidate_states[0]
    return GraceZeroRealDataIdentity(
        instrument=symbol,
        evaluation_bar_count=stream.evaluation_bar_count,
        equality_bar_count=stream.equality_bar_count,
        baseline_sequence_hash=baseline_hash,
        candidate_zero_sequence_hash=candidate_hash,
        baseline_transition_count=baseline_transitions,
        candidate_zero_transition_count=candidate_transitions,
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


def _blind_audit(runs: tuple[StrategyRunFacts, ...]) -> CorporateActionBlindAudit:
    parameter_fields = tuple(sorted(EconomicCarryParameters.model_fields))
    forbidden_absent = not set(FORBIDDEN_CORPORATE_ACTION_INPUTS).intersection(
        EconomicCarryParameters.model_fields
    )
    same_identity = all(
        len(
            {
                item.corporate_action_component_hash
                for item in runs
                if item.instrument == symbol
            }
        )
        == 1
        for symbol, _ in INSTRUMENTS
    )
    if (
        parameter_fields != ("exit_continuity_grace_bars", "sma_period")
        or not forbidden_absent
        or not same_identity
        or ACCOUNTING_SEQUENCE
        != (
            "market_data",
            "strategy_path",
            "target_and_execution",
            "frozen_position_history",
            "corporate_action_accounting_v1",
            "entitlement_metrics",
        )
    ):
        raise RuntimeError("M1-43 Corporate Action blindness audit failed.")
    return CorporateActionBlindAudit(
        strategy_corporate_action_reads=0,
        runtime_parameter_fields=("exit_continuity_grace_bars", "sma_period"),
        forbidden_runtime_inputs_absent=True,
        position_path_frozen_before_accounting=True,
        accounting_sequence_verified=True,
        same_corporate_action_identity_across_candidates=True,
        passed=True,
    )


def _selection_reason(
    selected: object,
    decisions: tuple[
        EconomicCarryCandidateClaimDecision,
        EconomicCarryCandidateClaimDecision,
    ],
) -> str:
    if selected == "MECHANISM_IMPLEMENTATION_ANOMALY":
        return "An accounting or mechanism anomaly blocks normal selection."
    passes = tuple(
        item.state == "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS" for item in decisions
    )
    if selected == 1 and passes == (True, True):
        return (
            "Both candidates passed; the preregistered smaller-change rule "
            "selects grace 1."
        )
    if selected == 1:
        return "Candidate 1 alone satisfied the strict entitlement criterion."
    if selected == 2:
        return "Candidate 2 alone satisfied the strict entitlement criterion."
    return "Neither candidate satisfied the strict entitlement criterion on 2/3."


def _source_provenance() -> str:
    source_paths = (
        ROOT / "quantos/strategy/research/economic_carry.py",
        ROOT / "quantos/backtest/service.py",
        ROOT / "quantos/backtest/engine.py",
        ROOT / "quantos/research/economic_carry_development_evaluation_models.py",
        ROOT / "scripts/execute_economic_carry_development.py",
    )
    source_hashes = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in source_paths
    }
    return f"base_git:{EXPECTED_BASE_HEAD};sources:" + json.dumps(
        source_hashes, sort_keys=True, separators=(",", ":")
    )


def _build_evaluation(
    *,
    protocol: Any,
    strategy_runs: tuple[StrategyRunFacts, ...],
    streams: Mapping[Instrument, RegimeStream],
) -> EconomicCarryDevelopmentEvaluation:
    by_key = {(item.instrument, item.candidate): item for item in strategy_runs}
    deltas = cast(
        tuple[CandidateDelta, ...],
        tuple(
            compare_to_baseline(by_key[(symbol, 0)], by_key[(symbol, candidate)])
            for candidate in NONBASELINE_CANDIDATES
            for symbol, _ in INSTRUMENTS
        ),
    )
    sanity = tuple(
        MechanismAccountingSanity.create(
            instrument=symbol,
            candidate=candidate,
            baseline=by_key[(symbol, 0)],
            candidate_run=by_key[(symbol, candidate)],
        )
        for candidate in NONBASELINE_CANDIDATES
        for symbol, _ in INSTRUMENTS
    )
    sanity_by_key = {(item.instrument, item.candidate): item for item in sanity}
    blind_audit = _blind_audit(strategy_runs)
    decisions = cast(
        tuple[EconomicCarryInstrumentClaimDecision, ...],
        tuple(
            EconomicCarryInstrumentClaimDecision.create(
                instrument=symbol,
                candidate=candidate,
                baseline_diagnostics=by_key[(symbol, 0)].diagnostics,
                candidate_diagnostics=by_key[(symbol, candidate)].diagnostics,
                baseline_entitlement=by_key[(symbol, 0)].entitlement,
                candidate_entitlement=by_key[(symbol, candidate)].entitlement,
                baseline_economic=by_key[(symbol, 0)].economic,
                candidate_economic=by_key[(symbol, candidate)].economic,
                corporate_action_runtime_blind=blind_audit.passed,
                accounting_identity_consistent=(
                    sanity_by_key[(symbol, candidate)].state
                    == "MECHANISM_AND_ACCOUNTING_SANITY_PASS"
                ),
            )
            for candidate in NONBASELINE_CANDIDATES
            for symbol, _ in INSTRUMENTS
        ),
    )
    candidate_decisions = cast(
        tuple[
            EconomicCarryCandidateClaimDecision,
            EconomicCarryCandidateClaimDecision,
        ],
        tuple(
            EconomicCarryCandidateClaimDecision.create(
                candidate,
                cast(
                    tuple[
                        EconomicCarryInstrumentClaimDecision,
                        EconomicCarryInstrumentClaimDecision,
                        EconomicCarryInstrumentClaimDecision,
                    ],
                    tuple(item for item in decisions if item.candidate == candidate),
                ),
            )
            for candidate in NONBASELINE_CANDIDATES
        ),
    )
    zero_identity = cast(
        tuple[
            GraceZeroRealDataIdentity,
            GraceZeroRealDataIdentity,
            GraceZeroRealDataIdentity,
        ],
        tuple(_zero_identity(symbol, streams[symbol]) for symbol, _ in INSTRUMENTS),
    )
    selected = select_development_candidate(*candidate_decisions)
    anomaly = (
        selected == "MECHANISM_IMPLEMENTATION_ANOMALY"
        or not all(item.passed for item in zero_identity)
        or any(
            item.state == "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
            for item in sanity
        )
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
            "corporate_action_qualification_hash": (
                protocol.corporate_action_qualification_hash
            ),
            "corporate_action_binding_hash": protocol.corporate_action_binding_hash,
            "corporate_action_component_hashes": (
                protocol.corporate_action_component_hashes
            ),
            "execution_corporate_action_component_hashes": (
                DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES
            ),
            "corporate_action_accounting": "Corporate Action Accounting v1",
            "strategy_version_id": protocol.strategy_version_id,
            "strategy_version_status": "TESTING",
            "runtime_identity": (
                "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
            ),
            "candidate_parameter_hashes": tuple(
                item.parameter_hash for item in protocol.candidates
            ),
            "universe": ("SPY", "QQQ", "IWM"),
            "formal_strategy_runs": strategy_runs,
            "formal_benchmark_run_count": 0,
            "grace_zero_identity": zero_identity,
            "corporate_action_blind_audit": blind_audit,
            "candidate_deltas": deltas,
            "mechanism_accounting_sanity": sanity,
            "instrument_claim_decisions": decisions,
            "candidate_claim_decisions": candidate_decisions,
            "anomaly_state": (
                "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
                if anomaly
                else "NO_IMPLEMENTATION_OR_ACCOUNTING_ANOMALY"
            ),
            "selected_candidate": selected_value,
            "selection_rationale": _selection_reason(selected, candidate_decisions),
            "no_post_hoc_candidate_expansion": True,
            "entitlement_metric_role": "SOLE_PRIMARY_CLAIM_CRITERION",
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "contamination_disclosure": (
                "2010-2017 was observed by Hypotheses 1, 2, 3, and 4.",
                "Hypothesis 5 Development reuse was frozen before execution.",
                "The Development dataset is not globally unseen.",
            ),
            "development_state": "OBSERVED_FOR_ECONOMIC_CARRY_DEVELOPMENT",
            "logical_observations": 1,
            "validation_state": "NOT_EXECUTED_FOR_ECONOMIC_CARRY",
            "validation_bars_access": 0,
            "validation_strategy_runs": 0,
            "validation_accounting_runs": 0,
            "validation_entitlement_metrics": 0,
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
    if set(EconomicCarryParameters.model_fields) != {
        "sma_period",
        "exit_continuity_grace_bars",
    }:
        raise RuntimeError("Economic Carry parameter surface contains leakage.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    artifact_store = EconomicCarryDevelopmentEvaluationStore(M1_43_ROOT)
    if artifact_store.evaluation_path.exists() or artifact_store.replay_path.exists():
        raise RuntimeError("M1-43 evidence already exists; replacement is prohibited.")

    historical_before = _historical_hashes()
    data_before = _core_data_metadata()
    snapshot_count_before = _snapshot_count()
    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    development_snapshot = _snapshot_by_hash(snapshot_store, DEVELOPMENT_SNAPSHOT_HASH)
    streams: dict[Instrument, RegimeStream] = {}
    data_load: dict[str, dict[str, int]] = {}
    for symbol, exchange in INSTRUMENTS:
        stream = await _regime_stream(development_snapshot, symbol, exchange)
        streams[symbol] = stream
        data_load[symbol] = {
            "warmup_bars": stream.warmup_bar_count,
            "evaluation_bars": stream.evaluation_bar_count,
            "grace_zero_equality_bars": stream.equality_bar_count,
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
        specification = await specifications.get_by_strategy_version(
            STRATEGY_VERSION_ID
        )
        if (
            version is None
            or specification is None
            or specification.runtime is None
            or version.status is not StrategyStatus.TESTING
            or version.spec_hash != protocol.strategy_spec_hash
            or version.code_hash != protocol.strategy_code_hash
            or version.git_commit != protocol.strategy_git_commit
            or specification.runtime.runtime_id != ECONOMIC_CARRY_CODE
            or specification.runtime.runtime_version != ECONOMIC_CARRY_VERSION
        ):
            raise RuntimeError("Frozen Economic Carry StrategyVersion changed.")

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
            item.exit_continuity_grace_bars: item.parameter_hash
            for item in protocol.candidates
        }

        formal_runs: list[tuple[Any, StrategyRunFacts]] = []
        for symbol, exchange in INSTRUMENTS:
            for candidate in CANDIDATES:
                formal_runs.append(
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
        formal_facts = tuple(item[1] for item in formal_runs)
        evaluation = _build_evaluation(
            protocol=protocol, strategy_runs=formal_facts, streams=streams
        )
        formal_persisted = [
            await result_service.persist(
                execution=governed.execution,
                run_input=governed.run_input,
                strategy_version=governed.strategy_version,
            )
            for governed, _ in formal_runs
        ]
        artifact_store.write_evaluation(evaluation)
        if artifact_store.load_evaluation() != evaluation:
            raise RuntimeError("M1-43 formal evaluation disk reload differs.")
        production_after_formal = await _counts(
            resources.session_factory, PRODUCTION_MODELS
        )
        research_after_formal = await _counts(
            resources.session_factory, RESEARCH_MODELS
        )
        governance_after_formal = await _counts(
            resources.session_factory, GOVERNANCE_MODELS
        )
        formal_delta = tuple(
            after - before
            for before, after in zip(
                research_before, research_after_formal, strict=True
            )
        )
        if (
            production_after_formal != production_before
            or formal_delta != (9, 9, 18)
            or governance_after_formal != governance_before
            or any(len(item.artifact_ids) != 2 for item in formal_persisted)
        ):
            raise RuntimeError("M1-43 formal persistence deltas are invalid.")
        if evaluation.anomaly_state != "NO_IMPLEMENTATION_OR_ACCOUNTING_ANOMALY":
            raise RuntimeError(
                "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
            )

        replay_runs: list[tuple[Any, StrategyRunFacts]] = []
        for symbol, exchange in INSTRUMENTS:
            for candidate in CANDIDATES:
                replay_runs.append(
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
        replay_facts = tuple(item[1] for item in replay_runs)
        replayed_evaluation = _build_evaluation(
            protocol=protocol, strategy_runs=replay_facts, streams=streams
        )
        if replayed_evaluation != evaluation:
            raise RuntimeError("M1-43 deterministic replay differs.")
        replay = finalize_replay(
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "formal_strategy_runs": formal_facts,
                "replay_strategy_runs": replay_facts,
                "replayed_evaluation_hash": replayed_evaluation.evaluation_hash,
                "strategy_result_hashes_equal": True,
                "strategy_metrics_hashes_equal": True,
                "diagnostics_equal": True,
                "entitlement_metrics_equal": True,
                "economic_metrics_equal": True,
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
        replay_persisted = [
            await result_service.persist(
                execution=governed.execution,
                run_input=governed.run_input,
                strategy_version=governed.strategy_version,
            )
            for governed, _ in replay_runs
        ]
        artifact_store.write_replay(evaluation, replay)
        if artifact_store.load_replay(evaluation) != replay:
            raise RuntimeError("M1-43 replay evidence disk reload differs.")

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
            or any(len(item.artifact_ids) != 2 for item in replay_persisted)
        ):
            raise RuntimeError("M1-43 final persistence deltas are invalid.")
        version_after = await versions.get_by_id(STRATEGY_VERSION_ID)
        if version_after is None or version_after.status is not StrategyStatus.TESTING:
            raise RuntimeError("Economic Carry StrategyVersion status changed.")
    finally:
        await resources.engine.dispose()

    if _historical_hashes() != historical_before:
        raise RuntimeError("Historical authority artifacts changed during M1-43.")
    if _core_data_metadata() != data_before:
        raise RuntimeError("Market or reference data changed during M1-43.")
    if _snapshot_count() != snapshot_count_before:
        raise RuntimeError("M1-43 created a prohibited Dataset Snapshot.")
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
        "formal_benchmark_runs": 0,
        "replay_strategy_runs": 9,
        "replay_benchmark_runs": 0,
        "logical_observations": 1,
        "backtest_delta": {"formal": 9, "replay": 9, "total": 18},
        "metrics_delta": {"formal": 9, "replay": 9, "total": 18},
        "artifact_metadata_delta": 36,
        "strategy_version_delta": 0,
        "approval_delta": 0,
        "snapshot_delta": 0,
        "bars_delta": 0,
        "corporate_actions_delta": 0,
        "production_delta": [0 for _ in PRODUCTION_MODELS],
        "provider_calls": 0,
        "validation_bars_access": 0,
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
