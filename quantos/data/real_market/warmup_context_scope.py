"""Frozen M1-10A Tiingo context and extended Base Snapshot scopes."""

from datetime import datetime, timezone
from uuid import UUID

from quantos.data.adapters.tiingo import TIINGO_ADAPTER_VERSION
from quantos.data.ingestion import IngestionRequest
from quantos.data.real_market.models import RealDataSource, RealMarketDatasetRequest
from quantos.data.real_market.qualification import RealMarketResearchRange
from quantos.data.real_market.verification_scope import SPY_KEY

WARMUP_CONTEXT_START = datetime(2021, 12, 1, tzinfo=timezone.utc)
M1_10_EVALUATION_START = datetime(2022, 1, 1, tzinfo=timezone.utc)
M1_10_EVALUATION_END = datetime(2025, 1, 1, tzinfo=timezone.utc)
WARMUP_CONTEXT_BARS_REQUIRED = 5
M1_10_BASE_SNAPSHOT_ID = UUID("7f2681d2-0617-4dd8-a032-43f7feb6a74e")
M1_10_BASE_SNAPSHOT_DETERMINISM_ID = UUID("dcae17d9-590f-4f0a-929f-4c3dd76a98b6")
M1_10_BASE_SNAPSHOT_HASH = (
    "600c86c8a8a93c7f6856464b6066f9ac844c85aa81e34819ded705de03b726a3"
)

TIINGO_WARMUP_CONTEXT_RANGE = RealMarketResearchRange.create(
    instrument=SPY_KEY,
    start=WARMUP_CONTEXT_START,
    end=M1_10_EVALUATION_START,
    source=RealDataSource.TIINGO,
    adapter_version=TIINGO_ADAPTER_VERSION,
)
TIINGO_EXTENDED_BASE_RANGE = RealMarketResearchRange.create(
    instrument=SPY_KEY,
    start=WARMUP_CONTEXT_START,
    end=M1_10_EVALUATION_END,
    source=RealDataSource.TIINGO,
    adapter_version=TIINGO_ADAPTER_VERSION,
)


def tiingo_warmup_context_ingestion_request() -> IngestionRequest:
    """Request only the missing pre-evaluation context interval."""
    return IngestionRequest(
        source=RealDataSource.TIINGO.value,
        exchange="ARCX",
        timeframe=TIINGO_WARMUP_CONTEXT_RANGE.timeframe,
        start=WARMUP_CONTEXT_START,
        end=M1_10_EVALUATION_START,
        requested_symbols=("SPY",),
    )


def tiingo_warmup_context_dataset_request() -> RealMarketDatasetRequest:
    """Declare the bounded formal import corresponding to the live fetch."""
    return RealMarketDatasetRequest.create(
        instruments=(SPY_KEY,),
        start=WARMUP_CONTEXT_START,
        end=M1_10_EVALUATION_START,
        created_by="human:m1-10a-warmup-context",
        source=RealDataSource.TIINGO,
        adapter_version=TIINGO_ADAPTER_VERSION,
    )


__all__ = [
    "M1_10_BASE_SNAPSHOT_DETERMINISM_ID",
    "M1_10_BASE_SNAPSHOT_HASH",
    "M1_10_BASE_SNAPSHOT_ID",
    "M1_10_EVALUATION_END",
    "M1_10_EVALUATION_START",
    "TIINGO_EXTENDED_BASE_RANGE",
    "TIINGO_WARMUP_CONTEXT_RANGE",
    "WARMUP_CONTEXT_BARS_REQUIRED",
    "WARMUP_CONTEXT_START",
    "tiingo_warmup_context_dataset_request",
    "tiingo_warmup_context_ingestion_request",
]
