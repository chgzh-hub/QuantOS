"""M1-10A frozen Context Snapshot and no-side-effect integration tests."""

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from quantos.backtest import BacktestContext, BacktestEngine, CorporateActionLedger
from quantos.core.enums import (
    AdjustmentType,
    BacktestRunStatus,
    CorporateActionAccountingMode,
    CorporateActionType,
    Timeframe,
)
from quantos.core.models import Bar, CorporateAction
from quantos.data.calendar import TradingCalendarRequest
from quantos.data.real_market.arcx_calendar_2021_12 import (
    december_2021_arcx_sessions,
)
from quantos.data.real_market.arcx_calendar_2022_2024 import (
    multi_year_arcx_sessions,
)
from quantos.data.real_market.verification_scope import (
    SPY_KEY,
    live_spy_instrument,
)
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalCorporateActionStore,
    LocalTradingCalendarStore,
)
from quantos.data.snapshot import (
    DatasetComponentType,
    DatasetSnapshot,
    DatasetSnapshotBuilder,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    SnapshotDataProvider,
)
from quantos.data.storage import LocalBarStore
from quantos.research import (
    ResearchSplitType,
    ResearchTimeSplit,
    WarmupRangeResolver,
)
from tests.unit.backtest.helpers import (
    NoOpStrategy,
    make_config,
    make_run_input,
    make_strategy_version,
)
from tests.unit.data.reference_helpers import MemoryInstrumentRepository

CONTEXT_START = datetime(2021, 12, 1, tzinfo=timezone.utc)
EVALUATION_START = datetime(2022, 1, 1, tzinfo=timezone.utc)
EVALUATION_END = datetime(2022, 1, 5, tzinfo=timezone.utc)


def _bar(timestamp: datetime, ordinal: int) -> Bar:
    price = Decimal(400 + ordinal)
    return Bar(
        symbol="SPY",
        exchange="ARCX",
        timestamp=timestamp,
        open=price,
        high=price + Decimal("1"),
        low=price - Decimal("1"),
        close=price,
        volume=Decimal("1000000"),
        timeframe=Timeframe.ONE_DAY,
    )


@dataclass(frozen=True, slots=True)
class ContextFixture:
    root: Path
    bars: LocalBarStore
    snapshots: DatasetSnapshotStore
    old_snapshot: DatasetSnapshot
    old_manifest: bytes
    first: DatasetSnapshot
    second: DatasetSnapshot
    context_timestamps: tuple[datetime, ...]


