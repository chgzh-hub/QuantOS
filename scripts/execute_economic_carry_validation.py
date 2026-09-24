"""Execute the single sealed M1-45 Economic Carry Validation observation."""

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
from quantos.research.economic_carry_development_artifacts import (
    EconomicCarryDevelopmentProtocolStore,
)
from quantos.research.economic_carry_development_evaluation_artifacts import (
    EconomicCarryDevelopmentEvaluationStore,
)
from quantos.research.economic_carry_development_evaluation_models import (
    CandidateDelta,
    CorporateActionBlindAudit,
    GraceZeroRealDataIdentity,
    MechanismAccountingSanity,
    StrategyRunFacts,
    compare_to_baseline,
    sequence_hash,
)
from quantos.research.economic_carry_development_protocol import (
    ACCOUNTING_SEQUENCE,
    FORBIDDEN_CORPORATE_ACTION_INPUTS,
    EconomicCarryEconomicMetrics,
    EconomicCarryEntitlementMetrics,
    EconomicCarryMechanismDiagnostics,
)
from quantos.research.economic_carry_semantic_artifacts import (
    EconomicCarrySemanticArtifactStore,
)
from quantos.research.economic_carry_validation_artifacts import (
    EconomicCarryValidationProtocolStore,
)
from quantos.research.economic_carry_validation_execution_artifacts import (
    EconomicCarryValidationExecutionStore,
)
from quantos.research.economic_carry_validation_execution_models import (
    EconomicCarryValidationAccessGuard,
    EconomicCarryValidationAuthorization,
    EconomicCarryValidationAuthorizationConsumption,
    EconomicCarryValidationEvaluation,
    EconomicCarryValidationInstrumentDecision,
    EconomicCarryValidationObservation,
    finalize_evaluation,
    finalize_replay,
    validation_outcome,
)
from quantos.research.economic_carry_validation_models import (
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    EXECUTION_COST_HASH,
    FORBIDDEN_PARAMETER_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    READINESS_AMENDMENT_HASH,
    SELECTED_PARAMETER_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    STRATEGY_CODE_HASH,
    STRATEGY_GIT_COMMIT,
    STRATEGY_SPEC_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_ID,
    VALIDATION_UNIVERSE,
    EconomicCarryValidationProtocol,
    EconomicCarryValidationSeal,
    ValidationStrategyRunLock,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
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
M1_44_ROOT = RESEARCH_ROOT / "m1-44"
M1_45_ROOT = RESEARCH_ROOT / "m1-45"
INITIAL_HEAD = "b1e90f4daa17ed9ecd6636c0668f3ac610af709c"
VALIDATION_PROTOCOL_HASH = (
    "359e8cff56269deb6027215c7bb4312c2c152cca77fd0665868fe1ae087a68c0"
)
VALIDATION_SEAL_HASH = (
    "07230c0a37a06b2d6dd6b44c6ae30dffdedc8b274484e59fb0e6d0527949dbea"
)

Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
Regime = Literal["ON", "OFF"]
Candidate = Literal[0, 1]
CANDIDATES: tuple[Literal[0], Literal[1]] = (0, 1)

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
        if not path.is_relative_to(M1_45_ROOT)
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


def _load_authority() -> tuple[
    EconomicCarryValidationProtocol, EconomicCarryValidationSeal
]:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    semantic = EconomicCarrySemanticArtifactStore(M1_41_ROOT)
    specification = semantic.load_specification()
    amendment = semantic.load_amendment()
    development = EconomicCarryDevelopmentProtocolStore(M1_42_ROOT).load()
    development_store = EconomicCarryDevelopmentEvaluationStore(M1_43_ROOT)
    development_evaluation = development_store.load_evaluation()
    development_replay = development_store.load_replay(development_evaluation)
    validation_store = EconomicCarryValidationProtocolStore(M1_44_ROOT)
    protocol = validation_store.load_protocol()
    seal = validation_store.load_seal(protocol)
    if (
        ledger.ledger_hash != LEDGER_HASH
        or specification.specification_hash != SEMANTIC_SPECIFICATION_HASH
        or amendment.amendment_hash != READINESS_AMENDMENT_HASH
        or development.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or development_evaluation.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or development_replay.replayed_evaluation_hash
        != development_evaluation.evaluation_hash
        or protocol.protocol_hash != VALIDATION_PROTOCOL_HASH
        or seal.seal_hash != VALIDATION_SEAL_HASH
        or protocol.hypothesis_hash != HYPOTHESIS_HASH
        or protocol.validation_snapshot_id != VALIDATION_SNAPSHOT_ID
        or protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or protocol.validation_candidate_set != (0, 1)
        or protocol.future_benchmark_runs != 0
        or seal.protocol_state != "VALIDATION_PROTOCOL_SEALED_UNOPENED"
        or seal.authorization_state != "NOT_ISSUED"
        or seal.first_validation_performance_bar_consumed
    ):
        raise RuntimeError("M1-45 frozen authority identity differs.")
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
        raise RuntimeError("M1-45 frozen execution-cost identity differs.")
    return costs


def _config(symbol: str, exchange: str) -> BacktestConfig:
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
) -> EconomicCarryEconomicMetrics:
    if metrics.annualized_volatility is None or metrics.turnover is None:
        raise RuntimeError("M1-45 required descriptive metrics are unavailable.")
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
            EconomicCarryParameters(
                sma_period=5, exit_continuity_grace_bars=candidate
            )
        )
        for candidate in CANDIDATES
    }
    previous: dict[Candidate, Regime] = {candidate: "OFF" for candidate in CANDIDATES}
    counts: dict[Candidate, int] = {candidate: 0 for candidate in CANDIDATES}
    deferrals: dict[Candidate, int] = {candidate: 0 for candidate in CANDIDATES}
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
            raise RuntimeError("M1-45 Validation warmup is insufficient.")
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
                    deferrals[candidate] += 1
            candidate_states[candidate].append(current)
            previous[candidate] = current
            counts[candidate] = next_count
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
        exit_deferral_counts=deferrals,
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
        raise RuntimeError("M1-45 mechanism observation series is incomplete.")
    executed, _, executed_off = _transition_counts(states)
    if len(execution.signals) != executed or len(execution.order_intents) != executed:
        raise RuntimeError("VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY")
    invested = sum(state == "ON" for state in states)
    return EconomicCarryMechanismDiagnostics(
        raw_regime_transition_count=_transition_counts(stream.baseline_states)[0],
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
        raise RuntimeError("M1-45 dividend entitlement accounting is inconsistent.")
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
    lock: ValidationStrategyRunLock,
    stream: RegimeStream,
) -> tuple[Any, StrategyRunFacts]:
    candidate = lock.exit_continuity_grace_bars
    governed = await service.execute_strategy_version(
        strategy_version_id=STRATEGY_VERSION_ID,
        dataset_snapshot_id=snapshot_id,
        config=_config(lock.instrument.symbol, lock.instrument.exchange),
        parameter_overrides={"exit_continuity_grace_bars": candidate},
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A formal Economic Carry Validation run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    component_hash = governed.run_input.corporate_action_component_hash
    if result_hash is None or component_hash is None:
        raise RuntimeError("A successful Validation run lacks a required hash.")
    if (
        governed.run_input.runtime_parameter_hash != lock.parameter_hash
        or execution.result.corporate_action_component_hash != component_hash
        or execution.result.corporate_action_accounting_version != 1
    ):
        raise RuntimeError("M1-45 governed run identity differs.")
    return governed, StrategyRunFacts(
        instrument=lock.instrument.symbol,
        exchange=lock.instrument.exchange,
        candidate=candidate,
        candidate_parameter_hash=lock.parameter_hash,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        corporate_action_component_hash=component_hash,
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
    equal = stream.baseline_states == stream.candidate_states[0]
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
        complete_sequence_equal=equal,
        passed=(
            equal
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
                if item.instrument == instrument.symbol
            }
        )
        == 1
        for instrument in VALIDATION_UNIVERSE
    )
    expected_sequence = (
        "market_data",
        "strategy_path",
        "execution",
        "frozen_position_history",
        "corporate_action_accounting_v1",
        "entitlement_metrics",
    )
    if (
        parameter_fields != ("exit_continuity_grace_bars", "sma_period")
        or not forbidden_absent
        or not same_identity
        or ACCOUNTING_SEQUENCE != expected_sequence
    ):
        raise RuntimeError("M1-45 Corporate Action blindness audit failed.")
    return CorporateActionBlindAudit(
        strategy_corporate_action_reads=0,
        runtime_parameter_fields=("exit_continuity_grace_bars", "sma_period"),
        forbidden_runtime_inputs_absent=True,
        position_path_frozen_before_accounting=True,
        accounting_sequence_verified=True,
        same_corporate_action_identity_across_candidates=True,
        passed=True,
    )


