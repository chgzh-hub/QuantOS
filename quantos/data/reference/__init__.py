"""Reference-data services and local calendar storage boundaries."""

from quantos.data.reference.adapter import (
    MemoryReferenceDataAdapter,
    ReferenceDataAdapter,
)
from quantos.data.reference.codec import TRADING_SESSION_SCHEMA_VERSION
from quantos.data.reference.exceptions import (
    ReferenceDataConflictError,
    ReferenceDataCorruptionError,
    ReferenceDataRecoveryRequiredError,
    ReferenceDataStorageError,
)
from quantos.data.reference.ingestion import ReferenceIngestionService
from quantos.data.reference.instruments import (
    InstrumentReferenceService,
    is_instrument_active_on,
)
from quantos.data.reference.integrity import validate_bars_against_reference
from quantos.data.reference.models import (
    CalendarWriteResult,
    InstrumentIngestionResult,
    ReferenceFileMetadata,
    ReferenceManifest,
    ReferenceSchema,
)
from quantos.data.reference.normalization import ReferenceNormalizer
from quantos.data.reference.quality import TradingCalendarQualityValidator
from quantos.data.reference.raw import (
    RawInstrumentRecord,
    RawTradingSessionRecord,
)
from quantos.data.reference.store import LocalTradingCalendarStore

__all__ = [
    "TRADING_SESSION_SCHEMA_VERSION",
    "CalendarWriteResult",
    "InstrumentIngestionResult",
    "InstrumentReferenceService",
    "LocalTradingCalendarStore",
    "MemoryReferenceDataAdapter",
    "RawInstrumentRecord",
    "RawTradingSessionRecord",
    "ReferenceDataConflictError",
    "ReferenceDataCorruptionError",
    "ReferenceDataRecoveryRequiredError",
    "ReferenceDataStorageError",
    "ReferenceFileMetadata",
    "ReferenceDataAdapter",
    "ReferenceIngestionService",
    "ReferenceManifest",
    "ReferenceNormalizer",
    "ReferenceSchema",
    "TradingCalendarQualityValidator",
    "validate_bars_against_reference",
    "is_instrument_active_on",
]
