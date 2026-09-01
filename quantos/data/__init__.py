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
    DataError,
    DataNotAvailableError,
    DataProviderError,
    DataValidationError,
    UnsupportedDataCapabilityError,
)
from quantos.data.provider import DataProvider
from quantos.data.providers import MemoryDataProvider
from quantos.data.quality import (
    BarQualityValidator,
    DataQualityIssue,
    DataQualityReport,
    InstrumentQualityValidator,
)

__all__ = [
    "BarsResult",
    "BarQualityValidator",
    "DataError",
    "DataNotAvailableError",
    "DataProvider",
    "DataProviderCapabilities",
    "DataProviderError",
    "DataQualityIssue",
    "DataQualityReport",
    "DataSourceInfo",
    "DataValidationError",
    "HistoricalBarsRequest",
    "InstrumentQualityValidator",
    "LatestTickRequest",
    "MemoryDataProvider",
    "TicksResult",
    "TradingCalendarRequest",
    "TradingCalendarResult",
    "TradingSession",
    "UnsupportedDataCapabilityError",
]
