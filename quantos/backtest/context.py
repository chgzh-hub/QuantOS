"""Controlled strategy context exposing current facts and a frozen portfolio view."""

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from quantos.backtest.clock import BacktestClock
from quantos.backtest.collector import BacktestOutputCollector
from quantos.backtest.exceptions import (
    BacktestContextPhaseError,
    BacktestExecutionError,
    BacktestLookaheadError,
    BacktestScopeError,
    BacktestStrategyError,
    BacktestTimeError,
)
from quantos.backtest.history import BacktestHistory, HistoryBuffer
from quantos.backtest.indicators import IndicatorService
from quantos.backtest.models import (
    BacktestConfig,
    BacktestDatasetProvenance,
    BacktestOrderRecord,
    BacktestPortfolioSnapshot,
    BacktestPositionSnapshot,
)
from quantos.backtest.orders import BacktestOrders
from quantos.core.models import Bar, Instrument, OrderIntent, Signal, StrategyVersion
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.runtime.exceptions import StrategyCapabilityError


class BacktestContext:
    """Expose no provider, mutable accounting, risk gate, or execution simulator."""

    def __init__(
        self,
        *,
        clock: BacktestClock,
        config: BacktestConfig,
        dataset_provenance: BacktestDatasetProvenance,
        strategy_version: StrategyVersion,
        allowed_instruments: tuple[Instrument, ...],
        collector: BacktestOutputCollector,
        portfolio_snapshot: BacktestPortfolioSnapshot,
        history_buffer: HistoryBuffer | None = None,
        supports_history: bool = True,
        supports_indicators: bool = True,
        emits_signals: bool = True,
        emits_order_intents: bool = True,
        pending_orders_provider: (
            Callable[[], tuple[BacktestOrderRecord, ...]] | None
        ) = None,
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
        self._portfolio_snapshot = portfolio_snapshot
        self._phase = "starting"
        self._supports_history = supports_history
        self._supports_indicators = supports_indicators
        self._emits_signals = emits_signals
        self._emits_order_intents = emits_order_intents
        buffer = history_buffer or HistoryBuffer(
            tuple(
                InstrumentKey(symbol=instrument.symbol, exchange=instrument.exchange)
                for instrument in allowed_instruments
            ),
            config.timeframe,
        )
        self._history = BacktestHistory(buffer, clock, self._require_history_phase)
        self._indicators = IndicatorService(self._history)
        self._orders = BacktestOrders(
            pending_orders_provider or (lambda: ()),
            self._require_orders_phase,
        )

    @property
    def strategy_id(self) -> UUID:
        return self._strategy_version.strategy_id

    @property
    def strategy_version(self) -> str:
        return self._strategy_version.version

    @property
    def orders(self) -> BacktestOrders:
        self._require_orders_phase()
        return self._orders

    @property
    def history(self) -> BacktestHistory:
        if not self._supports_history:
            raise StrategyCapabilityError(
                "This runtime did not declare history capability."
            )
        self._require_history_phase()
        return self._history

    @property
    def indicators(self) -> IndicatorService:
        if not self._supports_indicators:
            raise StrategyCapabilityError(
                "This runtime did not declare indicator capability."
            )
        self._require_history_phase()
        return self._indicators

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

    @property
    def portfolio_snapshot(self) -> BacktestPortfolioSnapshot:
        return self._portfolio_snapshot

    @property
    def cash(self) -> Decimal:
        return self._portfolio_snapshot.cash

    def get_position(
        self, symbol: str, exchange: str | None = None
    ) -> BacktestPositionSnapshot | None:
        return self._portfolio_snapshot.get_position(symbol, exchange)

    def emit_signal(self, signal: Signal) -> None:
        if not self._emits_signals:
            raise StrategyCapabilityError(
                "This runtime did not declare signal emission capability."
            )
        self._require_emission_phase()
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
        if not self._emits_order_intents:
            raise StrategyCapabilityError(
                "This runtime did not declare OrderIntent emission capability."
            )
        self._require_emission_phase()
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

    def _begin_bar(
        self,
        bar: Bar,
        instrument: Instrument,
        portfolio_snapshot: BacktestPortfolioSnapshot,
    ) -> None:
        if self._clock.current_time != bar.timestamp:
            raise BacktestTimeError("Current Bar does not match BacktestClock time.")
        if (bar.symbol, bar.exchange) != (instrument.symbol, instrument.exchange):
            raise BacktestScopeError("Current Bar and Instrument identity differ.")
        if portfolio_snapshot.timestamp != bar.timestamp:
            raise BacktestTimeError(
                "Portfolio view does not match current market time."
            )
        self._current_bar = bar
        self._instrument = instrument
        self._portfolio_snapshot = portfolio_snapshot
        self._phase = "bar"

    def _finish(self, portfolio_snapshot: BacktestPortfolioSnapshot) -> None:
        self._portfolio_snapshot = portfolio_snapshot
        self._current_bar = None
        self._instrument = None
        self._phase = "finishing"

    def _require_emission_phase(self) -> None:
        if self._phase != "bar":
            raise BacktestExecutionError(
                "Signals and OrderIntents may be emitted only during on_bar."
            )

    def _require_history_phase(self) -> None:
        if self._phase != "bar":
            raise BacktestContextPhaseError(
                "History and indicators may be accessed only during on_bar."
            )

    def _require_orders_phase(self) -> None:
        if self._phase != "bar":
            raise BacktestContextPhaseError(
                "Pending orders may be accessed only during on_bar."
            )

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
