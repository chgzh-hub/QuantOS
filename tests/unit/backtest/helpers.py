"""Synthetic test-only backtest strategies and immutable snapshot fixtures."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from quantos.backtest import (
    NO_CORPORATE_ACTION_COMPONENT_HASH,
    BacktestConfig,
    BacktestContext,
    BacktestRunInput,
    compute_backtest_input_hash,
)
from quantos.core.enums import (
    AdjustmentType,
    OrderIntentType,
    OrderType,
    Side,
    SignalType,
    StrategyStatus,
    Timeframe,
)
from quantos.core.models import Bar, Instrument, OrderIntent, Signal, StrategyVersion
from quantos.data.reference import InstrumentReferenceService, LocalTradingCalendarStore
from quantos.data.snapshot import (
    DatasetSnapshot,
    DatasetSnapshotBuilder,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    InstrumentKey,
    SnapshotDataProvider,
)
from quantos.data.storage import LocalBarStore
from quantos.persistence.repositories import StrategyVersionRepository
from tests.unit.data.reference_helpers import (
    MemoryInstrumentRepository,
    make_reference_instrument,
    make_reference_session,
)

START = datetime(2026, 1, 5, tzinfo=timezone.utc)
END = datetime(2026, 1, 7, tzinfo=timezone.utc)
FIRST_BAR_TIME = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)
SECOND_BAR_TIME = datetime(2026, 1, 6, 2, tzinfo=timezone.utc)
SPEC_HASH = "1" * 64
CODE_HASH = "2" * 64
GIT_COMMIT = "3" * 40
RUNTIME_ID = "synthetic_test_runtime"
RUNTIME_VERSION = "1.0.0"
RUNTIME_PARAMETER_HASH = "7" * 64


def make_bar(
    symbol: str = "TEST_A",
    timestamp: datetime = FIRST_BAR_TIME,
    *,
    exchange: str = "TESTEX",
) -> Bar:
    return Bar(
        symbol=symbol,
        exchange=exchange,
        timestamp=timestamp,
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("90"),
        close=Decimal("105"),
        volume=Decimal("1000"),
        timeframe=Timeframe.ONE_DAY,
    )


def make_strategy_version(
    status: StrategyStatus = StrategyStatus.TESTING,
    *,
    code_hash: str | None = CODE_HASH,
) -> StrategyVersion:
    values: dict[str, object] = {
        "strategy_version_id": UUID("00000000-0000-0000-0000-000000000117"),
        "strategy_id": UUID("00000000-0000-0000-0000-000000000017"),
        "version": "0.1.0",
        "status": status,
        "spec_hash": SPEC_HASH,
        "code_hash": code_hash,
        "git_commit": GIT_COMMIT,
    }
    if status is StrategyStatus.APPROVED:
        values.update(
            approved_at=START,
            approved_by="human:test-approver",
        )
    return StrategyVersion.model_validate(values)


def make_config(**changes: object) -> BacktestConfig:
    values: dict[str, object] = {
        "start": START,
        "end": END,
        "timeframe": Timeframe.ONE_DAY,
        "adjustment": AdjustmentType.NONE,
        "initial_cash": Decimal("100000"),
        "base_currency": "CNY",
        "seed": 0,
    }
    values.update(changes)
    return BacktestConfig.model_validate(values)


def make_run_input(
    version: StrategyVersion,
    snapshot: DatasetSnapshot,
    config: BacktestConfig,
    *,
    run_id: UUID | None = None,
    corporate_action_component_hash: str | None = None,
) -> BacktestRunInput:
    assert version.spec_hash is not None
    assert version.code_hash is not None
    assert version.git_commit is not None
    values: dict[str, object] = {
        "strategy_version_id": version.strategy_version_id,
        "strategy_spec_hash": version.spec_hash,
        "strategy_code_hash": version.code_hash,
        "git_commit": version.git_commit,
        "runtime_id": RUNTIME_ID,
        "runtime_version": RUNTIME_VERSION,
        "runtime_parameter_hash": RUNTIME_PARAMETER_HASH,
        "dataset_snapshot_id": snapshot.snapshot_id,
        "dataset_snapshot_hash": snapshot.snapshot_hash,
        "corporate_action_component_hash": (
            corporate_action_component_hash or NO_CORPORATE_ACTION_COMPONENT_HASH
        ),
        "config": config,
        "input_hash": compute_backtest_input_hash(
            strategy_version_id=version.strategy_version_id,
            strategy_spec_hash=version.spec_hash,
            strategy_code_hash=version.code_hash,
            git_commit=version.git_commit,
            runtime_id=RUNTIME_ID,
            runtime_version=RUNTIME_VERSION,
            runtime_parameter_hash=RUNTIME_PARAMETER_HASH,
            dataset_snapshot_id=snapshot.snapshot_id,
            dataset_snapshot_hash=snapshot.snapshot_hash,
            corporate_action_component_hash=corporate_action_component_hash,
            config=config,
        ),
    }
    if run_id is not None:
        values["run_id"] = run_id
    return BacktestRunInput.model_validate(values)


@dataclass(frozen=True, slots=True)
class SnapshotFixture:
    root: Path
    store: DatasetSnapshotStore
    snapshot: DatasetSnapshot
    provider: SnapshotDataProvider
    instruments: tuple[Instrument, ...]
    bars: tuple[Bar, ...]


async def create_snapshot_fixture(
    root: Path,
    *,
    bars: tuple[Bar, ...] | None = None,
    start: datetime = START,
    end: datetime = END,
    lot_size: Decimal = Decimal("100"),
) -> SnapshotFixture:
    selected_bars = bars or (
        make_bar(),
        make_bar(timestamp=SECOND_BAR_TIME),
    )
    identities = sorted({(bar.symbol, bar.exchange) for bar in selected_bars})
    instruments = tuple(
        make_reference_instrument(
            symbol=symbol,
            exchange=exchange,
            instrument_id=uuid4(),
            lot_size=lot_size,
        )
        for symbol, exchange in identities
    )
    repository = MemoryInstrumentRepository(instruments)
    bar_store = LocalBarStore(root)
    calendar_store = LocalTradingCalendarStore(root)
    snapshot_store = DatasetSnapshotStore(root)
    grouped: dict[str, list[Bar]] = {}
    for bar in selected_bars:
        grouped.setdefault(bar.exchange, []).append(bar)
    for exchange, group in grouped.items():
        await bar_store.write_bars(tuple(group), source="synthetic-backtest")
        sessions = tuple(
            make_reference_session(day, exchange=exchange)
            for day in sorted({bar.timestamp.date() for bar in group})
        )
        await calendar_store.write_sessions(sessions, source="synthetic-backtest")
    builder = DatasetSnapshotBuilder(
        bar_store=bar_store,
        calendar_store=calendar_store,
        instrument_reference=InstrumentReferenceService(repository),
        factor_store=None,
        snapshot_store=snapshot_store,
    )
    snapshot = await builder.create(
        DatasetSnapshotRequest(
            name="M0-17 synthetic snapshot",
            created_by="test-suite",
            instruments=tuple(
                InstrumentKey(symbol=symbol, exchange=exchange)
                for symbol, exchange in identities
            ),
            start=start,
            end=end,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
    )
    return SnapshotFixture(
        root=root,
        store=snapshot_store,
        snapshot=snapshot,
        provider=SnapshotDataProvider(snapshot.snapshot_id, snapshot_store),
        instruments=instruments,
        bars=selected_bars,
    )


def snapshot_fixture(
    root: Path,
    *,
    bars: tuple[Bar, ...] | None = None,
    start: datetime = START,
    end: datetime = END,
    lot_size: Decimal = Decimal("100"),
) -> SnapshotFixture:
    return asyncio.run(
        create_snapshot_fixture(
            root, bars=bars, start=start, end=end, lot_size=lot_size
        )
    )


class MemoryStrategyVersionRepository(StrategyVersionRepository):
    def __init__(self, versions: tuple[StrategyVersion, ...]) -> None:
        self._versions = {item.strategy_version_id: item for item in versions}

    async def add(self, entity: StrategyVersion) -> StrategyVersion:
        self._versions[entity.strategy_version_id] = entity
        return entity

    async def get_by_id(self, strategy_version_id: UUID) -> StrategyVersion | None:
        return self._versions.get(strategy_version_id)

    async def get_by_strategy_and_version(
        self, strategy_id: UUID, version: str
    ) -> StrategyVersion | None:
        return next(
            (
                item
                for item in self._versions.values()
                if item.strategy_id == strategy_id and item.version == version
            ),
            None,
        )

    async def list_by_strategy(self, strategy_id: UUID) -> list[StrategyVersion]:
        return [
            item for item in self._versions.values() if item.strategy_id == strategy_id
        ]


class NoOpStrategy:
    """Test-only lifecycle implementation with no investment meaning."""

    async def on_start(self, context: BacktestContext) -> None:
        pass

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        pass

    async def on_finish(self, context: BacktestContext) -> None:
        pass


class CountingStrategy(NoOpStrategy):
    """Test-only callback counter and ordering recorder."""

    def __init__(self) -> None:
        self.started = 0
        self.finished = 0
        self.bars: list[tuple[datetime, str, str]] = []

    async def on_start(self, context: BacktestContext) -> None:
        self.started += 1

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        self.bars.append((bar.timestamp, bar.exchange, bar.symbol))

    async def on_finish(self, context: BacktestContext) -> None:
        self.finished += 1


class SignalEmittingTestStrategy(NoOpStrategy):
    """Test-only deterministic Signal emitter."""

    def __init__(self, version: StrategyVersion) -> None:
        self._version = version

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        assert isinstance(context.current_time, datetime)
        context.emit_signal(
            Signal(
                strategy_id=str(self._version.strategy_id),
                strategy_version=self._version.version,
                symbol=bar.symbol,
                timestamp=context.current_time,
                signal_type=SignalType.BUY,
                value=Decimal("1"),
                reason="synthetic test only",
            )
        )


class IntentEmittingTestStrategy(NoOpStrategy):
    """Test-only deterministic OrderIntent emitter; it never executes."""

    def __init__(self, version: StrategyVersion) -> None:
        self._version = version

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        assert isinstance(context.current_time, datetime)
        context.emit_order_intent(
            OrderIntent(
                strategy_id=str(self._version.strategy_id),
                symbol=bar.symbol,
                side=Side.BUY,
                order_type=OrderType.MARKET,
                intent_type=OrderIntentType.QUANTITY,
                quantity=Decimal("1"),
                created_at=context.current_time,
            )
        )


class FailingStrategy(CountingStrategy):
    """Test-only controlled callback failure."""

    def __init__(self, callback: str, fail_on_bar: int = 1) -> None:
        super().__init__()
        self.callback = callback
        self.fail_on_bar = fail_on_bar

    async def on_start(self, context: BacktestContext) -> None:
        await super().on_start(context)
        if self.callback == "on_start":
            raise RuntimeError("password=abc")

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        if self.callback == "on_bar" and len(self.bars) + 1 == self.fail_on_bar:
            raise RuntimeError("password=abc")
        await super().on_bar(context, bar)

    async def on_finish(self, context: BacktestContext) -> None:
        await super().on_finish(context)
        if self.callback == "on_finish":
            raise RuntimeError("password=abc")
