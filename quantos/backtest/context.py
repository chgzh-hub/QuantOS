"""Controlled strategy runtime context with no provider or persistence access."""

from datetime import datetime

from quantos.backtest.clock import BacktestClock
from quantos.backtest.collector import BacktestOutputCollector
from quantos.backtest.exceptions import (
    BacktestLookaheadError,
    BacktestScopeError,
    BacktestStrategyError,
    BacktestTimeError,
)
from quantos.backtest.models import BacktestConfig, BacktestDatasetProvenance
from quantos.core.models import Bar, Instrument, OrderIntent, Signal, StrategyVersion


class BacktestContext:
    """Expose only the current frozen fact and controlled output methods."""

    def __init__(
        self,
        *,
        clock: BacktestClock,
        config: BacktestConfig,
        dataset_provenance: BacktestDatasetProvenance,
        strategy_version: StrategyVersion,
        allowed_instruments: tuple[Instrument, ...],
        collector: BacktestOutputCollector,
    ) -> None:
        self._clock = clock
        self._config = config
        self._dataset_provenance = dataset_provenance
        self._strategy_version = strategy_version
        self._allowed = {
            (instrument.symbol, instrument.exchange): instrument
            for instrument in allowed_instruments
        }
        self._collector = collector
        self._current_bar: Bar | None = None
        self._instrument: Instrument | None = None

    @property
    def current_time(self) -> datetime | None:
        return self._clock.current_time

    @property
    def current_bar(self) -> Bar | None:
        return self._current_bar

    @property
    def instrument(self) -> Instrument | None:
        return self._instrument

    @property
    def config(self) -> BacktestConfig:
        return self._config

    @property
    def dataset_provenance(self) -> BacktestDatasetProvenance:
        return self._dataset_provenance

    def emit_signal(self, signal: Signal) -> None:
        current = self._require_current_time()
        if signal.timestamp != current:
            raise BacktestLookaheadError(
                "Signal timestamp must equal the current backtest market time."
            )
        if (
            signal.strategy_id != str(self._strategy_version.strategy_id)
            or signal.strategy_version != self._strategy_version.version
        ):
            raise BacktestStrategyError(
                "Signal strategy identity does not match the governed run."
            )
        self._require_symbol(signal.symbol)
        self._collector.add_signal(signal)

    def emit_order_intent(self, intent: OrderIntent) -> None:
        current = self._require_current_time()
        if intent.created_at != current:
            raise BacktestLookaheadError(
                "OrderIntent created_at must equal the current backtest market time."
            )
        if intent.strategy_id != str(self._strategy_version.strategy_id):
            raise BacktestStrategyError(
                "OrderIntent strategy identity does not match the governed run."
            )
        self._require_symbol(intent.symbol)
        self._collector.add_order_intent(intent)

    def _begin_bar(self, bar: Bar, instrument: Instrument) -> None:
        if self._clock.current_time != bar.timestamp:
            raise BacktestTimeError("Current Bar does not match BacktestClock time.")
        if (bar.symbol, bar.exchange) != (instrument.symbol, instrument.exchange):
            raise BacktestScopeError("Current Bar and Instrument identity differ.")
        self._current_bar = bar
        self._instrument = instrument

    def _require_current_time(self) -> datetime:
        current = self._clock.current_time
        if current is None:
            raise BacktestTimeError("No backtest market time is currently visible.")
        return current

    def _require_symbol(self, symbol: str) -> None:
        if not any(key[0] == symbol for key in self._allowed):
            raise BacktestScopeError(
                "Emitted symbol is outside Dataset Snapshot scope."
            )