async def _context_fixture(root: Path) -> ContextFixture:
    instrument = live_spy_instrument()
    reference = InstrumentReferenceService(MemoryInstrumentRepository((instrument,)))
    bars = LocalBarStore(root)
    calendar = LocalTradingCalendarStore(root)
    actions = LocalCorporateActionStore(root)
    snapshots = DatasetSnapshotStore(root)
    builder = DatasetSnapshotBuilder(
        bar_store=bars,
        calendar_store=calendar,
        instrument_reference=reference,
        snapshot_store=snapshots,
        action_store=actions,
    )
    evaluation_sessions = tuple(
        item
        for item in multi_year_arcx_sessions()
        if item.trading_date in {date(2022, 1, 3), date(2022, 1, 4)}
    )
    evaluation_bars = tuple(
        _bar(item.close_time, ordinal)
        for ordinal, item in enumerate(evaluation_sessions, start=100)
    )
    await calendar.write_sessions(evaluation_sessions, source="fixture:reviewed")
    await bars.write_bars(evaluation_bars, source="fixture:tiingo-raw")
    old_snapshot = await builder.create(
        DatasetSnapshotRequest(
            name="old-evaluation-only",
            created_by="test-suite",
            instruments=(SPY_KEY,),
            start=EVALUATION_START,
            end=EVALUATION_END,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
    )
    old_path = root / "snapshots" / str(old_snapshot.snapshot_id) / "snapshot.json"
    old_manifest = old_path.read_bytes()

    context_sessions = december_2021_arcx_sessions()
    context_bars = tuple(
        _bar(item.close_time, ordinal) for ordinal, item in enumerate(context_sessions)
    )
    await calendar.write_sessions(context_sessions, source="fixture:reviewed")
    await bars.write_bars(context_bars, source="fixture:tiingo-raw")
    await actions.write_corporate_actions(
        (
            CorporateAction(
                action_id=UUID("00000000-0000-0000-0000-000000001210"),
                instrument_id=instrument.instrument_id,
                symbol="SPY",
                exchange="ARCX",
                action_type=CorporateActionType.CASH_DIVIDEND,
                ex_date=date(2021, 12, 17),
                cash_amount=Decimal("1.63"),
                currency="USD",
                source="tiingo:eod:v1",
            ),
        ),
        source="tiingo:eod:v1",
    )
    declaration = DatasetSnapshotRequest(
        name="extended-context",
        created_by="test-suite",
        instruments=(SPY_KEY,),
        start=CONTEXT_START,
        end=EVALUATION_END,
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
    )
    first = await builder.create(declaration)
    second = await builder.create(declaration)
    return ContextFixture(
        root=root,
        bars=bars,
        snapshots=snapshots,
        old_snapshot=old_snapshot,
        old_manifest=old_manifest,
        first=first,
        second=second,
        context_timestamps=tuple(item.timestamp for item in context_bars),
    )


def _split() -> ResearchTimeSplit:
    return ResearchTimeSplit(
        split_type=ResearchSplitType.DEVELOPMENT,
        start=EVALUATION_START,
        end=EVALUATION_END,
    )


def test_extended_snapshot_resolves_five_strictly_prior_bars(tmp_path: Path) -> None:
    fixture = asyncio.run(_context_fixture(tmp_path))
    resolved = asyncio.run(
        WarmupRangeResolver(fixture.snapshots).resolve(
            base_snapshot_id=fixture.first.snapshot_id,
            split=_split(),
            warmup_bars=5,
        )
    )

    assert resolved.warmup_start == fixture.context_timestamps[-5]
    assert fixture.context_timestamps[-5:] == tuple(
        item.close_time for item in december_2021_arcx_sessions()[-5:]
    )
    assert all(item < EVALUATION_START for item in fixture.context_timestamps[-5:])


def test_extension_preserves_old_snapshot_and_is_deterministic(tmp_path: Path) -> None:
    fixture = asyncio.run(_context_fixture(tmp_path))
    old_path = (
        tmp_path / "snapshots" / str(fixture.old_snapshot.snapshot_id) / "snapshot.json"
    )

    assert old_path.read_bytes() == fixture.old_manifest
    assert fixture.snapshots.validate(fixture.old_snapshot.snapshot_id).valid
    assert fixture.first.snapshot_id != fixture.second.snapshot_id
    assert fixture.first.snapshot_hash == fixture.second.snapshot_hash
    assert DatasetComponentType.CORPORATE_ACTION_FILE in {
        item.component_type for item in fixture.first.components
    }


def test_context_action_is_frozen_but_never_scheduled_for_evaluation(
    tmp_path: Path,
) -> None:
    fixture = asyncio.run(_context_fixture(tmp_path))
    ledger = CorporateActionLedger.from_snapshot(
        snapshot=fixture.first,
        store=fixture.snapshots,
        mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
    )
    provider = SnapshotDataProvider(fixture.first.snapshot_id, fixture.snapshots)
    sessions = asyncio.run(
        provider.get_trading_calendar(
            TradingCalendarRequest(
                exchange="ARCX",
                start=CONTEXT_START.date(),
                end=(EVALUATION_END - timedelta(microseconds=1)).date(),
            )
        )
    ).sessions
    ledger.prepare(
        start=EVALUATION_START,
        end=EVALUATION_END,
        sessions=sessions,
        instruments=(live_spy_instrument(),),
        base_currency="USD",
    )

    assert not ledger.actions_for(exchange="ARCX", trading_date=date(2021, 12, 17))


class _CallbackProbe(NoOpStrategy):
    def __init__(self) -> None:
        self.timestamps: list[datetime] = []

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        del context
        self.timestamps.append(bar.timestamp)


def test_warmup_has_no_callback_portfolio_or_metric_side_effects(
    tmp_path: Path,
) -> None:
    fixture = asyncio.run(_context_fixture(tmp_path))
    snapshot = fixture.first
    ledger = CorporateActionLedger.from_snapshot(
        snapshot=snapshot,
        store=fixture.snapshots,
        mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
    )
    version = make_strategy_version()
    config = make_config(
        start=EVALUATION_START,
        end=EVALUATION_END,
        initial_cash=Decimal("10000"),
        base_currency="USD",
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
    )
    probe = _CallbackProbe()
    execution = asyncio.run(
        BacktestEngine(
            SnapshotDataProvider(snapshot.snapshot_id, fixture.snapshots),
            corporate_action_ledger=ledger,
        ).execute(
            run_input=make_run_input(
                version,
                snapshot,
                config,
                corporate_action_component_hash=ledger.provenance.component_hash,
            ),
            snapshot=snapshot,
            strategy_version=version,
            strategy=probe,
            minimum_history_bars=5,
        )
    )

    assert execution.result.status is BacktestRunStatus.SUCCEEDED
    assert probe.timestamps and all(
        item >= EVALUATION_START for item in probe.timestamps
    )
    assert execution.corporate_action_events == ()
    assert execution.result.dividend_income == Decimal("0")
    assert len(execution.equity_points) == execution.result.processed_bars == 2


def test_current_datahub_drift_does_not_change_frozen_resolver(
    tmp_path: Path,
) -> None:
    fixture = asyncio.run(_context_fixture(tmp_path))
    before = asyncio.run(
        WarmupRangeResolver(fixture.snapshots).resolve(
            base_snapshot_id=fixture.first.snapshot_id,
            split=_split(),
            warmup_bars=5,
        )
    )
    asyncio.run(
        fixture.bars.write_bars(
            (
                Bar(
                    symbol="DRIFT",
                    exchange="OTHER",
                    timestamp=datetime(2030, 1, 2, tzinfo=timezone.utc),
                    open=Decimal("1"),
                    high=Decimal("1"),
                    low=Decimal("1"),
                    close=Decimal("1"),
                    volume=Decimal("1"),
                    timeframe=Timeframe.ONE_DAY,
                ),
            ),
            source="fixture:current-drift",
        )
    )
    after = asyncio.run(
        WarmupRangeResolver(fixture.snapshots).resolve(
            base_snapshot_id=fixture.first.snapshot_id,
            split=_split(),
            warmup_bars=5,
        )
    )

    assert after == before
    assert fixture.snapshots.validate(fixture.first.snapshot_id).valid
