"""Frozen M1-13 Tiingo acquisition and Snapshot scopes for the 2025 holdout."""

from datetime import datetime, timezone

from quantos.core.enums import Timeframe
from quantos.data.adapters.tiingo import TIINGO_ADAPTER_VERSION
from quantos.data.ingestion import IngestionRequest
from quantos.data.real_market.models import RealDataSource, RealMarketDatasetRequest
from quantos.data.real_market.qualification import RealMarketResearchRange
from quantos.data.real_market.verification_scope import SPY_KEY
from quantos.research.holdout_models import HOLDOUT_END, HOLDOUT_START

HOLDOUT_SNAPSHOT_START = datetime(2024, 12, 1, tzinfo=timezone.utc)
TIINGO_2025_HOLDOUT_RANGE = RealMarketResearchRange.create(
    instrument=SPY_KEY,
    start=HOLDOUT_START,
    end=HOLDOUT_END,
    source=RealDataSource.TIINGO,
    adapter_version=TIINGO_ADAPTER_VERSION,
)


def tiingo_2025_holdout_ingestion_request() -> IngestionRequest:
    return IngestionRequest(
        source=RealDataSource.TIINGO.value,
        exchange="ARCX",
        timeframe=Timeframe.ONE_DAY,
        start=HOLDOUT_START,
        end=HOLDOUT_END,
        requested_symbols=("SPY",),
    )


def tiingo_2025_holdout_dataset_request() -> RealMarketDatasetRequest:
    return RealMarketDatasetRequest.create(
        instruments=(SPY_KEY,),
        start=HOLDOUT_START,
        end=HOLDOUT_END,
        created_by="human:m1-13-holdout-acquisition",
        source=RealDataSource.TIINGO,
        adapter_version=TIINGO_ADAPTER_VERSION,
    )


__all__ = [
    "HOLDOUT_SNAPSHOT_START",
    "TIINGO_2025_HOLDOUT_RANGE",
    "tiingo_2025_holdout_dataset_request",
    "tiingo_2025_holdout_ingestion_request",
]
