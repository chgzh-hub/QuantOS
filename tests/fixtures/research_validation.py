"""Synthetic chronological dataset and governance for M1-02."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from quantos.core.enums import AdjustmentType, StrategyStatus, Timeframe
from quantos.core.models import AdjustmentFactor, Bar, StrategyVersion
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
from quantos.research import (
    ResearchBacktestSettings,
    ResearchDatasetPlan,
    ResearchSplitType,
    ResearchTimeSplit,
)
from quantos.strategy.research import (
    simple_trend_filter_specification,
)
from tests.fixtures.research import ResearchGovernanceFixture, research_governance
from tests.unit.data.reference_helpers import (
    MemoryInstrumentRepository,
    make_reference_instrument,
    make_reference_session,
)

UTC = timezone.utc
VALIDATION_BASE_START = datetime(2026, 1, 1, tzinfo=UTC)
WARMUP_BARS = 5
DEVELOPMENT_BARS = 30
VALIDATION_BARS = 20
OOS_BARS = 20
TOTAL_BARS = WARMUP_BARS + DEVELOPMENT_BARS + VALIDATION_BARS + OOS_BARS
VALIDATION_PRICES = (
    *(Decimal(95 + index) for index in range(WARMUP_BARS)),
    *(Decimal(100 + index) for index in range(DEVELOPMENT_BARS)),
    *(
        Decimal(value)
        for value in (
            120,
            122,
            119,
            123,
            118,
            124,
            117,
            125,
            116,
            126,
            115,
            127,
            114,
            128,
            113,
            129,
            112,
            130,
            111,
            131,
        )
    ),
    *(
        Decimal(value)
        for value in (
            100,
            106,
            99,
            107,
            98,
            108,
            97,
            109,
            96,
            110,
            95,
            111,
            94,
            112,
            93,
            113,
            92,
            114,
            91,
            115,
        )
    ),
)


@dataclass(frozen=True, slots=True)
class ValidationDatasetFixture:
    root: Path
    bar_store: LocalBarStore
    calendar_store: LocalTradingCalendarStore
    factor_store: LocalAdjustmentFactorStore
    snapshot_store: DatasetSnapshotStore
    base_snapshot: DatasetSnapshot
    bars: tuple[Bar, ...]
    plan: ResearchDatasetPlan
    settings: ResearchBacktestSettings


def _bars(
    symbols: tuple[str, ...],
    missing_indexes: dict[str, frozenset[int]] | None = None,
) -> tuple[Bar, ...]:
    values = []
    missing = missing_indexes or {}
    for symbol_index, symbol in enumerate(symbols):
        offset = Decimal(symbol_index * 10)
        for index, price in enumerate(VALIDATION_PRICES):
            if index in missing.get(symbol, frozenset()):
                continue
            value = price + offset
            values.append(
                Bar(
                    symbol=symbol,
                    exchange="TESTEX",
                    timestamp=(VALIDATION_BASE_START + timedelta(days=index, hours=2)),
                    open=value,
                    high=value,
                    low=value,
                    close=value,
                    volume=Decimal("1000"),
                    timeframe=Timeframe.ONE_DAY,
                )
            )
    return tuple(sorted(values, key=lambda item: (item.timestamp, item.symbol)))


async def create_validation_dataset(
    root: Path,
    *,
    adjustment: AdjustmentType = AdjustmentType.NONE,
    symbols: tuple[str, ...] = ("TEST_A",),
    missing_indexes: dict[str, frozenset[int]] | None = None,
) -> ValidationDatasetFixture:
    bars = _bars(symbols, missing_indexes)
    instruments = tuple(
        make_reference_instrument(
            instrument_id=UUID(int=2200 + index),
            symbol=symbol,
            exchange="TESTEX",
        )
        for index, symbol in enumerate(symbols, start=1)
    )
    bar_store = LocalBarStore(root)
    calendar_store = LocalTradingCalendarStore(root)
    factor_store = LocalAdjustmentFactorStore(root)
    snapshot_store = DatasetSnapshotStore(root)
    await bar_store.write_bars(bars, source="synthetic-m102-validation")
    await calendar_store.write_sessions(
        tuple(
            make_reference_session(
                (VALIDATION_BASE_START + timedelta(days=index)).date(),
                exchange="TESTEX",
            )
            for index in range(TOTAL_BARS)
        ),
        source="synthetic-m102-validation",
    )
    if adjustment is AdjustmentType.FORWARD:
        await factor_store.write_adjustment_factors(
            tuple(
                AdjustmentFactor(
                    instrument_id=instrument.instrument_id,
                    symbol=instrument.symbol,
                    exchange=instrument.exchange,
                    effective_date=VALIDATION_BASE_START.date() - timedelta(days=1),
                    adjustment_type=AdjustmentType.FORWARD,
                    factor=Decimal("0.5"),
                    source="synthetic-m102-validation",
                )
                for instrument in instruments
            ),
            source="synthetic-m102-validation",
        )
    base = await DatasetSnapshotBuilder(
        bar_store=bar_store,
        calendar_store=calendar_store,
        instrument_reference=InstrumentReferenceService(
            MemoryInstrumentRepository(instruments)
        ),
        factor_store=factor_store,
        snapshot_store=snapshot_store,
    ).create(
        DatasetSnapshotRequest(
            name="M1-02 synthetic chronological Base Snapshot",
            description="Artificial regimes only; not market data.",
            created_by="test-suite",
            instruments=tuple(
                InstrumentKey(symbol=symbol, exchange="TESTEX") for symbol in symbols
            ),
            start=VALIDATION_BASE_START,
            end=VALIDATION_BASE_START + timedelta(days=TOTAL_BARS),
            timeframe=Timeframe.ONE_DAY,
            adjustment=adjustment,
        )
    )
    ordered_a = tuple(item for item in bars if item.symbol == symbols[0])
    development = ResearchTimeSplit(
        split_type=ResearchSplitType.DEVELOPMENT,
        start=ordered_a[WARMUP_BARS].timestamp,
        end=ordered_a[WARMUP_BARS + DEVELOPMENT_BARS].timestamp,
    )
    validation = ResearchTimeSplit(
        split_type=ResearchSplitType.VALIDATION,
        start=development.end,
        end=ordered_a[WARMUP_BARS + DEVELOPMENT_BARS + VALIDATION_BARS].timestamp,
    )
    out_of_sample = ResearchTimeSplit(
        split_type=ResearchSplitType.OUT_OF_SAMPLE,
        start=validation.end,
        end=base.scope.end,
    )
    plan = ResearchDatasetPlan.create(
        name="M1-02 fixed synthetic dataset plan",
        created_by="human:test-researcher",
        base_snapshot_id=base.snapshot_id,
        base_snapshot_hash=base.snapshot_hash,
        development=development,
        validation=validation,
        out_of_sample=out_of_sample,
        warmup_bars=WARMUP_BARS,
    )
    settings = ResearchBacktestSettings(
        timeframe=Timeframe.ONE_DAY,
        adjustment=adjustment,
        initial_cash=Decimal("1000"),
        base_currency="CNY",
        seed=0,
    )
    return ValidationDatasetFixture(
        root,
        bar_store,
        calendar_store,
        factor_store,
        snapshot_store,
        base,
        bars,
        plan,
        settings,
    )


def validation_dataset(
    root: Path,
    *,
    adjustment: AdjustmentType = AdjustmentType.NONE,
    symbols: tuple[str, ...] = ("TEST_A",),
    missing_indexes: dict[str, frozenset[int]] | None = None,
) -> ValidationDatasetFixture:
    return asyncio.run(
        create_validation_dataset(
            root,
            adjustment=adjustment,
            symbols=symbols,
            missing_indexes=missing_indexes,
        )
    )


def validation_governance() -> ResearchGovernanceFixture:
    baseline = research_governance()
    benchmark, trend = baseline.strategies
    benchmark_version = baseline.versions[0]
    benchmark_spec = baseline.specifications[0]
    trend_spec = simple_trend_filter_specification(
        strategy_id=trend.strategy_id,
        sma_period=5,
        version="2.0.0",
    )
    trend_version = StrategyVersion(
        strategy_version_id=UUID(int=2312),
        strategy_id=trend.strategy_id,
        version=trend_spec.version,
        status=StrategyStatus.TESTING,
        spec_hash=hash_strategy_specification(trend_spec),
        code_hash="f" * 64,
        git_commit="e" * 40,
    )
    return ResearchGovernanceFixture(
        strategies=(benchmark, trend),
        versions=(benchmark_version, trend_version),
        specifications=(benchmark_spec, trend_spec),
    )
