"""Sealed Benchmark-first orchestration for the 2025 strict holdout."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from quantos.backtest import (
    BacktestConfig,
    BacktestMetrics,
    BacktestQueryService,
    BacktestResultService,
    BacktestService,
    GovernedBacktestExecution,
    PersistedBacktestResult,
)
from quantos.core.enums import BacktestRunStatus
from quantos.core.time import utc_now
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_dataset_models import (
    BoundHoldoutDataset,
    HoldoutDatasetQualification,
)
from quantos.research.holdout_execution_artifacts import (
    StrictHoldoutExecutionArtifactStore,
)
from quantos.research.holdout_execution_models import (
    BoundHoldoutExecutionAuthorization,
    CapitalAllocationFacts,
    HoldoutEvaluationAttempt,
    HoldoutEvaluationCompletion,
    HoldoutExecutionRound,
    StrictHoldoutEvaluationResult,
    StrictHoldoutExecutionSeal,
    StrictHoldoutObservationRecord,
    StrictHoldoutRunFacts,
    compare_holdout_runs,
)
from quantos.research.holdout_models import StrictHoldoutResearchProtocol


@dataclass(frozen=True, slots=True)
class CompletedHoldoutRun:
    governed: GovernedBacktestExecution
    receipt: PersistedBacktestResult
    metrics: BacktestMetrics


class HoldoutRunBackend(Protocol):
    async def execute_benchmark(self) -> StrictHoldoutRunFacts: ...

    async def execute_strategy(self) -> StrictHoldoutRunFacts: ...


class GovernedHoldoutRunBackend:
    """Dedicated adapter over the normal Runtime→Risk→Execution→Metrics path."""

    def __init__(
        self,
        *,
        backtests: BacktestService,
        results: BacktestResultService,
        queries: BacktestQueryService,
        strategy_version_id: UUID,
        benchmark_version_id: UUID,
        snapshot_id: UUID,
        config: BacktestConfig,
        corporate_action_schedule_count: int,
    ) -> None:
        self._backtests = backtests
        self._results = results
        self._queries = queries
        self._strategy_version_id = strategy_version_id
        self._benchmark_version_id = benchmark_version_id
        self._snapshot_id = snapshot_id
        self._config = config
        self._corporate_action_schedule_count = corporate_action_schedule_count

    async def execute_benchmark(self) -> StrictHoldoutRunFacts:
        return await self._execute(self._benchmark_version_id, "Benchmark")

    async def execute_strategy(self) -> StrictHoldoutRunFacts:
        return await self._execute(self._strategy_version_id, "Strategy")

    async def _execute(self, version_id: UUID, label: str) -> StrictHoldoutRunFacts:
        governed = await self._backtests.execute_strategy_version(
            strategy_version_id=version_id,
            dataset_snapshot_id=self._snapshot_id,
            config=self._config,
        )
        receipt = await self._results.persist(
            execution=governed.execution,
            run_input=governed.run_input,
            strategy_version=governed.strategy_version,
        )
        if governed.execution.result.status is not BacktestRunStatus.SUCCEEDED:
            raise ResearchProtocolError(f"{label} failed inside sealed execution.")
        metrics = await self._queries.get_metrics(receipt.run_id)
        if metrics is None:
            raise ResearchProtocolError(f"{label} Metrics are unavailable.")
        return build_holdout_run_facts(
            CompletedHoldoutRun(governed=governed, receipt=receipt, metrics=metrics),
            corporate_action_schedule_count=self._corporate_action_schedule_count,
        )


def build_holdout_run_facts(
    completed: CompletedHoldoutRun,
    *,
    corporate_action_schedule_count: int,
) -> StrictHoldoutRunFacts:
    execution = completed.governed.execution
    result = execution.result
    metrics = completed.metrics
    entry = next(
        (
            item
            for item in execution.position_sizing_decisions
            if item.target_percent > Decimal("0") and item.delta_quantity > Decimal("0")
        ),
        None,
    )
    minimum_cash = min(
        (item.cash for item in execution.equity_points),
        default=result.ending_cash,
    )
    if entry is None:
        allocation = CapitalAllocationFacts(
            initial_allocation_target=None,
            first_sized_quantity=None,
            first_execution_notional=None,
            post_entry_cash=None,
            deployed_capital_ratio=None,
            minimum_cash=minimum_cash,
            lot_size=None,
        )
    else:
        post_entry = next(
            item
            for item in execution.equity_points
            if item.timestamp == entry.timestamp
        )
        first_notional = entry.delta_quantity * entry.simulated_price
        allocation = CapitalAllocationFacts(
            initial_allocation_target=entry.target_percent,
            first_sized_quantity=entry.sized_target_quantity,
            first_execution_notional=first_notional,
            post_entry_cash=post_entry.cash,
            deployed_capital_ratio=first_notional / entry.pre_trade_equity,
            minimum_cash=minimum_cash,
            lot_size=entry.lot_size,
        )
    intent_times = {
        item.order.order_id: item.intent_created_at for item in execution.orders
    }
    same_bar_safe = all(
        item.trade.order_id in intent_times
        and item.trade.timestamp > intent_times[item.trade.order_id]
        for item in execution.trades
    )
    final = execution.final_portfolio
    conservation = final.equity - final.initial_cash == (
        final.realized_pnl + final.unrealized_pnl + final.dividend_income
    )
    if not same_bar_safe or not conservation:
        raise ResearchProtocolError("Formal run violated an execution invariant.")
    if result.result_hash is None or completed.receipt.metrics_hash is None:
        raise ResearchProtocolError("Completed formal run lacks deterministic hashes.")
    return StrictHoldoutRunFacts(
        run_id=result.run_id,
        started_at=result.started_at,
        finished_at=result.finished_at,
        input_hash=completed.governed.run_input.input_hash,
        result_hash=result.result_hash,
        metrics_hash=metrics.metrics_hash,
        processed_bars=result.processed_bars,
        trades=metrics.trades_count,
        ending_equity=metrics.end_equity,
        total_return=metrics.total_return,
        annualized_return=metrics.annualized_return,
        max_drawdown=metrics.max_drawdown,
        annualized_volatility=metrics.annualized_volatility,
        sharpe_ratio=metrics.sharpe_ratio,
        turnover=metrics.turnover,
        total_commission=result.total_commission,
        total_slippage_cost=result.total_slippage_cost,
        total_execution_cost=result.total_execution_cost,
        dividend_income=result.dividend_income,
        corporate_action_schedule_count=corporate_action_schedule_count,
        corporate_actions_applied=result.corporate_actions_applied,
        dividends_applied=result.dividends_applied,
        splits_applied=result.splits_applied,
        realized_pnl=result.realized_pnl,
        unrealized_pnl=result.unrealized_pnl,
        initial_cash=final.initial_cash,
        ending_cash=result.ending_cash,
        market_value=result.market_value,
        capital_allocation=allocation,
        same_bar_safe=True,
        portfolio_conservation=True,
    )


@dataclass(frozen=True, slots=True)
class FormalHoldoutOutcome:
    result: StrictHoldoutEvaluationResult
    observation: StrictHoldoutObservationRecord
    completion: HoldoutEvaluationCompletion


class StrictHoldoutExecutionService:
    """Return performance facts only after the whole sealed pair completes."""

    def __init__(
        self,
        *,
        backend: HoldoutRunBackend,
        artifacts: StrictHoldoutExecutionArtifactStore,
    ) -> None:
        self._backend = backend
        self._artifacts = artifacts

    async def execute_formal(
        self,
        *,
        protocol: StrictHoldoutResearchProtocol,
        qualification: HoldoutDatasetQualification,
        binding: BoundHoldoutDataset,
        authorization: BoundHoldoutExecutionAuthorization,
        seal: StrictHoldoutExecutionSeal,
        corporate_action_schedule_count: int,
    ) -> FormalHoldoutOutcome:
        if not self._artifacts.is_empty():
            raise ResearchProtocolError(
                "A prior strict Holdout attempt or result already exists."
            )
        authorization.require_exact_binding(protocol, qualification, binding)
        seal.require_current(protocol, qualification, binding, authorization)
        self._artifacts.write_authorization(authorization)
        self._artifacts.write_seal(seal)
        attempt = HoldoutEvaluationAttempt.create(
            authorization_hash=authorization.authorization_hash,
            seal_hash=seal.seal_hash,
            started_at=utc_now(),
        )
        self._artifacts.write_attempt(attempt)

        benchmark = await self._backend.execute_benchmark()
        strategy = await self._backend.execute_strategy()
        if (
            benchmark.corporate_action_schedule_count != corporate_action_schedule_count
            or strategy.corporate_action_schedule_count
            != corporate_action_schedule_count
        ):
            raise ResearchProtocolError("Frozen action schedule count changed.")
        if (
            benchmark.started_at < seal.sealed_at
            or strategy.started_at < seal.sealed_at
        ):
            raise ResearchProtocolError("Execution began before the formal seal.")
        if benchmark.processed_bars != qualification.expected_sessions or (
            strategy.processed_bars != qualification.expected_sessions
        ):
            raise ResearchProtocolError(
                "Formal run coverage differs from qualification."
            )
        if (
            benchmark.capital_allocation.initial_allocation_target != Decimal("1")
            or benchmark.capital_allocation.first_sized_quantity is None
        ):
            raise ResearchProtocolError(
                "Benchmark did not perform its frozen allocation."
            )
        comparison = compare_holdout_runs(strategy, benchmark)
        formal = StrictHoldoutEvaluationResult.create(
            round_type=HoldoutExecutionRound.FORMAL_HOLDOUT_EXECUTION,
            created_at=utc_now(),
            seal=seal,
            benchmark=benchmark,
            strategy=strategy,
            comparison=comparison,
        )
        self._artifacts.write_formal_result(formal)
        observation = StrictHoldoutObservationRecord.create(
            result=formal,
            seal=seal,
            observed_at=utc_now(),
        )
        self._artifacts.write_observation(observation)
        completion = HoldoutEvaluationCompletion.create(
            attempt=attempt,
            result=formal,
            observation=observation,
            completed_at=utc_now(),
        )
        self._artifacts.write_completion(completion)
        return FormalHoldoutOutcome(formal, observation, completion)

    async def execute_replay(
        self,
        *,
        protocol: StrictHoldoutResearchProtocol,
        qualification: HoldoutDatasetQualification,
        binding: BoundHoldoutDataset,
        authorization: BoundHoldoutExecutionAuthorization,
        seal: StrictHoldoutExecutionSeal,
        corporate_action_schedule_count: int,
    ) -> StrictHoldoutEvaluationResult:
        authorization.require_exact_binding(protocol, qualification, binding)
        seal.require_current(protocol, qualification, binding, authorization)
        self._artifacts.load_completion()
        formal = self._artifacts.load_formal_result()
        self._artifacts.load_observation()
        if self._artifacts.observation_count() != 1:
            raise ResearchProtocolError("First-observation cardinality changed.")

        benchmark = await self._backend.execute_benchmark()
        strategy = await self._backend.execute_strategy()
        if (
            benchmark.corporate_action_schedule_count != corporate_action_schedule_count
            or strategy.corporate_action_schedule_count
            != corporate_action_schedule_count
        ):
            raise ResearchProtocolError("Replay action schedule count changed.")
        replay = StrictHoldoutEvaluationResult.create(
            round_type=HoldoutExecutionRound.DETERMINISTIC_REPLAY,
            created_at=utc_now(),
            seal=seal,
            benchmark=benchmark,
            strategy=strategy,
            comparison=compare_holdout_runs(strategy, benchmark),
        )
        if replay.result_hash != formal.result_hash:
            raise ResearchProtocolError("Strict Holdout deterministic replay diverged.")
        run_ids = {
            formal.benchmark.run_id,
            formal.strategy.run_id,
            replay.benchmark.run_id,
            replay.strategy.run_id,
        }
        if len(run_ids) != 4:
            raise ResearchProtocolError("Formal and replay Run IDs are not distinct.")
        self._artifacts.write_replay_result(replay)
        if self._artifacts.observation_count() != 1:
            raise ResearchProtocolError("Replay created another first-observation.")
        return replay
