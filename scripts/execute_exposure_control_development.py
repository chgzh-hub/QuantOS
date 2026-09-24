"""Execute the frozen M1-32 Exposure Control matrix and offline replay."""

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
from quantos.research.exposure_control_development_artifacts import (
    ExposureControlDevelopmentProtocolStore,
)
from quantos.research.exposure_control_development_evaluation_artifacts import (
    ExposureControlDevelopmentEvaluationStore,
)
from quantos.research.exposure_control_development_evaluation_models import (
    BenchmarkRunFacts,
    CandidateDelta,
    ExposureControlDevelopmentAccessGuard,
    ExposureOrderingCheck,
    RawRegimeIdentity,
    StrategyRunFacts,
    compare_to_baseline,
    finalize_evaluation,
)
from quantos.research.exposure_control_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    EXECUTION_COST_HASH,
    HYPOTHESIS_3_HASH,
    M1_16_LEDGER_HASH,
    M1_30_READINESS_AMENDMENT_HASH,
    M1_30_SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_SNAPSHOT_HASH,
    CandidateTradeoffDecision,
    EconomicRiskMetrics,
    ExposureMechanismMetrics,
    InstrumentTradeoffDecision,
    evaluate_instrument_tradeoff,
    select_development_candidate,
)
from quantos.research.exposure_control_semantic_artifacts import (
    ExposureControlSemanticArtifactStore,
)
from quantos.research.holding_constraint_development_evaluation_artifacts import (
    HoldingConstraintDevelopmentEvaluationStore,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    HypothesisStatus,
    ResearchMechanism,
)
from quantos.strategy.research import register_research_strategies
from quantos.strategy.research.exposure_control import ExposureControlParameters
from quantos.strategy.research.exposure_control_specification import (
    EXPOSURE_CONTROL_CODE,
    EXPOSURE_CONTROL_VERSION,
)
from quantos.strategy.research.registry import FULLY_INVESTED_BUY_AND_HOLD_CODE
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_25_ROOT = RESEARCH_ROOT / "m1-25"
M1_30_ROOT = RESEARCH_ROOT / "m1-30"
M1_31_ROOT = RESEARCH_ROOT / "m1-31"
M1_32_ROOT = RESEARCH_ROOT / "m1-32"
EXPECTED_BASE_HEAD = "84c43729e756eeded8a9f5111eb28db45116cb3a"
EXPECTED_PROTOCOL_HASH = (
    "9de9e7a593abf671cdfeca68b2db35290273c16d194464a482e1aa05b11336df"
)
DEVELOPMENT_SNAPSHOT_ID = UUID("154c3547-57fc-4b3e-a0a4-6ef49db2b109")
STRATEGY_VERSION_ID = UUID("f3053374-82c5-40a9-9385-cd06b75f1530")
BENCHMARK_VERSION_ID = UUID("491fb4ce-fa52-4018-964d-43b77c5b13de")
INSTRUMENTS = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))
CANDIDATES = (Decimal("0"), Decimal("0.25"), Decimal("0.50"))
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
        if not path.is_relative_to(M1_32_ROOT)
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
    semantic_store = ExposureControlSemanticArtifactStore(M1_30_ROOT)
    specification = semantic_store.load_specification()
    amendment = semantic_store.load_amendment()
    protocol = ExposureControlDevelopmentProtocolStore(M1_31_ROOT).load()
    hypothesis = ledger.hypotheses[2]
    if (
        ledger.ledger_hash != M1_16_LEDGER_HASH
        or hypothesis.mechanism is not ResearchMechanism.EXPOSURE_CONTROL
        or hypothesis.hypothesis_hash != HYPOTHESIS_3_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or specification.specification_hash != M1_30_SEMANTIC_SPECIFICATION_HASH
        or amendment.amendment_hash != M1_30_READINESS_AMENDMENT_HASH
        or amendment.new_readiness_state != "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        or protocol.protocol_hash != EXPECTED_PROTOCOL_HASH
        or protocol.hypothesis_hash != HYPOTHESIS_3_HASH
        or protocol.ledger_hash != M1_16_LEDGER_HASH
        or protocol.semantic_specification_hash != M1_30_SEMANTIC_SPECIFICATION_HASH
        or protocol.readiness_amendment_hash != M1_30_READINESS_AMENDMENT_HASH
        or protocol.development_reservation != "EXPOSURE_CONTROL_DEVELOPMENT_RESERVED"
        or protocol.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
        or protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or protocol.validation_status != "NOT_EXECUTED_FOR_EXPOSURE_CONTROL"
        or protocol.strategy_version_id != STRATEGY_VERSION_ID
        or protocol.strategy_version_status != "TESTING"
        or tuple(item.off_state_target_percent for item in protocol.candidates)
        != CANDIDATES
        or protocol.year_2027_state != "NOT_FETCHED / NOT_OBSERVED"
        or protocol.year_2027_metadata_count != 0
    ):
        raise RuntimeError("M1-32 frozen authority identity mismatch.")
    ExposureControlDevelopmentAccessGuard.require_access(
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
        raise RuntimeError("M1-32 frozen execution-cost identity mismatch.")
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
) -> EconomicRiskMetrics:
    if metrics.annualized_volatility is None:
        raise RuntimeError("M1-32 annualized volatility is unavailable.")
    return EconomicRiskMetrics(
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
            raise RuntimeError("M1-32 Development warmup is insufficient.")
        sma = sum(closes[-5:], Decimal("0")) / Decimal("5")
        regimes[bar.timestamp] = bar.close > sma
    if len(regimes) != len(prepared.bars):
        raise RuntimeError("M1-32 raw-regime series is incomplete.")
    return regimes, len(prepared.warmup_bars), len(prepared.bars)


def _raw_transition_count(regimes: Mapping[datetime, bool]) -> int:
    previous = False
    transitions = 0
    for current in regimes.values():
        if current != previous:
            transitions += 1
        previous = current
    return transitions


def _mechanism(
    execution: BacktestExecution,
    metrics: BacktestMetrics,
    candidate: Decimal,
    regimes: Mapping[datetime, bool],
) -> ExposureMechanismMetrics:
    points = execution.equity_points
    if len(points) != len(regimes) or not points:
        raise RuntimeError("M1-32 exposure observation series is incomplete.")
    on_bars = sum(regimes.values())
    off_bars = len(regimes) - on_bars
    targets = tuple(
        Decimal("1") if raw_on else candidate for raw_on in regimes.values()
    )
    deployments = tuple(
        Decimal("0") if point.equity == 0 else point.market_value / point.equity
        for point in points
    )
    cash_fractions = tuple(
        Decimal("0") if point.equity == 0 else point.cash / point.equity
        for point in points
    )
    if metrics.turnover is None:
        raise RuntimeError("M1-32 turnover is unavailable.")
    count = Decimal(len(points))
    return ExposureMechanismMetrics(
        raw_regime_transition_count=_raw_transition_count(regimes),
        on_regime_bar_count=on_bars,
        off_regime_bar_count=off_bars,
        average_target_exposure=sum(targets, Decimal("0")) / count,
        average_capital_deployed=sum(deployments, Decimal("0")) / count,
        average_cash_fraction=sum(cash_fractions, Decimal("0")) / count,
        minimum_capital_deployed=min(deployments),
        maximum_capital_deployed=max(deployments),
        time_with_nonzero_market_exposure=(
            Decimal(sum(point.market_value > 0 for point in points)) / count
        ),
        target_exposure_change_count=len(execution.order_intents),
        turnover=metrics.turnover,
        execution_cost=execution.result.total_execution_cost,
    )


async def _strategy_run(
    service: BacktestService,
    snapshot_id: UUID,
    symbol: str,
    exchange: str,
    candidate: Decimal,
    parameter_hash: str,
    regimes: Mapping[datetime, bool],
) -> tuple[Any, StrategyRunFacts]:
    governed = await service.execute_strategy_version(
        strategy_version_id=STRATEGY_VERSION_ID,
        dataset_snapshot_id=snapshot_id,
        config=_config(symbol, exchange),
        parameter_overrides={"off_state_target_percent": candidate},
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A formal Exposure Control run failed.")
    metrics = _metrics(execution)
    result_hash = execution.result.result_hash
    if result_hash is None:
        raise RuntimeError("A successful Exposure Control run has no result hash.")
    if governed.run_input.runtime_parameter_hash != parameter_hash:
        raise RuntimeError("Runtime parameter hash differs from frozen candidate.")
    return governed, StrategyRunFacts(
        instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
        exchange=cast(Literal["ARCX", "XNAS"], exchange),
        candidate=candidate,
        candidate_parameter_hash=parameter_hash,
        runtime_parameter_hash=governed.run_input.runtime_parameter_hash,
        input_hash=governed.run_input.input_hash,
        result_hash=result_hash,
        metrics_hash=metrics.metrics_hash,
        mechanism=_mechanism(execution, metrics, candidate, regimes),
        economic=_economic(execution, metrics),
    )


async def _benchmark_run(
    service: BacktestService, snapshot_id: UUID, symbol: str, exchange: str
) -> tuple[Any, BenchmarkRunFacts]:
    governed = await service.execute_strategy_version(
        strategy_version_id=BENCHMARK_VERSION_ID,
        dataset_snapshot_id=snapshot_id,
        config=_config(symbol, exchange),
    )
    execution = governed.execution
    if execution.result.status is not BacktestRunStatus.SUCCEEDED:
        raise RuntimeError("A formal M1-32 benchmark run failed.")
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
    previous = HoldingConstraintDevelopmentEvaluationStore(M1_25_ROOT).load()
    verified: list[str] = []
    for symbol, _ in INSTRUMENTS:
        current = next(
            item for item in runs if item.instrument == symbol and item.candidate == 0
        )
        baseline = next(
            item
            for item in previous.formal_strategy_runs
            if item.instrument == symbol and item.candidate == 0
        )
        if (
            current.economic.model_dump() != baseline.economic.model_dump()
            or current.mechanism.turnover != baseline.mechanism.turnover
            or current.mechanism.execution_cost != baseline.mechanism.execution_cost
            or current.mechanism.time_with_nonzero_market_exposure
            != baseline.mechanism.time_invested
            or current.mechanism.average_capital_deployed
            != baseline.mechanism.average_capital_deployed
        ):
            raise RuntimeError("Candidate 0 differs from frozen baseline semantics.")
        verified.append(symbol)
    return tuple(verified)


def _raw_identity(
    by_key: Mapping[tuple[str, Decimal], StrategyRunFacts],
) -> tuple[RawRegimeIdentity, RawRegimeIdentity, RawRegimeIdentity]:
    values: list[RawRegimeIdentity] = []
    for symbol, _ in INSTRUMENTS:
        zero = by_key[(symbol, Decimal("0"))].mechanism
        quarter = by_key[(symbol, Decimal("0.25"))].mechanism
        half = by_key[(symbol, Decimal("0.50"))].mechanism
        invariant = (
            zero.raw_regime_transition_count
            == quarter.raw_regime_transition_count
            == half.raw_regime_transition_count
            and zero.on_regime_bar_count
            == quarter.on_regime_bar_count
            == half.on_regime_bar_count
            and zero.off_regime_bar_count
            == quarter.off_regime_bar_count
            == half.off_regime_bar_count
        )
        values.append(
            RawRegimeIdentity(
                instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
                candidate_0_transitions=zero.raw_regime_transition_count,
                candidate_025_transitions=quarter.raw_regime_transition_count,
                candidate_050_transitions=half.raw_regime_transition_count,
                candidate_0_on_bars=zero.on_regime_bar_count,
                candidate_025_on_bars=quarter.on_regime_bar_count,
                candidate_050_on_bars=half.on_regime_bar_count,
                candidate_0_off_bars=zero.off_regime_bar_count,
                candidate_025_off_bars=quarter.off_regime_bar_count,
                candidate_050_off_bars=half.off_regime_bar_count,
                invariant=invariant,
            )
        )
    return cast(
        tuple[RawRegimeIdentity, RawRegimeIdentity, RawRegimeIdentity], tuple(values)
    )


def _ordering(
    by_key: Mapping[tuple[str, Decimal], StrategyRunFacts],
) -> tuple[ExposureOrderingCheck, ExposureOrderingCheck, ExposureOrderingCheck]:
    values: list[ExposureOrderingCheck] = []
    for symbol, _ in INSTRUMENTS:
        zero = by_key[(symbol, Decimal("0"))].mechanism
        quarter = by_key[(symbol, Decimal("0.25"))].mechanism
        half = by_key[(symbol, Decimal("0.50"))].mechanism
        target = (
            zero.average_target_exposure
            < quarter.average_target_exposure
            < half.average_target_exposure
        )
        cash = (
            zero.average_cash_fraction
            > quarter.average_cash_fraction
            > half.average_cash_fraction
        )
        deployed = (
            zero.average_capital_deployed
            < quarter.average_capital_deployed
            < half.average_capital_deployed
        )
        values.append(
            ExposureOrderingCheck(
                instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
                target_exposure_strictly_increasing=target,
                cash_fraction_strictly_decreasing=cash,
                capital_deployed_strictly_increasing=deployed,
                passed=target and cash and deployed,
            )
        )
    return cast(
        tuple[ExposureOrderingCheck, ExposureOrderingCheck, ExposureOrderingCheck],
        tuple(values),
    )


async def execute_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    protocol = _load_authority()
    if set(ExposureControlParameters.model_fields) != {
        "sma_period",
        "on_state_target_percent",
        "off_state_target_percent",
    }:
        raise RuntimeError("Exposure Control parameter surface contains leakage.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    artifact_store = ExposureControlDevelopmentEvaluationStore(M1_32_ROOT)
    if artifact_store.path.exists():
        raise RuntimeError("M1-32 Development evaluation already exists.")

    historical_before = _historical_hashes()
    data_before = _core_data_metadata()
    snapshot_count_before = _snapshot_count()
    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    development_snapshot = _snapshot_by_hash(snapshot_store, DEVELOPMENT_SNAPSHOT_HASH)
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
            or specification.runtime.runtime_id != EXPOSURE_CONTROL_CODE
            or specification.runtime.runtime_version != EXPOSURE_CONTROL_VERSION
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
            item.off_state_target_percent: item.parameter_hash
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
                        regimes[symbol],
                    )
                )
        formal_benchmarks = [
            await _benchmark_run(
                service, development_snapshot.snapshot_id, symbol, exchange
            )
            for symbol, exchange in INSTRUMENTS
        ]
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
                        regimes[symbol],
                    )
                )
        replay_benchmarks = [
            await _benchmark_run(
                service, development_snapshot.snapshot_id, symbol, exchange
            )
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
            raise RuntimeError("M1-32 deterministic replay differs.")

        baseline_verified = _verify_baseline_identity(formal_strategy_facts)
        by_key: dict[tuple[str, Decimal], StrategyRunFacts] = {
            (item.instrument, item.candidate): item for item in formal_strategy_facts
        }
        benchmark_by_instrument: dict[str, BenchmarkRunFacts] = {
            item.instrument: item for item in formal_benchmark_facts
        }
        raw_identity = _raw_identity(by_key)
        ordering = _ordering(by_key)
        if not all(item.invariant for item in raw_identity) or not all(
            item.passed for item in ordering
        ):
            raise RuntimeError("MECHANISM_IMPLEMENTATION_ANOMALY")
        deltas = cast(
            tuple[CandidateDelta, ...],
            tuple(
                compare_to_baseline(
                    by_key[(symbol, Decimal("0"))],
                    by_key[(symbol, candidate)],
                )
                for candidate in (Decimal("0.25"), Decimal("0.50"))
                for symbol, _ in INSTRUMENTS
            ),
        )
        decisions = cast(
            tuple[InstrumentTradeoffDecision, ...],
            tuple(
                evaluate_instrument_tradeoff(
                    instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
                    candidate=candidate,
                    baseline_mechanism=by_key[(symbol, Decimal("0"))].mechanism,
                    candidate_mechanism=by_key[(symbol, candidate)].mechanism,
                    baseline_economic=by_key[(symbol, Decimal("0"))].economic,
                    candidate_economic=by_key[(symbol, candidate)].economic,
                    benchmark_economic=benchmark_by_instrument[symbol].economic,
                )
                for candidate in (Decimal("0.25"), Decimal("0.50"))
                for symbol, _ in INSTRUMENTS
            ),
        )
        candidate_decisions = cast(
            tuple[CandidateTradeoffDecision, CandidateTradeoffDecision],
            tuple(
                CandidateTradeoffDecision.create(
                    candidate,
                    cast(
                        tuple[
                            InstrumentTradeoffDecision,
                            InstrumentTradeoffDecision,
                            InstrumentTradeoffDecision,
                        ],
                        tuple(
                            item for item in decisions if item.candidate == candidate
                        ),
                    ),
                )
                for candidate in (Decimal("0.25"), Decimal("0.50"))
            ),
        )
        selected = select_development_candidate(*candidate_decisions)
        if selected == "MECHANISM_IMPLEMENTATION_ANOMALY":
            raise RuntimeError("MECHANISM_IMPLEMENTATION_ANOMALY")
        reason = (
            "Both candidates passed; the preregistered smaller-change rule "
            "selects 0.25."
            if selected == "0.25"
            and all(
                item.state == "MULTI_INSTRUMENT_TRADEOFF_CRITERION_PASS"
                for item in candidate_decisions
            )
            else "Candidate 0.25 alone satisfied the preregistered tradeoff criterion."
            if selected == "0.25"
            else "Candidate 0.50 alone satisfied the preregistered tradeoff criterion."
            if selected == "0.50"
            else "Neither candidate satisfied the preregistered tradeoff criterion."
        )
        source_paths = (
            ROOT / "quantos/strategy/research/exposure_control.py",
            ROOT / "quantos/backtest/service.py",
            ROOT / "quantos/backtest/data_feed.py",
            ROOT / "quantos/research/exposure_control_development_evaluation_models.py",
            ROOT / "scripts/execute_exposure_control_development.py",
        )
        source_hashes = {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in source_paths
        }
        evaluation = finalize_evaluation(
            {
                "hypothesis_hash": protocol.hypothesis_hash,
                "ledger_hash": protocol.ledger_hash,
                "semantic_specification_hash": protocol.semantic_specification_hash,
                "readiness_amendment_hash": protocol.readiness_amendment_hash,
                "development_protocol_hash": protocol.protocol_hash,
                "development_snapshot_hash": development_snapshot.snapshot_hash,
                "strategy_version_id": version.strategy_version_id,
                "strategy_version_status": "TESTING",
                "candidate_parameter_hashes": tuple(
                    parameter_hashes[item] for item in CANDIDATES
                ),
                "benchmark_identity": "fully_invested_buy_and_hold@1.0.0",
                "universe": ("SPY", "QQQ", "IWM"),
                "formal_strategy_runs": formal_strategy_facts,
                "formal_benchmark_runs": formal_benchmark_facts,
                "replay_strategy_runs": replay_strategy_facts,
                "replay_benchmark_runs": replay_benchmark_facts,
                "baseline_identity_verified": baseline_verified,
                "raw_regime_identity": raw_identity,
                "exposure_ordering": ordering,
                "candidate_deltas": deltas,
                "tradeoff_decisions": decisions,
                "candidate_decisions": candidate_decisions,
                "anomaly_state": "NO_IMPLEMENTATION_ANOMALY",
                "selected_candidate": selected,
                "selection_rationale": reason,
                "cross_hypothesis_contamination_disclosure": (
                    "2010-2017 was observed under Hypotheses 1 and 2.",
                    "Reuse was preregistered before Exposure Control execution.",
                    "The Development dataset is not globally unseen.",
                ),
                "development_state": ("OBSERVED_FOR_EXPOSURE_CONTROL_DEVELOPMENT"),
                "logical_observations": 1,
                "validation_state": "NOT_EXECUTED_FOR_EXPOSURE_CONTROL",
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
            raise RuntimeError("M1-32 evaluation disk reload differs.")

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
            raise RuntimeError("M1-32 persistence deltas are invalid.")
        version_after = await versions.get_by_id(STRATEGY_VERSION_ID)
        if version_after is None or version_after.status is not StrategyStatus.TESTING:
            raise RuntimeError("Exposure Control StrategyVersion status changed.")
    finally:
        await resources.engine.dispose()

    if _historical_hashes() != historical_before:
        raise RuntimeError("Historical authority artifacts changed during M1-32.")
    if _core_data_metadata() != data_before:
        raise RuntimeError("Market or reference data changed during M1-32.")
    if _snapshot_count() != snapshot_count_before:
        raise RuntimeError("M1-32 created a prohibited Dataset Snapshot.")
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
