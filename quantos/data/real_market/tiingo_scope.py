"""Frozen M1-08A/B Tiingo SPY/ARCX scope fixed before observing results."""

from datetime import datetime, timezone

from quantos.core.enums import Timeframe
from quantos.data.adapters.tiingo import TIINGO_ADAPTER_VERSION
from quantos.data.ingestion import IngestionRequest
from quantos.data.real_market.models import RealDataSource, RealMarketDatasetRequest
from quantos.data.real_market.qualification import RealMarketResearchRange
from quantos.data.real_market.verification_scope import (
    SPY_KEY,
    live_spy_instrument,
    live_spy_mapping,
)

MULTI_YEAR_START = datetime(2022, 1, 1, tzinfo=timezone.utc)
MULTI_YEAR_END = datetime(2025, 1, 1, tzinfo=timezone.utc)
TIINGO_CAPABILITY_START = datetime(2024, 1, 2, tzinfo=timezone.utc)
TIINGO_CAPABILITY_END = datetime(2024, 1, 11, tzinfo=timezone.utc)
TIINGO_RESEARCH_RANGE = RealMarketResearchRange.create(
    instrument=SPY_KEY,
    start=MULTI_YEAR_START,
    end=MULTI_YEAR_END,
    source=RealDataSource.TIINGO,
    adapter_version=TIINGO_ADAPTER_VERSION,
)


def tiingo_capability_request() -> IngestionRequest:
    return IngestionRequest(
        source=RealDataSource.TIINGO.value,
        exchange="ARCX",
        timeframe=Timeframe.ONE_DAY,
        start=TIINGO_CAPABILITY_START,
        end=TIINGO_CAPABILITY_END,
        requested_symbols=("SPY",),
    )


def tiingo_ingestion_request() -> IngestionRequest:
    return IngestionRequest(
        source=RealDataSource.TIINGO.value,
        exchange="ARCX",
        timeframe=Timeframe.ONE_DAY,
        start=MULTI_YEAR_START,
        end=MULTI_YEAR_END,
        requested_symbols=("SPY",),
    )


def tiingo_dataset_request() -> RealMarketDatasetRequest:
    return RealMarketDatasetRequest.create(
        instruments=(SPY_KEY,),
        start=MULTI_YEAR_START,
        end=MULTI_YEAR_END,
        created_by="human:m1-08ab-tiingo-qualification",
        source=RealDataSource.TIINGO,
        adapter_version=TIINGO_ADAPTER_VERSION,
    )


__all__ = [
    "MULTI_YEAR_END",
    "MULTI_YEAR_START",
    "TIINGO_CAPABILITY_END",
    "TIINGO_CAPABILITY_START",
    "TIINGO_RESEARCH_RANGE",
    "live_spy_instrument",
    "live_spy_mapping",
    "tiingo_capability_request",
    "tiingo_dataset_request",
    "tiingo_ingestion_request",
]