def _code_provenance_hash() -> str:
    source_paths = (
        ROOT / "quantos/strategy/research/economic_carry.py",
        ROOT / "quantos/backtest/service.py",
        ROOT / "quantos/backtest/data_feed.py",
        ROOT / "quantos/backtest/engine.py",
        ROOT / "quantos/backtest/execution.py",
        ROOT / "quantos/backtest/portfolio.py",
        ROOT / "quantos/backtest/sizing.py",
        ROOT / "quantos/backtest/costs.py",
        ROOT / "quantos/backtest/corporate_actions.py",
        ROOT / "quantos/backtest/analytics.py",
        ROOT / "quantos/research/economic_carry_validation_models.py",
        ROOT / "quantos/research/economic_carry_validation_execution_models.py",
        ROOT / "quantos/research/economic_carry_validation_execution_artifacts.py",
        ROOT / "scripts/execute_economic_carry_validation.py",
    )
    payload = {
        "initial_git_head": INITIAL_HEAD,
        "protocol_hash": VALIDATION_PROTOCOL_HASH,
        "seal_hash": VALIDATION_SEAL_HASH,
        "execution_cost_hash": EXECUTION_COST_HASH,
        "sources": {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in source_paths
        },
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _build_evaluation(
    *,
    protocol: EconomicCarryValidationProtocol,
    seal: EconomicCarryValidationSeal,
    authorization: EconomicCarryValidationAuthorization,
    consumption: EconomicCarryValidationAuthorizationConsumption,
    strategy_runs: tuple[StrategyRunFacts, ...],
    streams: Mapping[Instrument, RegimeStream],
) -> EconomicCarryValidationEvaluation:
    by_key = {(item.instrument, item.candidate): item for item in strategy_runs}
    deltas = cast(
        tuple[CandidateDelta, CandidateDelta, CandidateDelta],
        tuple(
            compare_to_baseline(
                by_key[(instrument.symbol, 0)], by_key[(instrument.symbol, 1)]
            )
            for instrument in VALIDATION_UNIVERSE
        ),
    )
    sanity = cast(
        tuple[
            MechanismAccountingSanity,
            MechanismAccountingSanity,
            MechanismAccountingSanity,
        ],
        tuple(
            MechanismAccountingSanity.create(
                instrument=instrument.symbol,
                candidate=1,
                baseline=by_key[(instrument.symbol, 0)],
                candidate_run=by_key[(instrument.symbol, 1)],
            )
            for instrument in VALIDATION_UNIVERSE
        ),
    )
    blind_audit = _blind_audit(strategy_runs)
    decisions = cast(
        tuple[
            EconomicCarryValidationInstrumentDecision,
            EconomicCarryValidationInstrumentDecision,
            EconomicCarryValidationInstrumentDecision,
        ],
        tuple(
            EconomicCarryValidationInstrumentDecision.create(
                instrument=instrument.symbol,
                comparator=by_key[(instrument.symbol, 0)],
                candidate=by_key[(instrument.symbol, 1)],
                runtime_corporate_action_blind=blind_audit.passed,
                accounting_identity_consistent=(
                    sanity[index].state == "MECHANISM_AND_ACCOUNTING_SANITY_PASS"
                ),
            )
            for index, instrument in enumerate(VALIDATION_UNIVERSE)
        ),
    )
    supported = sum(
        item.claim == "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"
        for item in decisions
    )
    outcome = validation_outcome(decisions)
    criterion = (
        "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY"
        if outcome.startswith("VALIDATION_BLOCKED")
        else "ECONOMIC_CARRY_VALIDATION_CRITERION_PASS"
        if supported >= 2
        else "ECONOMIC_CARRY_VALIDATION_CRITERION_FAIL"
    )
    zero_identity = cast(
        tuple[
            GraceZeroRealDataIdentity,
            GraceZeroRealDataIdentity,
            GraceZeroRealDataIdentity,
        ],
        tuple(
            _zero_identity(instrument.symbol, streams[instrument.symbol])
            for instrument in VALIDATION_UNIVERSE
        ),
    )
    execution_components = cast(
        tuple[str, str, str],
        tuple(
            by_key[(instrument.symbol, 0)].corporate_action_component_hash
            for instrument in VALIDATION_UNIVERSE
        ),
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
            "forbidden_parameter_hash": FORBIDDEN_PARAMETER_HASH,
            "forbidden_candidate_status": "NOT_AUTHORIZED_FOR_VALIDATION",
            "strategy_version_id": STRATEGY_VERSION_ID,
            "runtime": (
                "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
            ),
            "validation_snapshot_id": VALIDATION_SNAPSHOT_ID,
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "corporate_action_qualification_hash": (
                protocol.corporate_action_qualification_hash
            ),
            "corporate_action_binding_hash": protocol.corporate_action_binding_hash,
            "validation_revision_binding_hash": (
                protocol.validation_revision_binding_hash
            ),
            "corporate_action_component_hashes": (
                protocol.corporate_action_component_hashes
            ),
            "execution_corporate_action_component_hashes": execution_components,
            "corporate_action_accounting": "Corporate Action Accounting v1",
            "validation_dataset_status": (
                "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
            ),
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
                "candidate_set={0,1};grace_2=FORBIDDEN",
            ),
            "formal_strategy_runs": strategy_runs,
            "formal_benchmark_run_count": 0,
            "grace_zero_identity": zero_identity,
            "corporate_action_blind_audit": blind_audit,
            "candidate_deltas": deltas,
            "mechanism_accounting_sanity": sanity,
            "instrument_decisions": decisions,
            "supported_instrument_count": supported,
            "validation_criterion": criterion,
            "validation_outcome": outcome,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "no_rescue_statement": (
                "GRACE2_UNOBSERVED_AND_NOT_USED_FOR_VALIDATION_RESCUE"
            ),
            "grace_2_strategy_runs": 0,
            "grace_2_accounting_runs": 0,
            "grace_2_entitlement_metrics": 0,
            "grace_2_performance_reads": 0,
            "grace_2_rescue_uses": 0,
            "provider_calls": 0,
            "observation_state": "OBSERVED_FOR_ECONOMIC_CARRY_VALIDATION",
            "logical_observation_count": 1,
            "contamination_status": (
                "2018_2021_MULTI_HYPOTHESIS_OBSERVED_"
                "HYPOTHESIS_SPECIFIC_VALIDATION"
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
        }
    )


