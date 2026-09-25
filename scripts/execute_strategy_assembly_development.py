"""Execute the frozen M2-05 Assembly Development matrix and offline replay."""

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
    StrategyStatus,
    Timeframe,
)
from quantos.core.strategy_hashing import hash_strategy_code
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
    StrategyORM,
    StrategySpecificationORM,
    StrategyVersionORM,
    TradeORM,
)
from quantos.persistence.repositories import (
    SQLAlchemyStrategyRepository,
    SQLAlchemyStrategySpecificationRepository,
    SQLAlchemyStrategyVersionRepository,
)
from quantos.persistence.uow import SQLAlchemyStrategyGovernanceUnitOfWork
from quantos.research.m1_engineering_closure_artifacts import (
    M1EngineeringClosureStore,
)
from quantos.research.strategy_assembly_architecture_artifacts import (
    StrategyAssemblyArchitectureStore,
)
from quantos.research.strategy_assembly_development_evaluation_artifacts import (
    StrategyAssemblyDevelopmentEvaluationStore,
)
from quantos.research.strategy_assembly_development_evaluation_models import (
    CONFIGURATION_HASHES,
    AcceptabilityState,
    AssemblyComparison,
    AssemblyConfigurationAcceptability,
    AssemblyEconomicMetrics,
    AssemblyEquivalenceEvidence,
    AssemblyIntegrityMetrics,
    AssemblyInteractionConclusion,
    AssemblyRedundancyAssessment,
    AssemblyStrategyRunFacts,
    AssemblyTransitionDiagnostics,
    InstrumentRedundancyMetrics,
    SelectionOutcome,
    StrategyAssemblyDevelopmentEvaluation,
    finalize_evaluation,
    finalize_replay,
    sequence_hash,
)
from quantos.research.strategy_assembly_development_protocol_artifacts import (
    StrategyAssemblyDevelopmentProtocolStore,
)
from quantos.research.strategy_assembly_development_protocol_models import (
    AssemblyCandidateAssessment,
)
from quantos.research.strategy_assembly_redundancy_amendment_artifacts import (
    StrategyAssemblyRedundancyAmendmentStore,
)
from quantos.research.strategy_assembly_redundancy_amendment_models import (
    aggregate_c4_redundancy_warning,
    duplicate_suppression_warning,
    excessive_latch_dependence_warning,
    holding_extension_ratio,
    latch_dependence_ratio,
    near_duplicate_h1_h4_warning,
    pathological_holding_extension_warning,
    select_candidate_with_redundancy,
)
from quantos.services import StrategyVersionService
from quantos.strategy.assembly_semantics import (
    AssemblyState,
    AssemblyStep,
    Regime,
    evaluate_visible_bar,
    target_for_state,
)
from quantos.strategy.research import register_research_strategies
from quantos.strategy.research.assembly import (
    ASSEMBLY_RUNTIME_CODE,
    ASSEMBLY_RUNTIME_VERSION,
    AssemblyConfigurationCode,
    StrategyAssemblyParameters,
    configuration_flags,
)
from quantos.strategy.research.assembly_specification import (
    strategy_assembly_specification,
)
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_48_ROOT = RESEARCH_ROOT / "m1-48"
M2_01_ROOT = RESEARCH_ROOT / "m2-01"
M2_02_ROOT = RESEARCH_ROOT / "m2-02"
M2_04_ROOT = RESEARCH_ROOT / "m2-04"
M2_05_ROOT = RESEARCH_ROOT / "m2-05"
EXPECTED_BASE_HEAD = "69b8827161235004b58aae0ee5a5f6d1e183a480"
EXPECTED_HANDOFF_HASH = (
    "cc6cb1631309d016546d15c848bbb7e012625361b08ff6e7ab55ac9ed05fc118"
)
EXPECTED_DECISION_HASH = (
    "3c7bda7df841a0738644166f2be33e66d3964dadebdf1f05647c83a83ff1b6b7"
)
EXPECTED_SPECIFICATION_HASH = (
    "6495a87f912be8e8259e57b2cba81ec6ea9a41c7ff6bfa51874b656a452653bc"
)
EXPECTED_PROTOCOL_HASH = (
    "a873246a549ffccb0703a1837acb2633ee2e3548c915044fba75a4c85a172ac0"
)
EXPECTED_BLOCKED_HASH = (
    "d6600ac1b8b65d09da760bc7632fd74e7840f6b4d495541e87c849f620d55713"
)
EXPECTED_AMENDMENT_HASH = (
    "04a5553451ba5238ca64e5112a29d3a121f604503a835bd0be84185ef9b9cac9"
)
EXPECTED_EFFECTIVE_HASH = (
    "5841f7a389601933e97e5f96f76b07c65e4c190c4cf8a85b3dca8cd5e0199474"
)
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
DEVELOPMENT_SNAPSHOT_ID = "154c3547-57fc-4b3e-a0a4-6ef49db2b109"
EXECUTION_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
INSTRUMENTS: tuple[
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
] = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))
CONFIGURATIONS: tuple[
    Literal["C0"], Literal["C1"], Literal["C2"], Literal["C3"], Literal["C4"]
] = ("C0", "C1", "C2", "C3", "C4")
ACCEPTABILITY_CONFIGURATIONS: tuple[Literal["C2"], Literal["C3"], Literal["C4"]] = (
    "C2",
    "C3",
    "C4",
)
COMPARISONS: tuple[
    tuple[Literal["C1"], Literal["C0"]],
    tuple[Literal["C2"], Literal["C1"]],
    tuple[Literal["C3"], Literal["C1"]],
    tuple[Literal["C4"], Literal["C1"]],
    tuple[Literal["C4"], Literal["C2"]],
    tuple[Literal["C4"], Literal["C3"]],
] = (
    ("C1", "C0"),
    ("C2", "C1"),
    ("C3", "C1"),
    ("C4", "C1"),
    ("C4", "C2"),
    ("C4", "C3"),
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
GOVERNANCE_MODELS = (
    StrategyORM,
    StrategyVersionORM,
    StrategySpecificationORM,
    StrategyApprovalRecordORM,
)


@dataclass(frozen=True, slots=True)
class AssemblyStream:
    warmup_bar_count: int
    evaluation_bar_count: int
    equality_bar_count: int
    timestamps: tuple[datetime, ...]
    raw_states: tuple[Regime, ...]
    h4_states: tuple[Regime, ...]
    final_states: tuple[Regime, ...]
    targets: tuple[Decimal, ...]
    transitions: tuple[str, ...]
    states: tuple[AssemblyState, ...]
    h1_confirmed_transition_count: int
    h2_blocked_exit_count: int
    latched_exit_count: int
    latched_exit_execution_count: int
    cancelled_latched_exit_count: int
    integrity: AssemblyIntegrityMetrics


async def _counts(
    session_factory: Any,
    models: Sequence[type[Any]],
) -> tuple[int, ...]:
    async with session_factory() as session:
        values: list[int] = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            values.append(int(value or 0))
        return tuple(values)


def _git_head() -> str:
    import subprocess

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
        raise RuntimeError("Local market-data manifest is malformed.")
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
        if not path.is_relative_to(M2_05_ROOT)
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


def _load_authority() -> tuple[Any, Any, Any, Any]:
    handoff = M1EngineeringClosureStore(M1_48_ROOT).load_handoff()
    architecture = StrategyAssemblyArchitectureStore(M2_01_ROOT)
    decision = architecture.load_decision()
    specification = architecture.load_specification()
    protocol = StrategyAssemblyDevelopmentProtocolStore(M2_02_ROOT).load()
    amendment_store = StrategyAssemblyRedundancyAmendmentStore(M2_04_ROOT)
    blocked = amendment_store.load_blocked_attempt()
    amendment = amendment_store.load_amendment()
    effective = amendment_store.load_effective_protocol()
    if (
        handoff.handoff_hash != EXPECTED_HANDOFF_HASH
        or decision.decision_hash != EXPECTED_DECISION_HASH
        or specification.specification_hash != EXPECTED_SPECIFICATION_HASH
        or protocol.protocol_hash != EXPECTED_PROTOCOL_HASH
        or blocked.blocked_attempt_hash != EXPECTED_BLOCKED_HASH
        or amendment.amendment_hash != EXPECTED_AMENDMENT_HASH
        or effective.effective_protocol_hash != EXPECTED_EFFECTIVE_HASH
        or effective.effective_protocol_state
        != "ASSEMBLY_DEVELOPMENT_RESERVED_WITH_REDUNDANCY_AMENDMENT"
        or tuple(item.code for item in protocol.configurations) != CONFIGURATIONS
        or tuple(item.configuration_hash for item in protocol.configurations)
        != tuple(CONFIGURATION_HASHES.values())
        or amendment.logical_observations != 0
        or protocol.future_2027_state != "NOT_FETCHED / NOT_OBSERVED"
    ):
        raise RuntimeError("M2-05 authority differs from frozen artifacts.")
    return handoff, decision, protocol, amendment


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
        raise RuntimeError("M2-05 execution-cost identity differs.")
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


def _snapshot_by_hash(store: DatasetSnapshotStore) -> DatasetSnapshot:
    snapshot = store.require_valid(UUID(DEVELOPMENT_SNAPSHOT_ID))
    if snapshot.snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH:
        raise RuntimeError("Assembly Development Snapshot identity changed.")
    return snapshot


def _transition_locations(states: Sequence[Regime]) -> tuple[int, ...]:
    previous: Regime = "OFF"
    locations: list[int] = []
    for index, current in enumerate(states):
        if current != previous:
            locations.append(index)
        previous = current
    return tuple(locations)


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
    if not durations:
        return Decimal(0)
    return Decimal(sum(durations)) / Decimal(len(durations))


def _integrity_delta(
    previous: AssemblyState,
    step: AssemblyStep,
) -> tuple[int, int, int, int, int, int]:
    state = step.state
    impossible = 0
    duplicate = 0
    if not previous.initialized:
        impossible += int(step.transition != "INITIALIZED")
    else:
        assert previous.final_strategy_state is not None
        assert state.final_strategy_state is not None
        changed = previous.final_strategy_state != state.final_strategy_state
        expected_change = step.transition in {"OFF_TO_ON", "ON_TO_OFF"}
        impossible += int(changed != expected_change)
        duplicate += int(
            (step.transition == "OFF_TO_ON" and previous.final_strategy_state == "ON")
            or (
                step.transition == "ON_TO_OFF"
                and previous.final_strategy_state == "OFF"
            )
        )
    stale_latch = int(
        (step.transition in {"ON_TO_OFF", "EXIT_LATCH_CANCELLED"})
        and state.latched_exit_request
    )
    holding_error = int(
        (state.final_strategy_state == "OFF" and state.holding_age != 0)
        or (state.final_strategy_state == "ON" and state.holding_age < 1)
    )
    target_desync = int(
        step.target_percent is None
        or (
            state.final_strategy_state is not None
            and step.target_percent != target_for_state(state.final_strategy_state)
        )
    )
    reset_anomaly = int(
        (
            step.transition == "ON_TO_OFF"
            and (
                state.final_strategy_state != "OFF"
                or state.holding_age != 0
                or state.latched_exit_request
                or state.persistence_pending_state is not None
                or state.persistence_count != 0
            )
        )
        or (
            step.transition == "OFF_TO_ON"
            and (
                state.final_strategy_state != "ON"
                or state.holding_age != 1
                or state.latched_exit_request
                or state.persistence_pending_state is not None
                or state.persistence_count != 0
            )
        )
        or (
            step.transition == "EXIT_LATCHED"
            and (
                state.final_strategy_state != "ON"
                or not state.latched_exit_request
                or state.persistence_pending_state is not None
                or state.persistence_count != 0
            )
        )
        or (
            step.transition == "EXIT_LATCH_CANCELLED"
            and (
                state.final_strategy_state != "ON"
                or state.latched_exit_request
                or state.persistence_pending_state is not None
                or state.persistence_count != 0
            )
        )
    )
    return (
        impossible,
        stale_latch,
        holding_error,
        duplicate,
        target_desync,
        reset_anomaly,
    )


async def _build_streams(
    snapshot: DatasetSnapshot,
    symbol: str,
    exchange: str,
) -> dict[AssemblyConfigurationCode, AssemblyStream]:
    prepared = await BacktestDataFeed(
        SnapshotDataProvider(snapshot.snapshot_id, DatasetSnapshotStore(DATA_ROOT))
    ).prepare(snapshot=snapshot, config=_config(symbol, exchange))
    closes = [bar.close for bar in prepared.warmup_bars]
    states = {code: AssemblyState() for code in CONFIGURATIONS}
    raw: dict[AssemblyConfigurationCode, list[Regime]] = {
        code: [] for code in CONFIGURATIONS
    }
    h4: dict[AssemblyConfigurationCode, list[Regime]] = {
        code: [] for code in CONFIGURATIONS
    }
    final: dict[AssemblyConfigurationCode, list[Regime]] = {
        code: [] for code in CONFIGURATIONS
    }
    targets: dict[AssemblyConfigurationCode, list[Decimal]] = {
        code: [] for code in CONFIGURATIONS
    }
    transitions: dict[AssemblyConfigurationCode, list[str]] = {
        code: [] for code in CONFIGURATIONS
    }
    state_rows: dict[AssemblyConfigurationCode, list[AssemblyState]] = {
        code: [] for code in CONFIGURATIONS
    }
    h1_counts = dict.fromkeys(CONFIGURATIONS, 0)
    h2_counts = dict.fromkeys(CONFIGURATIONS, 0)
    latch_counts = dict.fromkeys(CONFIGURATIONS, 0)
    latch_execution_counts = dict.fromkeys(CONFIGURATIONS, 0)
    latch_cancel_counts = dict.fromkeys(CONFIGURATIONS, 0)
    integrity = {code: [0, 0, 0, 0, 0, 0] for code in CONFIGURATIONS}
    timestamps: list[datetime] = []
    equality_count = 0

    for bar in prepared.bars:
        closes.append(bar.close)
        if len(closes) < 5:
            raise RuntimeError("M2-05 technical warmup is insufficient.")
        with localcontext() as context:
            context.prec = 50
            visible_sma5 = sum(closes[-5:], Decimal(0)) / Decimal(5)
        timestamps.append(bar.timestamp)
        equality_count += int(bar.close == visible_sma5)
        for code in CONFIGURATIONS:
            previous = states[code]
            step = evaluate_visible_bar(
                previous,
                close=bar.close,
                visible_sma5=visible_sma5,
                flags=configuration_flags(code),
            )
            states[code] = step.state
            assert step.state.raw_regime is not None
            assert step.state.hysteresis_regime is not None
            assert step.state.final_strategy_state is not None
            assert step.target_percent is not None
            raw[code].append(step.state.raw_regime)
            h4[code].append(step.state.hysteresis_regime)
            final[code].append(step.state.final_strategy_state)
            targets[code].append(step.target_percent)
            transitions[code].append(step.transition)
            state_rows[code].append(step.state)
            flags = configuration_flags(code)
            if flags.h1_signal_persistence and (
                step.transition
                in {
                    "OFF_TO_ON",
                    "EXIT_LATCHED",
                    "EXIT_LATCH_CANCELLED",
                }
                or (
                    step.transition == "ON_TO_OFF" and not previous.latched_exit_request
                )
            ):
                h1_counts[code] += 1
            if step.transition == "EXIT_LATCHED":
                h2_counts[code] += 1
                latch_counts[code] += 1
            if previous.latched_exit_request and step.transition == "ON_TO_OFF":
                latch_execution_counts[code] += 1
            if step.transition == "EXIT_LATCH_CANCELLED":
                latch_cancel_counts[code] += 1
            delta = _integrity_delta(previous, step)
            for index, value in enumerate(delta):
                integrity[code][index] += value

    if not prepared.bars:
        raise RuntimeError("M2-05 Development stream is empty.")
    return {
        code: AssemblyStream(
            warmup_bar_count=len(prepared.warmup_bars),
            evaluation_bar_count=len(prepared.bars),
            equality_bar_count=equality_count,
            timestamps=tuple(timestamps),
            raw_states=tuple(raw[code]),
            h4_states=tuple(h4[code]),
            final_states=tuple(final[code]),
            targets=tuple(targets[code]),
            transitions=tuple(transitions[code]),
            states=tuple(state_rows[code]),
            h1_confirmed_transition_count=h1_counts[code],
            h2_blocked_exit_count=h2_counts[code],
            latched_exit_count=latch_counts[code],
            latched_exit_execution_count=latch_execution_counts[code],
            cancelled_latched_exit_count=latch_cancel_counts[code],
            integrity=AssemblyIntegrityMetrics(
                impossible_transition_count=integrity[code][0],
                stale_latch_count=integrity[code][1],
                invalid_holding_age_transition_count=integrity[code][2],
                duplicate_transition_request_count=integrity[code][3],
                target_state_desync_count=integrity[code][4],
                state_reset_anomaly_count=integrity[code][5],
            ),
        )
        for code in CONFIGURATIONS
    }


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


def _run_facts(
    execution: BacktestExecution,
    metrics: BacktestMetrics,
    *,
    instrument: Instrument,
    exchange: Exchange,
    configuration: AssemblyConfigurationCode,
    configuration_hash: str,
    runtime_parameter_hash: str,
    input_hash: str,
    stream: AssemblyStream,
) -> AssemblyStrategyRunFacts:
    if (
        len(execution.equity_points) != stream.evaluation_bar_count
        or tuple(point.timestamp for point in execution.equity_points)
        != stream.timestamps
    ):
        raise RuntimeError("Assembly observation stream is incomplete.")
    final_locations = _transition_locations(stream.final_states)
    if len(execution.signals) != len(final_locations) or len(
        execution.order_intents
    ) != len(final_locations):
        raise RuntimeError("ASSEMBLY_IMPLEMENTATION_ANOMALY: runtime path differs.")
    if metrics.turnover is None or metrics.annualized_volatility is None:
        raise RuntimeError("Required M2-05 metrics are unavailable.")
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("Successful Assembly run has no result hash.")
    return AssemblyStrategyRunFacts(
        instrument=instrument,
        exchange=exchange,
        configuration=configuration,
        configuration_hash=configuration_hash,
        runtime_parameter_hash=runtime_parameter_hash,
        input_hash=input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        diagnostics=AssemblyTransitionDiagnostics(
            raw_transition_count=len(_transition_locations(stream.raw_states)),
            h4_transition_count=len(_transition_locations(stream.h4_states)),
            h1_confirmed_transition_count=stream.h1_confirmed_transition_count,
            h2_blocked_exit_count=stream.h2_blocked_exit_count,
            latched_exit_count=stream.latched_exit_count,
            latched_exit_execution_count=stream.latched_exit_execution_count,
            cancelled_latched_exit_count=stream.cancelled_latched_exit_count,
            final_exit_transition_count=sum(
                previous == "ON" and current == "OFF"
                for previous, current in zip(
                    ("OFF", *stream.final_states[:-1]),
                    stream.final_states,
                    strict=True,
                )
            ),
            final_strategy_transition_count=len(final_locations),
            average_holding_duration=_average_holding_duration(stream.final_states),
            time_invested=Decimal(sum(state == "ON" for state in stream.final_states))
            / Decimal(len(stream.final_states)),
            turnover=metrics.turnover,
            execution_cost=execution.result.total_execution_cost,
            final_state_sequence_hash=sequence_hash(
                cast(tuple[object, ...], stream.final_states)
            ),
            target_sequence_hash=sequence_hash(
                cast(tuple[object, ...], stream.targets)
            ),
            transition_locations_hash=sequence_hash(
                cast(tuple[object, ...], final_locations)
            ),
            final_state=stream.final_states[-1],
        ),
        integrity=stream.integrity,
        economic=AssemblyEconomicMetrics(
            total_return=metrics.total_return,
            cagr=metrics.annualized_return,
            max_drawdown=metrics.max_drawdown,
            annualized_volatility=metrics.annualized_volatility,
            sharpe_ratio=metrics.sharpe_ratio,
            ending_equity=execution.result.ending_equity,
            dividend_income=execution.result.dividend_income,
        ),
    )


async def _strategy_run(
    service: BacktestService,
    strategy_version_id: UUID,
    snapshot: DatasetSnapshot,
    symbol: Instrument,
    exchange: Exchange,
    configuration: AssemblyConfigurationCode,
    stream: AssemblyStream,
) -> tuple[Any, AssemblyStrategyRunFacts]:
    governed = await service.execute_strategy_version(
        strategy_version_id=strategy_version_id,
        dataset_snapshot_id=snapshot.snapshot_id,
        config=_config(symbol, exchange),
        parameter_overrides={"configuration_code": configuration},
    )
    if governed.execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A formal Assembly Strategy run failed.")
    metrics = _metrics(governed.execution)
    return governed, _run_facts(
        governed.execution,
        metrics,
        instrument=symbol,
        exchange=exchange,
        configuration=configuration,
        configuration_hash=CONFIGURATION_HASHES[configuration],
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        stream=stream,
    )


def _equivalence(
    instrument: Instrument,
    configuration: Literal["C0", "C1"],
    stream: AssemblyStream,
) -> AssemblyEquivalenceEvidence:
    expected_states = stream.raw_states if configuration == "C0" else stream.h4_states
    expected_targets = tuple(target_for_state(state) for state in expected_states)
    expected_locations = _transition_locations(expected_states)
    actual_locations = _transition_locations(stream.final_states)
    return AssemblyEquivalenceEvidence(
        instrument=instrument,
        configuration=configuration,
        expected_state_sequence_hash=sequence_hash(
            cast(tuple[object, ...], expected_states)
        ),
        actual_state_sequence_hash=sequence_hash(
            cast(tuple[object, ...], stream.final_states)
        ),
        expected_target_sequence_hash=sequence_hash(
            cast(tuple[object, ...], expected_targets)
        ),
        actual_target_sequence_hash=sequence_hash(
            cast(tuple[object, ...], stream.targets)
        ),
        expected_transition_locations_hash=sequence_hash(
            cast(tuple[object, ...], expected_locations)
        ),
        actual_transition_locations_hash=sequence_hash(
            cast(tuple[object, ...], actual_locations)
        ),
        expected_transition_count=len(expected_locations),
        actual_transition_count=len(actual_locations),
        expected_final_state=expected_states[-1],
        actual_final_state=stream.final_states[-1],
        passed=(
            expected_states == stream.final_states
            and expected_targets == stream.targets
            and expected_locations == actual_locations
        ),
    )


def _comparison(
    candidate: AssemblyStrategyRunFacts,
    comparator: AssemblyStrategyRunFacts,
) -> AssemblyComparison:
    if candidate.instrument != comparator.instrument:
        raise ValueError("Assembly comparison requires the same Instrument.")
    return AssemblyComparison(
        instrument=candidate.instrument,
        candidate=candidate.configuration,
        comparator=comparator.configuration,
        final_transition_delta=(
            candidate.diagnostics.final_strategy_transition_count
            - comparator.diagnostics.final_strategy_transition_count
        ),
        turnover_delta=(
            candidate.diagnostics.turnover - comparator.diagnostics.turnover
        ),
        execution_cost_delta=(
            candidate.diagnostics.execution_cost - comparator.diagnostics.execution_cost
        ),
        average_holding_duration_delta=(
            candidate.diagnostics.average_holding_duration
            - comparator.diagnostics.average_holding_duration
        ),
        time_invested_delta=(
            candidate.diagnostics.time_invested - comparator.diagnostics.time_invested
        ),
    )


def _acceptability(
    code: Literal["C2", "C3", "C4"],
    runs: Mapping[
        tuple[Instrument, AssemblyConfigurationCode], AssemblyStrategyRunFacts
    ],
) -> AssemblyConfigurationAcceptability:
    integrity = cast(
        tuple[bool, bool, bool],
        tuple(runs[(symbol, code)].integrity.total == 0 for symbol, _ in INSTRUMENTS),
    )
    state: AcceptabilityState = (
        "ASSEMBLY_INTERACTION_ACCEPTABLE"
        if all(integrity)
        else "ASSEMBLY_CANDIDATE_INVALID"
    )
    return AssemblyConfigurationAcceptability(
        configuration=code,
        instrument_integrity_pass=integrity,
        frozen_semantics_preserved=True,
        forbidden_dependency_count=0,
        target_state_synchronized=all(
            runs[(symbol, code)].integrity.target_state_desync_count == 0
            for symbol, _ in INSTRUMENTS
        ),
        deterministic_replay_required=True,
        state=state,
    )


def _redundancy(
    runs: Mapping[
        tuple[Instrument, AssemblyConfigurationCode], AssemblyStrategyRunFacts
    ],
) -> AssemblyRedundancyAssessment:
    rows: list[InstrumentRedundancyMetrics] = []
    exact_flags: list[bool] = []
    latch_flags: list[bool] = []
    duplicate_flags: list[bool] = []
    holding_flags: list[bool] = []
    for symbol, _ in INSTRUMENTS:
        c1 = runs[(symbol, "C1")]
        c2 = runs[(symbol, "C2")]
        c3 = runs[(symbol, "C3")]
        c4 = runs[(symbol, "C4")]
        latch_ratio = latch_dependence_ratio(
            c4.diagnostics.latched_exit_execution_count,
            c4.diagnostics.final_exit_transition_count,
        )
        latch_warning = excessive_latch_dependence_warning(
            c4.diagnostics.latched_exit_execution_count,
            c4.diagnostics.final_exit_transition_count,
        )
        duplicate_warning = duplicate_suppression_warning(
            c4.integrity.duplicate_transition_request_count
        )
        holding_ratio = holding_extension_ratio(
            c4.diagnostics.average_holding_duration,
            c2.diagnostics.average_holding_duration,
            c3.diagnostics.average_holding_duration,
        )
        holding_warning = pathological_holding_extension_warning(
            c4.diagnostics.average_holding_duration,
            c2.diagnostics.average_holding_duration,
            c3.diagnostics.average_holding_duration,
        )
        exact = (
            c1.diagnostics.final_state_sequence_hash
            == c2.diagnostics.final_state_sequence_hash
            and c1.diagnostics.target_sequence_hash
            == c2.diagnostics.target_sequence_hash
            and c1.diagnostics.transition_locations_hash
            == c2.diagnostics.transition_locations_hash
        )
        exact_flags.append(exact)
        latch_flags.append(latch_warning)
        duplicate_flags.append(duplicate_warning)
        holding_flags.append(holding_warning)
        rows.append(
            InstrumentRedundancyMetrics(
                instrument=symbol,
                latch_dependence_ratio=latch_ratio,
                excessive_latch_dependence_warning=latch_warning,
                duplicate_suppression_warning=duplicate_warning,
                holding_extension_ratio=(
                    "INFINITY" if holding_ratio.is_infinite() else holding_ratio
                ),
                pathological_holding_extension_warning=holding_warning,
            )
        )
    exact_tuple = cast(tuple[bool, bool, bool], tuple(exact_flags))
    latch_tuple = cast(tuple[bool, bool, bool], tuple(latch_flags))
    duplicate_tuple = cast(tuple[bool, bool, bool], tuple(duplicate_flags))
    holding_tuple = cast(tuple[bool, bool, bool], tuple(holding_flags))
    near = near_duplicate_h1_h4_warning(exact_tuple)
    return AssemblyRedundancyAssessment(
        instrument_metrics=cast(
            tuple[
                InstrumentRedundancyMetrics,
                InstrumentRedundancyMetrics,
                InstrumentRedundancyMetrics,
            ],
            tuple(rows),
        ),
        h1_h4_exact_identity_count=sum(exact_flags),
        near_duplicate_h1_h4_warning=near,
        c4_redundancy_warning=aggregate_c4_redundancy_warning(
            latch_tuple, duplicate_tuple, near, holding_tuple
        ),
    )


def _selection(
    acceptability: tuple[
        AssemblyConfigurationAcceptability,
        AssemblyConfigurationAcceptability,
        AssemblyConfigurationAcceptability,
    ],
    redundancy: AssemblyRedundancyAssessment,
    *,
    equivalence_passed: bool,
) -> tuple[SelectionOutcome, str]:
    if not equivalence_passed or any(
        item.state == "ASSEMBLY_CANDIDATE_INVALID" for item in acceptability
    ):
        return (
            "ASSEMBLY_IMPLEMENTATION_ANOMALY",
            "An equivalence or hard integrity anomaly blocks research selection.",
        )
    assessments = cast(
        tuple[AssemblyCandidateAssessment, ...],
        tuple(
            AssemblyCandidateAssessment(
                configuration=item.configuration,
                interaction_acceptable=(
                    item.state == "ASSEMBLY_INTERACTION_ACCEPTABLE"
                ),
            )
            for item in acceptability
        ),
    )
    selected = cast(
        SelectionOutcome,
        select_candidate_with_redundancy(
            assessments,
            c4_redundancy_warning=redundancy.c4_redundancy_warning,
            c4_integrity_invalid=False,
        ),
    )
    rationale = {
        "C4": "C4 is acceptable and has no preregistered redundancy warning.",
        "C2": "Only C2 is acceptable under the frozen selection tree.",
        "C3": "Only C3 is acceptable under the frozen selection tree.",
        "NONE": "No assembled candidate is interaction-acceptable.",
        "ASSEMBLY_REDESIGN_REQUIRED": (
            "The frozen selection tree requires redesign without parameter rescue."
        ),
    }
    return selected, rationale[selected]


def _interaction_conclusions(
    acceptability: tuple[
        AssemblyConfigurationAcceptability,
        AssemblyConfigurationAcceptability,
        AssemblyConfigurationAcceptability,
    ],
    redundancy: AssemblyRedundancyAssessment,
) -> tuple[
    AssemblyInteractionConclusion,
    AssemblyInteractionConclusion,
    AssemblyInteractionConclusion,
    AssemblyInteractionConclusion,
]:
    by_code = {item.configuration: item.state for item in acceptability}
    return (
        AssemblyInteractionConclusion(
            question_id="Q1",
            comparisons=("C2_vs_C1",),
            conclusion=f"C2 structural interaction state: {by_code['C2']}.",
            economics_used_for_decision=False,
        ),
        AssemblyInteractionConclusion(
            question_id="Q2",
            comparisons=("C3_vs_C1",),
            conclusion=f"C3 structural interaction state: {by_code['C3']}.",
            economics_used_for_decision=False,
        ),
        AssemblyInteractionConclusion(
            question_id="Q3",
            comparisons=("C4_vs_C1",),
            conclusion=(
                f"C4 structural state: {by_code['C4']}; redundancy warning="
                f"{redundancy.c4_redundancy_warning}."
            ),
            economics_used_for_decision=False,
        ),
        AssemblyInteractionConclusion(
            question_id="Q4",
            comparisons=("C4_vs_C2", "C4_vs_C3"),
            conclusion=(
                "C4 is compared directly with both constituent assembled paths; "
                "no additive-effect assumption is used."
            ),
            economics_used_for_decision=False,
        ),
    )


def _build_evaluation(
    *,
    handoff: Any,
    decision: Any,
    protocol: Any,
    amendment: Any,
    code_provenance_hash: str,
    strategy_version: Any,
    strategy_runs: tuple[AssemblyStrategyRunFacts, ...],
    streams: Mapping[Instrument, Mapping[AssemblyConfigurationCode, AssemblyStream]],
) -> StrategyAssemblyDevelopmentEvaluation:
    by_key = {(item.instrument, item.configuration): item for item in strategy_runs}
    c0 = cast(
        tuple[
            AssemblyEquivalenceEvidence,
            AssemblyEquivalenceEvidence,
            AssemblyEquivalenceEvidence,
        ],
        tuple(
            _equivalence(symbol, "C0", streams[symbol]["C0"])
            for symbol, _ in INSTRUMENTS
        ),
    )
    c1 = cast(
        tuple[
            AssemblyEquivalenceEvidence,
            AssemblyEquivalenceEvidence,
            AssemblyEquivalenceEvidence,
        ],
        tuple(
            _equivalence(symbol, "C1", streams[symbol]["C1"])
            for symbol, _ in INSTRUMENTS
        ),
    )
    comparisons = tuple(
        _comparison(by_key[(symbol, candidate)], by_key[(symbol, comparator)])
        for candidate, comparator in COMPARISONS
        for symbol, _ in INSTRUMENTS
    )
    acceptability = cast(
        tuple[
            AssemblyConfigurationAcceptability,
            AssemblyConfigurationAcceptability,
            AssemblyConfigurationAcceptability,
        ],
        tuple(_acceptability(code, by_key) for code in ACCEPTABILITY_CONFIGURATIONS),
    )
    redundancy = _redundancy(by_key)
    selected, rationale = _selection(
        acceptability,
        redundancy,
        equivalence_passed=all(item.passed for item in (*c0, *c1)),
    )
    return finalize_evaluation(
        {
            "m1_to_m2_handoff_hash": handoff.handoff_hash,
            "architecture_decision_hash": decision.decision_hash,
            "semantic_specification_hash": protocol.semantic_specification_hash,
            "original_protocol_hash": protocol.protocol_hash,
            "blocked_attempt_hash": EXPECTED_BLOCKED_HASH,
            "amendment_hash": amendment.amendment_hash,
            "effective_protocol_hash": EXPECTED_EFFECTIVE_HASH,
            "code_provenance_hash": code_provenance_hash,
            "runtime_identity": ("simple_trend_filter_assembled_target_percent@1.0.0"),
            "strategy_version_id": strategy_version.strategy_version_id,
            "strategy_version_status": "TESTING",
            "strategy_code_hash": strategy_version.code_hash,
            "strategy_spec_hash": strategy_version.spec_hash,
            "configuration_hashes": tuple(CONFIGURATION_HASHES.values()),
            "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
            "dataset_classification": ("MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"),
            "evidence_classification": "ASSEMBLY_DEVELOPMENT_EVIDENCE",
            "formal_strategy_runs": strategy_runs,
            "c0_equivalence": c0,
            "c1_equivalence": c1,
            "comparisons": comparisons,
            "interaction_conclusions": _interaction_conclusions(
                acceptability, redundancy
            ),
            "redundancy": redundancy,
            "acceptability": acceptability,
            "selected_candidate": selected,
            "selection_rationale": rationale,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "no_grid_no_rescue": True,
            "formal_strategy_run_count": 15,
            "formal_benchmark_run_count": 0,
            "development_state": "OBSERVED_FOR_ASSEMBLY_DEVELOPMENT",
            "logical_observations": 1,
            "validation_performance_access": 0,
            "validation_strategy_runs": 0,
            "validation_metrics": 0,
            "future_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_2027_access": 0,
            "provider_calls": 0,
            "snapshot_delta": 0,
            "bar_mutation_delta": 0,
            "corporate_action_mutation_delta": 0,
            "approval_delta": 0,
            "paper_live_delta": 0,
            "production_side_effect_delta": 0,
        }
    )


def _code_provenance_hash() -> str:
    paths = (
        ROOT / "quantos/strategy/assembly_semantics.py",
        ROOT / "quantos/strategy/research/assembly.py",
        ROOT / "quantos/strategy/research/assembly_specification.py",
        ROOT / "quantos/strategy/research/registry.py",
        ROOT / "quantos/research/strategy_assembly_redundancy_amendment_models.py",
        ROOT / "quantos/research/strategy_assembly_development_evaluation_models.py",
        ROOT / "quantos/backtest/service.py",
        ROOT / "quantos/backtest/data_feed.py",
        ROOT / "scripts/execute_strategy_assembly_development.py",
    )
    payload = {
        "base_git": EXPECTED_BASE_HEAD,
        "sources": {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in paths
        },
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


async def execute_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    if _git_head() != EXPECTED_BASE_HEAD:
        raise RuntimeError("M2-05 Git baseline changed.")
    handoff, decision, protocol, amendment = _load_authority()
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    store = StrategyAssemblyDevelopmentEvaluationStore(M2_05_ROOT)
    if not store.is_empty():
        raise RuntimeError("M2-05 evidence exists; replacement is prohibited.")
    if set(StrategyAssemblyParameters.model_fields) != {
        "sma_period",
        "configuration_code",
    }:
        raise RuntimeError("Assembly runtime parameter surface contains leakage.")

    historical_before = _historical_hashes()
    data_before = _core_data_metadata()
    snapshots_before = _snapshot_count()
    provenance = _code_provenance_hash()
    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    snapshot = _snapshot_by_hash(snapshot_store)
    streams: dict[Instrument, dict[AssemblyConfigurationCode, AssemblyStream]] = {}
    data_load: dict[str, dict[str, int]] = {}
    for symbol, exchange in INSTRUMENTS:
        streams[symbol] = await _build_streams(snapshot, symbol, exchange)
        sample = streams[symbol]["C0"]
        data_load[symbol] = {
            "warmup_bars": sample.warmup_bar_count,
            "evaluation_bars": sample.evaluation_bar_count,
            "equality_bars": sample.equality_bar_count,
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
        governance = StrategyVersionService(
            strategies,
            versions,
            SQLAlchemyStrategyGovernanceUnitOfWork(resources.session_factory),
        )
        strategy = await strategies.get_by_code(ASSEMBLY_RUNTIME_CODE)
        if strategy is not None:
            raise RuntimeError("Assembly Strategy identity already exists.")
        strategy = await governance.create_strategy(
            ASSEMBLY_RUNTIME_CODE,
            "Strategy Assembly Target Percent Research",
            "M2 research-only frozen H4 then H1 then H2 assembly.",
        )
        runtime_source = (ROOT / "quantos/strategy/research/assembly.py").read_bytes()
        version = await governance.create_version(
            strategy.strategy_id,
            ASSEMBLY_RUNTIME_VERSION,
            code_source=runtime_source,
            git_commit=EXPECTED_BASE_HEAD,
            notes="M2-05 Assembly Development; not approved for trading.",
        )
        version = await governance.save_specification(
            version.strategy_version_id,
            strategy_assembly_specification(strategy_id=strategy.strategy_id),
        )
        version = await governance.transition(
            version.strategy_version_id, StrategyStatus.TESTING
        )
        if (
            version.status is not StrategyStatus.TESTING
            or version.code_hash != hash_strategy_code(runtime_source)
            or version.spec_hash is None
        ):
            raise RuntimeError("Assembly StrategyVersion provenance is incomplete.")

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
        if _code_provenance_hash() != provenance:
            raise RuntimeError("Assembly code changed before formal execution.")

        formal: list[tuple[Any, AssemblyStrategyRunFacts]] = []
        for symbol, exchange in INSTRUMENTS:
            for configuration in CONFIGURATIONS:
                formal.append(
                    await _strategy_run(
                        service,
                        version.strategy_version_id,
                        snapshot,
                        symbol,
                        exchange,
                        configuration,
                        streams[symbol][configuration],
                    )
                )
        formal_facts = tuple(item[1] for item in formal)
        evaluation = _build_evaluation(
            handoff=handoff,
            decision=decision,
            protocol=protocol,
            amendment=amendment,
            code_provenance_hash=provenance,
            strategy_version=version,
            strategy_runs=formal_facts,
            streams=streams,
        )
        formal_persisted = [
            await result_service.persist(
                execution=governed.execution,
                run_input=governed.run_input,
                strategy_version=governed.strategy_version,
            )
            for governed, _ in formal
        ]
        store.write_evaluation(evaluation)
        if store.load_evaluation() != evaluation:
            raise RuntimeError("M2-05 Evaluation disk reload differs.")

        production_after_formal = await _counts(
            resources.session_factory, PRODUCTION_MODELS
        )
        research_after_formal = await _counts(
            resources.session_factory, RESEARCH_MODELS
        )
        governance_after_formal = await _counts(
            resources.session_factory, GOVERNANCE_MODELS
        )
        if (
            production_after_formal != production_before
            or tuple(
                after - before
                for before, after in zip(
                    research_before, research_after_formal, strict=True
                )
            )
            != (15, 15, 30)
            or tuple(
                after - before
                for before, after in zip(
                    governance_before, governance_after_formal, strict=True
                )
            )
            != (1, 1, 1, 0)
            or any(len(item.artifact_ids) != 2 for item in formal_persisted)
        ):
            raise RuntimeError("M2-05 formal persistence deltas are invalid.")
        if evaluation.selected_candidate == "ASSEMBLY_IMPLEMENTATION_ANOMALY":
            raise RuntimeError("ASSEMBLY_IMPLEMENTATION_ANOMALY")
        if _code_provenance_hash() != provenance:
            raise RuntimeError("Assembly code changed after formal execution.")

        replay_rows: list[tuple[Any, AssemblyStrategyRunFacts]] = []
        for symbol, exchange in INSTRUMENTS:
            for configuration in CONFIGURATIONS:
                replay_rows.append(
                    await _strategy_run(
                        service,
                        version.strategy_version_id,
                        snapshot,
                        symbol,
                        exchange,
                        configuration,
                        streams[symbol][configuration],
                    )
                )
        replay_facts = tuple(item[1] for item in replay_rows)
        replayed = _build_evaluation(
            handoff=handoff,
            decision=decision,
            protocol=protocol,
            amendment=amendment,
            code_provenance_hash=provenance,
            strategy_version=version,
            strategy_runs=replay_facts,
            streams=streams,
        )
        if replayed != evaluation:
            raise RuntimeError("M2-05 deterministic replay differs.")
        replay = finalize_replay(
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "formal_strategy_runs": formal_facts,
                "replay_strategy_runs": replay_facts,
                "replayed_evaluation_hash": replayed.evaluation_hash,
                "result_hashes_equal": True,
                "metrics_hashes_equal": True,
                "diagnostics_equal": True,
                "integrity_equal": True,
                "redundancy_equal": replayed.redundancy == evaluation.redundancy,
                "conclusions_equal": (
                    replayed.interaction_conclusions
                    == evaluation.interaction_conclusions
                ),
                "acceptability_equal": (
                    replayed.acceptability == evaluation.acceptability
                ),
                "selection_equal": (
                    replayed.selected_candidate == evaluation.selected_candidate
                    and replayed.selection_rationale == evaluation.selection_rationale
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
            for governed, _ in replay_rows
        ]
        store.write_replay(evaluation, replay)
        if store.load_replay(evaluation) != replay:
            raise RuntimeError("M2-05 Replay disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or tuple(
                after - before
                for before, after in zip(research_before, research_after, strict=True)
            )
            != (30, 30, 60)
            or tuple(
                after - before
                for before, after in zip(
                    governance_before, governance_after, strict=True
                )
            )
            != (1, 1, 1, 0)
            or any(len(item.artifact_ids) != 2 for item in replay_persisted)
        ):
            raise RuntimeError("M2-05 final persistence deltas are invalid.")
        version_after = await versions.get_by_id(version.strategy_version_id)
        if version_after is None or version_after.status is not StrategyStatus.TESTING:
            raise RuntimeError("Assembly StrategyVersion status changed.")
    finally:
        await resources.engine.dispose()

    if _code_provenance_hash() != provenance:
        raise RuntimeError("Assembly code provenance changed during execution.")
    if _historical_hashes() != historical_before:
        raise RuntimeError("M2-05 changed an upstream research Artifact.")
    if _core_data_metadata() != data_before:
        raise RuntimeError("M2-05 changed market or reference data.")
    if _snapshot_count() != snapshots_before:
        raise RuntimeError("M2-05 created a prohibited Snapshot.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("M2-05 final 2027 gate failed.")

    final_evaluation = store.load_evaluation()
    final_replay = store.load_replay(final_evaluation)
    return {
        "status": "succeeded",
        "runtime_identity": final_evaluation.runtime_identity,
        "strategy_version_id": str(final_evaluation.strategy_version_id),
        "strategy_version_status": final_evaluation.strategy_version_status,
        "code_provenance_hash": provenance,
        "development_data_load": data_load,
        "evaluation": final_evaluation.model_dump(mode="json"),
        "replay_hash": final_replay.replay_hash,
        "formal_strategy_runs": 15,
        "formal_benchmark_runs": 0,
        "replay_strategy_runs": 15,
        "replay_benchmark_runs": 0,
        "logical_observations": 1,
        "backtest_delta": {"formal": 15, "replay": 15, "total": 30},
        "metrics_delta": {"formal": 15, "replay": 15, "total": 30},
        "artifact_metadata_delta": 60,
        "strategy_version_delta": 1,
        "approval_delta": 0,
        "snapshot_delta": 0,
        "bar_mutation_delta": 0,
        "corporate_action_mutation_delta": 0,
        "production_delta": [0 for _ in PRODUCTION_MODELS],
        "provider_calls": 0,
        "validation_strategy_runs": 0,
        "future_2027_access": 0,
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
