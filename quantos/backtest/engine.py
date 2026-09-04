"""Deterministic Bar-driven backtest lifecycle without execution simulation."""

from dataclasses import dataclass
from datetime import datetime

import structlog

from quantos.backtest.clock import BacktestClock
from quantos.backtest.collector import BacktestOutputCollector
from quantos.backtest.context import BacktestContext
from quantos.backtest.data_feed import BacktestDataFeed
from quantos.backtest.exceptions import (
    BacktestConfigurationError,
    BacktestStrategyError,
)
from quantos.backtest.hashing import (
    compute_backtest_input_hash,
    compute_backtest_result_hash,
)
from quantos.backtest.models import (
    BacktestRunInput,
    BacktestRunResult,
    BacktestTraceEntry,
)
from quantos.backtest.strategy import BacktestStrategy
from quantos.core.enums import BacktestRunStatus, StrategyStatus
from quantos.core.models import OrderIntent, Signal, StrategyVersion
from quantos.core.time import utc_now
from quantos.data.provider import DataProvider
from quantos.data.snapshot import DatasetSnapshot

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
    """Internal bounded execution detail used for deterministic verification."""

    result: BacktestRunResult
    trace: tuple[BacktestTraceEntry, ...]
    signals: tuple[Signal, ...]
    order_intents: tuple[OrderIntent, ...]


class BacktestEngine:
    """Run a governed strategy over a single validated frozen dataset."""

    def __init__(self, data_provider: DataProvider) -> None:
        self._feed = BacktestDataFeed(data_provider)

    async def run(
        self,
        *,
        run_input: BacktestRunInput,
        snapshot: DatasetSnapshot,
        strategy_version: StrategyVersion,
        strategy: BacktestStrategy,
    ) -> BacktestRunResult:
        execution = await self.execute(
            run_input=run_input,
            snapshot=snapshot,
            strategy_version=strategy_version,
            strategy=strategy,
        )
        return execution.result

    async def execute(
        self,
        *,
        run_input: BacktestRunInput,
        snapshot: DatasetSnapshot,
        strategy_version: StrategyVersion,
        strategy: BacktestStrategy,
    ) -> BacktestExecution:
        validate_strategy_version(strategy_version)
        validate_run_input(run_input, snapshot, strategy_version)
        prepared = await self._feed.prepare(snapshot=snapshot, config=run_input.config)
        started_at = utc_now()
        clock = BacktestClock()
        clock.start()
        collector = BacktestOutputCollector()
        context = BacktestContext(
            clock=clock,
            config=run_input.config,
            dataset_provenance=prepared.provenance,
            strategy_version=strategy_version,
            allowed_instruments=prepared.instruments,
            collector=collector,
        )
        instruments = {
            (item.symbol, item.exchange): item for item in prepared.instruments
        }
        processed_bars = 0

        try:
            await strategy.on_start(context)
        except Exception as error:
            return self._failed(
                run_input,
                started_at,
                processed_bars,
                collector,
                callback="on_start",
                error=error,
            )

        for bar in prepared.bars:
            checkpoint = collector.checkpoint()
            try:
                clock.advance_to(bar.timestamp)
                context._begin_bar(bar, instruments[(bar.symbol, bar.exchange)])
                collector.record_bar(bar)
                await strategy.on_bar(context, bar)
            except Exception as error:
                collector.rollback(checkpoint)
                return self._failed(
                    run_input,
                    started_at,
                    processed_bars,
                    collector,
                    callback="on_bar",
                    error=error,
                )
            processed_bars += 1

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
                callback="on_finish",
                error=error,
            )

        result_hash = compute_backtest_result_hash(
            input_hash=run_input.input_hash,
            signals=collector.signals,
            order_intents=collector.order_intents,
            processed_bars=processed_bars,
        )
        result = BacktestRunResult(
            run_id=run_input.run_id,
            input_hash=run_input.input_hash,
            strategy_version_id=run_input.strategy_version_id,
            dataset_snapshot_id=run_input.dataset_snapshot_id,
            status=BacktestRunStatus.SUCCEEDED,
            started_at=started_at,
            finished_at=utc_now(),
            processed_bars=processed_bars,
            emitted_signals=len(collector.signals),
            emitted_order_intents=len(collector.order_intents),
            result_hash=result_hash,
        )
        return BacktestExecution(
            result=result,
            trace=collector.trace,
            signals=collector.signals,
            order_intents=collector.order_intents,
        )

    @staticmethod
    def _failed(
        run_input: BacktestRunInput,
        started_at: datetime,
        processed_bars: int,
        collector: BacktestOutputCollector,
        *,
        callback: str,
        error: Exception,
    ) -> BacktestExecution:
        _LOGGER.error(
            "backtest_strategy_callback_failed",
            run_id=str(run_input.run_id),
            callback=callback,
            exception_type=type(error).__name__,
        )
        result = BacktestRunResult(
            run_id=run_input.run_id,
            input_hash=run_input.input_hash,
            strategy_version_id=run_input.strategy_version_id,
            dataset_snapshot_id=run_input.dataset_snapshot_id,
            status=BacktestRunStatus.FAILED,
            started_at=started_at,
            finished_at=utc_now(),
            processed_bars=processed_bars,
            emitted_signals=len(collector.signals),
            emitted_order_intents=len(collector.order_intents),
            error_code="strategy_execution_failed",
            error_message="A strategy callback failed safely.",
        )
        return BacktestExecution(
            result=result,
            trace=collector.trace,
            signals=collector.signals,
            order_intents=collector.order_intents,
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
        dataset_snapshot_id=snapshot.snapshot_id,
        dataset_snapshot_hash=snapshot.snapshot_hash,
        config=run_input.config,
    )
    if run_input.input_hash != expected:
        raise BacktestConfigurationError("Run input hash is inconsistent.")
