"""Deterministic Bar-driven simulation with risk, execution, and accounting."""

from dataclasses import dataclass
from datetime import datetime

import structlog

from quantos.backtest.clock import BacktestClock
from quantos.backtest.collector import BacktestOutputCollector
from quantos.backtest.context import BacktestContext
from quantos.backtest.corporate_actions import (
    CORPORATE_ACTION_ACCOUNTING_VERSION,
    CorporateActionLedger,
)
from quantos.backtest.costs import ExecutionCostProvenance, SimulatedFill
from quantos.backtest.data_feed import BacktestDataFeed
from quantos.backtest.exceptions import (
    BacktestConfigurationError,
    BacktestStrategyError,
)
from quantos.backtest.execution import ExecutionSimulator
from quantos.backtest.hashing import (
    compute_backtest_input_hash,
    compute_backtest_result_hash,
)
from quantos.backtest.history import HistoryBuffer, build_timestamp_batches
from quantos.backtest.models import (
    BacktestOrderRecord,
    BacktestPortfolioSnapshot,
    BacktestRunInput,
    BacktestRunResult,
    BacktestTraceEntry,
    BacktestTradeRecord,
)
from quantos.backtest.performance_models import (
    CorporateActionAppliedEvent,
    EquityPoint,
    RealizedPnLEvent,
)
from quantos.backtest.portfolio import PortfolioAccounting
from quantos.backtest.risk import BacktestRiskGate
from quantos.backtest.sizing import (
    BacktestTargetPercentRequest,
    PositionSizingDecision,
)
from quantos.backtest.strategy import (
    BacktestStrategy,
    BacktestStrategyCapabilities,
)
from quantos.core.enums import (
    BacktestRunStatus,
    CorporateActionType,
    OrderIntentType,
    OrderStatus,
    StrategyStatus,
)
from quantos.core.models import OrderIntent, RiskDecision, Signal, StrategyVersion
from quantos.core.time import utc_now
from quantos.data.calendar import TradingSession
from quantos.data.provider import DataProvider
from quantos.data.snapshot import DatasetSnapshot
from quantos.strategy.runtime.exceptions import StrategyHistoryRequirementError

_LOGGER = structlog.get_logger(__name__)
_RUNNABLE_STATUSES = frozenset(
    {
        StrategyStatus.TESTING,
        StrategyStatus.BACKTESTED,
        StrategyStatus.PAPER,
        StrategyStatus.APPROVED,
        StrategyStatus.PAUSED,
    }
)


@dataclass(frozen=True, slots=True)
class BacktestExecution:
    """Bounded in-memory simulation detail for deterministic verification."""

    result: BacktestRunResult
    trace: tuple[BacktestTraceEntry, ...]
    signals: tuple[Signal, ...]
    order_intents: tuple[OrderIntent, ...]
    risk_decisions: tuple[RiskDecision, ...]
    position_sizing_decisions: tuple[PositionSizingDecision, ...]
    orders: tuple[BacktestOrderRecord, ...]
    trades: tuple[BacktestTradeRecord, ...]
    final_portfolio: BacktestPortfolioSnapshot
    equity_points: tuple[EquityPoint, ...]
    realized_pnl_events: tuple[RealizedPnLEvent, ...]
    corporate_action_events: tuple[CorporateActionAppliedEvent, ...]
    trading_sessions: tuple[TradingSession, ...]
    exchanges: tuple[str, ...]
    simulated_fills: tuple[SimulatedFill, ...]
    execution_cost_provenance: ExecutionCostProvenance


