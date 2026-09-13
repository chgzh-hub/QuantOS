"""Frozen M1-17 multi-instrument acquisition and evaluation boundaries."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from quantos.core.enums import AssetType, Timeframe
from quantos.core.models import Instrument
from quantos.data.ingestion import IngestionRequest
from quantos.data.real_market.models import (
    ProviderInstrumentMapping,
    RealDataSource,
    RealMarketDatasetRequest,
)
from quantos.data.real_market.qualification import RealMarketResearchRange
from quantos.data.snapshot import InstrumentKey

M1_16_LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
REVIEWED_REVISION_REGISTRY_HASH = (
    "912f760bffa1836993ec4f69947dff83263fe5d15f861b9de4316d20014cca20"
)
SPY_2021_12_17_LOGICAL_ACTION_ID = (
    "ced7ab9d1b2a834af447df90b2532366dae94fff166f08148faead5f26567935"
)
SPY_2021_12_17_CANONICAL_V2_HASH = (
    "0b44401739408c82d7dded112a88c4ff553b7326ce444ff6db7c85ce3ed20ec1"
)
TECHNICAL_CONTEXT_START = datetime(2009, 12, 1, tzinfo=timezone.utc)
DEVELOPMENT_START = datetime(2010, 1, 1, tzinfo=timezone.utc)
DEVELOPMENT_END = datetime(2018, 1, 1, tzinfo=timezone.utc)
VALIDATION_START = DEVELOPMENT_END
VALIDATION_END = datetime(2022, 1, 1, tzinfo=timezone.utc)
ACQUISITION_END = VALIDATION_END
DEVELOPMENT_SNAPSHOT_START = TECHNICAL_CONTEXT_START
DEVELOPMENT_SNAPSHOT_END = DEVELOPMENT_END
VALIDATION_SNAPSHOT_START = datetime(2017, 12, 1, tzinfo=timezone.utc)
VALIDATION_SNAPSHOT_END = VALIDATION_END
FUTURE_HOLDOUT_YEAR = 2027
SPY_KEY = InstrumentKey(symbol="SPY", exchange="ARCX")
QQQ_KEY = InstrumentKey(symbol="QQQ", exchange="XNAS")
IWM_KEY = InstrumentKey(symbol="IWM", exchange="ARCX")
ACQUISITION_ORDER = (SPY_KEY, QQQ_KEY, IWM_KEY)
CANONICAL_UNIVERSE = tuple(
    sorted(ACQUISITION_ORDER, key=lambda item: (item.exchange, item.symbol))
)
SPY_INSTRUMENT_ID = UUID("00000000-0000-0000-0000-000000001601")
QQQ_INSTRUMENT_ID = UUID("00000000-0000-0000-0000-000000001701")
IWM_INSTRUMENT_ID = UUID("00000000-0000-0000-0000-000000001801")


def independent_research_instruments() -> tuple[Instrument, Instrument, Instrument]:
    return (
        Instrument(
            instrument_id=SPY_INSTRUMENT_ID,
            symbol="SPY",
            exchange="ARCX",
            name="SPDR S&P 500 ETF Trust",
            asset_type=AssetType.ETF,
            currency="USD",
            lot_size=Decimal("1"),
            tick_size=Decimal("0.01"),
            listing_date=date(1993, 1, 22),
        ),
        Instrument(
            instrument_id=QQQ_INSTRUMENT_ID,
            symbol="QQQ",
            exchange="XNAS",
            name="Invesco QQQ Trust, Series 1",
            asset_type=AssetType.ETF,
            currency="USD",
            lot_size=Decimal("1"),
            tick_size=Decimal("0.01"),
            listing_date=date(1999, 3, 10),
        ),
        Instrument(
            instrument_id=IWM_INSTRUMENT_ID,
            symbol="IWM",
            exchange="ARCX",
            name="iShares Russell 2000 ETF",
            asset_type=AssetType.ETF,
            currency="USD",
            lot_size=Decimal("1"),
            tick_size=Decimal("0.01"),
            listing_date=date(2000, 5, 22),
        ),
    )


def independent_research_mappings() -> tuple[
    ProviderInstrumentMapping,
    ProviderInstrumentMapping,
    ProviderInstrumentMapping,
]:
    instruments = independent_research_instruments()
    return tuple(
        ProviderInstrumentMapping(
            instrument_id=item.instrument_id,
            instrument=InstrumentKey(symbol=item.symbol, exchange=item.exchange),
            provider_symbol=item.symbol,
            provider_timezone="US/Eastern",
            exchange_timezone="America/New_York",
            currency="USD",
            asset_type=AssetType.ETF,
            lot_size=Decimal("1"),
            tick_size=Decimal("0.01"),
            listing_date=item.listing_date,
            price_unit="USD",
        )
        for item in instruments
    )  # type: ignore[return-value]


def acquisition_ingestion_request(key: InstrumentKey) -> IngestionRequest:
    if key not in ACQUISITION_ORDER:
        raise ValueError("Instrument is outside the M1-17 predeclared universe.")
    request = IngestionRequest(
        source=RealDataSource.TIINGO.value,
        exchange=key.exchange,
        timeframe=Timeframe.ONE_DAY,
        start=TECHNICAL_CONTEXT_START,
        end=ACQUISITION_END,
        requested_symbols=(key.symbol,),
    )
    if request.start != TECHNICAL_CONTEXT_START or request.end != ACQUISITION_END:
        raise ValueError("M1-17 acquisition scope changed.")
    return request


def acquisition_dataset_request(key: InstrumentKey) -> RealMarketDatasetRequest:
    return RealMarketDatasetRequest.create(
        instruments=(key,),
        start=TECHNICAL_CONTEXT_START,
        end=ACQUISITION_END,
        created_by="human:m1-17-independent-research-data",
        source=RealDataSource.TIINGO,
    )


def acquisition_research_range(key: InstrumentKey) -> RealMarketResearchRange:
    return RealMarketResearchRange.create(
        instrument=key,
        start=TECHNICAL_CONTEXT_START,
        end=ACQUISITION_END,
        source=RealDataSource.TIINGO,
        adapter_version=1,
    )
