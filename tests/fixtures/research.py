"""Synthetic-only M1-01 data and governance fixtures."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from quantos.backtest import BacktestConfig, BacktestService
from quantos.core.enums import AdjustmentType, StrategyStatus, Timeframe
from quantos.core.models import (
    AdjustmentFactor,
    Bar,
    Strategy,
    StrategySpecification,
    StrategyVersion,
)
from quantos.core.strategy_hashing import hash_strategy_specification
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
from quantos.strategy.research import (
    BUY_AND_HOLD_CODE,
    SIMPLE_TREND_FILTER_CODE,
    buy_and_hold_specification,
    register_research_strategies,
    simple_trend_filter_specification,
)
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry
from tests.fixtures.strategy_runtime import (
    MemoryStrategyRepository,
    MemoryStrategySpecificationRepository,
)
from tests.unit.backtest.helpers import MemoryStrategyVersionRepository
from tests.unit.data.reference_helpers import (
    MemoryInstrumentRepository,
    make_reference_instrument,
    make_reference_session,
)

UTC = timezone.utc
RESEARCH_START = datetime(2026, 1, 5, tzinfo=UTC)
RESEARCH_PRICES = (
    Decimal("100"),
    Decimal("102"),
    Decimal("104"),
    Decimal("106"),
    Decimal("108"),
    Decimal("105"),
    Decimal("100"),
    Decimal("95"),
    Decimal("90"),
)
BENCHMARK_STRATEGY_ID = UUID("00000000-0000-0000-0000-000000001101")
BENCHMARK_VERSION_ID = UUID("00000000-0000-0000-0000-000000001111")
TREND_STRATEGY_ID = UUID("00000000-0000-0000-0000-000000001102")
TREND_VERSION_ID = UUID("00000000-0000-0000-0000-000000001112")


@dataclass(frozen=True, slots=True)
class ResearchSnapshotFixture:
    root: Path
    store: DatasetSnapshotStore
    snapshot: DatasetSnapshot
    raw_bars: tuple[Bar, ...]


@dataclass(frozen=True, slots=True)
class ResearchGovernanceFixture:
    strategies: tuple[Strategy, Strategy]
    versions: tuple[StrategyVersion, StrategyVersion]
    specifications: tuple[StrategySpecification, StrategySpecification]

    @property
    def benchmark_version(self) -> StrategyVersion:
        return self.versions[0]

    @property
    def trend_version(self) -> StrategyVersion:
        return self.versions[1]


def research_bars(
    prices: tuple[Decimal, ...] = RESEARCH_PRICES,
) -> tuple[Bar, ...]:
    return tuple(
        Bar(
            symbol="TEST_A",
            exchange="TESTEX",
            timestamp=RESEARCH_START + timedelta(days=index, hours=2),
            open=price,
            high=price,
            low=price,
            close=price,
            volume=Decimal("1000"),
            timeframe=Timeframe.ONE_DAY,
        )
        for index, price in enumerate(prices)
    )


async def create_research_snapshot(
    root: Path,
    *,
    adjustment: AdjustmentType = AdjustmentType.NONE,
) -> ResearchSnapshotFixture:
    bars = research_bars()
    instrument = make_reference_instrument(
        instrument_id=UUID("00000000-0000-0000-0000-000000001001"),
        symbol="TEST_A",
        exchange="TESTEX",
    )
    bar_store = LocalBarStore(root)
    calendar_store = LocalTradingCalendarStore(root)
    factor_store = LocalAdjustmentFactorStore(root)
    snapshot_store = DatasetSnapshotStore(root)
    await bar_store.write_bars(bars, source="synthetic-m1-research")
    await calendar_store.write_sessions(
        tuple(
            make_reference_session(bar.timestamp.date(), exchange="TESTEX")
            for bar in bars
        ),
        source="synthetic-m1-research",
    )
    if adjustment is AdjustmentType.FORWARD:
        await factor_store.write_adjustment_factors(
            (
                AdjustmentFactor(
                    instrument_id=instrument.instrument_id,
                    symbol=instrument.symbol,
                    exchange=instrument.exchange,
                    effective_date=RESEARCH_START.date() - timedelta(days=1),
                    adjustment_type=AdjustmentType.FORWARD,
                    factor=Decimal("0.5"),
                    source="synthetic-m1-research",
                ),
            ),
            source="synthetic-m1-research",
        )
    builder = DatasetSnapshotBuilder(
        bar_store=bar_store,
        calendar_store=calendar_store,
        instrument_reference=InstrumentReferenceService(
            MemoryInstrumentRepository((instrument,))
        ),
        factor_store=factor_store,
        snapshot_store=snapshot_store,
    )
    snapshot = await builder.create(
        DatasetSnapshotRequest(
            name="M1-01 synthetic research snapshot",
            description="Artificial trend-then-decline sequence; no market data.",
            created_by="test-suite",
            instruments=(InstrumentKey(symbol="TEST_A", exchange="TESTEX"),),
            start=RESEARCH_START,
            end=RESEARCH_START + timedelta(days=len(bars)),
            timeframe=Timeframe.ONE_DAY,
            adjustment=adjustment,
        )
    )
    return ResearchSnapshotFixture(root, snapshot_store, snapshot, bars)


def research_snapshot(
    root: Path,
    *,
    adjustment: AdjustmentType = AdjustmentType.NONE,
) -> ResearchSnapshotFixture:
    return asyncio.run(create_research_snapshot(root, adjustment=adjustment))


def research_config(
    fixture: ResearchSnapshotFixture,
    **changes: object,
) -> BacktestConfig:
    values: dict[str, object] = {
        "start": fixture.snapshot.scope.start,
        "end": fixture.snapshot.scope.end,
        "timeframe": Timeframe.ONE_DAY,
        "adjustment": fixture.snapshot.scope.adjustment,
        "initial_cash": Decimal("1000"),
        "base_currency": "CNY",
        "seed": 0,
    }
    values.update(changes)
    return BacktestConfig.model_validate(values)


def research_governance() -> ResearchGovernanceFixture:
    benchmark = Strategy(
        strategy_id=BENCHMARK_STRATEGY_ID,
        strategy_code=BUY_AND_HOLD_CODE,
        name="Buy and Hold Mechanism Benchmark",
    )
    trend = Strategy(
        strategy_id=TREND_STRATEGY_ID,
        strategy_code=SIMPLE_TREND_FILTER_CODE,
        name="Simple Trend Filter Research",
    )
    benchmark_spec = buy_and_hold_specification(strategy_id=benchmark.strategy_id)
    trend_spec = simple_trend_filter_specification(strategy_id=trend.strategy_id)
    benchmark_version = StrategyVersion(
        strategy_version_id=BENCHMARK_VERSION_ID,
        strategy_id=benchmark.strategy_id,
        version=benchmark_spec.version,
        status=StrategyStatus.TESTING,
        spec_hash=hash_strategy_specification(benchmark_spec),
        code_hash="a" * 64,
        git_commit="c" * 40,
    )
    trend_version = StrategyVersion(
        strategy_version_id=TREND_VERSION_ID,
        strategy_id=trend.strategy_id,
        version=trend_spec.version,
        status=StrategyStatus.TESTING,
        spec_hash=hash_strategy_specification(trend_spec),
        code_hash="b" * 64,
        git_commit="c" * 40,
    )
    return ResearchGovernanceFixture(
        strategies=(benchmark, trend),
        versions=(benchmark_version, trend_version),
        specifications=(benchmark_spec, trend_spec),
    )


def memory_research_backtest_service(
    snapshot_fixture: ResearchSnapshotFixture,
) -> tuple[BacktestService, ResearchGovernanceFixture]:
    governance = research_governance()
    benchmark_spec, trend_spec = governance.specifications
    registry = register_research_strategies(StrategyRuntimeRegistry())
    registry.freeze()
    return (
        BacktestService(
            strategies=MemoryStrategyRepository(governance.strategies),
            strategy_versions=MemoryStrategyVersionRepository(governance.versions),
            strategy_specifications=MemoryStrategySpecificationRepository(
                (
                    (governance.benchmark_version.strategy_version_id, benchmark_spec),
                    (governance.trend_version.strategy_version_id, trend_spec),
                )
            ),
            snapshot_store=snapshot_fixture.store,
            runtime_factory=StrategyRuntimeFactory(registry),
        ),
        governance,
    )