class BacktestEngine:
    """Run a governed strategy over one frozen Dataset Snapshot."""

    def __init__(
        self,
        data_provider: DataProvider,
        *,
        corporate_action_ledger: CorporateActionLedger | None = None,
    ) -> None:
        self._feed = BacktestDataFeed(data_provider)
        self._corporate_action_ledger = (
            corporate_action_ledger or CorporateActionLedger.none()
        )

    async def run(
        self,
        *,
        run_input: BacktestRunInput,
        snapshot: DatasetSnapshot,
        strategy_version: StrategyVersion,
        strategy: BacktestStrategy,
        capabilities: BacktestStrategyCapabilities | None = None,
        minimum_history_bars: int = 0,
    ) -> BacktestRunResult:
        execution = await self.execute(
            run_input=run_input,
            snapshot=snapshot,
            strategy_version=strategy_version,
            strategy=strategy,
            capabilities=capabilities,
            minimum_history_bars=minimum_history_bars,
        )
        return execution.result

    async def execute(
        self,
        *,
        run_input: BacktestRunInput,
        snapshot: DatasetSnapshot,
        strategy_version: StrategyVersion,
        strategy: BacktestStrategy,
        capabilities: BacktestStrategyCapabilities | None = None,
        minimum_history_bars: int = 0,
    ) -> BacktestExecution:
        validate_strategy_version(strategy_version)
        validate_run_input(run_input, snapshot, strategy_version)
        prepared = await self._feed.prepare(snapshot=snapshot, config=run_input.config)
        action_ledger = self._corporate_action_ledger
        if (
            action_ledger.provenance.mode
            is not run_input.config.corporate_action_accounting
            or action_ledger.provenance.component_hash
            != run_input.corporate_action_component_hash
        ):
            raise BacktestConfigurationError(
                "Corporate Action ledger differs from the canonical run input."
            )
        started_at = utc_now()
        clock = BacktestClock()
        clock.start()
        collector = BacktestOutputCollector(
            trading_sessions=prepared.trading_sessions,
            exchanges=prepared.exchanges,
        )
        portfolio = PortfolioAccounting(
            run_input.config.initial_cash, run_input.config.base_currency
        )
        simulator = ExecutionSimulator(run_input.config.execution_costs)
        risk_gate = BacktestRiskGate(
            strategy_version=strategy_version,
            instruments=prepared.instruments,
            position_sizing_mode=run_input.config.position_sizing_mode,
        )
        processed_bars = 0
        action_ledger.prepare(
            start=run_input.config.start,
            end=run_input.config.end,
            sessions=prepared.trading_sessions,
            instruments=prepared.instruments,
            base_currency=run_input.config.base_currency,
        )
        regular_sessions = tuple(
            session
            for session in prepared.trading_sessions
            if session.session_name == "regular"
        )
        try:
            history_buffer = HistoryBuffer(
                snapshot.scope.instruments, run_input.config.timeframe
            )
            for warmup_batch in build_timestamp_batches(prepared.warmup_bars):
                history_buffer.append_batch(
                    warmup_batch,
                    visible_at=run_input.config.start,
                )
            tradable_batches = build_timestamp_batches(prepared.bars)
        except Exception as error:
            return self._failed(
                run_input,
                started_at,
                processed_bars,
                collector,
                simulator,
                portfolio.snapshot(),
                callback="execution",
                error=error,
            )
        _validate_history_requirement(
            history_buffer,
            snapshot,
            cutoff=run_input.config.start,
            minimum_history_bars=minimum_history_bars,
        )
        context = BacktestContext(
            clock=clock,
            config=run_input.config,
            dataset_provenance=prepared.provenance,
            strategy_version=strategy_version,
            allowed_instruments=prepared.instruments,
            collector=collector,
            portfolio_snapshot=portfolio.snapshot(),
            history_buffer=history_buffer,
            supports_history=(
                True if capabilities is None else capabilities.supports_history
            ),
            supports_indicators=(
                True if capabilities is None else capabilities.supports_indicators
            ),
            emits_signals=(
                True if capabilities is None else capabilities.emits_signals
            ),
            emits_order_intents=(
                True if capabilities is None else capabilities.emits_order_intents
            ),
            pending_orders_provider=lambda: simulator.eligible_pending_orders,
        )
        instruments = {
            (item.symbol, item.exchange): item for item in prepared.instruments
        }
        try:
            await strategy.on_start(context)
        except Exception as error:
            return self._failed(
                run_input,
                started_at,
                processed_bars,
                collector,
                simulator,
                portfolio.snapshot(),
                callback="on_start",
                error=error,
            )

        for batch in tradable_batches:
            failure_stage = "execution"
            try:
                clock.advance_to(batch.timestamp)
                exchanges_at_timestamp = sorted({bar.exchange for bar in batch.bars})
                for exchange in exchanges_at_timestamp:
                    matching_sessions = tuple(
                        session
                        for session in regular_sessions
                        if session.exchange == exchange
                        and batch.timestamp.astimezone(session.open_time.tzinfo).date()
                        == session.trading_date
                    )
                    if len(matching_sessions) != 1:
                        raise BacktestConfigurationError(
                            "Bar timestamp has no unique frozen trading session."
                        )
                    session = matching_sessions[0]
                    for scheduled_action in action_ledger.actions_for(
                        exchange=exchange,
                        trading_date=session.trading_date,
                    ):
                        if scheduled_action.action.action_type in {
                            CorporateActionType.SPLIT,
                            CorporateActionType.REVERSE_SPLIT,
                        } and simulator.has_pending(
                            symbol=scheduled_action.action.symbol,
                            exchange=scheduled_action.action.exchange,
                        ):
                            raise BacktestConfigurationError(
                                "Pending order exists at a split boundary."
                            )
                        applied_event = portfolio.apply_corporate_action(
                            scheduled_action,
                            sequence=len(collector.corporate_action_events) + 1,
                        )
                        collector.add_corporate_action_event(applied_event)
                        action_ledger.mark_applied(scheduled_action)
                for bar in batch.bars:
                    collector.record_bar(bar)
                for bar in batch.bars:
                    for pending in simulator.eligible_executions(bar):
                        if isinstance(pending, BacktestTargetPercentRequest):
                            portfolio.mark(bar)
                            target_outcome = simulator.execute_target_percent(
                                pending, bar, portfolio.snapshot()
                            )
                            collector.record_event(
                                f"position_sizing_{target_outcome.decision.status.value}",
                                bar.symbol,
                                bar.timestamp,
                            )
                            trade_record = target_outcome.trade
                            rejected = (
                                target_outcome.order is not None
                                and target_outcome.order.order.status
                                is OrderStatus.REJECTED
                            )
                        else:
                            outcome = simulator.execute(
                                pending, bar, portfolio.snapshot()
                            )
                            trade_record = outcome.trade
                            rejected = (
                                outcome.order.order.status is OrderStatus.REJECTED
                            )
                        if trade_record is None:
                            if rejected:
                                collector.record_event(
                                    "order_rejected", bar.symbol, bar.timestamp
                                )
                            continue
                        realized_event = portfolio.apply_trade(
                            trade_record.trade, exchange=trade_record.exchange
                        )
                        if realized_event is not None:
                            collector.add_realized_pnl_event(realized_event)
                        collector.record_event(
                            "order_filled", bar.symbol, bar.timestamp
                        )
                        collector.record_event("trade", bar.symbol, bar.timestamp)

                for bar in batch.bars:
                    portfolio.mark(bar)
                    collector.record_event("portfolio_mark", bar.symbol, bar.timestamp)
                current_portfolio = portfolio.snapshot()
                history_buffer.append_batch(batch, visible_at=batch.timestamp)

                for bar in batch.bars:
                    context._begin_bar(
                        bar,
                        instruments[(bar.symbol, bar.exchange)],
                        current_portfolio,
                    )
                    checkpoint = collector.checkpoint()
                    first_new_intent = len(collector.order_intents)
                    failure_stage = "on_bar"
                    try:
                        await strategy.on_bar(context, bar)
                    except Exception:
                        collector.rollback(checkpoint)
                        raise
                    failure_stage = "execution"

                    for intent in collector.order_intents[first_new_intent:]:
                        evaluation = risk_gate.evaluate(
                            intent,
                            timestamp=bar.timestamp,
                            portfolio=current_portfolio,
                        )
                        collector.add_risk_decision(
                            evaluation.decision, symbol=intent.symbol
                        )
                        if not evaluation.passed:
                            continue
                        if evaluation.instrument is None:
                            raise RuntimeError(
                                "A PASS risk decision did not resolve an Instrument."
                            )
                        if intent.intent_type is OrderIntentType.TARGET_PERCENT:
                            simulator.submit_target_percent(
                                intent,
                                evaluation.decision,
                                evaluation.instrument,
                                run_input.config.timeframe,
                            )
                            event_type = "position_sizing_requested"
                        else:
                            simulator.submit(
                                intent,
                                evaluation.decision,
                                evaluation.instrument,
                                run_input.config.timeframe,
                            )
                            event_type = "order_created"
                        collector.record_event(
                            event_type, intent.symbol, intent.created_at
                        )
                    processed_bars += 1
                point_snapshot = portfolio.snapshot()
                collector.add_equity_point(
                    EquityPoint(
                        timestamp=batch.timestamp,
                        cash=point_snapshot.cash,
                        market_value=point_snapshot.market_value,
                        equity=point_snapshot.equity,
                        realized_pnl=point_snapshot.realized_pnl,
                        unrealized_pnl=point_snapshot.unrealized_pnl,
                        dividend_income=point_snapshot.dividend_income,
                    )
                )
            except Exception as error:
                return self._failed(
                    run_input,
                    started_at,
                    processed_bars,
                    collector,
                    simulator,
                    portfolio.snapshot(),
                    callback=failure_stage,
                    error=error,
                )

        final_timestamp = prepared.bars[-1].timestamp
        for cancelled in simulator.cancel_all(final_timestamp):
            collector.record_event(
                "order_cancelled", cancelled.order.symbol, final_timestamp
            )
        for cancelled_request in simulator.cancel_target_requests():
            collector.record_event(
                "position_sizing_request_cancelled",
                cancelled_request.symbol,
                final_timestamp,
            )
        final_portfolio = portfolio.snapshot()
        context._finish(final_portfolio)
        checkpoint = collector.checkpoint()
        try:
            await strategy.on_finish(context)
        except Exception as error:
            collector.rollback(checkpoint)
            return self._failed(
                run_input,
                started_at,
                processed_bars,
                collector,
                simulator,
                final_portfolio,
                callback="on_finish",
                error=error,
            )

        result_hash = compute_backtest_result_hash(
            signals=collector.signals,
            order_intents=collector.order_intents,
            risk_decisions=collector.risk_decisions,
            position_sizing_decisions=simulator.sizing_decisions,
            orders=simulator.orders,
            trades=simulator.trades,
            final_portfolio=final_portfolio,
            processed_bars=processed_bars,
            corporate_action_events=collector.corporate_action_events,
        )
        result = self._result(
            run_input=run_input,
            started_at=started_at,
            processed_bars=processed_bars,
            collector=collector,
            simulator=simulator,
            portfolio=final_portfolio,
            status=BacktestRunStatus.SUCCEEDED,
            result_hash=result_hash,
        )
        return self._execution(result, collector, simulator, final_portfolio)

    @classmethod
    def _failed(
        cls,
        run_input: BacktestRunInput,
        started_at: datetime,
        processed_bars: int,
        collector: BacktestOutputCollector,
        simulator: ExecutionSimulator,
        portfolio: BacktestPortfolioSnapshot,
        *,
        callback: str,
        error: Exception,
    ) -> BacktestExecution:
        _LOGGER.error(
            "backtest_execution_failed",
            run_id=str(run_input.run_id),
            callback=callback,
            exception_type=type(error).__name__,
        )
        result = cls._result(
            run_input=run_input,
            started_at=started_at,
            processed_bars=processed_bars,
            collector=collector,
            simulator=simulator,
            portfolio=portfolio,
            status=BacktestRunStatus.FAILED,
            error_code=(
                "strategy_execution_failed"
                if callback in {"on_start", "on_bar", "on_finish"}
                else "backtest_execution_failed"
            ),
            error_message=(
                "A strategy callback failed safely."
                if callback in {"on_start", "on_bar", "on_finish"}
                else "Backtest execution failed safely."
            ),
        )
        return cls._execution(result, collector, simulator, portfolio)

    @staticmethod
    def _result(
        *,
        run_input: BacktestRunInput,
        started_at: datetime,
        processed_bars: int,
        collector: BacktestOutputCollector,
        simulator: ExecutionSimulator,
        portfolio: BacktestPortfolioSnapshot,
        status: BacktestRunStatus,
        result_hash: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> BacktestRunResult:
        orders = simulator.orders
        return BacktestRunResult(
            run_id=run_input.run_id,
            input_hash=run_input.input_hash,
            strategy_version_id=run_input.strategy_version_id,
            dataset_snapshot_id=run_input.dataset_snapshot_id,
            status=status,
            started_at=started_at,
            finished_at=utc_now(),
            processed_bars=processed_bars,
            emitted_signals=len(collector.signals),
            emitted_order_intents=len(collector.order_intents),
            risk_passed_intents=sum(
                item.decision.value == "pass" for item in collector.risk_decisions
            ),
            risk_rejected_intents=sum(
                item.decision.value == "reject" for item in collector.risk_decisions
            ),
            orders_created=len(orders),
            orders_filled=sum(
                item.order.status is OrderStatus.FILLED for item in orders
            ),
            orders_rejected=sum(
                item.order.status is OrderStatus.REJECTED for item in orders
            ),
            orders_cancelled=sum(
                item.order.status is OrderStatus.CANCELLED for item in orders
            ),
            trades_count=len(simulator.trades),
            ending_cash=portfolio.cash,
            market_value=portfolio.market_value,
            ending_equity=portfolio.equity,
            realized_pnl=portfolio.realized_pnl,
            unrealized_pnl=portfolio.unrealized_pnl,
            dividend_income=portfolio.dividend_income,
            corporate_action_accounting=(run_input.config.corporate_action_accounting),
            corporate_action_accounting_version=(CORPORATE_ACTION_ACCOUNTING_VERSION),
            corporate_action_component_hash=(run_input.corporate_action_component_hash),
            corporate_actions_applied=len(collector.corporate_action_events),
            dividends_applied=sum(
                item.action_type is CorporateActionType.CASH_DIVIDEND
                for item in collector.corporate_action_events
            ),
            splits_applied=sum(
                item.action_type
                in {CorporateActionType.SPLIT, CorporateActionType.REVERSE_SPLIT}
                for item in collector.corporate_action_events
            ),
            open_positions_count=len(portfolio.positions),
            total_commission=simulator.total_commission,
            total_slippage_cost=simulator.total_slippage_cost,
            total_execution_cost=simulator.total_execution_cost,
            error_code=error_code,
            error_message=error_message,
            result_hash=result_hash,
        )

    @staticmethod
    def _execution(
        result: BacktestRunResult,
        collector: BacktestOutputCollector,
        simulator: ExecutionSimulator,
        portfolio: BacktestPortfolioSnapshot,
    ) -> BacktestExecution:
        return BacktestExecution(
            result=result,
            trace=collector.trace,
            signals=collector.signals,
            order_intents=collector.order_intents,
            risk_decisions=collector.risk_decisions,
            position_sizing_decisions=simulator.sizing_decisions,
            orders=simulator.orders,
            trades=simulator.trades,
            final_portfolio=portfolio,
            equity_points=collector.equity_points,
            realized_pnl_events=collector.realized_pnl_events,
            corporate_action_events=collector.corporate_action_events,
            trading_sessions=collector.trading_sessions,
            exchanges=collector.exchanges,
            simulated_fills=simulator.fills,
            execution_cost_provenance=simulator.cost_provenance,
        )


def _validate_history_requirement(
    history_buffer: HistoryBuffer,
    snapshot: DatasetSnapshot,
    *,
    cutoff: datetime,
    minimum_history_bars: int,
) -> None:
    if (
        isinstance(minimum_history_bars, bool)
        or not isinstance(minimum_history_bars, int)
        or minimum_history_bars < 0
    ):
        raise StrategyHistoryRequirementError(
            "Minimum history bars must be a non-negative integer."
        )
    for instrument in snapshot.scope.instruments:
        available = history_buffer.count(
            instrument,
            cutoff=cutoff,
            include_current=False,
            timeframe=snapshot.scope.timeframe,
        )
        if available < minimum_history_bars:
            raise StrategyHistoryRequirementError(
                "Dataset Snapshot does not satisfy the runtime history requirement."
            )


def validate_strategy_version(version: StrategyVersion) -> None:
    if version.status not in _RUNNABLE_STATUSES:
        raise BacktestStrategyError(
            "Strategy version status is not eligible for a new backtest."
        )
    if (
        version.spec_hash is None
        or version.code_hash is None
        or version.git_commit is None
    ):
        raise BacktestStrategyError(
            "Strategy version provenance is incomplete for reproducible backtesting."
        )


def validate_run_input(
    run_input: BacktestRunInput,
    snapshot: DatasetSnapshot,
    version: StrategyVersion,
) -> None:
    if run_input.strategy_version_id != version.strategy_version_id:
        raise BacktestStrategyError("Run input is bound to another strategy version.")
    if (
        run_input.strategy_spec_hash != version.spec_hash
        or run_input.strategy_code_hash != version.code_hash
        or run_input.git_commit != version.git_commit
    ):
        raise BacktestStrategyError(
            "Run input strategy provenance differs from the authoritative version."
        )
    if (
        run_input.dataset_snapshot_id != snapshot.snapshot_id
        or run_input.dataset_snapshot_hash != snapshot.snapshot_hash
    ):
        raise BacktestConfigurationError(
            "Run input dataset provenance differs from the bound snapshot."
        )
    expected = compute_backtest_input_hash(
        strategy_version_id=version.strategy_version_id,
        strategy_spec_hash=version.spec_hash,
        strategy_code_hash=version.code_hash,
        git_commit=version.git_commit,
        runtime_id=run_input.runtime_id,
        runtime_version=run_input.runtime_version,
        runtime_parameter_hash=run_input.runtime_parameter_hash,
        dataset_snapshot_id=snapshot.snapshot_id,
        dataset_snapshot_hash=snapshot.snapshot_hash,
        corporate_action_component_hash=run_input.corporate_action_component_hash,
        config=run_input.config,
    )
    if run_input.input_hash != expected:
        raise BacktestConfigurationError("Run input hash is inconsistent.")
