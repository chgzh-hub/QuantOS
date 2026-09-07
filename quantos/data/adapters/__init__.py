"""Raw market-data source boundaries used by ingestion."""

from quantos.data.adapters.alpha_vantage import (
    AlphaVantageDailyAdapter,
    AlphaVantageDailyRecord,
    ExternalDataProviderError,
    JsonHttpTransport,
    ProviderInstrumentMappingRegistry,
    UrllibJsonTransport,
)
from quantos.data.adapters.base import DataSourceAdapter
from quantos.data.adapters.memory import MemoryBarAdapter
from quantos.data.adapters.tiingo import (
    TIINGO_ADAPTER_VERSION,
    TIINGO_SOURCE_ID,
    TiingoDataProviderError,
    TiingoEodAdapter,
    TiingoEodDataset,
    TiingoEodRecord,
    TiingoJsonTransport,
    TiingoMetadata,
    TiingoUrllibJsonTransport,
)

__all__ = [
    "DataSourceAdapter",
    "AlphaVantageDailyAdapter",
    "AlphaVantageDailyRecord",
    "ExternalDataProviderError",
    "JsonHttpTransport",
    "MemoryBarAdapter",
    "ProviderInstrumentMappingRegistry",
    "UrllibJsonTransport",
    "TIINGO_ADAPTER_VERSION",
    "TIINGO_SOURCE_ID",
    "TiingoDataProviderError",
    "TiingoEodAdapter",
    "TiingoEodDataset",
    "TiingoEodRecord",
    "TiingoJsonTransport",
    "TiingoMetadata",
    "TiingoUrllibJsonTransport",
]
