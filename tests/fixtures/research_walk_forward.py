"""125-Bar multi-regime Dataset Snapshot and explicit M1-04 windows."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from quantos.backtest import (
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
)
from quantos.core.enums import AdjustmentType, Timeframe
from quantos.core.models import AdjustmentFactor, Bar
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalAdjustmentFactorStore,
    LocalTradingCalendarStore,
)
from quantos.data.snapshot import (
    DatasetSnapshot,
    DatasetSnapshotBuilder,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    InstrumentKey,
)
from quantos.data.storage import LocalBarStore
from quantos.research import (
    ResearchBacktestSettings,
    ResearchCostScenario,
    ResearchCostScenarioType,
    WalkForwardPlan,
    WalkForwardPlanBuilder,
    WalkForwardWindow,
)
from tests.unit.data.reference_helpers import (
    MemoryInstrumentRepository,
    make_reference_instrument,
    make_reference_session,
)

UTC = timezone.utc
WALK_FORWARD_START = datetime(2026, 1, 1, tzinfo=UTC)
TOTAL_BARS = 125
CONTEXT_BARS = 20
EVALUATION_BOUNDARIES = (20, 45, 70, 95, 125)
WALK_FORWARD_PRICES = (
    *(Decimal(80 + index) for index in range(45)),
    *(
        Decimal(value)
        for value in (
            125,
            126,
            127,
            128,
            129,
            128,
            126,
            124,
            122,
            120,
            118,
            116,
            117,
            119,
            121,
            123,
            125,
            127,
            129,
            128,
            126,
            124,
            122,
            120,
            118,
        )
    ),
    *(Decimal(118 - 2 * index) for index in range(25)),
    *(Decimal(70 + 2 * index) for index in range(30)),
)


@dataclass(frozen=True, slots=True)
class WalkForwardDatasetFixture:
    root: Path
    bar_store: LocalBarStore
    calendar_store: LocalTradingCalendarStore
    factor_store: LocalAdjustmentFactorStore
    snapshot_store: DatasetSnapshotStore
    base_snapshot: DatasetSnapshot
    bars: tuple[Bar, ...]
    plan: WalkForwardPlan
    settings: ResearchBacktestSettings


def base_cost_scenario() -> ResearchCostScenario:
    """Synthetic assumption only: 0.1% commission and 5 bps slippage."""
    return ResearchCostScenario.create(
        ResearchCostScenarioType.BASE,
        ExecutionCostConfig(
            commission=CommissionSpec(
                model_type=CommissionModelType.PROPORTIONAL,
                rate=Decimal("0.001"),
            ),
            slippage=SlippageSpec(
                model_type=SlippageModelType.BPS,
                bps=Decimal("5"),
            ),
        ),
    )


async def create_walk_forward_dataset(
    root: Path,
    *,
    adjustment: AdjustmentType = AdjustmentType.NONE,
    cost_scenario: ResearchCostScenario | None = None,
) -> WalkForwardDatasetFixture:
    instrument = make_reference_instrument(
        instrument_id=UUID(int=2401),
        symbol="TEST_A",
        exchange="TESTEX",
    )
    bars = tuple(
        Bar(
            symbol="TEST_A",
            exchange="TESTEX",
            timestamp=WALK_FORWARD_START + timedelta(days=index, hours=2),
            open=price,
            high=price,
            low=price,
            close=price,
            volume=Decimal("1000"),
            timeframe=Timeframe.ONE_DAY,
        )
        for index, price in enumerate(WALK_FORWARD_PRICES)
    )
    bar_store = LocalBarStore(root)
    calendar_store = LocalTradingCalendarStore(root)
    factor_store = LocalAdjustmentFactorStore(root)
    snapshot_store = DatasetSnapshotStore(root)
    await bar_store.write_bars(bars, source="synthetic-m104-walk-forward")
    await calendar_store.write_sessions(
        tuple(
            make_reference_session(
                (WALK_FORWARD_START + timedelta(days=index)).date(),
                exchange="TESTEX",
            )
            for index in range(TOTAL_BARS)
        ),
        source="synthetic-m104-walk-forward",
    )
    if adjustment is AdjustmentType.FORWARD:
        await factor_store.write_adjustment_factors(
            (
                AdjustmentFactor(
                    instrument_id=instrument.instrument_id,
                    symbol=instrument.symbol,
                    exchange=instrument.exchange,
                    effective_date=WALK_FORWARD_START.date() - timedelta(days=1),
                    adjustment_type=AdjustmentType.FORWARD,
                    factor=Decimal("0.5"),
                    source="synthetic-m104-walk-forward",
                ),
            ),
            source="synthetic-m104-walk-forward",
        )
    base = await DatasetSnapshotBuilder(
        bar_store=bar_store,
        calendar_store=calendar_store,
        instrument_reference=InstrumentReferenceService(
            MemoryInstrumentRepository((instrument,))
        ),
        factor_store=factor_store,
        snapshot_store=snapshot_store,
    ).create(
        DatasetSnapshotRequest(
            name="M1-04 synthetic multi-regime Base Snapshot",
            description="Artificial rising, sideways, falling, and recovery regimes.",
            created_by="test-suite",
            instruments=(InstrumentKey(symbol="TEST_A", exchange="TESTEX"),),
            start=WALK_FORWARD_START,
            end=WALK_FORWARD_START + timedelta(days=TOTAL_BARS),
            timeframe=Timeframe.ONE_DAY,
            adjustment=adjustment,
        )
    )
    settings = ResearchBacktestSettings(
        timeframe=Timeframe.ONE_DAY,
        adjustment=adjustment,
        initial_cash=Decimal("1000"),
        base_currency="CNY",
        seed=0,
    )
    windows = tuple(
        WalkForwardWindow.create(
            ordinal=ordinal,
            context_start=bars[evaluation_start - CONTEXT_BARS].timestamp,
            evaluation_start=bars[evaluation_start].timestamp,
            evaluation_end=(
                bars[evaluation_end].timestamp
                if evaluation_end < TOTAL_BARS
                else base.scope.end
            ),
            parent_snapshot_hash=base.snapshot_hash,
        )
        for ordinal, (evaluation_start, evaluation_end) in enumerate(
            zip(
                EVALUATION_BOUNDARIES[:-1],
                EVALUATION_BOUNDARIES[1:],
                strict=True,
            ),
            start=1,
        )
    )
    plan = WalkForwardPlanBuilder.build(
        name="M1-04 explicit rolling temporal plan",
        created_by="human:test-researcher",
        base_snapshot_id=base.snapshot_id,
        base_snapshot_hash=base.snapshot_hash,
        base_scope_start=base.scope.start,
        base_scope_end=base.scope.end,
        windows=windows,
        cost_scenario=cost_scenario or base_cost_scenario(),
        backtest_settings=settings,
        context_bars_required=5,
    )
    return WalkForwardDatasetFixture(
        root=root,
        bar_store=bar_store,
        calendar_store=calendar_store,
        factor_store=factor_store,
        snapshot_store=snapshot_store,
        base_snapshot=base,
        bars=bars,
        plan=plan,
        settings=settings,
    )