async def _matrix(
    service: BacktestService,
    *,
    snapshot_id: UUID,
    protocol: EconomicCarryValidationProtocol,
    streams: Mapping[Instrument, RegimeStream],
) -> list[tuple[Any, StrategyRunFacts]]:
    return [
        await _strategy_run(
            service,
            snapshot_id,
            lock,
            streams[lock.instrument.symbol],
        )
        for lock in protocol.future_strategy_run_matrix
    ]


async def execute_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    if _current_git_head() != INITIAL_HEAD:
        raise RuntimeError("M1-45 initial Git HEAD differs.")
    store = EconomicCarryValidationExecutionStore(M1_45_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-45 execution state exists; re-execution is prohibited.")
    protocol, seal = _load_authority()
    if set(EconomicCarryParameters.model_fields) != {
        "sma_period",
        "exit_continuity_grace_bars",
    }:
        raise RuntimeError("Economic Carry runtime parameter surface contains leakage.")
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
            or version.spec_hash != STRATEGY_SPEC_HASH
            or version.code_hash != STRATEGY_CODE_HASH
            or version.git_commit != STRATEGY_GIT_COMMIT
            or specification.runtime.runtime_id != ECONOMIC_CARRY_CODE
            or specification.runtime.runtime_version != ECONOMIC_CARRY_VERSION
        ):
            raise RuntimeError("Frozen M1-45 StrategyVersion authority changed.")

        provenance = _code_provenance_hash()
        authorization = EconomicCarryValidationAuthorization.create(
            protocol,
            seal,
            issued_at=datetime.now(UTC),
            validation_code_provenance_hash=provenance,
            initial_git_head=INITIAL_HEAD,
        )
        store.write_authorization(authorization)
        authorization = store.load_authorization()
        EconomicCarryValidationAccessGuard.require_authorization_gate(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            current_code_provenance_hash=_code_provenance_hash(),
            current_git_head=_current_git_head(),
        )
        consumption = EconomicCarryValidationAuthorizationConsumption.create(
            authorization, consumed_at=datetime.now(UTC)
        )
        store.write_consumption(consumption)
        consumption = store.load_consumption()
        for lock in protocol.future_strategy_run_matrix:
            EconomicCarryValidationAccessGuard.require_strategy_access(
                protocol=protocol,
                seal=seal,
                authorization=authorization,
                consumption=consumption,
                instrument=lock.instrument,
                parameter_hash=lock.parameter_hash,
                role=lock.role,
                current_code_provenance_hash=_code_provenance_hash(),
            )

        snapshot = snapshot_store.require_valid(VALIDATION_SNAPSHOT_ID)
        if snapshot.snapshot_hash != authorization.validation_snapshot_hash:
            raise RuntimeError("Authorized Validation Snapshot differs.")
        streams: dict[Instrument, RegimeStream] = {}
        data_load: dict[str, dict[str, int]] = {}
        for instrument in VALIDATION_UNIVERSE:
            stream = await _regime_stream(
                snapshot, instrument.symbol, instrument.exchange
            )
            streams[instrument.symbol] = stream
            data_load[instrument.symbol] = {
                "warmup_bars": stream.warmup_bar_count,
                "evaluation_bars": stream.evaluation_bar_count,
                "grace_zero_equality_bars": stream.equality_bar_count,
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
        formal_runs = await _matrix(
            service,
            snapshot_id=snapshot.snapshot_id,
            protocol=protocol,
            streams=streams,
        )
        formal_facts = cast(
            tuple[
                StrategyRunFacts,
                StrategyRunFacts,
                StrategyRunFacts,
                StrategyRunFacts,
                StrategyRunFacts,
                StrategyRunFacts,
            ],
            tuple(item[1] for item in formal_runs),
        )
        evaluation = _build_evaluation(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            consumption=consumption,
            strategy_runs=formal_facts,
            streams=streams,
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
        observation = EconomicCarryValidationObservation.create(
            evaluation, observed_at=datetime.now(UTC)
        )
        store.write_observation(observation)
        formal_research = await _counts(resources.session_factory, RESEARCH_MODELS)
        formal_delta = tuple(
            after - before
            for before, after in zip(research_before, formal_research, strict=True)
        )
        if (
            formal_delta != (6, 6, 12)
            or store.observation_count() != 1
            or any(len(item.artifact_ids) != 2 for item in formal_persisted)
            or _code_provenance_hash() != provenance
        ):
            raise RuntimeError("M1-45 formal observation integrity differs.")

        replay_runs = await _matrix(
            service,
            snapshot_id=snapshot.snapshot_id,
            protocol=protocol,
            streams=streams,
        )
        replay_facts = cast(
            tuple[
                StrategyRunFacts,
                StrategyRunFacts,
                StrategyRunFacts,
                StrategyRunFacts,
                StrategyRunFacts,
                StrategyRunFacts,
            ],
            tuple(item[1] for item in replay_runs),
        )
        replayed = _build_evaluation(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            consumption=consumption,
            strategy_runs=replay_facts,
            streams=streams,
        )
        if replayed != evaluation:
            raise RuntimeError("M1-45 deterministic Replay differs.")
        replay_persisted = [
            await result_service.persist(
                execution=governed.execution,
                run_input=governed.run_input,
                strategy_version=governed.strategy_version,
            )
            for governed, _ in replay_runs
        ]
        replay = finalize_replay(
            {
                "formal_evaluation_hash": evaluation.evaluation_hash,
                "replayed_evaluation_hash": replayed.evaluation_hash,
                "replay_strategy_runs": replay_facts,
                "result_hashes_equal": True,
                "metrics_hashes_equal": True,
                "diagnostics_equal": True,
                "entitlement_metrics_equal": True,
                "economic_metrics_equal": True,
                "ca_audit_equal": True,
                "decisions_equal": True,
                "outcome_equal": True,
                "evaluation_hash_equal": True,
                "authorization_replay_uses": 0,
                "logical_observation_delta": 0,
                "grace_2_runs": 0,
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
            or research_delta != (12, 12, 24)
            or governance_after != governance_before
            or any(len(item.artifact_ids) != 2 for item in replay_persisted)
            or _code_provenance_hash() != provenance
        ):
            raise RuntimeError("M1-45 persistence or provenance delta differs.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _core_data_metadata() != data_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError(
            "M1-45 historical, data, Snapshot, or 2027 integrity failed."
        )
    final = store.load_evaluation()
    return {
        "status": "succeeded",
        "validation_data_load": data_load,
        "authorization_hash": store.load_authorization().authorization_hash,
        "authorization_consumption_hash": store.load_consumption().consumption_hash,
        "validation_code_provenance_hash": provenance,
        "evaluation_hash": final.evaluation_hash,
        "observation_hash": store.load_observation().observation_hash,
        "replay_hash": store.load_replay().replay_hash,
        "validation_outcome": final.validation_outcome,
        "supported_instrument_count": final.supported_instrument_count,
        "logical_observations": store.observation_count(),
        "formal_strategy_runs": 6,
        "formal_benchmark_runs": 0,
        "replay_strategy_runs": 6,
        "replay_benchmark_runs": 0,
        "backtest_delta": 12,
        "metrics_delta": 12,
        "artifact_metadata_delta": 24,
        "grace_2": {
            "strategy_runs": 0,
            "accounting_runs": 0,
            "entitlement_metrics": 0,
            "performance_reads": 0,
            "rescue_uses": 0,
        },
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
