"""Snapshot-only deterministic Bar preparation for backtest execution."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from quantos.backtest.exceptions import (
    BacktestConfigurationError,
    BacktestDataNotAvailableError,
    BacktestScopeError,
    BacktestSnapshotError,
)
from quantos.backtest.models import BacktestConfig, BacktestDatasetProvenance
from quantos.core.models import Bar, Instrument
from quantos.data.calendar import TradingCalendarRequest, TradingSession
from quantos.data.contracts import HistoricalBarsRequest
from quantos.data.provider import DataProvider
from quantos.data.snapshot import DatasetSnapshot, SnapshotDataProvider
from quantos.data.snapshot.exceptions import DatasetSnapshotError


@dataclass(frozen=True, slots=True)
class PreparedBacktestData:
    bars: tuple[Bar, ...]
    warmup_bars: tuple[Bar, ...]
    instruments: tuple[Instrument, ...]
    provenance: BacktestDatasetProvenance
    trading_sessions: tuple[TradingSession, ...]
    exchanges: tuple[str, ...]


class BacktestDataFeed:
    """Load one validated immutable snapshot into a deterministic execution view."""

    def __init__(self, data_provider: DataProvider) -> None:
        if not isinstance(data_provider, SnapshotDataProvider):
            raise BacktestSnapshotError(
                "Backtests require a SnapshotDataProvider, not a current provider."
            )
        self._provider = data_provider

    async def prepare(
        self, *, snapshot: DatasetSnapshot, config: BacktestConfig
    ) -> PreparedBacktestData:
        try:
            validated = self._provider.require_valid_snapshot()
        except DatasetSnapshotError as error:
            raise BacktestSnapshotError(
                "Dataset Snapshot failed validation before strategy startup."
            ) from error
        if self._provider.snapshot_id != snapshot.snapshot_id:
            raise BacktestSnapshotError("Data provider is bound to another snapshot.")
        if validated.snapshot_hash != snapshot.snapshot_hash:
            raise BacktestSnapshotError("Dataset Snapshot provenance changed.")
        validate_config_scope(config, snapshot)

        instruments: list[Instrument] = []
        grouped: dict[str, list[str]] = {}
        scoped_keys = snapshot.scope.instruments
        if config.instrument_scope is not None:
            scoped_keys = tuple(
                key
                for key in scoped_keys
                if key.symbol == config.instrument_scope.symbol
                and key.exchange == config.instrument_scope.exchange
            )
        for key in scoped_keys:
            grouped.setdefault(key.exchange, []).append(key.symbol)
            instrument = await self._provider.get_instrument(key.symbol, key.exchange)
            if instrument is None:
                raise BacktestSnapshotError(
                    "A frozen Instrument required by the snapshot is missing."
                )
            instruments.append(instrument)

        bars: list[Bar] = []
        trading_sessions: list[TradingSession] = []
        for exchange in sorted(grouped):
            result = await self._provider.get_bars(
                HistoricalBarsRequest(
                    symbols=tuple(sorted(grouped[exchange])),
                    exchange=exchange,
                    start=snapshot.scope.start,
                    end=config.end,
                    timeframe=config.timeframe,
                    adjustment=config.adjustment,
                )
            )
            bars.extend(result.bars)
            calendar = await self._provider.get_trading_calendar(
                TradingCalendarRequest(
                    exchange=exchange,
                    start=config.start.date(),
                    end=(config.end - timedelta(microseconds=1)).date(),
                )
            )
            trading_sessions.extend(calendar.sessions)
        ordered = tuple(
            sorted(bars, key=lambda item: (item.timestamp, item.exchange, item.symbol))
        )
        self._validate_bars(ordered, snapshot, config)
        warmup_bars = tuple(bar for bar in ordered if bar.timestamp < config.start)
        tradable_bars = tuple(bar for bar in ordered if bar.timestamp >= config.start)
        if not tradable_bars:
            raise BacktestDataNotAvailableError(
                "No Bars exist in the requested backtest subrange."
            )
        provenance = BacktestDatasetProvenance(
            snapshot_id=snapshot.snapshot_id,
            snapshot_hash=snapshot.snapshot_hash,
            created_at=snapshot.created_at,
            instrument_fingerprint=snapshot.instrument_fingerprint.fingerprint,
        )
        return PreparedBacktestData(
            bars=tradable_bars,
            warmup_bars=warmup_bars,
            instruments=tuple(
                sorted(instruments, key=lambda item: (item.exchange, item.symbol))
            ),
            provenance=provenance,
            trading_sessions=tuple(
                sorted(
                    trading_sessions,
                    key=lambda item: (item.trading_date, item.exchange, item.open_time),
                )
            ),
            exchanges=tuple(sorted(grouped)),
        )

    @staticmethod
    def _validate_bars(
        bars: tuple[Bar, ...], snapshot: DatasetSnapshot, config: BacktestConfig
    ) -> None:
        allowed = {(item.symbol, item.exchange) for item in snapshot.scope.instruments}
        seen: set[tuple[str, str, object, object]] = set()
        previous: datetime | None = None
        for bar in bars:
            if (bar.symbol, bar.exchange) not in allowed:
                raise BacktestScopeError("A Bar is outside Dataset Snapshot scope.")
            if not snapshot.scope.start <= bar.timestamp < config.end:
                raise BacktestScopeError("A Bar is outside the configured time range.")
            if bar.timeframe is not config.timeframe:
                raise BacktestScopeError(
                    "A Bar timeframe differs from the configuration."
                )
            identity = (bar.symbol, bar.exchange, bar.timeframe, bar.timestamp)
            if identity in seen:
                raise BacktestSnapshotError(
                    "Duplicate Bar identity detected in data feed."
                )
            seen.add(identity)
            if previous is not None and bar.timestamp < previous:
                raise BacktestSnapshotError("Backtest Bar sequence is non-monotonic.")
            previous = bar.timestamp


def validate_config_scope(config: BacktestConfig, snapshot: DatasetSnapshot) -> None:
    if config.timeframe is not snapshot.scope.timeframe:
        raise BacktestConfigurationError(
            "Backtest timeframe must match Dataset Snapshot scope."
        )
    if config.adjustment is not snapshot.scope.adjustment:
        raise BacktestConfigurationError(
            "Backtest adjustment must match Dataset Snapshot scope."
        )
    if config.start < snapshot.scope.start or config.end > snapshot.scope.end:
        raise BacktestConfigurationError(
            "Backtest time range must be contained by Dataset Snapshot scope."
        )
    if config.instrument_scope is not None:
        allowed = {(item.symbol, item.exchange) for item in snapshot.scope.instruments}
        requested = (
            config.instrument_scope.symbol,
            config.instrument_scope.exchange,
        )
        if requested not in allowed:
            raise BacktestConfigurationError(
                "Backtest instrument scope is outside Dataset Snapshot scope."
            )
