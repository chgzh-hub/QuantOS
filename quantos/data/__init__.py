"""Provider-neutral market-data contracts and quality boundaries."""

from quantos.data.calendar import (
    TradingCalendarRequest,
    TradingCalendarResult,
    TradingSession,
)
from quantos.data.contracts import (
    BarsResult,
    DataProviderCapabilities,
    DataSourceInfo,
    HistoricalBarsRequest,
    LatestTickRequest,
    TicksResult,
)
from quantos.data.exceptions import (
    CorruptDataFileError,
    DataConflictError,
    DataError,
    DataNotAvailableError,
    DataProviderError,
    DataStorageError,
    DataValidationError,
    DuplicateIngestionError,
    StagingCommitError,
    UnsupportedDataCapabilityError,
    UnsupportedSchemaVersionError,
)
from quantos.data.provider import DataProvider
from quantos.data.providers import MemoryDataProvider, ParquetDataProvider
from quantos.data.quality import (
    BarQualityValidator,
    DataQualityIssue,
    DataQualityReport,
    InstrumentQualityValidator,
)

__all__ = [
    "BarsResult",
    "BarQualityValidator",
    "CorruptDataFileError",
    "DataConflictError",
    "DataError",
    "DataNotAvailableError",
    "DataProvider",
    "DataProviderCapabilities",
    "DataProviderError",
    "DataQualityIssue",
    "DataStorageError",
    "DataQualityReport",
    "DataSourceInfo",
    "DataValidationError",
    "DuplicateIngestionError",
    "HistoricalBarsRequest",
    "InstrumentQualityValidator",
    "LatestTickRequest",
    "MemoryDataProvider",
    "TicksResult",
    "ParquetDataProvider",
    "StagingCommitError",
    "TradingCalendarRequest",
    "TradingCalendarResult",
    "TradingSession",
    "UnsupportedDataCapabilityError",
    "UnsupportedSchemaVersionError",
]
